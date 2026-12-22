"""Account-only statistics over completed games, independent of replay recording."""
from __future__ import annotations

import json
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field
from sqlite3 import Row
from typing import Any


COMBAT_FIELDS = ("kills", "damage_dealt", "damage_taken", "healing_done", "shields_broken", "chain_reactions")
MATCH_FIELDS = (
    "match_id", "room_id", "mode", "mode_name", "experience_kind", "created_at", "finished_at",
    "winner_team_id", "reason_code", "reason_text", "duration_seconds", "mvp_name", "result",
)
SEAT_FIELDS = (
    "player_id", "team_id", "team_name", "controller_type", "is_ai", "name", "hero_summary", "hero_total_count",
)
HERO_FIELDS = ("hero_code", "unit_id", "name", "owner_name", "owner_seat_id", "player_id", "contribution_score",
               "deaths", "actions", *COMBAT_FIELDS)


def _only(item: dict, keys: tuple[str, ...]) -> dict:
    return {
        key: item[key] for key in keys
        if key in item and not isinstance(item[key], (list, dict))
        and (not isinstance(item[key], float) or math.isfinite(item[key]))
    }


def _entries(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _positive_int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def seat_roster(seat: dict) -> list[dict]:
    """Normalize old and new rosters for mastery, personal stats and opponents alike."""
    roster = []
    for hero in _entries(seat.get("hero_roster")):
        code = str(hero.get("code") or hero.get("hero_code") or "").strip()
        count = _positive_int(hero.get("count", 1))
        if code and count:
            roster.append({"code": code, "name": str(hero.get("name") or code), "count": count})
    if roster:
        return roster
    names = {str(h["code"]): str(h["name"]) for h in _entries(seat.get("heroes")) if h.get("code") and h.get("name")}
    counts = seat.get("hero_counts")
    if isinstance(counts, dict):
        for code, raw in counts.items():
            count = _positive_int(raw)
            if code and count:
                roster.append({"code": code, "name": names.get(code, code), "count": count})
    if not roster and seat.get("hero_code"):
        code = str(seat["hero_code"])
        roster.append({"code": code, "name": str(seat.get("hero_name") or code), "count": 1})
    return roster


def _postgame(value: str) -> dict:
    try:
        loaded = json.loads(value)
    except (ValueError, TypeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _postgame_details(postgame: dict) -> dict:
    """Only expose the summary fields used for an expanded match."""
    mvp = postgame.get("mvp")
    return {
        **_only(postgame, ("completed_turns", "winner_team_name", "round_number", "round_limit")),
        "mvp": _only(mvp, (*HERO_FIELDS, "explanation")) if isinstance(mvp, dict) else None,
        "key_turns": [_only(turn, ("kind", "turn_index", "title", "detail"))
                      for turn in _entries(postgame.get("key_turns"))[-4:]],
        "hero_stats": [_only(item, HERO_FIELDS) for item in _entries(postgame.get("hero_stats"))],
        "team_stats": [_only(item, ("team_id", "team_name", *COMBAT_FIELDS))
                       for item in _entries(postgame.get("team_stats"))],
    }


def _owns(entry: dict, row: Row) -> bool:
    # player_id is a team, not a seat. A teammate may have picked the same hero.
    return (str(entry.get("owner_seat_id")) == str(row["seat_id"])
            and str(entry.get("player_id", row["team_id"])) == str(row["team_id"]))


def _empty_combat() -> dict:
    return dict.fromkeys(COMBAT_FIELDS, 0)


def _add_combat(totals: dict, entry: dict) -> None:
    for key, value in entry.items():
        totals[key] = round(totals[key] + value, 3)


def _personal_stats(row: Row, hero_stats: list[dict], roster: dict) -> tuple[dict | None, dict]:
    personal = None
    by_hero = {}
    for entry in hero_stats:
        if not _owns(entry, row):
            continue
        values = {key: value for key, value in _only(entry, COMBAT_FIELDS).items() if type(value) in (float, int)}
        if not values:
            continue
        if personal is None:
            personal = _empty_combat()
        _add_combat(personal, values)
        code = entry.get("hero_code")
        if isinstance(code, str) and code in roster:
            _add_combat(by_hero.setdefault(code, _empty_combat()), values)
    return personal, by_hero


def _results(matches: int, wins: int) -> dict:
    return {
        "matches": matches, "wins": wins, "losses": matches - wins,
        "win_rate": round(wins / matches, 4) if matches else 0.0,
    }


@dataclass
class _Performance:
    """Accumulate newest first, once per match even for duplicate heroes."""

    matches: int = 0
    wins: int = 0
    run: int = 0
    best: int = 0
    current: int = 0
    mvp_count: int = 0
    stats_matches: int = 0
    first_played_at: float = 0
    last_played_at: float = 0
    combat: dict = field(default_factory=_empty_combat)
    recent: list[str] = field(default_factory=list)

    def add(self, row: Row, stats: dict | None, is_mvp: bool) -> None:
        if not self.matches:
            self.last_played_at = row["finished_at"]
        self.first_played_at = row["finished_at"]
        self.matches += 1
        if row["result"] == "win":
            self.wins += 1
            self.run += 1
            self.best = max(self.best, self.run)
            if self.matches == self.wins:
                self.current = self.run
        else:
            self.run = 0
        if len(self.recent) < 20:
            self.recent.append(row["result"])
        if is_mvp:
            self.mvp_count += 1
        if stats is not None:
            self.stats_matches += 1
            _add_combat(self.combat, stats)

    def summary(self) -> dict:
        return {
            **_results(self.matches, self.wins),
            **self.combat,
            "stats_matches": self.stats_matches, "mvp_count": self.mvp_count,
            "best_win_streak": self.best, "win_streak": self.current,
            "first_played_at": self.first_played_at, "last_played_at": self.last_played_at,
        }


class MatchProfile:
    """Stream the account's history, retaining only the requested page of detailed rows."""

    def __init__(self, *, mode: str, days: int, hero: str, result: str, page: int, page_size: int):
        self.mode = mode
        self.since = time.time() - days * 86400 if days else 0
        self.hero = hero
        self.result = result
        self.page = page
        self.page_size = page_size
        self.summary = _Performance()
        self.total_seconds = 0
        self.modes: dict[str, dict] = {}
        self.heroes: dict[str, _Performance] = defaultdict(_Performance)
        self.opponents: dict[str, dict] = {}
        self.matches: list[dict] = []
        self.total = 0

    def _add_opponents(self, row: Row, seats: list[dict]) -> None:
        # Only on the selected hero's page. Cross-seat duplicates count as one encounter.
        if not row["team_id"]:
            return
        seen = set()
        for seat in seats:
            team = _positive_int(seat.get("team_id"))
            if not team or team == row["team_id"] or _positive_int(seat.get("player_id")) == row["seat_id"]:
                continue
            for hero in seat_roster(seat):
                code = hero["code"]
                if code in seen:
                    continue
                seen.add(code)
                group = self.opponents.setdefault(code, {
                    "hero_code": code, "hero_name": hero["name"], "matches": 0, "wins": 0,
                })
                group["matches"] += 1
                group["wins"] += int(row["result"] == "win")

    def add(self, row: Row, seats: list[dict], roster: dict[str, dict]) -> None:
        if row["finished_at"] < self.since or (self.mode != "all" and row["mode"] != self.mode):
            return
        if self.hero and self.hero not in roster:
            return
        postgame = _postgame(row["postgame_json"])
        mvp = postgame.get("mvp")
        is_mvp = isinstance(mvp, dict) and _owns(mvp, row)
        personal, by_hero = _personal_stats(row, _entries(postgame.get("hero_stats")), roster)
        self.summary.add(row, personal, is_mvp)
        self.total_seconds += row["duration_seconds"]
        group = self.modes.setdefault(row["mode"], {
            "mode": row["mode"], "mode_name": row["mode_name"], "matches": 0, "wins": 0,
        })
        group["matches"] += 1
        group["wins"] += int(row["result"] == "win")
        for code in roster:
            self.heroes[code].add(row, by_hero.get(code), is_mvp and mvp.get("hero_code") == code)
        if self.hero:
            self._add_opponents(row, seats)

        # Filtering the list by wins or losses must never manufacture a 100% or 0% win rate.
        if self.result != "all" and row["result"] != self.result:
            return
        self.total += 1
        if (self.page - 1) * self.page_size < self.total <= self.page * self.page_size:
            self.matches.append({
                **{key: row[key] for key in MATCH_FIELDS},
                "viewer_seat_id": row["seat_id"], "viewer_team_id": row["team_id"],
                "is_mvp": is_mvp, "personal_stats": personal, "my_heroes": list(roster.values()),
                "seats": [{**_only(seat, SEAT_FIELDS), "hero_roster": seat_roster(seat)} for seat in seats],
                "postgame": _postgame_details(postgame),
            })

    def payload(self, progression: dict) -> dict:
        # Mastery is account-wide; changing a date or mode must not demote a hero.
        heroes = []
        options = []
        for item in progression["hero_progress"]:
            code = item["hero_code"]
            options.append(_only(item, ("hero_code", "hero_name")))
            if code in self.heroes:
                performance = self.heroes[code]
                hero = {**item, **performance.summary(), "recent_results": performance.recent[:10]}
                if code == self.hero:
                    frequent = sorted(self.opponents.values(), key=lambda g: -g["matches"])[:3]
                    hero["opponents"] = [{**g, **_results(g["matches"], g["wins"])} for g in frequent]
                heroes.append(hero)
        heroes.sort(key=lambda hero: (-hero["matches"], -hero["wins"], -hero["last_played_at"]))
        count = self.summary.matches
        return {
            "summary": {
                **self.summary.summary(), "total_seconds": self.total_seconds,
                "average_seconds": round(self.total_seconds / count) if count else 0,
            },
            "recent_results": self.summary.recent,
            "modes": [{**group, **_results(group["matches"], group["wins"])} for group in self.modes.values()],
            "heroes": heroes, "hero_options": options, "next_goal": progression["next_goal"],
            "matches": self.matches, "total": self.total, "page": self.page, "page_size": self.page_size,
        }
