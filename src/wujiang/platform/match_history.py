from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any

from wujiang.platform.match_profile import MatchProfile, seat_roster


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MATCH_HISTORY_DB_PATH = PROJECT_ROOT / "var" / "match-history.sqlite3"
RECENT_MATCH_LIMIT = 10
MASTERY_LEVELS: tuple[tuple[int, str], ...] = (
    (1, "初识"),
    (3, "熟练"),
    (8, "精通"),
    (15, "专家"),
    (30, "大师"),
)


class MatchHistoryError(ValueError):
    pass


def match_history_database_path(raw_path: str | None = None) -> Path:
    configured = str(raw_path or os.environ.get("WUJIANG_MATCH_HISTORY_DB") or "").strip()
    return Path(configured).expanduser() if configured else DEFAULT_MATCH_HISTORY_DB_PATH


class MatchHistoryStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = match_history_database_path(str(db_path) if db_path is not None else None)
        self._lock = threading.RLock()
        self._schema_ready = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def healthcheck(self) -> None:
        self._ensure_schema()
        connection = self._connect()
        try:
            connection.execute("SELECT 1 FROM match_history LIMIT 1").fetchone()
        finally:
            connection.close()

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with closing(self._connect()) as connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS match_history (
                      match_id TEXT PRIMARY KEY,
                      room_id TEXT NOT NULL,
                      mode TEXT NOT NULL,
                      mode_name TEXT NOT NULL,
                      experience_kind TEXT NOT NULL,
                      created_at REAL NOT NULL,
                      finished_at REAL NOT NULL,
                      winner_team_id INTEGER NOT NULL,
                      reason_code TEXT NOT NULL,
                      reason_text TEXT NOT NULL,
                      duration_seconds INTEGER NOT NULL,
                      mvp_name TEXT,
                      replay_path TEXT NOT NULL,
                      replay_step_count INTEGER NOT NULL,
                      postgame_json TEXT NOT NULL,
                      seats_json TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS bp_choices (
                      match_id TEXT NOT NULL, step INTEGER NOT NULL, rules TEXT NOT NULL,
                      allies TEXT NOT NULL, enemies TEXT NOT NULL, user_id INTEGER,
                      eligible TEXT NOT NULL, hero TEXT NOT NULL, won INTEGER NOT NULL,
                      PRIMARY KEY (match_id, step)
                    );
                    CREATE INDEX IF NOT EXISTS idx_bp_context ON bp_choices(rules, allies, enemies);
                    CREATE TABLE IF NOT EXISTS match_participants (
                      match_id TEXT NOT NULL REFERENCES match_history(match_id) ON DELETE CASCADE,
                      user_id INTEGER NOT NULL,
                      seat_id INTEGER NOT NULL,
                      team_id INTEGER NOT NULL,
                      result TEXT NOT NULL,
                      PRIMARY KEY (match_id, user_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_match_participants_user
                      ON match_participants(user_id, match_id);
                    CREATE INDEX IF NOT EXISTS idx_match_history_finished
                      ON match_history(finished_at DESC);
                    CREATE TABLE IF NOT EXISTS chess_ai_samples (
                      sample_id TEXT NOT NULL, stage INTEGER NOT NULL,
                      kind TEXT NOT NULL, code TEXT NOT NULL, won INTEGER NOT NULL,
                      PRIMARY KEY (sample_id, kind, code)
                    );
                    CREATE INDEX IF NOT EXISTS idx_chess_ai_samples_context
                      ON chess_ai_samples(stage, kind, code);
                    CREATE TABLE IF NOT EXISTS chess_ai_aggregates (
                      stage INTEGER NOT NULL, kind TEXT NOT NULL, code TEXT NOT NULL,
                      plays INTEGER NOT NULL, wins INTEGER NOT NULL,
                      PRIMARY KEY (stage, kind, code)
                    );
                    CREATE TABLE IF NOT EXISTS chess_ai_rounds (
                      sample_id TEXT PRIMARY KEY, stage INTEGER NOT NULL,
                      won INTEGER NOT NULL, preparation_json TEXT NOT NULL
                    );
                    """
                )
                connection.commit()
            self._schema_ready = True

    def record_match(
        self,
        *,
        match: dict[str, Any],
        participants: list[dict[str, Any]],
    ) -> bool:
        self._ensure_schema()
        match_id = str(match.get("match_id") or "").strip()
        if not match_id or not (participants or match.get("bp_choices")):
            return False
        with self._lock, closing(self._connect()) as connection:
            inserted = connection.execute(
                """
                INSERT INTO match_history (
                  match_id, room_id, mode, mode_name, experience_kind,
                  created_at, finished_at, winner_team_id, reason_code, reason_text,
                  duration_seconds, mvp_name, replay_path, replay_step_count,
                  postgame_json, seats_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(match_id) DO NOTHING
                """,
                (
                    match_id,
                    str(match.get("room_id") or ""),
                    str(match.get("mode") or "classic"),
                    str(match.get("mode_name") or "标准选将"),
                    str(match.get("experience_kind") or "custom"),
                    float(match.get("created_at") or 0),
                    float(match.get("finished_at") or 0),
                    int(match.get("winner_team_id") or 0),
                    str(match.get("reason_code") or "other"),
                    str(match.get("reason_text") or "对局已结束。"),
                    max(0, int(match.get("duration_seconds") or 0)),
                    str(match.get("mvp_name") or "") or None,
                    str(match.get("replay_path") or ""),
                    max(0, int(match.get("replay_step_count") or 0)),
                    json.dumps(match.get("postgame") or {}, ensure_ascii=False),
                    json.dumps(match.get("seats") or [], ensure_ascii=False),
                ),
            )
            if not inserted.rowcount:
                return False
            for sample in match.get("bp_choices", ()):
                connection.execute(
                    "INSERT INTO bp_choices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (match_id, sample["step"], sample["rules"], sample["allies"], sample["enemies"],
                     sample["user_id"], json.dumps(sample["eligible"]), sample["hero"],
                     int(sample["team"] == match["winner_team_id"])),
                )
            for participant in participants:
                connection.execute(
                    """
                    INSERT INTO match_participants (match_id, user_id, seat_id, team_id, result)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        match_id,
                        int(participant["user_id"]),
                        int(participant["seat_id"]),
                        int(participant["team_id"]),
                        str(participant["result"]),
                    ),
                )
            connection.commit()
        return True

    def bp_results(self):
        """Aggregate BP outcomes across all recorded formats and rules."""
        self._ensure_schema()
        with closing(self._connect()) as connection:
            rows = connection.execute("""
                SELECT hero, COUNT(*) AS picks, SUM(won) AS wins FROM bp_choices
                GROUP BY hero
            """)
            return {row["hero"]: dict(row) for row in rows}

    def bp_pick_counts(self, lineups):
        """All-faction AI scores from one snapshot, without decoding eligibility lists."""
        self._ensure_schema()
        totals, exact = {}, {pair: {} for pair in lineups}

        def add(bucket, hero, won):
            row = bucket.setdefault(hero, {"picks": 0, "wins": 0})
            row["picks"] += 1
            row["wins"] += won

        with closing(self._connect()) as connection:
            for hero, won, allies, enemies in connection.execute("SELECT hero, won, allies, enemies FROM bp_choices"):
                add(totals, hero, won)
                if (allies, enemies) in exact:
                    add(exact[allies, enemies], hero, won)
        return totals, exact

    @staticmethod
    def _chess_stage(round_number: int) -> int:
        return 1 if round_number <= 3 else 2 if round_number <= 7 else 3

    def record_chess_round(self, game_id: str, round_number: int,
                           observations: list[dict[str, Any]]) -> None:
        """Record visible fielded choices once per real player's battle round."""
        if not game_id or not observations:
            return
        self._ensure_schema()
        stage = self._chess_stage(round_number)
        rows = []
        rounds = []
        for observation in observations:
            sample_id = f"{game_id}:{round_number}:{int(observation['seat_id'])}"
            won = int(bool(observation["won"]))
            rounds.append((sample_id, stage, won,
                           json.dumps(observation.get("preparation") or {}, ensure_ascii=False)))
            for kind in ("hero", "equipment", "synergy", "pair", "formation", "economy"):
                for code in set(observation.get(kind, ())):
                    rows.append((sample_id, stage, kind, str(code), won))
        with self._lock, closing(self._connect()) as connection:
            connection.executemany(
                "INSERT OR IGNORE INTO chess_ai_rounds (sample_id, stage, won, preparation_json) VALUES (?, ?, ?, ?)",
                rounds,
            )
            increments: dict[tuple[int, str, str], list[int]] = {}
            for row in rows:
                inserted = connection.execute(
                    "INSERT OR IGNORE INTO chess_ai_samples (sample_id, stage, kind, code, won) VALUES (?, ?, ?, ?, ?)",
                    row,
                )
                if inserted.rowcount:
                    aggregate = increments.setdefault((row[1], row[2], row[3]), [0, 0])
                    aggregate[0] += 1
                    aggregate[1] += row[4]
            connection.executemany(
                "INSERT INTO chess_ai_aggregates (stage, kind, code, plays, wins) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(stage, kind, code) DO UPDATE SET "
                "plays = plays + excluded.plays, wins = wins + excluded.wins",
                [(*key, *counts) for key, counts in increments.items()],
            )
            connection.commit()

    def chess_rates(self, round_number: int) -> dict[str, dict[str, dict[str, int]]]:
        """Use same-stage evidence once it is large enough, otherwise all rounds."""
        self._ensure_schema()
        stage = self._chess_stage(round_number)
        with closing(self._connect()) as connection:
            rows = connection.execute("SELECT stage, kind, code, plays, wins FROM chess_ai_aggregates")
            all_rates: dict[str, dict[str, dict[str, int]]] = {}
            stage_rates: dict[str, dict[str, dict[str, int]]] = {}
            for row in rows:
                kind, code = str(row["kind"]), str(row["code"])
                total = all_rates.setdefault(kind, {}).setdefault(code, {"plays": 0, "wins": 0})
                total["plays"] += int(row["plays"])
                total["wins"] += int(row["wins"])
                if int(row["stage"]) == stage:
                    stage_rates.setdefault(kind, {})[code] = {
                        "plays": int(row["plays"]), "wins": int(row["wins"])}
        return {kind: {code: (stage_rates.get(kind, {}).get(code, counts)
                              if stage_rates.get(kind, {}).get(code, {}).get("plays", 0) >= 16 else counts)
                       for code, counts in values.items()}
                for kind, values in all_rates.items()}

    def bp_rates(self, allies, enemies, *, user_id=None, fallback=False):
        """Count legal opportunities across all BP formats; prefer matching lineups."""
        self._ensure_schema()
        if fallback:
            query = """
                SELECT eligible, hero, won, (allies = ? AND enemies = ?) AS specificity
                FROM bp_choices
                WHERE 1 = 1
            """
            params = [allies, enemies]
        else:
            query = "SELECT eligible, hero, won, 1 AS specificity FROM bp_choices WHERE allies = ? AND enemies = ?"
            params = [allies, enemies]
        if user_id is not None:
            query += " AND user_id = ?"
            params.append(user_id)
        buckets = [{}, {}]
        with closing(self._connect()) as connection:
            for row in connection.execute(query, params):
                rates = buckets[row["specificity"]]
                for code in json.loads(row["eligible"]):
                    stat = rates.setdefault(code, {"available": 0, "picks": 0, "wins": 0})
                    stat["available"] += 1
                chosen = rates[row["hero"]]
                chosen["picks"] += 1
                chosen["wins"] += row["won"]
        if not fallback:
            return buckets[1]
        result = {}
        for scope, rates in zip(("overall", "lineup"), buckets):
            for code, counts in rates.items():
                result[code] = {**counts, "scope": scope}
        return result

    def _public_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "match_id": row["match_id"],
            "room_id": row["room_id"],
            "mode": row["mode"],
            "mode_name": row["mode_name"],
            "experience_kind": row["experience_kind"],
            "created_at": row["created_at"],
            "finished_at": row["finished_at"],
            "winner_team_id": row["winner_team_id"],
            "reason_code": row["reason_code"],
            "reason_text": row["reason_text"],
            "duration_seconds": row["duration_seconds"],
            "mvp_name": row["mvp_name"],
            "replay_step_count": row["replay_step_count"],
            "postgame": json.loads(row["postgame_json"]),
            "seats": json.loads(row["seats_json"]),
            "viewer_seat_id": row["seat_id"],
            "viewer_team_id": row["team_id"],
            "result": row["result"],
            "replay_available": False,
        }

    def list_recent(self, user_id: int, *, limit: int = RECENT_MATCH_LIMIT) -> list[dict[str, Any]]:
        self._ensure_schema()
        normalized_limit = max(1, min(int(limit), RECENT_MATCH_LIMIT))
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT history.*, participant.seat_id, participant.team_id, participant.result
                FROM match_history AS history
                JOIN match_participants AS participant ON participant.match_id = history.match_id
                WHERE participant.user_id = ?
                ORDER BY history.finished_at DESC, history.match_id DESC
                LIMIT ?
                """,
                (int(user_id), normalized_limit),
            ).fetchall()
        return [self._public_row(row) for row in rows]

    def get_for_user(self, user_id: int, match_id: str) -> dict[str, Any]:
        self._ensure_schema()
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT history.*, participant.seat_id, participant.team_id, participant.result
                FROM match_history AS history
                JOIN match_participants AS participant ON participant.match_id = history.match_id
                WHERE participant.user_id = ? AND history.match_id = ?
                """,
                (int(user_id), str(match_id or "").strip()),
            ).fetchone()
        if row is None:
            raise MatchHistoryError("战绩不存在，或当前账号没有查看权限。")
        payload = self._public_row(row)
        payload["replay_path"] = row["replay_path"]
        return payload

    @staticmethod
    def _mastery_level(points: int) -> dict[str, Any]:
        normalized = max(0, int(points))
        current_threshold, current_name = MASTERY_LEVELS[0]
        for threshold, name in MASTERY_LEVELS:
            if normalized < threshold:
                break
            current_threshold, current_name = threshold, name
        next_level = next(((threshold, name) for threshold, name in MASTERY_LEVELS if threshold > normalized), None)
        return {
            "name": current_name,
            "threshold": current_threshold,
            "next_name": next_level[1] if next_level else None,
            "next_threshold": next_level[0] if next_level else None,
            "remaining": max(0, next_level[0] - normalized) if next_level else 0,
        }

    def profile(self, user_id: int, *, mode: str = "all", days: int | str = 0, hero: str = "",
                result: str = "all", page: int | str = 1, page_size: int | str = 10) -> dict[str, Any]:
        try:
            days, page, page_size = int(days), int(page), int(page_size)
        except (ValueError, TypeError) as exc:
            raise MatchHistoryError("请检查战绩的时间范围和页码。") from exc
        if days not in (0, 7, 30) or page < 1 or not 1 <= page_size <= 30:
            raise MatchHistoryError("请检查战绩的时间范围和页码。")
        if mode not in ("all", "classic", "random", "bp") or result not in ("all", "win", "loss"):
            raise MatchHistoryError("请选择有效的对局模式和胜负结果。")
        profile = MatchProfile(mode=mode, days=days, hero=hero.strip(), result=result, page=page, page_size=page_size)
        progression = self._account_progression(user_id, profile)
        return profile.payload(progression)

    def progression_overview(self, user_id: int) -> dict[str, Any]:
        return self._account_progression(user_id)

    def _account_progression(self, user_id: int, profile: MatchProfile | None = None) -> dict[str, Any]:
        """Read mastery and optional profile data from a single consistent account snapshot."""
        self._ensure_schema()
        fields = "history.*" if profile is not None else "history.finished_at, history.seats_json"
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"""
                SELECT {fields}, participant.seat_id, participant.team_id, participant.result
                FROM match_history AS history
                JOIN match_participants AS participant ON participant.match_id = history.match_id
                WHERE participant.user_id = ?
                ORDER BY history.finished_at DESC, history.match_id DESC
                """,
                (int(user_id),),
            )
            return self._summarize_history(rows, profile)

    def _summarize_history(self, rows: sqlite3.Cursor, profile: MatchProfile | None) -> dict[str, Any]:
        heroes: dict[str, dict[str, Any]] = {}
        total_matches = 0
        total_wins = 0
        for row in rows:
            total_matches += 1
            won = str(row["result"]) == "win"
            if won:
                total_wins += 1
            try:
                seats = json.loads(row["seats_json"])
            except (TypeError, ValueError):
                seats = []
            seats = [s for s in seats if isinstance(s, dict)] if isinstance(seats, list) else []
            seat = next((s for s in seats if str(s.get("player_id")) == str(row["seat_id"])), {})
            distinct_roster = {hero["code"]: hero for hero in seat_roster(seat)}
            if profile is not None:
                profile.add(row, seats, distinct_roster)
            for code, hero in distinct_roster.items():
                progress = heroes.setdefault(
                    code,
                    {
                        "hero_code": code,
                        "hero_name": hero["name"],
                        "matches": 0,
                        "wins": 0,
                        "losses": 0,
                        "mastery_points": 0,
                        "last_played_at": 0.0,
                    },
                )
                if progress["hero_name"] == code:
                    progress["hero_name"] = hero["name"] or code
                progress["matches"] += 1
                progress["wins"] += 1 if won else 0
                progress["losses"] += 0 if won else 1
                progress["mastery_points"] += 2 if won else 1
                progress["last_played_at"] = max(float(progress["last_played_at"]), float(row["finished_at"] or 0))

        hero_progress: list[dict[str, Any]] = []
        for progress in heroes.values():
            level = self._mastery_level(int(progress["mastery_points"]))
            progress["mastery_level"] = level["name"]
            progress["mastery_threshold"] = level["threshold"]
            progress["next_mastery_level"] = level["next_name"]
            progress["next_mastery_threshold"] = level["next_threshold"]
            progress["points_to_next_level"] = level["remaining"]
            progress["win_rate"] = round(progress["wins"] / progress["matches"], 4) if progress["matches"] else 0.0
            hero_progress.append(progress)
        hero_progress.sort(
            key=lambda item: (
                -int(item["mastery_points"]),
                -int(item["matches"]),
                -int(item["wins"]),
                -float(item["last_played_at"]),
                str(item["hero_code"]),
            )
        )

        candidates = [item for item in hero_progress if item["next_mastery_level"]]
        candidates.sort(
            key=lambda item: (
                int(item["points_to_next_level"]),
                -int(item["mastery_points"]),
                -float(item["last_played_at"]),
                str(item["hero_code"]),
            )
        )
        if candidates:
            target = candidates[0]
            next_goal = {
                "kind": "mastery_level",
                "hero_code": target["hero_code"],
                "hero_name": target["hero_name"],
                "target_level": target["next_mastery_level"],
                "points_remaining": target["points_to_next_level"],
                "message": (
                    f"再获得 {target['points_to_next_level']} 点熟练度，"
                    f"{target['hero_name']}即可达到{target['next_mastery_level']}。"
                ),
            }
        elif hero_progress:
            next_goal = {
                "kind": "mastery_complete",
                "hero_code": hero_progress[0]["hero_code"],
                "hero_name": hero_progress[0]["hero_name"],
                "target_level": None,
                "points_remaining": 0,
                "message": f"{hero_progress[0]['hero_name']}已达到大师；尝试培养另一名武将。",
            }
        else:
            next_goal = {
                "kind": "first_match",
                "hero_code": None,
                "hero_name": None,
                "target_level": "初识",
                "points_remaining": 1,
                "message": "完成第一场正式对局，开始积累武将熟练度。",
            }

        return {
            "total_matches": total_matches,
            "total_wins": total_wins,
            "total_losses": total_matches - total_wins,
            "win_rate": round(total_wins / total_matches, 4) if total_matches else 0.0,
            "hero_progress": hero_progress,
            "next_goal": next_goal,
            "mastery_levels": [
                {"name": name, "threshold": threshold}
                for threshold, name in MASTERY_LEVELS
            ],
            "grants_gameplay_power": False,
        }
