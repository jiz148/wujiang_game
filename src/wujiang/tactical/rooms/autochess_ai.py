"""Bounded, information-safe planning for auto chess preparation.

The planner never draws a shop or equipment item while evaluating candidates.
Only committed room methods consume the room's random streams.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import prod
from typing import Any


@dataclass(frozen=True)
class Lineup:
    ids: tuple[str, ...]
    board: float
    total: float


class ChessPreparationPlanner:
    def __init__(self, chess: Any, seat_id: int, rates: dict[str, dict[str, dict[str, int]]] | None = None):
        from wujiang.tactical.rooms.autochess import hero_catalog

        self.chess = chess
        self.seat_id = seat_id
        self.player = chess.players[seat_id]
        self.catalog = hero_catalog()
        self.rates = rates or {}
        self._base_cache: dict[str, float] = {}
        self.opponent = self._visible_opponent()

    def _visible_opponent(self):
        for match in self.chess.matches:
            if match.left == self.seat_id:
                return self.chess.players[match.right]
            if match.right == self.seat_id and not match.mirror:
                return self.chess.players[match.left]
        return None

    def _history_bonus(self, kind: str, code: str) -> float:
        sample = self.rates.get(kind, {}).get(code, {})
        plays = int(sample.get("plays", 0))
        wins = int(sample.get("wins", 0))
        # A deliberately weak prior: lineup outcomes are correlated, not a
        # causal estimate of one hero's or one item's standalone strength.
        return max(-1.5, min(1.5, 4.0 * ((wins + 8) / (plays + 16) - 0.5)))

    def _hero_base(self, code: str) -> float:
        if code in self._base_cache:
            return self._base_cache[code]
        hero = self.catalog[code]
        stats = hero["stats"]
        attack = max(0.0, float(stats.get("attack", 0)))
        defense = max(0.0, float(stats.get("defense", 0)))
        speed = max(0.0, float(stats.get("speed", 0)))
        reach = max(0.0, float(stats.get("attack_range", 0)))
        mana = max(0.0, float(stats.get("mana", 0)))
        level = int(hero["level"])
        value = (5.0 + 1.7 * level + 1.1 * attack + 0.9 * defense
                 + 0.45 * speed + 0.55 * min(reach, 6) + 0.35 * mana
                 + self._history_bonus("hero", code))
        self._base_cache[code] = value
        return value

    def _piece_value(self, piece: Any) -> float:
        hero = self.catalog[piece.code]
        stats = hero["stats"]
        value = self._hero_base(piece.code)
        for stat, count in piece.upgrades.items():
            weight = {"attack": 1.3, "defense": 1.1, "speed": 0.65,
                      "attack_range": 0.85, "mana": 0.55}.get(stat, 0.5)
            value += max(0, int(count)) * weight
        for code in piece.equipment:
            value += self._equipment_value(code, piece)
        # Star itself has no generic combat multiplier: buying a copy grants
        # one selected permanent stat point instead.
        value += max(0, int(piece.pending_upgrades)) * 1.1
        opponent = self.opponent
        if opponent is not None and opponent.fielded():
            enemy_defense = sum(float(self.catalog[p.code]["stats"].get("defense", 0))
                                for p in opponent.fielded()) / len(opponent.fielded())
            enemy_reach = sum(float(self.catalog[p.code]["stats"].get("attack_range", 0))
                              for p in opponent.fielded()) / len(opponent.fielded())
            value += 0.12 * max(-4.0, min(4.0, float(stats.get("attack", 0)) - enemy_defense))
            value += 0.1 * max(-4.0, min(4.0, float(stats.get("defense", 0)) - enemy_reach))
        return value

    def _equipment_value(self, code: str, piece: Any) -> float:
        from wujiang.tactical.rooms.autochess import EQUIPMENT_CATALOG, hero_accepts_equipment

        item = EQUIPMENT_CATALOG[code]
        hero = self.catalog[piece.code]
        allowed = item.get("allowed_roles")
        if not hero_accepts_equipment(piece.code) or (allowed and hero["role"] not in allowed):
            return -1000.0
        weights = {"attack": 1.4, "defense": 1.25, "speed": 0.75,
                   "attack_range": 0.95, "mana": 0.7, "max_health": 0.3}
        value = 1.8 + sum(weights.get(stat, 0.5) * float(amount)
                          for stat, amount in item.get("stats", {}).items())
        if hero["role"] in item["effect"] or hero["race"] in item["effect"] or hero["attribute"] in item["effect"]:
            value += 1.5
        if code == "点金手":
            value += 2.0
        return (value + self._history_bonus("equipment", code)
                + 0.5 * self._history_bonus("pair", f"{piece.code}:{code}"))

    def _board_value(self, pieces: list[Any]) -> float:
        if not pieces:
            return 0.0
        value = sum(self._piece_value(piece) for piece in pieces)
        for category in ("role", "attribute", "race"):
            counts = Counter(str(self.catalog[piece.code][category]) for piece in pieces)
            for name, count in counts.items():
                if count >= 6:
                    value += 14.0 + self._history_bonus("synergy", f"{category}:{name}:2")
                elif count >= 3:
                    value += 6.0 + self._history_bonus("synergy", f"{category}:{name}:1")
                elif count == 2:
                    value += 0.5
        reaches = [float(self.catalog[piece.code]["stats"].get("attack_range", 0)) for piece in pieces]
        if any(r <= 1 for r in reaches) and any(r > 1 for r in reaches):
            value += min(3.0, len(pieces) * 0.5)
        return value

    def best_lineup(self, pieces: list[Any], level: int) -> Lineup:
        if not pieces:
            return Lineup((), 0.0, 0.0)
        budget = self.chess.config.level_budgets[level - 1]
        ordered = sorted(pieces, key=lambda p: self._piece_value(p) / max(1, int(self.catalog[p.code]["level"])),
                         reverse=True)
        values = [self._piece_value(piece) for piece in ordered]
        tags = [tuple((category, str(self.catalog[piece.code][category]))
                      for category in ("role", "attribute", "race")) for piece in ordered]
        is_ranged = [float(self.catalog[piece.code]["stats"].get("attack_range", 0)) > 1
                     for piece in ordered]
        # Keep several alternatives at each budget. Synergy thresholds make
        # ordinary knapsack DP (one winner per budget) unsound.
        # The partial score is updated from three changed tags; evaluating a
        # full Counter for every beam child is too slow in dense late rounds.
        beam = [((), 0, 0.0, {}, False, False)]
        width = 28
        for index, piece in enumerate(ordered):
            cost = int(self.catalog[piece.code]["level"])
            options = list(beam)
            for indices, used, board, counts, has_front, has_back in beam:
                if used + cost > budget:
                    continue
                selected = (*indices, index)
                new_counts = dict(counts)
                new_board = board + values[index]
                for category, name in tags[index]:
                    key = category, name
                    old = new_counts.get(key, 0)
                    new_counts[key] = old + 1
                    if old == 1:
                        new_board += 0.5
                    elif old == 2:
                        new_board += 5.5 + self._history_bonus("synergy", f"{category}:{name}:1")
                    elif old == 5:
                        new_board += (8.0 + self._history_bonus("synergy", f"{category}:{name}:2")
                                      - self._history_bonus("synergy", f"{category}:{name}:1"))
                new_front = has_front or not is_ranged[index]
                new_back = has_back or is_ranged[index]
                old_mix = min(3.0, len(indices) * 0.5) if has_front and has_back else 0.0
                new_mix = min(3.0, len(selected) * 0.5) if new_front and new_back else 0.0
                new_board += new_mix - old_mix
                options.append((selected, used + cost, new_board, new_counts, new_front, new_back))
            # Retain different budgets and counts so cheap filler units and
            # expensive synergy completions can both survive the beam.
            by_bucket: dict[tuple[int, int], list[Any]] = {}
            for entry in options:
                key = (entry[1], len(entry[0]))
                by_bucket.setdefault(key, []).append(entry)
            beam = sorted((candidate for group in by_bucket.values()
                           for candidate in sorted(group, key=lambda x: x[2], reverse=True)[:2]),
                          key=lambda x: x[2] + 0.12 * (budget - x[1]), reverse=True)[:width]
        best: Lineup | None = None
        for indices, _, board, _, _, _ in beam:
            selected_ids = {ordered[index].id for index in indices}
            if len(pieces) - len(selected_ids) > self.chess.config.bench_capacity:
                continue
            reserve = sum(min(12.0, values[index]) for index, piece in enumerate(ordered)
                          if piece.id not in selected_ids) * 0.42
            total = board + reserve
            candidate = Lineup(tuple(piece.id for piece in pieces if piece.id in selected_ids), board, total)
            if best is None or candidate.total > best.total:
                best = candidate
        if best is not None:
            return best
        current = [piece for piece in pieces if piece.x is not None]
        return Lineup(tuple(piece.id for piece in current), self._board_value(current),
                      self._board_value(current))

    def _gold_value(self, gold: int, level: int | None = None) -> float:
        pressure = (0.43 if self.player.health <= 10 else
                    0.66 if self.player.loss_streak >= 2 and self.player.health > 15 else 0.58)
        interest = min(self.chess.config.interest_cap, max(0, gold) // self.chess.config.interest_step)
        level = self.player.level if level is None else level
        bucket = min(3, max(0, gold) // self.chess.config.interest_step)
        return (pressure * gold + (1.2 if self.player.health <= 10 else 2.0) * interest
                + 0.5 * self._history_bonus("economy", f"{level}:{bucket}"))

    def state_value(self, pieces: list[Any], gold: int, level: int) -> tuple[float, Lineup]:
        lineup = self.best_lineup(pieces, level)
        board_weight = (1.4 if self.player.health <= 10 else
                        1.15 if self.player.win_streak >= 2 else
                        0.94 if self.player.loss_streak >= 2 and self.player.health > 15 else 1.0)
        value = board_weight * lineup.total + self._gold_value(gold, level)
        if not lineup.ids:
            value -= 10.0
        return value, lineup

    def _new_piece(self, code: str):
        from wujiang.tactical.rooms.autochess import ChessPiece

        return ChessPiece(f"candidate:{code}", code)

    def _buy_result(self, code: str, pieces: list[Any]) -> list[Any] | None:
        from copy import copy

        owned = [piece for piece in pieces if piece.code == code]
        if owned:
            target = min(owned, key=lambda piece: (piece.x is None, -piece.star))
            upgraded = copy(target)
            upgraded.upgrades = dict(target.upgrades)
            upgraded.pending_upgrades += 1
            upgraded.star = min(3, upgraded.star + 1)
            return [upgraded if piece.id == target.id else piece for piece in pieces]
        if sum(piece.x is None for piece in pieces) >= self.chess.config.bench_capacity:
            return None
        return [*pieces, self._new_piece(code)]

    def next_economy_action(self, *, allow_reroll: bool) -> tuple[str, Any] | None:
        from wujiang.tactical.rooms.autochess import EQUIPMENT_CATALOG, hero_cost

        player = self.player
        pieces = list(player.pieces)
        current, current_lineup = self.state_value(pieces, player.gold, player.level)
        best_gain = 0.35
        best_action: tuple[str, Any] | None = None

        def offer(gain: float, action: tuple[str, Any]) -> None:
            nonlocal best_gain, best_action
            if gain > best_gain:
                best_gain, best_action = gain, action

        if player.level < len(self.chess.config.level_budgets):
            cost = self.chess.config.level_costs[player.level - 1]
            if player.gold >= cost:
                after, _ = self.state_value(pieces, player.gold - cost, player.level + 1)
                future = 0.5 * (self.chess.config.level_budgets[player.level] -
                                self.chess.config.level_budgets[player.level - 1])
                offer(after + future - current, ("level", None))

        for slot, code in enumerate(player.shop):
            if code is None:
                continue
            cost = hero_cost(self.catalog[code]["level"])
            after_pieces = self._buy_result(code, pieces)
            if player.gold >= cost and after_pieces is not None:
                after, _ = self.state_value(after_pieces, player.gold - cost, player.level)
                offer(after - current, ("buy", slot))
            elif after_pieces is None:
                for piece in pieces:
                    reduced = [item for item in pieces if item.id != piece.id]
                    after_pieces = self._buy_result(code, reduced)
                    if after_pieces is None:
                        continue
                    refund = (hero_cost(self.catalog[piece.code]["level"]) + 1) // 2
                    if player.gold + refund < cost:
                        continue
                    after, _ = self.state_value(after_pieces, player.gold + refund - cost, player.level)
                    offer(after - current, ("sell_buy", (piece.id, slot)))

        # Selling an unused reserve can unlock interest or a later purchase.
        for piece in pieces:
            if piece.x is not None:
                continue
            refund = (hero_cost(self.catalog[piece.code]["level"]) + 1) // 2
            after, _ = self.state_value([item for item in pieces if item.id != piece.id],
                                        player.gold + refund, player.level)
            offer(after - current, ("sell", piece.id))

        if allow_reroll and player.gold >= self.chess.config.reroll_cost + 1:
            expectation = self._reroll_expected_gain(pieces, player.gold - self.chess.config.reroll_cost,
                                                     player.level)
            cost = self._gold_value(player.gold) - self._gold_value(player.gold - self.chess.config.reroll_cost)
            offer(expectation - cost, ("reroll", None))

        if (EQUIPMENT_CATALOG and player.equipment_drawn_round != self.chess.round_number
                and player.gold >= self.chess.config.equipment_draw_cost):
            fielded = [piece for piece in pieces if piece.id in current_lineup.ids]
            slots = sum(max(0, self.chess.config.equipment_slots - len(piece.equipment)) for piece in fielded)
            if slots > 0:
                eligible = []
                for item in EQUIPMENT_CATALOG:
                    values = [self._equipment_value(item, piece) for piece in fielded
                              if len(piece.equipment) < self.chess.config.equipment_slots]
                    eligible.append(max([0.0, *values]))
                weights = [max(0, int(EQUIPMENT_CATALOG[item].get("weight", 1)))
                           for item in EQUIPMENT_CATALOG]
                expected = sum(value * weight for value, weight in zip(eligible, weights)) / max(1, sum(weights))
                # Equipment persists across rounds and can be transferred for
                # free; one draw has more value than a single battle's gain.
                expected *= 1.7
                cost = self._gold_value(player.gold) - self._gold_value(player.gold - self.chess.config.equipment_draw_cost)
                offer(expected - cost, ("draw_equipment", None))
        return best_action

    def _reroll_expected_gain(self, pieces: list[Any], gold: int, level: int) -> float:
        from wujiang.tactical.rooms.autochess import SHOP_DRAW_EXCLUDED_HERO_CODES, hero_cost

        owned = {piece.code for piece in pieces}
        owned.difference_update(SHOP_DRAW_EXCLUDED_HERO_CODES)
        by_tier: list[list[str]] = [[] for _ in range(5)]
        for code, hero in self.catalog.items():
            if code in SHOP_DRAW_EXCLUDED_HERO_CODES or code in owned:
                continue
            by_tier[min(4, (max(1, int(hero["level"])) - 1) // 2)].append(code)
        weights = self.chess.config.shop_weights[level - 1]
        total_weight = sum(weights[tier] for tier in range(5) if by_tier[tier])
        owned_gains = []
        for code in owned:
            price = hero_cost(self.catalog[code]["level"])
            if price > gold:
                continue
            target = next((piece for piece in pieces if piece.code == code and piece.x is not None), None)
            stat_gain = 1.1 if target is not None else 0.42 * 1.1
            owned_gains.append(max(0.0, stat_gain -
                                   (self._gold_value(gold) - self._gold_value(gold - price))))
        if not total_weight:
            return max(owned_gains, default=0.0)
        prospects: list[tuple[float, float]] = []
        for tier, codes in enumerate(by_tier):
            if not codes or weights[tier] <= 0:
                continue
            probability = weights[tier] / total_weight / len(codes)
            for code in codes:
                price = hero_cost(self.catalog[code]["level"])
                if price > gold:
                    continue
                bought = self._buy_result(code, pieces)
                if bought is None:
                    continue
                # A cheap proxy prevents full lineup search for every public
                # hero on every reroll decision.
                gain = max(0.0, 0.42 * self._hero_base(code) -
                           (self._gold_value(gold) - self._gold_value(gold - price)))
                if gain > 0:
                    prospects.append((gain, probability))
        prospects.sort(reverse=True)
        prospects = prospects[:12]
        if not prospects:
            return sum(owned_gains) / len(owned_gains) * sum(self.chess.config.owned_shop_slot_chances) if owned_gains else 0.0
        expected = 0.0
        cumulative_probability = 0.0
        for index, (gain, probability) in enumerate(prospects):
            cumulative_probability += probability
            chance = 1.0 - prod((1.0 - cumulative_probability *
                                 (1.0 - self.chess.config.owned_shop_slot_chances[slot]))
                                for slot in range(self.chess.config.shop_slots))
            next_gain = prospects[index + 1][0] if index + 1 < len(prospects) else 0.0
            expected += (gain - next_gain) * chance
        # Reserve value is uncertain and only one reroll is evaluated here.
        owned_expectation = (sum(owned_gains) / len(owned_gains) *
                             sum(self.chess.config.owned_shop_slot_chances) if owned_gains else 0.0)
        return min(5.0, max(0.0, expected + owned_expectation))

    def upgrade_stat(self, piece: Any) -> str:
        hero = self.catalog[piece.code]
        stats = hero["stats"]
        reach = float(stats.get("attack_range", 0)) + piece.upgrades.get("attack_range", 0)
        weights = {"attack": 1.3, "defense": 1.1, "speed": 0.65,
                   "attack_range": 0.9 if reach <= 2 else 0.5, "mana": 0.55}
        if hero["role"] in ("法师", "辅助"):
            weights["mana"] += 0.3
        return max(weights, key=lambda stat: (weights[stat] / (1.0 + 0.12 * piece.upgrades.get(stat, 0)),
                                              float(stats.get(stat, 0)) * 0.01, stat == "attack"))

    def equipment_plan(self, pieces: list[Any], inventory: list[str]) -> dict[str, list[str]]:
        from wujiang.tactical.rooms.autochess import EQUIPMENT_CATALOG

        all_items = [code for code in inventory if code in EQUIPMENT_CATALOG]
        assignments = {piece.id: [] for piece in pieces}
        # Repeated improvement makes free transfers possible even when every
        # item starts on a different hero. Inventory is treated as a multiset.
        for code in sorted(all_items, key=lambda item: max((self._equipment_value(item, piece)
                                                             for piece in pieces), default=0), reverse=True):
            if code not in EQUIPMENT_CATALOG:
                continue
            candidates = [piece for piece in pieces
                          if len(assignments[piece.id]) < self.chess.config.equipment_slots]
            if not candidates:
                break
            target = max(candidates, key=lambda piece: self._equipment_value(code, piece))
            if self._equipment_value(code, target) > 0:
                assignments[target.id].append(code)
        return assignments

    def formation(self, pieces: list[Any], selected_ids: tuple[str, ...]) -> dict[str, tuple[int, int]]:
        from wujiang.tactical.rooms.autochess import _footprint

        chosen = [piece for piece in pieces if piece.id in set(selected_ids)]
        chosen.sort(key=lambda p: (float(self.catalog[p.code]["stats"].get("attack_range", 0)) > 1,
                                   -len(_footprint(p.code)), -self._piece_value(p)))
        enemy_y = [int(piece.y) for piece in self.opponent.fielded() if piece.y is not None] if self.opponent else []
        center_y = sum(enemy_y) / len(enemy_y) if enemy_y else (self.chess.config.board_height - 1) / 2
        rear_y = ([int(piece.y) for piece in self.opponent.fielded()
                   if piece.y is not None and
                   float(self.catalog[piece.code]["stats"].get("attack_range", 0)) > 1]
                  if self.opponent else [])
        occupied: set[tuple[int, int]] = set()
        result: dict[str, tuple[int, int]] = {}
        for piece in chosen:
            hero = self.catalog[piece.code]
            stats = hero["stats"]
            reach = float(stats.get("attack_range", 0)) + piece.upgrades.get("attack_range", 0)
            defense = float(stats.get("defense", 0)) + piece.upgrades.get("defense", 0)
            target_x = 3.0 if reach <= 1 else max(0.0, 3.0 - min(3.0, reach - 1.0))
            if defense >= 5 and reach <= 1:
                target_x = 3.0
            if hero["role"] in ("法师", "贤者", "术士"):
                target_x = min(target_x, 1.0)
            if hero["role"] == "刺客":
                target_x = min(target_x, 2.0)
            focus_y = (sum(rear_y) / len(rear_y) if hero["role"] == "刺客" and rear_y
                       else center_y)
            best: tuple[float, int, int, set[tuple[int, int]]] | None = None
            for x in range(self.chess.config.deployment_width):
                for y in range(self.chess.config.board_height):
                    cells = {(x + dx, y + dy) for dx, dy in _footprint(piece.code)}
                    if (not cells or cells & occupied or any(
                            not (0 <= cx < self.chess.config.deployment_width and
                                 0 <= cy < self.chess.config.board_height) for cx, cy in cells)):
                        continue
                    spacing = sum(1 for cx, cy in cells for ox, oy in occupied
                                  if abs(cx - ox) + abs(cy - oy) == 1)
                    score = (-1.7 * abs(x - target_x) - 0.35 * abs(y - focus_y)
                             - (0.55 if reach > 1 else 0.12) * spacing)
                    if reach > 1:
                        covered = any(self.catalog[other.code]["stats"].get("attack_range", 0) <= 1
                                      and result[other.id][0] > x
                                      and abs(result[other.id][1] - y) <= 2
                                      for other in chosen if other.id in result)
                        if covered:
                            score += 1.4
                    zone = "front" if x >= 2 else "back"
                    score += 0.5 * self._history_bonus("formation", f"{piece.code}:{zone}")
                    candidate = (score, x, y, cells)
                    if best is None or score > best[0]:
                        best = candidate
            if best is not None:
                _, x, y, cells = best
                result[piece.id] = (x, y)
                occupied.update(cells)
        return result
