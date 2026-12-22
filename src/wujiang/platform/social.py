"""Account friendships. Only participants ever see their shared relationship."""
from __future__ import annotations

import sqlite3
from http import HTTPStatus

from wujiang.platform.auth import AuthError, normalized_username_key, validate_username


def list_friends(connection: sqlite3.Connection, user_id: int) -> dict:
    groups = {"friends": [], "incoming": [], "outgoing": []}
    rows = connection.execute(
        """
        SELECT f.id, u.username, f.requester_id, f.requested_at, f.accepted_at
        FROM friendships f
        JOIN users u ON u.id = CASE WHEN f.requester_id = :me THEN f.recipient_id ELSE f.requester_id END
        WHERE f.requester_id = :me OR f.recipient_id = :me
        ORDER BY coalesce(f.accepted_at, f.requested_at) DESC, f.id DESC
        """,
        {"me": user_id},
    )
    for row in rows:
        if row["accepted_at"] is not None:
            group, since = "friends", row["accepted_at"]
        else:
            group = "outgoing" if row["requester_id"] == user_id else "incoming"
            since = row["requested_at"]
        groups[group].append({"id": row["id"], "username": row["username"], "since": since})
    return groups


def _request(connection: sqlite3.Connection, user_id: int, username: str, now: float) -> None:
    if not isinstance(username, str):
        raise AuthError("请输入对方的账号名。")
    target = connection.execute(
        "SELECT id FROM users WHERE normalized_username = ?",
        (normalized_username_key(validate_username(username)),),
    ).fetchone()
    if target is None:
        raise AuthError("没有找到该账号，请核对账号名。")
    other = target["id"]
    if other == user_id:
        raise AuthError("不能添加自己为好友。")
    existing = connection.execute(
        """
        SELECT requester_id, accepted_at FROM friendships
        WHERE min(requester_id, recipient_id) = ? AND max(requester_id, recipient_id) = ?
        """,
        (min(user_id, other), max(user_id, other)),
    ).fetchone()
    if existing:
        if existing["accepted_at"] is not None:
            message = "你们已经是好友了。"
        elif existing["requester_id"] == user_id:
            message = "已发出申请，等待对方确认。"
        else:
            message = "对方已发来申请，请在收到的申请中确认。"
        raise AuthError(message, status=HTTPStatus.CONFLICT)
    connection.execute(
        "INSERT INTO friendships(requester_id, recipient_id, requested_at) VALUES (?, ?, ?)",
        (user_id, other, now),
    )


def change_friendship(connection: sqlite3.Connection, user_id: int, command: dict, now: float) -> None:
    action = command.get("action")
    if action == "request":
        _request(connection, user_id, command.get("username", ""), now)
        return

    # Address the particular request, not a username. A late response to a withdrawn
    # request cannot accept or remove a later relationship between the same accounts.
    link_id = command.get("id")
    if type(link_id) is not int or not 0 < link_id < 2**63:
        raise AuthError("请选择要操作的好友或申请。")
    if action == "accept":
        result = connection.execute(
            "UPDATE friendships SET accepted_at = ? WHERE id = ? AND recipient_id = ? AND accepted_at IS NULL",
            (now, link_id, user_id),
        )
    elif action == "decline":
        result = connection.execute(
            "DELETE FROM friendships WHERE id = ? AND recipient_id = ? AND accepted_at IS NULL",
            (link_id, user_id),
        )
    elif action == "cancel":
        result = connection.execute(
            "DELETE FROM friendships WHERE id = ? AND requester_id = ? AND accepted_at IS NULL",
            (link_id, user_id),
        )
    elif action == "remove":
        result = connection.execute(
            "DELETE FROM friendships WHERE id = ? AND ? IN (recipient_id, requester_id) AND accepted_at IS NOT NULL",
            (link_id, user_id),
        )
    else:
        raise AuthError("不支持该好友操作。")
    if not result.rowcount:
        raise AuthError("好友关系已变化，请刷新后再试。", status=HTTPStatus.CONFLICT)

