from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from wujiang.platform.app_settings import RoomSettings


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AUTH_DB_PATH = PROJECT_ROOT / "var" / "wujiang.sqlite3"
PASSWORD_HASH_ITERATIONS = 300_000
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30
SESSION_IDLE_TTL_SECONDS = 60 * 60 * 24 * 7
SESSION_TOUCH_INTERVAL_SECONDS = 5 * 60
MAX_ACTIVE_SESSIONS_PER_USER = 8
SQLITE_BUSY_TIMEOUT_SECONDS = 30.0


class AuthError(Exception):
    def __init__(self, message: str, *, status: HTTPStatus = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class AuthUser:
    user_id: int
    username: str
    created_at: float

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.user_id,
            "username": self.username,
            "created_at": self.created_at,
        }


def auth_database_path(raw_path: str | None = None) -> Path:
    configured = str(raw_path or os.environ.get("WUJIANG_AUTH_DB") or "").strip()
    return Path(configured).expanduser() if configured else DEFAULT_AUTH_DB_PATH


def normalize_username(username: str) -> str:
    return " ".join(str(username or "").strip().split())


def normalized_username_key(username: str) -> str:
    return normalize_username(username).casefold()


def validate_username(username: str) -> str:
    normalized = normalize_username(username)
    if len(normalized) < 2:
        raise AuthError("用户名至少需要 2 个字符。")
    if len(normalized) > 32:
        raise AuthError("用户名最多 32 个字符。")
    if any(ord(char) < 32 for char in normalized):
        raise AuthError("用户名不能包含控制字符。")
    return normalized


def validate_password(password: str) -> str:
    raw = str(password or "")
    if len(raw) < 8:
        raise AuthError("密码至少需要 8 个字符。")
    if len(raw) > 128:
        raise AuthError("密码最多 128 个字符。")
    return raw


def validate_login_password(password: str) -> str:
    raw = str(password or "")
    if not raw or len(raw) > 128:
        raise AuthError("用户名或密码不正确。", status=HTTPStatus.UNAUTHORIZED)
    return raw


def hash_password(password: str, *, iterations: int = PASSWORD_HASH_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        algorithm, iterations_raw, salt_hex, digest_hex = encoded_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_raw)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (TypeError, ValueError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def password_hash_needs_upgrade(encoded_hash: str) -> bool:
    try:
        algorithm, iterations_raw, _salt_hex, _digest_hex = encoded_hash.split("$", 3)
        return algorithm != "pbkdf2_sha256" or int(iterations_raw) < PASSWORD_HASH_ITERATIONS
    except (AttributeError, TypeError, ValueError):
        return True


def session_token_hash(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


DUMMY_PASSWORD_HASH = hash_password("not-a-real-account-password")


def _database_is_busy(exc: sqlite3.OperationalError) -> bool:
    code = getattr(exc, "sqlite_errorcode", None)
    if code is not None:
        return (code & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    return str(exc).lower() in {"database is locked", "database table is locked"}


class UserStore:
    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        clock: Callable[[], float] = time.time,
        session_ttl_seconds: int = SESSION_TTL_SECONDS,
        session_idle_ttl_seconds: int = SESSION_IDLE_TTL_SECONDS,
        max_active_sessions_per_user: int = MAX_ACTIVE_SESSIONS_PER_USER,
        busy_timeout_seconds: float = SQLITE_BUSY_TIMEOUT_SECONDS,
    ) -> None:
        self.db_path = auth_database_path(str(db_path) if db_path is not None else None)
        self._clock = clock
        self._session_ttl_seconds = max(60, int(session_ttl_seconds))
        self._session_idle_ttl_seconds = max(60, int(session_idle_ttl_seconds))
        self._max_active_sessions_per_user = max(1, int(max_active_sessions_per_user))
        self._busy_timeout_seconds = max(0.0, float(busy_timeout_seconds))
        self._lock = threading.RLock()
        self._schema_ready = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db_path, timeout=self._busy_timeout_seconds)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def healthcheck(self) -> None:
        self._ensure_schema()
        connection = self._connect()
        try:
            connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        finally:
            connection.close()

    @contextmanager
    def _connection(self) -> sqlite3.Connection:
        connection: sqlite3.Connection | None = None
        try:
            connection = self._connect()
            yield connection
            connection.commit()
        except sqlite3.OperationalError as exc:
            if connection is not None:
                connection.rollback()
            if _database_is_busy(exc):
                raise AuthError("账号服务繁忙，请稍后重试。", status=HTTPStatus.SERVICE_UNAVAILABLE) from exc
            raise
        except Exception:
            if connection is not None:
                connection.rollback()
            raise
        finally:
            if connection is not None:
                connection.close()

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with self._connection() as connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,
                      username TEXT NOT NULL,
                      normalized_username TEXT NOT NULL UNIQUE,
                      password_hash TEXT NOT NULL,
                      created_at REAL NOT NULL,
                      updated_at REAL NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS sessions (
                      token TEXT PRIMARY KEY,
                      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                      created_at REAL NOT NULL,
                      last_seen_at REAL NOT NULL,
                      expires_at REAL NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
                    CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

                    CREATE TABLE IF NOT EXISTS friendships (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,
                      requester_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                      recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                      requested_at REAL NOT NULL,
                      accepted_at REAL,
                      CHECK (requester_id <> recipient_id)
                    );
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_friend_pair
                      ON friendships(min(requester_id, recipient_id), max(requester_id, recipient_id));
                    CREATE INDEX IF NOT EXISTS idx_friend_sender ON friendships(requester_id);
                    CREATE INDEX IF NOT EXISTS idx_friend_receiver ON friendships(recipient_id);

                    CREATE TABLE IF NOT EXISTS user_room_settings (
                      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                      ai_mode TEXT,
                      replay_recording TEXT,
                      autochess_replay INTEGER
                    );
                    """
                )
                session_columns = {
                    str(row["name"])
                    for row in connection.execute("PRAGMA table_info(sessions)").fetchall()
                }
                if "token_hash" not in session_columns:
                    connection.execute("ALTER TABLE sessions ADD COLUMN token_hash TEXT")
                legacy_rows = connection.execute(
                    "SELECT token FROM sessions WHERE token_hash IS NULL OR token_hash = ''"
                ).fetchall()
                for row in legacy_rows:
                    raw_token = str(row["token"])
                    digest = session_token_hash(raw_token)
                    connection.execute(
                        "UPDATE sessions SET token = ?, token_hash = ? WHERE token = ?",
                        (f"migrated:{digest}", digest, raw_token),
                    )
                connection.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_token_hash ON sessions(token_hash)"
                )
            self._schema_ready = True

    def friends(self, user_id: int, *, command: dict | None = None) -> dict:
        """Read the signed-in player's relationships, optionally applying one change first."""
        from wujiang.platform.social import change_friendship, list_friends

        self._ensure_schema()
        with self._connection() as connection:
            if command is not None:
                connection.execute("BEGIN IMMEDIATE")
                change_friendship(connection, user_id, command, self._clock())
            return list_friends(connection, user_id)

    def room_settings(self, user_id: int, *, patch: dict | None = None) -> RoomSettings:
        """Save only requested fields. Unset preferences inherit operator defaults."""
        from wujiang.platform.app_settings import RoomSettings, validated_settings_patch

        changes = validated_settings_patch(patch) if patch is not None else None
        self._ensure_schema()
        with self._connection() as connection:
            if changes:
                connection.execute(
                    """
                    INSERT INTO user_room_settings (user_id, ai_mode, replay_recording, autochess_replay)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                      ai_mode = COALESCE(excluded.ai_mode, ai_mode),
                      replay_recording = COALESCE(excluded.replay_recording, replay_recording),
                      autochess_replay = COALESCE(excluded.autochess_replay, autochess_replay)
                    """,
                    (user_id, changes.get("ai_mode"), changes.get("replay_recording"), changes.get("autochess_replay")),
                )
            row = connection.execute(
                "SELECT ai_mode, replay_recording, autochess_replay FROM user_room_settings WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return RoomSettings.resolve(dict(row) if row else None)

    def _user_from_row(self, row: sqlite3.Row | None) -> AuthUser | None:
        if row is None:
            return None
        return AuthUser(
            user_id=int(row["id"]),
            username=str(row["username"]),
            created_at=float(row["created_at"]),
        )

    def register(self, username: str, password: str) -> tuple[AuthUser, str]:
        normalized = validate_username(username)
        normalized_key = normalized_username_key(normalized)
        valid_password = validate_password(password)
        now = self._clock()
        with self._lock:
            self._ensure_schema()
            with self._connection() as connection:
                try:
                    cursor = connection.execute(
                        """
                        INSERT INTO users (username, normalized_username, password_hash, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (normalized, normalized_key, hash_password(valid_password), now, now),
                    )
                except sqlite3.IntegrityError as exc:
                    raise AuthError("这个用户名已经被注册。") from exc
                user = AuthUser(user_id=int(cursor.lastrowid), username=normalized, created_at=now)
                token = self._create_session(connection, user.user_id, now)
                return user, token

    def authenticate(self, username: str, password: str) -> tuple[AuthUser, str]:
        normalized_key = normalized_username_key(username)
        valid_password = validate_login_password(password)
        self._ensure_schema()
        # Password hashing is intentionally outside the write transaction.
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE normalized_username = ?",
                (normalized_key,),
            ).fetchone()
            encoded_hash = str(row["password_hash"]) if row is not None else DUMMY_PASSWORD_HASH
        password_matches = verify_password(valid_password, encoded_hash)
        if row is None or not password_matches:
            raise AuthError("用户名或密码不正确。", status=HTTPStatus.UNAUTHORIZED)
        user = self._user_from_row(row)
        if user is None:
            raise AuthError("用户不存在。", status=HTTPStatus.UNAUTHORIZED)
        upgraded_hash = hash_password(valid_password) if password_hash_needs_upgrade(encoded_hash) else None
        with self._connection() as connection:
            # Acquire the write lock before reading again, so a competing
            # strategy write cannot trap login in a read-to-write upgrade.
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?", (user.user_id,)
            ).fetchone()
            if current is None or str(current["password_hash"]) != encoded_hash:
                raise AuthError("用户名或密码不正确。", status=HTTPStatus.UNAUTHORIZED)
            now = self._clock()
            if upgraded_hash is not None:
                connection.execute(
                    "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                    (upgraded_hash, now, user.user_id),
                )
            token = self._create_session(connection, user.user_id, now)
            return user, token

    def user_for_session(self, token: str) -> AuthUser:
        normalized_token = str(token or "").strip()
        if not normalized_token:
            raise AuthError("缺少登录令牌。", status=HTTPStatus.UNAUTHORIZED)
        now = self._clock()
        token_hash = session_token_hash(normalized_token)
        with self._lock:
            self._ensure_schema()
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT users.*, sessions.last_seen_at
                    FROM sessions
                    JOIN users ON users.id = sessions.user_id
                    WHERE sessions.token_hash = ? AND sessions.expires_at > ?
                      AND sessions.last_seen_at > ?
                    """,
                    (token_hash, now, now - self._session_idle_ttl_seconds),
                ).fetchone()
                if row is None:
                    connection.execute(
                        "DELETE FROM sessions WHERE token_hash = ?",
                        (token_hash,),
                    )
                    raise AuthError("登录状态已失效，请重新登录。", status=HTTPStatus.UNAUTHORIZED)
                if now - float(row["last_seen_at"]) >= SESSION_TOUCH_INTERVAL_SECONDS:
                    connection.execute(
                        "UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?",
                        (now, token_hash),
                    )
                user = self._user_from_row(row)
                if user is None:
                    raise AuthError("登录状态已失效，请重新登录。", status=HTTPStatus.UNAUTHORIZED)
                return user

    def logout(self, token: str) -> None:
        normalized_token = str(token or "").strip()
        if not normalized_token:
            return
        with self._lock:
            self._ensure_schema()
            with self._connection() as connection:
                connection.execute(
                    "DELETE FROM sessions WHERE token_hash = ?",
                    (session_token_hash(normalized_token),),
                )

    def _create_session(self, connection: sqlite3.Connection, user_id: int, now: float) -> str:
        connection.execute(
            "DELETE FROM sessions WHERE expires_at <= ? OR last_seen_at <= ?",
            (now, now - self._session_idle_ttl_seconds),
        )
        overflow = connection.execute(
            """
            SELECT token_hash FROM sessions WHERE user_id = ?
            ORDER BY last_seen_at DESC, created_at DESC
            LIMIT -1 OFFSET ?
            """,
            (user_id, self._max_active_sessions_per_user - 1),
        ).fetchall()
        if overflow:
            connection.executemany(
                "DELETE FROM sessions WHERE token_hash = ?",
                [(str(row["token_hash"]),) for row in overflow],
            )
        token = secrets.token_urlsafe(32)
        token_hash = session_token_hash(token)
        connection.execute(
            """
            INSERT INTO sessions (token, token_hash, user_id, created_at, last_seen_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (f"stored:{token_hash}", token_hash, user_id, now, now, now + self._session_ttl_seconds),
        )
        return token
