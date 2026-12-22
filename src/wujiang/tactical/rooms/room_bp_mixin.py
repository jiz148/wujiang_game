"""GameRoom RoomBPMixin methods, retained under the public API."""

from __future__ import annotations

import json
import secrets

from typing import Any, Optional

class RoomBPMixin:
    """A cohesive Battle responsibility with no independent state."""

    def _bp_individual(self) -> bool:
        # Legacy two-side rooms may create temporary AI seats after the draft.
        seats = [seat for seat in self.seats.values() if seat.player_id not in self.bp_virtual_seat_ids]
        return len(seats) > 2 or any(seat.team_id not in (1, 2) for seat in seats)

    def _bp_participants(self) -> tuple[int, ...]:
        """Draft slots are independent of the factions used for combat and wins."""
        if self._bp_individual():
            return tuple(sorted(key for key in self.seats if key not in self.bp_virtual_seat_ids))
        return (1, 2)

    def _bp_faction(self, participant: int) -> int:
        return self.seats[participant].team_id if self._bp_individual() else participant

    def _bp_order(self, first: int, offset: int = 0) -> tuple[int, ...]:
        slots = self._bp_participants()
        start = (slots.index(first) + offset) % len(slots)
        return slots[start:] + slots[:start]

    def set_bp_team_size(self, token: str, team_size: Any) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
        )
        with self._lock:
            self.require_host(token)
            if self.status != "lobby" or self.mode != "bp":
                raise RoomError("只能在BP模式大厅设置武将数量。")
            if str(team_size) not in {"3", "5"}:
                raise RoomError("BP模式只支持3v3或5v5。")
            team_size = int(team_size)
            if self.bp_team_size != team_size:
                self.bp_team_size = team_size
                self.invalidate_readiness()
                self.touch()


    def set_bp_settings(self, token: str, *, team_size: Any, level_cap: Any, show_win_count: Any,
                        bp_format: Any = None, allow_same_hero: Any = None, tier_pool: Any = None,
                        tier_rounds: Any = None, rule_mode: Any = None,
                        fixed_rule: Any = None, rule_pool: Any = None) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
            normalize_bp_format,
            normalize_bp_rule_code,
            normalize_bp_rule_mode,
            normalize_bp_rule_pool,
            normalize_bp_tier_pool,
            normalize_bp_tier_rounds,
        )
        with self._lock:
            self.require_host(token)
            if self.status != "lobby" or self.mode != "bp":
                raise RoomError("只能在BP模式大厅修改赛前设置。")
            if str(team_size) not in {"3", "5"}:
                raise RoomError("BP模式只支持3v3或5v5。")
            size = int(team_size)
            if isinstance(level_cap, bool) or not str(level_cap).isdigit() or not 1 <= int(level_cap) <= 50:
                raise RoomError("每人选将总等级上限必须为1到50的整数。")
            if not isinstance(show_win_count, bool):
                raise RoomError("胜场显示设置无效。")
            next_format = self.bp_format if bp_format is None else normalize_bp_format(bp_format)
            next_same = False  # Older clients can submit this option, but uniqueness is mandatory.
            next_pool = self.bp_tier_pool if tier_pool is None else normalize_bp_tier_pool(tier_pool)
            next_rounds = self.bp_tier_rounds if tier_rounds is None else normalize_bp_tier_rounds(tier_rounds)
            try:
                next_rule_mode = self.bp_rule_mode if rule_mode is None else normalize_bp_rule_mode(rule_mode)
                next_fixed_rule = self.bp_fixed_rule if fixed_rule is None else normalize_bp_rule_code(fixed_rule)
                next_rule_pool = self.bp_rule_pool if rule_pool is None else normalize_bp_rule_pool(rule_pool)
            except ValueError as exc:
                raise RoomError(str(exc)) from exc
            cap = int(level_cap)
            if (size == self.bp_team_size and cap == self.bp_level_caps[size]
                    and show_win_count == self.bp_show_win_count
                    and next_format == self.bp_format
                    and next_same == bool(self.bp_allow_same_hero)
                    and tuple(next_pool) == tuple(self.bp_tier_pool)
                    and next_rounds == int(self.bp_tier_rounds)
                    and next_rule_mode == self.bp_rule_mode
                    and next_fixed_rule == self.bp_fixed_rule
                    and tuple(next_rule_pool) == tuple(self.bp_rule_pool)):
                return
            self.bp_team_size = size
            self.bp_level_caps[size] = cap
            self.bp_show_win_count = show_win_count
            self.bp_format = next_format
            self.bp_allow_same_hero = next_same
            self.bp_tier_pool = tuple(next_pool)
            self.bp_tier_rounds = next_rounds
            self.bp_rule_mode = next_rule_mode
            self.bp_fixed_rule = next_fixed_rule
            self.bp_rule_pool = tuple(next_rule_pool)
            self._bp_legal_cache = None
            self.invalidate_readiness()
            self.touch()


    def set_bp_captain(self, token: str, team_id: Any, seat_id: Any) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
            normalize_team_id,
        )
        with self._lock:
            self.require_host(token)
            if self.status != "lobby" or self.mode != "bp":
                raise RoomError("只能在BP模式大厅指定队长。")
            if self._bp_individual():
                raise RoomError("多人 BP 由每名玩家独立禁选，无需指定队长。")
            team = normalize_team_id(team_id)
            seat = self._seat(seat_id)
            if not seat.is_human or seat.team_id != team:
                raise RoomError("队长必须是该队的真人玩家。")
            if self.bp_captains.get(team) != seat.player_id:
                self.bp_captains[team] = seat.player_id
                self.invalidate_readiness()
                self.touch()


    def _sync_default_captains(self) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            TEAM_IDS,
        )
        if self.mode != "bp" or self.status != "lobby":
            return
        if self._bp_individual():
            self.bp_captains = {slot: slot for slot in self._bp_participants()}
            return
        for team_id in TEAM_IDS:
            current = self.seats.get(self.bp_captains.get(team_id, -1))
            if current is not None and current.is_human and current.team_id == team_id:
                continue
            ai = next((seat for seat in self._team_seats(team_id) if seat.is_ai), None)
            humans = [seat for seat in self._team_seats(team_id) if seat.is_human]
            if len(humans) == 1:
                self.bp_captains[team_id] = humans[0].player_id
            elif not humans and ai:
                self.bp_captains[team_id] = ai.player_id


    def _tier_round_steps(self, round_plan: dict[str, Any]) -> list[tuple[str, int]]:
        from wujiang.tactical.rooms.multiplayer import (
            tier_round_steps,
        )
        steps = round_plan.get("steps")
        if steps is None:
            return tier_round_steps(int(round_plan["starter"]), int(round_plan["bans"]), int(round_plan["picks"]),
                                    participants=self._bp_participants())
        return [(str(kind), int(team)) for kind, team in steps]


    def _bp_sequence(self) -> list[tuple[str, int]]:
        from wujiang.tactical.rooms.multiplayer import (
            BP_FORMAT_TIER,
        )
        if self.bp_format == BP_FORMAT_TIER:
            sequence: list[tuple[str, int]] = []
            for round_plan in self.bp_tier_plan:
                sequence += self._tier_round_steps(round_plan)
            return sequence
        first = self.bp_first_pick_team
        if first not in self._bp_participants():
            return []
        stages = (2, 2, 1) if self.bp_team_size == 5 else (2, 1)
        steps = ((kind, slot) for index, count in enumerate(stages)
                 for kind in ("ban", "pick") for slot in self._bp_order(first, index)
                 for _ in range(count))
        return [step for index, step in enumerate(steps) if index not in self.bp_skipped_bans]


    def _bp_picks(self, team_id: int) -> list[str]:
        return [action["hero_code"] for action in self.bp_actions if action["kind"] == "pick" and action["team_id"] == team_id]


    def _bp_level_cap(self) -> int:
        return int(self.bp_level_caps.get(self.bp_team_size, self.bp_team_size * 5))


    def _bp_total_level(self, team_id: int, actions: Optional[list[dict[str, Any]]] = None, *, known=None) -> int:
        from wujiang.tactical.rooms.multiplayer import (
            hero_lookup,
        )
        known = known if known is not None else hero_lookup()
        return sum(int(action.get("level", known.get(action["hero_code"], {}).get("level", 0)))
                   for action in (self.bp_actions if actions is None else actions)
                   if action["kind"] == "pick" and action["team_id"] == team_id)


    def _bp_draft_feasible(self, actions: list[dict[str, Any]],
                           *, banned_levels: Optional[tuple[int, ...]] = None, known=None) -> bool:
        from wujiang.tactical.rooms.multiplayer import (
            BP_FORMAT_TIER,
            hero_lookup,
            lru_cache,
        )
        if self.bp_format == BP_FORMAT_TIER:
            return True
        known = known if known is not None else hero_lookup()
        used = {action["hero_code"] for action in actions}
        excluded = set(self.bp_auto_banned_levels if banned_levels is None else banned_levels)
        available_levels = sorted(int(hero["level"]) for code, hero in known.items()
                                  if code not in used and int(hero["level"]) not in excluded)
        participants = self._bp_participants()
        needs = tuple(self.bp_team_size - sum(action["kind"] == "pick" and action["team_id"] == team
                                                for action in actions) for team in participants)
        budgets = tuple(self._bp_level_cap() - self._bp_total_level(team, actions, known=known) for team in participants)
        if any(need < 0 or budget < 0 for need, budget in zip(needs, budgets)):
            return False
        # Picks are mandatory. Bans without a legal target are skipped.
        if len(available_levels) < sum(needs):
            return False
        if any(sum(available_levels[:need]) > budget for need, budget in zip(needs, budgets)):
            return False
        if sum(available_levels[:sum(needs)]) > sum(budgets):
            return False
        # Any feasible completion can substitute the cheapest remaining heroes.
        # Assign the most expensive of those first, merging equivalent budgets.
        levels = tuple(reversed(available_levels[:sum(needs)]))

        @lru_cache(maxsize=None)
        def can_fill(index: int, remaining: tuple[tuple[int, int], ...]) -> bool:
            if index == len(levels):
                return True
            level = levels[index]
            for pos, (need, budget) in enumerate(remaining):
                if not need or budget < level or (pos and remaining[pos - 1] == (need, budget)):
                    continue
                updated = list(remaining)
                updated[pos] = (need - 1, budget - level)
                if can_fill(index + 1, tuple(sorted(updated))):
                    return True
            return False

        return can_fill(0, tuple(sorted(zip(needs, budgets))))


    def _bp_pool_size(self, known) -> int:
        if self.bp_format != "tier":
            return len(known)
        from collections import Counter

        players = len(self._bp_participants())
        counts = Counter(int(hero["level"]) for hero in known.values())
        minimum = sum(players for count in counts.values() if count >= players)
        return min(len(known), max(minimum, round(len(known) * players / 6)))


    def _catalog_level_counts(self) -> Counter[int]:
        from wujiang.tactical.rooms.multiplayer import (
            Counter,
            hero_lookup,
        )
        known = hero_lookup()
        return Counter(int(known[code]["level"]) for code in (self.bp_hero_pool or known))


    def _tier_pool_can_start(self) -> bool:
        from wujiang.tactical.rooms.multiplayer import (
            bp_tier_round_shape,
        )
        counts = self._catalog_level_counts()
        players = len(self._bp_participants())
        return any(
            bp_tier_round_shape(counts[level], player_count=players) is not None
            for level in self.bp_tier_pool
        )


    def _plan_tier_rounds(self) -> list[dict[str, Any]]:
        from wujiang.tactical.rooms.multiplayer import (
            bp_tier_round_shape,
            secrets,
            tier_round_steps,
        )
        counts = self._catalog_level_counts()
        slots = self._bp_participants()
        first = self.bp_first_pick_team if self.bp_first_pick_team in slots else secrets.choice(list(slots))
        plan: list[dict[str, Any]] = []
        for index in range(int(self.bp_tier_rounds)):
            pool = [
                level for level in self.bp_tier_pool
                if bp_tier_round_shape(counts[level], player_count=len(slots)) is not None
            ]
            if not pool:
                break
            level = secrets.choice(pool)
            bans, picks = bp_tier_round_shape(counts[level], player_count=len(slots))
            counts[level] -= len(slots) * (bans + picks)
            starter = self._bp_order(first, index)[0]
            plan.append({
                "level": level,
                "bans": bans,
                "picks": picks,
                "starter": starter,
                "steps": tier_round_steps(starter, bans, picks, participants=slots),
            })
        return plan


    def _bp_tier_round_at(self, step_index: int) -> tuple[Optional[dict[str, Any]], Optional[int]]:
        cursor = 0
        number = 0
        for round_plan in self.bp_tier_plan:
            steps = self._tier_round_steps(round_plan)
            if not steps:
                continue
            number += 1
            if step_index < cursor + len(steps):
                return round_plan, number
            cursor += len(steps)
        return None, None


    def _tier_step_has_hero(self, kind: str, team: int, level: int) -> bool:
        from wujiang.tactical.rooms.multiplayer import (
            hero_lookup,
        )
        known = hero_lookup()
        for code in self.bp_hero_pool or known:
            hero = known.get(code)
            if hero is None:
                continue
            if int(hero["level"]) != int(level):
                continue
            if self._bp_hero_taken_error(code, team, kind) is None:
                return True
        return False


    def _drop_stuck_tier_steps(self) -> None:
        """当前这一步已经没有武将可选时，把这一步拿掉，避免整局卡死。"""
        from wujiang.tactical.rooms.multiplayer import (
            BP_FORMAT_TIER,
        )
        if self.bp_format != BP_FORMAT_TIER or self.status != "bp":
            return
        changed = False
        for _ in range(len(self._bp_sequence())):
            index = len(self.bp_actions)
            sequence = self._bp_sequence()
            if index >= len(sequence):
                break
            kind, team = sequence[index]
            round_plan, _number = self._bp_tier_round_at(index)
            if round_plan is None:
                break
            if self._tier_step_has_hero(kind, team, int(round_plan["level"])):
                break
            if "steps" not in round_plan:
                round_plan["steps"] = self._tier_round_steps(round_plan)
            cursor = 0
            for earlier in self.bp_tier_plan:
                if earlier is round_plan:
                    break
                cursor += len(self._tier_round_steps(earlier))
            offset = index - cursor
            steps = round_plan.get("steps") or []
            if offset < 0 or offset >= len(steps):
                break
            del steps[offset]
            changed = True
        if changed:
            self._bp_legal_cache = None
            self.touch()


    def _bp_hero_taken_error(self, hero_code: str, team: int, kind: str) -> Optional[str]:
        for action in self.bp_actions:
            if action["hero_code"] == hero_code:
                return "该武将已经被禁用。" if action["kind"] == "ban" else "该武将已经被选走。"
        return None


    def _bp_choice_error(self, kind: str, team: int, hero_code: str, *, known=None) -> Optional[str]:
        from wujiang.tactical.rooms.multiplayer import (
            BP_FORMAT_TIER,
            hero_lookup,
            team_name,
        )
        known = known if known is not None else hero_lookup()
        hero = known.get(hero_code)
        if hero is None:
            return "所选武将不存在。"
        if self.bp_format == BP_FORMAT_TIER and self.bp_hero_pool and hero_code not in self.bp_hero_pool:
            return "该武将不在本局武将池中。"
        level = int(hero["level"])
        if self.bp_format == BP_FORMAT_TIER:
            round_plan, _round_number = self._bp_tier_round_at(len(self.bp_actions))
            if round_plan is None:
                return "BP 已经结束。"
            if level != int(round_plan["level"]):
                return f"这一轮只能选择 {int(round_plan['level'])} 点的武将。"
            return self._bp_hero_taken_error(hero_code, team, kind)
        if level in self.bp_auto_banned_levels:
            return "该等级已被系统禁用。"
        taken = self._bp_hero_taken_error(hero_code, team, kind)
        if taken is not None:
            return taken
        if kind == "pick" and self._bp_total_level(team, known=known) + level > self._bp_level_cap():
            name = f"席位 {team}" if self._bp_individual() else team_name(team)
            return f"{name}选将总等级不能超过{self._bp_level_cap()}。"
        if kind == "ban" and not any(
            len(self._bp_picks(candidate_team)) < self.bp_team_size
            and self._bp_draft_feasible([*self.bp_actions, {"kind": "pick", "team_id": candidate_team,
                                                            "hero_code": hero_code, "level": level}], known=known)
            for candidate_team in self._bp_participants()
        ):
            return "该武将的等级选后无法补齐阵容，不能禁用。"
        candidate = {"kind": kind, "team_id": team, "hero_code": hero_code, "level": level}
        if not self._bp_draft_feasible([*self.bp_actions, candidate], known=known):
            return "这次禁选会使其他玩家无法在等级上限内补齐阵容，请换一名武将。"
        return None


    def _bp_legal_levels(self) -> list[int]:
        from wujiang.tactical.rooms.multiplayer import (
            hero_lookup,
        )
        sequence = self._bp_sequence()
        if self.status != "bp" or len(self.bp_actions) >= len(sequence):
            return []
        kind, team = sequence[len(self.bp_actions)]
        key = (self._bp_participants(), self.bp_team_size, self._bp_level_cap(), self.bp_hero_pool, self.bp_auto_banned_levels,
               self.bp_first_pick_team, self.bp_format, bool(self.bp_allow_same_hero), kind, team,
               tuple((action["kind"], action["team_id"], action["hero_code"])
                     for action in self.bp_actions))
        cached = getattr(self, "_bp_legal_cache", None)
        if cached and cached[0] == key:
            return cached[1]
        known = hero_lookup()
        legal = sorted({int(known[code]["level"]) for code in self._bp_candidates(kind, team, known=known)})
        self._bp_legal_cache = (key, legal)
        return legal


    def _bp_candidates(self, kind, team, *, known=None):
        from wujiang.tactical.rooms.multiplayer import BP_FORMAT_TIER, hero_lookup
        known = known if known is not None else hero_lookup()
        # Availability and budget feasibility are symmetric within these groups.
        groups = {}
        result = []
        for code in self.bp_hero_pool if self.bp_format == BP_FORMAT_TIER and self.bp_hero_pool else known:
            if self._bp_hero_taken_error(code, team, kind):
                continue
            key = known[code]["level"]
            if key not in groups:
                groups[key] = self._bp_choice_error(kind, team, code, known=known) is None
            if groups[key]:
                result.append(code)
        return result

    def _bp_context(self, team, *, banning=False):
        plan, _ = self._bp_tier_round_at(len(self.bp_actions))
        rules = [self.bp_format, self.bp_team_size, sorted(self.bp_special_modes), False,
                 plan["level"] if plan else None, self._bp_level_cap() if self.bp_format == "full" else None]
        allies, enemies = [], []
        for slot in self._bp_participants():
            side = allies if self._bp_faction(slot) == self._bp_faction(team) else enemies
            side.extend(self._bp_picks(slot))
        if banning:
            allies, enemies = enemies, allies
        return tuple(json.dumps(value) for value in (rules, sorted(allies), sorted(enemies)))

    def _advance_bp_ai(self):
        while self.status == "bp":
            self._drop_stuck_tier_steps()
            if self._bp_phase() != "draft":
                return
            index = len(self.bp_actions)
            sequence = self._bp_sequence()
            kind, team = sequence[index]
            if kind == "ban" and self.bp_format == "full" and not self._bp_legal_levels():
                # Everyone bans from the same pool. It can only change after a pick.
                # Store original step offsets so saved games retain a compact action log.
                for next_kind, _ in sequence[index:]:
                    if next_kind != "ban":
                        break
                    self.bp_skipped_bans.add(index + len(self.bp_skipped_bans))
                self._bp_legal_cache = None
                continue
            captain = self.seats.get(self.bp_captains.get(team))
            if not captain or not captain.is_ai:
                return
            self._choose_bp_ai(kind, team, captain)

    def _choose_bp_ai(self, kind, team, captain):
        from wujiang.platform.http import runtime
        from wujiang.tactical.rooms.bp_draft_ai import draft_choice
        from wujiang.tactical.rooms.multiplayer import hero_lookup
        known = hero_lookup()
        candidates = self._bp_candidates(kind, team, known=known)
        code = draft_choice(self, kind, team, candidates, known, runtime.MATCH_HISTORY_STORE)
        self._commit_bp_choice(kind, team, code, captain, candidates)

    def _commit_bp_choice(self, kind, team, code, captain, candidates=None):
        from wujiang.tactical.rooms.multiplayer import hero_lookup
        if kind == "pick":
            rules, allies, enemies = self._bp_context(team)
            if not hasattr(self, "bp_choice_samples"):
                self.bp_choice_samples = []
            self.bp_choice_samples.append(dict(step=len(self.bp_actions), rules=rules, allies=allies,
                                               enemies=enemies, eligible=candidates or self._bp_candidates(kind, team),
                                               team=self._bp_faction(team), hero=code, user_id=captain.account_user_id))
        self.bp_actions.append(dict(kind=kind, team_id=team, hero_code=code, level=int(hero_lookup()[code]["level"])))

    def _bp_phase(self) -> str:
        if self.status != "bp":
            return "closed"
        if len(self.bp_actions) < len(self._bp_sequence()):
            return "draft"
        if not self.bp_assign_opened:
            return "review"
        return "assign"


    def _roll_bp_special_modes(self) -> tuple[str, ...]:
        if self._bp_individual():
            return ()
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
            SPECIAL_MODE_BY_CODE,
            choose_bp_special_modes,
        )
        if self.bp_rule_mode == "fixed":
            code = self.bp_fixed_rule if self.bp_fixed_rule in SPECIAL_MODE_BY_CODE else "none"
            return choose_bp_special_modes((code,))
        pool = tuple(self.bp_rule_pool)
        if not pool:
            raise RoomError("请至少勾选一条可随机的规则。")
        try:
            return choose_bp_special_modes(pool)
        except ValueError as exc:
            raise RoomError("请至少勾选一条可随机的规则。") from exc


    def _begin_bp(self) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            BP_FORMAT_TIER,
            RoomError,
            secrets,
        )
        self._sync_default_captains()
        self.bp_allow_same_hero = False
        self.bp_skipped_bans.clear()
        # Battle match IDs are issued only after BP. Even a rematch in this
        # room with an identical first step must invalidate the old page.
        self.bp_draft_id = secrets.token_hex(12)
        if self.bp_format == BP_FORMAT_TIER:
            self._begin_tier_bp()
            self._advance_bp_ai()
            return
        self.bp_hero_pool = ()
        self.bp_auto_banned_levels = ()
        if not self._bp_draft_feasible([]):
            raise RoomError("当前公开武将无法在等级上限内完成所有玩家的禁选。")
        self.bp_special_modes = self._roll_bp_special_modes()
        self.bp_first_pick_team = secrets.choice(self._bp_participants())
        self.bp_choice_samples = []
        self.bp_actions = []
        self.bp_assignments = {}
        self.bp_assign_opened = False
        self.bp_team_ai = self._bp_default_control()
        self.bp_tier_plan = []
        self.status = "bp"
        self._advance_bp_ai()


    def _bp_default_control(self) -> dict[int, bool]:
        """Default battle control only. Draft choices still belong to each captain."""
        return dict.fromkeys(self._bp_participants(), True)

    def _begin_tier_bp(self) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
            draw_bp_hero_pool,
            hero_lookup,
            secrets,
        )
        known = hero_lookup()
        slots = self._bp_participants()
        self.bp_hero_pool = draw_bp_hero_pool(known, size=self._bp_pool_size(known), player_count=len(slots))
        if not self._tier_pool_can_start():
            self.bp_hero_pool = ()
            raise RoomError("勾选等级中的武将不足以让每人选到一名。")
        self.bp_first_pick_team = secrets.choice(list(slots))
        plan = self._plan_tier_rounds()
        if not plan:
            self.bp_first_pick_team = None
            self.bp_hero_pool = ()
            raise RoomError("勾选等级中的武将不足以让每人选到一名。")
        self.bp_tier_plan = plan
        self.bp_auto_banned_levels = ()
        self.bp_special_modes = self._roll_bp_special_modes()
        self.bp_choice_samples = []
        self.bp_actions = []
        self.bp_assignments = {}
        self.bp_assign_opened = False
        self.bp_team_ai = self._bp_default_control()
        self.status = "bp"


    def open_bp_assign(self, token: str) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
        )
        with self._lock:
            self.require_host(token)
            if self.mode != "bp" or self._bp_phase() != "review":
                raise RoomError("禁选结束后，才能进入分配。")
            self.bp_assign_opened = True
            self.touch()


    def set_bp_team_ai(self, token: str, team_id: Any, enabled: Any) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
            normalize_team_id,
        )
        with self._lock:
            seat = self.require_seat(token)
            if self.mode != "bp" or self._bp_phase() != "assign":
                raise RoomError("进入分配后才能选择是否交给 AI。")
            team = normalize_team_id(team_id)
            if not isinstance(enabled, bool):
                raise RoomError("AI 控制设置无效。")
            if self._bp_individual():
                if team != seat.player_id:
                    raise RoomError("只能设置本人武将的控制方式。")
            elif seat.team_id != team and seat.player_id != self.host_player_id:
                raise RoomError("只能设置自己这一侧。")
            if self.bp_team_ai.get(team) == enabled:
                return
            self.bp_team_ai[team] = enabled
            self.touch()


    def bp_choose(self, token: str, hero_code: str, *, expected_step: Optional[dict[str, Any]] = None) -> None:
        from wujiang.tactical.rooms.multiplayer import RoomError
        with self._lock:
            seat = self.require_seat(token)
            if self.mode != "bp" or self.status != "bp":
                raise RoomError("当前不在BP禁选阶段。")
            self._drop_stuck_tier_steps()
            if self._bp_phase() != "draft":
                raise RoomError("这一步已经没有可选武将。")
            kind, team = self._bp_sequence()[len(self.bp_actions)]
            # The HTTP endpoint always supplies the step the user saw. Check
            # it under the commit lock, including two consecutive bans by one seat.
            if expected_step is not None:
                if not expected_step.get("draft_id"):
                    raise RoomError("页面缺少禁选信息，请刷新页面后重新确认。")
                if expected_step["draft_id"] != self.bp_draft_id:
                    raise RoomError("本房间已开始新的禁选，本次操作未生效。请查看新一局的进度。")
                if (type(expected_step.get("step_index")) is not int
                        or expected_step["step_index"] != len(self.bp_actions)
                        or expected_step.get("kind") != kind
                        or type(expected_step.get("participant_id")) is not int
                        or expected_step["participant_id"] != team):
                    raise RoomError("禁选步骤已变化，本次操作未生效。请查看当前步骤后重新确认。")
            if self.bp_captains.get(team) != seat.player_id:
                raise RoomError("当前轮到其他玩家操作。" if self._bp_individual() else "当前轮到另一队队长操作。")
            error = self._bp_choice_error(kind, team, hero_code)
            if error is not None:
                raise RoomError(error)
            self._commit_bp_choice(kind, team, hero_code, seat)
            self._advance_bp_ai()
            self.touch()


    def bp_assign(self, token: str, hero_code: str, controller: Any) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            RoomError,
        )
        with self._lock:
            seat = self.require_seat(token)
            if self.mode != "bp" or self._bp_phase() != "assign":
                raise RoomError("禁选结束后才能分配武将。")
            if self._bp_individual():
                raise RoomError("多人 BP 的武将由选将者本人控制或托管。")
            if not seat.is_human or hero_code not in self._bp_picks(seat.team_id):
                raise RoomError("只能分配本队选中的武将。")
            previous = self.bp_assignments.get(hero_code)
            captain = self.bp_captains.get(seat.team_id) == seat.player_id
            if previous is not None and previous not in (seat.player_id, "ai") and not captain:
                raise RoomError("该武将已被分配；只有原控制者或队长可以调整。")
            if controller == "ai":
                self.bp_assignments[hero_code] = "ai"
            else:
                try:
                    target = self._seat(int(controller))
                except (TypeError, ValueError) as exc:
                    raise RoomError("控制席位无效。") from exc
                if not target.is_human or target.team_id != seat.team_id:
                    raise RoomError("只能交给本队真人玩家，或指定AI。")
                if target.player_id != seat.player_id and not captain:
                    raise RoomError("只有队长可以代其他队员分配武将。")
                self.bp_assignments[hero_code] = target.player_id
            self.touch()


    def _bp_assignment_blocker(self) -> Optional[str]:
        phase = self._bp_phase()
        if phase == "review":
            return "请房主确认后再进入分配。"
        if phase != "assign":
            return "请先完成BP禁选。"
        if self._bp_individual() and any(not self._bp_picks(slot) for slot in self._bp_participants()):
            return "每名玩家至少需要一名武将。"
        return None


    def _bp_ai_seat(self, team: int, ai_seats: dict[int, Any]) -> Any:
        from wujiang.tactical.rooms.multiplayer import (
            PlayerSeat,
        )
        if team in ai_seats:
            return ai_seats[team]
        existing = next((seat for seat in self._team_seats(team) if seat.is_ai), None)
        if existing is not None:
            ai_seats[team] = existing
            return existing
        seat_id = max(self.seats) + 1
        virtual = PlayerSeat(player_id=seat_id, team_id=team)
        virtual.set_ai()
        self.seats[seat_id] = virtual
        self.bp_virtual_seat_ids.append(seat_id)
        ai_seats[team] = virtual
        return virtual


    def _materialize_bp_assignments(self) -> None:
        from wujiang.tactical.rooms.multiplayer import (
            TEAM_IDS,
        )
        for seat in self.seats.values():
            seat.clear_roster()
        if self._bp_individual():
            for slot in self._bp_participants():
                seat = self.seats[slot]
                seat.replace_roster(self._bp_picks(slot))
                seat.ai_takeover = seat.is_human and bool(self.bp_team_ai.get(slot))
            return
        ai_seats: dict[int, Any] = {}
        for team in TEAM_IDS:
            human = next((seat for seat in self._team_seats(team) if seat.is_human), None)
            use_ai = bool(self.bp_team_ai.get(team)) or human is None
            target = self._bp_ai_seat(team, ai_seats) if use_ai else human
            for code in self._bp_picks(team):
                target.adjust_hero_count(code, 1)


    def _bp_public_state(self, *, with_rates=False, viewer=None) -> dict[str, Any]:
        from wujiang.tactical.rooms.multiplayer import (
            BP_FORMAT_NAMES,
            BP_FORMAT_TIER,
            Counter,
            hero_lookup,
            public_special_modes,
            special_mode_catalog,
        )
        self._drop_stuck_tier_steps()
        sequence = self._bp_sequence()
        index = len(self.bp_actions)
        step = sequence[index] if index < len(sequence) else None
        known = hero_lookup()
        slots = self._bp_participants()
        individual = self._bp_individual()
        round_plan, round_number = self._bp_tier_round_at(index) if self.bp_format == BP_FORMAT_TIER else (None, None)
        # Use the surviving steps, not the original ban quota. Consecutive
        # rounds can share a level, and an exhausted round can be empty.
        round_levels = []
        step_rounds = []
        if self.bp_format == BP_FORMAT_TIER:
            for plan in self.bp_tier_plan:
                count = len(self._tier_round_steps(plan))
                if count:
                    round_levels.append(int(plan["level"]))
                    step_rounds.extend([len(round_levels)] * count)
        phase = self._bp_phase()
        draft_steps = [
            {"kind": kind, "participant_id": slot, "round_index": step_rounds[i] if step_rounds else None}
            for i, (kind, slot) in enumerate(sequence)
        ] if phase in ("draft", "review") else []
        rates = {}
        if with_rates and self.status == "bp" and step:
            from wujiang.platform.http import runtime
            context = self._bp_context(step[1], banning=step[0] == "ban")
            rates["overall"] = runtime.MATCH_HISTORY_STORE.bp_rates(context[1], context[2], fallback=True)
            if viewer and viewer.account_user_id is not None:
                rates["personal"] = runtime.MATCH_HISTORY_STORE.bp_rates(context[1], context[2], user_id=viewer.account_user_id, fallback=True)
        return {
            "rates": rates,
            "individual": individual,
            "participants": [
                {"id": slot, "team_id": self.seats[slot].team_id, "name": self.seats[slot].name or f"席位 {slot}"}
                for slot in slots
            ] if individual else [],
            "pool_size": len(self.bp_hero_pool) or self._bp_pool_size(known),
            "team_size": self.bp_team_size,
            "level_cap": self._bp_level_cap(),
            "level_caps": dict(self.bp_level_caps),
            "show_win_count": self.bp_show_win_count,
            "wins": {team: self.bp_wins.get(team, 0) for team in self._team_ids()} if self.bp_show_win_count else None,
            "total_levels": {slot: self._bp_total_level(slot, known=known) for slot in slots},
            "captains": {slot: slot for slot in slots} if individual else dict(self.bp_captains),
            "format": self.bp_format,
            "format_name": BP_FORMAT_NAMES[self.bp_format],
            "allow_same_hero": False,
            "tier_pool": list(self.bp_tier_pool),
            "tier_rounds": int(self.bp_tier_rounds),
            "round_index": round_number,
            "round_count": len(round_levels),
            "round_levels": round_levels,
            "current_level": None if round_plan is None else int(round_plan["level"]),
            "round_bans": None if round_plan is None else int(round_plan["bans"]),
            "round_picks": None if round_plan is None else int(round_plan["picks"]),
            "phase": phase,
            "first_pick_team": self.bp_first_pick_team,
            "auto_banned_levels": list(self.bp_auto_banned_levels),
            "hero_pool_codes": list(self.bp_hero_pool) if self.bp_format == BP_FORMAT_TIER else [],
            "hero_pool_levels": (dict(sorted(Counter(int(known[code]["level"])
                                                    for code in self.bp_hero_pool).items()))
                                 if self.bp_format == BP_FORMAT_TIER else {}),
            "special_modes": public_special_modes(self.bp_special_modes),
            "rule_mode": self.bp_rule_mode,
            "fixed_rule": self.bp_fixed_rule,
            "rule_pool": list(self.bp_rule_pool),
            "rule_catalog": special_mode_catalog(),
            "legal_levels": self._bp_legal_levels(),
            "draft_id": self.bp_draft_id if self.status == "bp" else None,
            "step_index": index,
            "step_count": len(sequence),
            "draft_steps": draft_steps,
            "skipped_bans": len(self.bp_skipped_bans),
            "current_kind": step[0] if step else None,
            "current_team_id": step[1] if step else None,
            "actions": [{**action, "faction_id": self._bp_faction(action["team_id"]),
                         "hero_name": known.get(action["hero_code"], {}).get("name", action["hero_code"]),
                         "hero_level": action.get("level", known.get(action["hero_code"], {}).get("level", 0))}
                        for action in self.bp_actions],
            "picks": {slot: self._bp_picks(slot) for slot in slots},
            "assignments": dict(self.bp_assignments),
            "team_ai": {slot: bool(self.bp_team_ai.get(slot)) for slot in slots},
        }


