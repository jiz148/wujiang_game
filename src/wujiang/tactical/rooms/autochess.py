"""Server-authoritative auto chess economy and tournament state.

Only the published hero catalog and the player supplied equipment workbook are used.
"""
from __future__ import annotations

import random
import secrets
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from wujiang.platform.app_settings import RoomSettings
from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.engine.status_presentation import public_unit_status_effects
from wujiang.tactical.heroes.hero_kit import hero_kit_for
from wujiang.tactical.heroes.registry import (
    create_hero, entry_footprint_offsets, interleaved_classic_turn_order,
    list_heroes, sort_units_for_classic,
)
from wujiang.tactical.rooms.equipment import load_equipment_catalog
from wujiang.tactical.rooms.equipment_effects import EquipmentStatus
from wujiang.tactical.rooms.synergy import CATEGORY_LABELS, SynergyField, SynergyStatus, synergy_counts, synergy_description


@dataclass(frozen=True)
class AutoChessConfig:
    initial_health: int = 30
    initial_gold: int = 10
    base_income: int = 7
    interest_step: int = 10
    interest_cap: int = 3
    win_streak_reward_cap: int = 4
    loss_streak_reward_cap: int = 2
    preparation_seconds: int = 90
    bench_capacity: int = 8
    shop_slots: int = 5
    owned_shop_slot_chances: tuple[float, ...] = (0.20, 0.15, 0.10, 0.05, 0.01)
    reroll_cost: int = 2
    equipment_draw_cost: int = 10
    equipment_slots: int = 3
    board_width: int = 10
    board_height: int = 10
    deployment_width: int = 4
    battle_round_limit: int = 30  # Every auto chess battle has the same full-round limit.
    battle_round_max: int = 30  # Legacy public config field mirrors the fixed limit.
    level_budgets: tuple[int, ...] = (6, 9, 12, 15, 18, 21, 24, 27)
    level_costs: tuple[int, ...] = (4, 6, 8, 10, 12, 14, 16)
    shop_weights: tuple[tuple[int, ...], ...] = (
        (70, 25, 5, 0, 0), (55, 30, 13, 2, 0),
        (40, 32, 20, 7, 1), (28, 30, 25, 14, 3),
        (18, 26, 28, 21, 7), (10, 21, 28, 28, 13),
        (5, 15, 25, 32, 23), (2, 9, 19, 35, 35),
    )


CONFIG = AutoChessConfig()

# Temporarily omit these heroes from new shop draws without removing them from
# the published roster or from existing auto chess lineups.
SHOP_DRAW_EXCLUDED_HERO_CODES = frozenset({"excel_r327"})


def chess_round_limit(initial_hero_count: int, config: AutoChessConfig = CONFIG) -> int:
    """Keep every auto chess battle to the same number of full rounds."""
    return max(1, int(config.battle_round_limit))


STATS = ("attack", "defense", "speed", "attack_range", "mana")
STAT_LABELS = {"attack": "攻击", "defense": "防御", "speed": "速度", "attack_range": "范围", "mana": "魔法"}
EQUIPMENT_CATALOG: dict[str, dict[str, Any]] = load_equipment_catalog()


def _error(message: str) -> None:
    from wujiang.tactical.rooms.multiplayer import RoomError
    raise RoomError(message)


@lru_cache(maxsize=1)
def hero_catalog() -> dict[str, dict[str, Any]]:
    return {str(hero["code"]): hero for hero in list_heroes(with_trait_sources=True)}


@lru_cache(maxsize=None)
def hero_accepts_equipment(code: str) -> bool:
    kit = hero_kit_for(code)
    return kit is None or not kit.unit_attributes().get("blocks_chess_equipment", False)


@lru_cache(maxsize=None)
def _footprint(code: str) -> tuple[tuple[int, int], ...]:
    return tuple(entry_footprint_offsets(create_hero(code, 1)))


@lru_cache(maxsize=None)
def _entry_companion(code: str) -> str:
    unit = create_hero(code, 1)
    return next((trait.description for trait in unit.traits
                 if trait.name == "骑士开场坐骑"), "")


def _hero_preview(hero: dict[str, Any]) -> dict[str, Any]:
    preview = dict(hero)
    preview["synergies"] = [
        {"category": category, "category_name": label,
         "name": str(hero[category]),
         "first": synergy_description(category, str(hero[category]), 1),
         "second": synergy_description(category, str(hero[category]), 2)}
        for category, label in CATEGORY_LABELS.items()
    ]
    preview["entry_companion"] = _entry_companion(str(hero["code"]))
    return preview


def hero_cost(level: int) -> int:
    """Convex native-level price: 1, 2, 3, 5, ... and level 10 costs 30."""
    native_level = max(1, int(level))
    distance = native_level - 1
    return 1 + (29 * distance * distance + 80) // 81


def streak_reward(streak: int, cap: int) -> int:
    """A streak first pays on its third consecutive result."""
    return min(cap, max(0, int(streak) - 2))


def live_units(battle: Battle, side: int) -> list[Any]:
    battle.cleanup_dead_units()
    return [unit for unit in battle.all_units()
            if unit.player_id == side and unit.alive and not unit.banished and unit.position is not None]


def battle_score(battle: Battle, side: int) -> tuple[int, float, float]:
    units = live_units(battle, side)
    damage = sum(float(event.get("amount") or 0) for event in battle.summary_events
                 if event.get("kind") == "damage" and event.get("actor_player_id") == side
                 and event.get("target_player_id") == 3 - side)
    return len(units), round(sum(max(0, unit.current_hp) / max(unit.max_health, 0.001)
                                  for unit in units), 6), round(damage, 6)


def chess_timeout_result(battle: Battle) -> dict[str, Any]:
    """Decide a timeout by living on-board unit count, then the seeded draw."""
    left, right = battle_score(battle, 1), battle_score(battle, 2)
    criterion = "units" if left[0] != right[0] else "seeded_coin"
    winner = (1 if left[0] > right[0] else 2 if right[0] > left[0] else
              int(getattr(battle, "chess_tie_winner", 1)))
    damage = abs(left[0] - right[0]) if criterion == "units" else 1
    return {"winner": winner, "damage": max(1, damage), "criterion": criterion,
            "scores": {1: left, 2: right}}


def battle_observer_snapshot(battle: Battle) -> dict[str, Any]:
    """Only the fields used by the read-only chess board; avoid action previews."""
    round_limit = max(0, int(getattr(battle, "chess_round_cap", 0) or 0))
    rounds_remaining = (max(0, round_limit - battle.round_number + 1)
                        if round_limit and battle.winner is None else 0)
    units = []
    # Passive equipment and synergies already have their own public summaries.
    # Keep the effects they trigger, with the same filter for legacy tooltips.
    passive_types = (SynergyStatus, EquipmentStatus)
    known_units = {unit.unit_id: unit for unit in [*battle.all_units(), *battle.destroyed_units]}
    for unit in battle.all_units():
        if not unit.alive or unit.position is None or unit.banished:
            continue
        shields = unit.total_shields()
        units.append({"id": unit.unit_id, "name": unit.name, "player_id": unit.player_id,
                      "hero_code": str(getattr(unit, "hero_code", "") or ""),
                      "position": unit.position.to_dict(), "alive": True, "banished": False,
                      "occupied_cells": [cell.to_dict() for cell in battle.unit_cells(unit)],
                      "hp": unit.current_hp, "max_hp": unit.max_health,
                      "mana": unit.current_mana, "max_mana": unit.max_mana(),
                      "unbounded_mana": bool(unit.allow_unbounded_mana),
                      "stats": {key: unit.stat(key) for key in STATS},
                      "statuses": [getattr(status, "public_status_description", "") or status.description or status.name
                                   for status in unit.statuses
                                   if not isinstance(status, passive_types) and not getattr(status, "hidden", False)][-8:],
                      "restrictions": [label for active, label in (
                          (unit.cannot_move, "无法移动"), (unit.cannot_attack, "无法普攻"),
                          (unit.cannot_use_skills, "无法施法"), (unit.cannot_heal, "无法治疗"),
                          (unit.cannot_be_targeted, "无法成为目标"),
                          (unit.magic_immunity, "魔法免疫"),
                          (getattr(unit, "physical_immunity", False), "物理免疫"),
                          (shields > 0, f"护盾 {shields}"),
                          (unit.dodge_charges > 0, f"闪避次数 {unit.dodge_charges}")) if active],
                      "is_mount": unit.is_mount,
                      "is_summon": unit.is_summon,
                      "mounted_on_unit_id": unit.mounted_on_unit_id,
                      "chess_star": int(getattr(unit, "chess_star", 0) or 0),
                      "chess_upgrades": {key: int(value) for key, value in dict(getattr(unit, "chess_upgrades", {}) or {}).items()},
                      "synergy_lines": [status.description for status in unit.statuses
                                       if isinstance(status, SynergyStatus) and status.tier]})
        effects = public_unit_status_effects(unit, battle, exclude_types=passive_types)
        if effects:
            units[-1]["status_effects"] = effects
        if shields > 0:
            units[-1]["total_shields"] = shields
        if unit.dodge_charges > 0:
            units[-1]["dodge_charges"] = unit.dodge_charges
    actions = []
    for event in battle.visual_events[-24:]:
        item = event.to_public_dict()
        actor = known_units.get(event.actor_id)
        item["actor_name"] = actor.name if actor else "战场效果"
        item["target_names"] = [known_units[target_id].name for target_id in event.target_unit_ids
                                if target_id in known_units]
        actions.append(item)
    snapshot = {
        "board": {"width": battle.width, "height": battle.height},
        "round_number": battle.round_number, "round_limit": round_limit,
        "rounds_remaining": rounds_remaining,
        "initial_hero_count": int(getattr(battle, "chess_starting_hero_count", 0) or 0),
        "winner": battle.winner,
        "units": units, "logs": battle.logs[-80:], "actions": actions,
        "field_effects": [effect.to_public_dict(battle) for effect in battle.field_effects
                          if not getattr(effect, "hidden", False)],
        "visual_events": [event.to_public_dict() for event in battle.visual_events[-24:]],
    }
    # The viewer can anchor a final delta to a previously visible body.
    # Destruction need not exhaust either resource (e.g. dependent summons).
    destroyed = [{"id": unit.unit_id, "hp": unit.current_hp, "mana": unit.current_mana}
                 for unit in battle.destroyed_units[-12:] if not unit.alive]
    if destroyed:
        snapshot["destroyed_units"] = destroyed
    return snapshot


@dataclass
class ChessPiece:
    id: str
    code: str
    star: int = 1
    upgrades: dict[str, int] = field(default_factory=dict)
    pending_upgrades: int = 0
    x: int | None = None
    y: int | None = None
    equipment: list[str] = field(default_factory=list)

    def public(self, catalog: dict[str, dict[str, Any]]) -> dict[str, Any]:
        hero = catalog[self.code]
        return {"id": self.id, "code": self.code, "name": hero["name"],
                "level": int(hero["level"]), "cost": hero_cost(hero["level"]),
                "star": self.star, "upgrades": dict(self.upgrades),
                "pending_upgrades": self.pending_upgrades, "x": self.x, "y": self.y,
                "equipment": list(self.equipment),
                "footprint": _footprint(self.code),
                "entry_companion": _entry_companion(self.code)}


@dataclass
class ChessPlayer:
    seat_id: int
    health: int = CONFIG.initial_health
    gold: int = CONFIG.initial_gold
    level: int = 1
    wins: int = 0
    losses: int = 0
    win_streak: int = 0
    loss_streak: int = 0
    ready: bool = False
    eliminated: bool = False
    pieces: list[ChessPiece] = field(default_factory=list)
    shop: list[str | None] = field(default_factory=list)
    last_shop_seed: int | None = None
    equipment_inventory: list[str] = field(default_factory=list)
    equipment_drawn_round: int = 0

    def fielded(self) -> list[ChessPiece]:
        return [piece for piece in self.pieces if piece.x is not None and piece.y is not None]


@dataclass
class ChessMatch:
    left: int
    right: int
    mirror: bool = False
    runner: Any = None
    result: dict[str, Any] | None = None


class AutoChessState:
    def __getstate__(self) -> dict[str, Any]:
        state = dict(self.__dict__)
        state.pop("_ai_rates_cache", None)
        # Battle runners contain live replay frames and remain memory-only.
        state["matches"] = [ChessMatch(match.left, match.right, match.mirror, result=match.result)
                            for match in self.matches]
        return state

    def __init__(self, seat_count: int, *, seed: int | None = None,
                 learning_enabled: bool = False, room_settings: RoomSettings | None = None) -> None:
        if seat_count not in (4, 8):
            _error("自走棋只支持 4 人或 8 人。")
        self.config = CONFIG
        self.room_settings = room_settings
        self.learning_enabled = learning_enabled
        self.learning_id = secrets.token_hex(12) if learning_enabled else None
        self.rng = random.Random(seed if seed is not None else secrets.randbits(64))
        self.seat_count = seat_count
        self.players = {seat_id: ChessPlayer(seat_id) for seat_id in range(1, seat_count + 1)}
        self.round_number = 0
        self.phase = "lobby"
        self.deadline_at: float | None = None
        self.matches: list[ChessMatch] = []
        self.history: list[dict[str, Any]] = []
        self._ai_round_open: dict[int, dict[str, Any]] = {}
        self._ai_round_actions: dict[int, list[str]] = {}
        self.champion: int | None = None
        self.last_mirror: int | None = None
        self.next_match_cursor = 0
        self.version = 0

    def use_board_size(self, width: int, height: int) -> None:
        from dataclasses import replace
        self.config = replace(self.config, board_width=max(6, int(width)), board_height=max(6, int(height)))

    def use_preparation_seconds(self, seconds: int) -> None:
        from dataclasses import replace
        value = int(seconds)
        if value not in {0, 30, 45, 60, 90}:
            value = 90
        self.config = replace(self.config, preparation_seconds=value)

    def _change(self) -> None:
        self.version += 1

    def _living(self) -> list[int]:
        return [seat_id for seat_id, player in self.players.items() if not player.eliminated]

    def _player(self, seat_id: int) -> ChessPlayer:
        player = self.players.get(seat_id)
        if player is None or player.eliminated:
            _error("该玩家已淘汰或不存在。")
        return player

    def _preparing(self, seat_id: int) -> ChessPlayer:
        if self.phase != "preparation":
            _error("当前不在备战阶段。")
        player = self._player(seat_id)
        if player.ready:
            _error("本轮已确认，不能继续更改。")
        return player

    def _draw_shop(self, player: ChessPlayer) -> list[str]:
        player.last_shop_seed = secrets.randbits(128)
        shop_rng = random.Random(player.last_shop_seed)
        catalog = hero_catalog()
        by_tier: list[list[str]] = [[] for _ in range(5)]
        for code, hero in catalog.items():
            if code in SHOP_DRAW_EXCLUDED_HERO_CODES:
                continue
            # Shop odds retain their five native-level bands; prices are independent.
            by_tier[min(4, (max(1, int(hero["level"])) - 1) // 2)].append(code)
        if not any(by_tier):
            _error("当前没有可出售的公开武将。")
        owned = sorted({piece.code for piece in player.pieces
                        if piece.code in catalog and piece.code not in SHOP_DRAW_EXCLUDED_HERO_CODES})
        ordinary_by_tier = [[code for code in tier_codes if code not in owned] for tier_codes in by_tier]
        weights = [weight if ordinary_by_tier[index] else 0
                   for index, weight in enumerate(self.config.shop_weights[player.level - 1])]
        ordinary_available = any(weights)
        if not ordinary_available and not owned:
            _error("当前没有可出售的公开武将。")
        result = []
        for slot in range(self.config.shop_slots):
            owned_chance = self.config.owned_shop_slot_chances[slot]
            if owned and (not ordinary_available or shop_rng.random() < owned_chance):
                result.append(shop_rng.choice(owned))
            else:
                tier = shop_rng.choices(range(5), weights=weights, k=1)[0]
                result.append(shop_rng.choice(ordinary_by_tier[tier]))
        return result

    def start(self) -> None:
        if self.phase != "lobby":
            _error("自走棋已经开局。")
        self._begin_round(initial=True)

    def _begin_round(self, *, initial: bool = False) -> None:
        living = self._living()
        if len(living) <= 1:
            self.phase = "finished"
            self.champion = living[0] if living else None
            self._change()
            return
        self.round_number += 1
        self.rng.shuffle(living)
        self.matches = [ChessMatch(living[index], living[index + 1])
                        for index in range(0, len(living) - 1, 2)]
        if len(living) % 2:
            candidate = [seat_id for seat_id in living[:-1] if seat_id != self.last_mirror]
            mirror_id = self.rng.choice(candidate or living[:-1])
            self.last_mirror = mirror_id
            self.matches.append(ChessMatch(living[-1], mirror_id, mirror=True))
        for seat_id in living:
            player = self.players[seat_id]
            if not initial:
                player.gold += self.config.base_income + min(
                    self.config.interest_cap, player.gold // self.config.interest_step)
            player.ready = False
            player.shop = self._draw_shop(player)
        self._ai_round_open = {seat_id: {"gold": self.players[seat_id].gold,
                                         "level": self.players[seat_id].level,
                                         "shop": list(self.players[seat_id].shop)}
                               for seat_id in living}
        self._ai_round_actions = {seat_id: [] for seat_id in living}
        self.phase = "preparation"
        seconds = int(self.config.preparation_seconds or 0)
        self.deadline_at = time.time() + seconds if seconds > 0 else None
        self._change()

    def _piece(self, player: ChessPlayer, piece_id: str) -> ChessPiece:
        piece = next((piece for piece in player.pieces if piece.id == piece_id), None)
        if piece is None:
            _error("该武将不在你的阵容中。")
        return piece

    def _budget_used(self, player: ChessPlayer) -> int:
        catalog = hero_catalog()
        return sum(int(catalog[piece.code]["level"]) for piece in player.fielded())

    def _roster_capacity(self, player: ChessPlayer, budget: int) -> int:
        levels = sorted(int(hero_catalog()[piece.code]["level"]) for piece in player.pieces)
        used = count = 0
        for level in levels:
            if used + level > budget:
                break
            used += level
            count += 1
        return count

    def _can_place(self, player: ChessPlayer, piece: ChessPiece, x: int, y: int) -> bool:
        catalog = hero_catalog()
        used = self._budget_used(player) - (int(catalog[piece.code]["level"]) if piece.x is not None else 0)
        if used + int(catalog[piece.code]["level"]) > self.config.level_budgets[player.level - 1]:
            return False
        occupied: set[tuple[int, int]] = set()
        for other in player.fielded():
            if other.id == piece.id:
                continue
            for dx, dy in _footprint(other.code):
                occupied.add((int(other.x) + dx, int(other.y) + dy))
        for dx, dy in _footprint(piece.code):
            cell = x + dx, y + dy
            if not (0 <= cell[0] < self.config.deployment_width and
                    0 <= cell[1] < self.config.board_height) or cell in occupied:
                return False
        return True

    def _shopping(self, seat_id: int) -> ChessPlayer:
        if self.phase not in {"preparation", "battle"}:
            _error("当前不能购买。")
        player = self._player(seat_id)
        if self.phase == "preparation" and player.ready:
            _error("本轮已确认，不能继续更改。")
        return player

    def _mutable_piece(self, seat_id: int, piece_id: str) -> tuple[ChessPlayer, ChessPiece]:
        if self.phase == "battle":
            player = self._shopping(seat_id)
            piece = self._piece(player, piece_id)
            if piece.x is not None:
                _error("已上场的武将在交战中不能操作。")
            return player, piece
        player = self._preparing(seat_id)
        return player, self._piece(player, piece_id)

    def buy(self, seat_id: int, slot: int, target_piece_id: str | None = None) -> None:
        player = self._shopping(seat_id)
        if not 0 <= slot < len(player.shop) or player.shop[slot] is None:
            _error("商店格无可购买武将。")
        code = str(player.shop[slot])
        price = hero_cost(hero_catalog()[code]["level"])
        if player.gold < price:
            _error("金币不足。")
        owned = [piece for piece in player.pieces if piece.code == code]
        if target_piece_id:
            target = self._piece(player, target_piece_id)
            if target.code != code:
                _error("所选强化目标与商店武将不同。")
        else:
            target = min(owned, key=lambda piece: (piece.x is None, -piece.star)) if owned else None
        bench_full = len([piece for piece in player.pieces if piece.x is None]) >= self.config.bench_capacity
        if bench_full and target is None:
            _error("后备席已满，请先上场或出售武将。")
        player.gold -= price
        player.shop[slot] = None
        if target is None:
            player.pieces.append(ChessPiece(secrets.token_hex(5), code))
        else:
            target.star = min(3, target.star + 1)
            target.pending_upgrades += 1
        self._change()

    def reroll(self, seat_id: int) -> None:
        player = self._shopping(seat_id)
        if player.gold < self.config.reroll_cost:
            _error("金币不足。")
        player.gold -= self.config.reroll_cost
        player.shop = self._draw_shop(player)
        self._change()

    def level_up(self, seat_id: int) -> None:
        player = self._shopping(seat_id)
        if player.level >= len(self.config.level_budgets):
            _error("玩家等级已达上限。")
        cost = self.config.level_costs[player.level - 1]
        if player.gold < cost:
            _error("金币不足。")
        player.gold -= cost
        player.level += 1
        self._change()

    def choose_upgrade(self, seat_id: int, piece_id: str, stat: str) -> None:
        if self.phase != "preparation":
            _error("交战结束后才能选择升级。")
        player, piece = self._mutable_piece(seat_id, piece_id)
        if piece.pending_upgrades <= 0 or stat not in STATS:
            _error("该能力值升级选择无效。")
        piece.pending_upgrades -= 1
        piece.upgrades[stat] = piece.upgrades.get(stat, 0) + 1
        self._change()

    def place(self, seat_id: int, piece_id: str, x: int | None, y: int | None) -> None:
        player = self._preparing(seat_id)
        piece = self._piece(player, piece_id)
        if x is None and y is None:
            if piece.x is not None and len([item for item in player.pieces if item.x is None]) >= self.config.bench_capacity:
                _error("后备席已满，不能撤回。")
            piece.x = piece.y = None
        elif x is not None and y is not None and self._can_place(player, piece, int(x), int(y)):
            piece.x, piece.y = int(x), int(y)
        else:
            _error("放置位置超出己侧、与其他武将重叠或超出总等级预算。")
        self._change()

    def sell(self, seat_id: int, piece_id: str) -> None:
        player, piece = self._mutable_piece(seat_id, piece_id)
        player.gold += (hero_cost(hero_catalog()[piece.code]["level"]) + 1) // 2
        player.equipment_inventory.extend(piece.equipment)
        player.pieces.remove(piece)
        self._change()

    def draw_equipment(self, seat_id: int) -> None:
        player = self._shopping(seat_id)
        if not EQUIPMENT_CATALOG:
            _error("装备表无法读取，暂不能抽取装备；不会扣除金币。")
        if player.equipment_drawn_round == self.round_number:
            _error("每轮只能抽取一件装备。")
        if player.gold < self.config.equipment_draw_cost:
            _error("金币不足。")
        codes = list(EQUIPMENT_CATALOG)
        weights = [max(0, int(EQUIPMENT_CATALOG[code].get("weight", 1))) for code in codes]
        if not any(weights):
            _error("装备表没有可抽取项目。")
        code = self.rng.choices(codes, weights=weights, k=1)[0]
        player.gold -= self.config.equipment_draw_cost
        player.equipment_inventory.append(code)
        player.equipment_drawn_round = self.round_number
        self._change()

    def equip(self, seat_id: int, piece_id: str, code: str) -> None:
        player, piece = self._mutable_piece(seat_id, piece_id)
        if code not in EQUIPMENT_CATALOG or code not in player.equipment_inventory:
            _error("该装备不在背包中。")
        if not hero_accepts_equipment(piece.code):
            _error("该武将不能携带道具。")
        if len(piece.equipment) >= self.config.equipment_slots:
            _error("该武将的装备位已满。")
        allowed = EQUIPMENT_CATALOG[code].get("allowed_roles")
        if allowed and hero_catalog()[piece.code]["role"] not in allowed:
            _error("该装备不适用于此武将。")
        player.equipment_inventory.remove(code)
        piece.equipment.append(code)
        self._change()

    def unequip(self, seat_id: int, piece_id: str, code: str) -> None:
        player, piece = self._mutable_piece(seat_id, piece_id)
        if code not in piece.equipment:
            _error("该武将没有这件装备。")
        piece.equipment.remove(code)
        player.equipment_inventory.append(code)
        self._change()

    def ready(self, seat_id: int) -> None:
        player = self._preparing(seat_id)
        if any(piece.pending_upgrades for piece in player.pieces):
            _error("请先为强化武将选择能力值。")
        player.ready = True
        self._change()

    def _ai_prepare(self, seat_id: int) -> None:
        from copy import copy

        from wujiang.tactical.rooms.autochess_ai import ChessPreparationPlanner

        player = self._player(seat_id)
        if player.ready:
            return
        rates = {}
        if getattr(self, "learning_enabled", False):
            from wujiang.platform.http import runtime
            cache = getattr(self, "_ai_rates_cache", None)
            if cache is None or cache[0] != self.round_number:
                try:
                    cache = (self.round_number, runtime.MATCH_HISTORY_STORE.chess_rates(self.round_number))
                    self._ai_rates_cache = cache
                except Exception:
                    import logging

                    logging.getLogger(__name__).exception("Could not read chess preparation history")
                    cache = (self.round_number, {})
            rates = cache[1]
        planner = ChessPreparationPlanner(self, seat_id, rates)
        if not hasattr(self, "_ai_round_actions"):
            self._ai_round_actions = {}

        def resolve_upgrades() -> None:
            for piece in list(player.pieces):
                while piece.pending_upgrades:
                    self.choose_upgrade(seat_id, piece.id, planner.upgrade_stat(piece))

        resolve_upgrades()
        rerolls = 0
        for _ in range(16):
            action = planner.next_economy_action(allow_reroll=rerolls < 1)
            if action is None:
                break
            kind, value = action
            if kind == "level":
                self.level_up(seat_id)
            elif kind == "buy":
                self.buy(seat_id, value)
            elif kind == "sell":
                self.sell(seat_id, value)
            elif kind == "sell_buy":
                piece_id, slot = value
                self.sell(seat_id, piece_id)
                self.buy(seat_id, slot)
            elif kind == "reroll":
                self.reroll(seat_id)
                rerolls += 1
            elif kind == "draw_equipment":
                self.draw_equipment(seat_id)
            self._ai_round_actions.setdefault(seat_id, []).append(kind)
            resolve_upgrades()

        lineup = planner.best_lineup(player.pieces, player.level)
        positions = planner.formation(player.pieces, lineup.ids)
        if len(positions) == len(lineup.ids) and len(player.pieces) - len(positions) <= self.config.bench_capacity:
            scratch = copy(player)
            scratch.pieces = [copy(piece) for piece in player.pieces]
            for piece in scratch.pieces:
                piece.x = piece.y = None
            staged = {piece.id: piece for piece in scratch.pieces}
            valid = True
            for piece_id, (x, y) in positions.items():
                if not self._can_place(scratch, staged[piece_id], x, y):
                    valid = False
                    break
                staged[piece_id].x, staged[piece_id].y = x, y
            if valid:
                for piece in player.pieces:
                    piece.x, piece.y = positions.get(piece.id, (None, None))
                self._change()

        fielded = player.fielded()
        available_equipment = list(player.equipment_inventory) + [code for piece in player.pieces
                                                                 for code in piece.equipment]
        assignments = planner.equipment_plan(fielded, available_equipment)
        for piece in list(player.pieces):
            for code in list(piece.equipment):
                self.unequip(seat_id, piece.id, code)
        for piece in fielded:
            for code in assignments.get(piece.id, ()):
                self.equip(seat_id, piece.id, code)
        self.ready(seat_id)

    def _economy_ai_for_seat(self, seat: Any) -> bool:
        if bool(getattr(seat, "ai_takeover", False)):
            return True
        status = getattr(seat, "connection_status", None)
        return callable(status) and status() == "offline"

    def _battle_position(self, piece: ChessPiece, side: int) -> Position:
        """Keep a player's left-to-right formation in their own battle view."""
        x, y = int(piece.x), int(piece.y)
        if side == 2:
            offsets = _footprint(piece.code)
            min_dx = min(dx for dx, _ in offsets)
            max_dx = max(dx for dx, _ in offsets)
            x = self.config.board_width - 1 - x - min_dx - max_dx
        return Position(x, y)

    def _lock_present_preparation(self, seat_id: int) -> None:
        player = self._player(seat_id)
        if player.ready:
            return
        for piece in list(player.pieces):
            while piece.pending_upgrades:
                self.choose_upgrade(seat_id, piece.id, "attack")
        self.ready(seat_id)

    def _create_match_battle(self, match: ChessMatch) -> Any:
        from wujiang.tactical.rooms.multiplayer import GameRoom
        left = self.players[match.left]
        right = self.players[match.right]
        battle = Battle(width=self.config.board_width, height=self.config.board_height)
        battle.chess_rng = random.Random(self.rng.randrange(2**64))
        units_by_side: dict[int, list[Any]] = {1: [], 2: []}
        catalog = hero_catalog()
        synergies_by_side = {
            side: [item for item in synergy_counts(player.fielded(), catalog) if item["tier"]]
            for side, player in ((1, left), (2, right))
        }
        for side, player in ((1, left), (2, right)):
            for piece in player.fielded():
                unit = create_hero(piece.code, side)
                unit.owner_seat_id = side
                for stat, amount in piece.upgrades.items():
                    setattr(unit.base_stats, stat, getattr(unit.base_stats, stat) + amount)
                # Printed stats come from the workbook; named effects are battle components.
                equipment = piece.equipment if hero_accepts_equipment(piece.code) else ()
                for code in equipment:
                    item = EQUIPMENT_CATALOG.get(code)
                    if item is None:
                        continue
                    for stat, amount in item["stats"].items():
                        if stat in STATS:
                            setattr(unit.base_stats, stat, getattr(unit.base_stats, stat) + float(amount))
                        elif stat == "max_health":
                            unit.max_health += float(amount)
                            unit.current_hp += float(amount)
                    unit.add_status(EquipmentStatus(code, item["attributes"], item["effect"]))
                unit.chess_star = int(piece.star)
                unit.chess_upgrades = {key: int(value) for key, value in piece.upgrades.items()}
                unit.current_mana = unit.max_mana()
                battle.add_unit(unit, self._battle_position(piece, side))
                units_by_side[side].append(unit)
        if not units_by_side[1] or not units_by_side[2]:
            return None
        if any(synergies_by_side.values()):
            synergy_field = SynergyField(synergies_by_side)
            battle.add_field_effect(synergy_field)
            synergy_field.apply_initial(battle)
        sorted_left = sort_units_for_classic(units_by_side[1])
        sorted_right = sort_units_for_classic(units_by_side[2])
        turn_order = interleaved_classic_turn_order(sorted_left, sorted_right)
        battle.configure_turn_order([unit.unit_id for unit in turn_order])
        battle.chess_tie_winner = self.rng.choice((1, 2))
        battle.chess_starting_hero_count = len(units_by_side[1]) + len(units_by_side[2])
        battle.chess_round_cap = chess_round_limit(battle.chess_starting_hero_count, self.config)
        battle.start_battle()
        # Use complete battlefield rounds instead of the generic per-hero turn cap.
        battle.turn_timeout_limit = 0
        # Standalone AI baselines may predate room settings and have no parent room.
        runner = GameRoom(f"{match.left}{match.right}{self.round_number:04d}", seat_count=2,
                          room_settings=getattr(self, "room_settings", None))
        for seat in runner.seats.values():
            seat.set_ai()
        runner.battle = battle
        runner.status = "battle"
        runner.fast_ai_simulation = True
        battle.fast_ai_simulation = True
        # Keep lightweight attack/skill cues for spectators without disabling fast AI.
        battle.record_live_visual_events = True
        # 默认不记；开启后仅在当前房间内存中保留步骤。
        if runner.room_settings.autochess_replay and runner._replay_mode() != "off":
            runner.replay_mode_name = "autochess"
            runner.record_fast_replay_steps = True
            runner._bind_replay_checkpoint()
            runner._record_replay_step("battle_start")
        else:
            runner.replay_forced = "off"
        return runner

    def _begin_battles(self) -> None:
        self.phase = "battle"
        self.deadline_at = None
        self.next_match_cursor = 0
        self._change()

    def _run_battle_slice(self, seconds: float, *, step_limit: int) -> None:
        """Give every open board a fixed run of actions, then stop.

        The client only draws the latest snapshot, so extra steps move the
        fight forward instead of filling a local playback queue. The time
        limit keeps one poll from holding the request if a single action is slow.
        """
        deadline = time.perf_counter() + max(0.0, seconds)
        per_match = max(1, step_limit)
        for match in self.matches:
            if match.result is not None or time.perf_counter() >= deadline:
                continue
            for _ in range(per_match):
                if match.result is not None or time.perf_counter() >= deadline:
                    break
                if not self._advance_match(match):
                    break

    def _advance_match(self, match: ChessMatch) -> bool:
        from wujiang.tactical.rooms.ai_parallel import board_step
        with board_step(self, match):
            return self._advance_match_serial(match)

    def _advance_match_serial(self, match: ChessMatch) -> bool:
        if match.runner is None:
            match.runner = self._create_match_battle(match)
            if match.runner is None:
                left_count = len(self.players[match.left].fielded())
                right_count = len(self.players[match.right].fielded())
                side = (1 if left_count > right_count else 2 if right_count > left_count
                        else self.rng.choice((1, 2)))
                match.result = {"winner": side, "damage": max(1, left_count if side == 1 else right_count),
                                "criterion": "empty_board", "scores": {}}
            self._change()
            return True
        steps = match.runner.resolve_ai_until_human_input(max_steps=1)
        if steps:
            self._change()
        if match.runner.battle is not None and match.runner.battle.winner is not None:
            self._settle_match(match)
            self._change()
            return True
        return bool(steps)

    def _settle_match(self, match: ChessMatch) -> None:
        battle = match.runner.battle if match.runner else None
        if battle is None:
            return
        battle.cleanup_dead_units()
        timeout = getattr(battle, "chess_timeout_result", None)
        if timeout:
            match.result = timeout
        else:
            winner = int(battle.winner)
            match.result = {"winner": winner, "damage": max(1, len(live_units(battle, winner))),
                            "criterion": battle.win_reason_code or "normal",
                            "scores": {1: battle_score(battle, 1), 2: battle_score(battle, 2)}}
        defeated_heroes = sum(1 for event in battle.summary_events
                              if event.get("kind") == "defeat" and
                              event.get("target_player_id") == 3 - match.result["winner"])
        match.result["hero_kills"] = defeated_heroes
        runner = match.runner
        if runner is not None and getattr(runner, "replay", None) is not None and battle.winner is not None:
            runner._finish_replay()

    def force_finish_open_matches(self) -> None:
        """End unfinished fights by living unit count or a seeded draw."""
        if self.phase != "battle":
            _error("当前没有进行中的战斗。")
        pending = [match for match in self.matches if match.result is None]
        if not pending:
            _error("本轮战斗已经结束。")
        for match in pending:
            battle = match.runner.battle if match.runner is not None else None
            if battle is None:
                left_count = len(self.players[match.left].fielded())
                right_count = len(self.players[match.right].fielded())
                if left_count != right_count:
                    side = 1 if left_count > right_count else 2
                    damage = abs(left_count - right_count)
                    criterion = "units"
                else:
                    side = self.rng.choice((1, 2))
                    damage = 1
                    criterion = "seeded_coin"
                match.result = {"winner": side, "damage": max(1, damage), "criterion": criterion,
                                "scores": {}, "hero_kills": 0}
                continue
            battle.cleanup_dead_units()
            result = chess_timeout_result(battle)
            battle.chess_timeout_result = result
            battle.winner = int(result["winner"])
            battle.win_reason_code = "chess_force_end"
            battle.log("本轮战斗被强行结束。")
            self._settle_match(match)
        if self.matches and all(item.result is not None for item in self.matches):
            self._finish_round()

    def _finish_round(self) -> None:
        outcomes: dict[int, list[dict[str, Any]]] = {seat_id: [] for seat_id in self._living()}
        preparation_economy = {seat_id: (self.players[seat_id].gold, self.players[seat_id].level)
                               for seat_id in outcomes}
        for match in self.matches:
            result = match.result or {}
            winner_side = int(result["winner"])
            winner_id = match.left if winner_side == 1 else match.right
            loser_id = match.right if winner_side == 1 else match.left
            damage = max(0, int(result["damage"]))
            # A defeated mirror has no player health to deduct. A real player
            # who loses to a mirror still loses health.
            dealt_to_player = (min(damage, max(0, self.players[loser_id].health))
                               if not match.mirror or loser_id == match.left else 0)
            result["actual_health_loss"] = dealt_to_player
            # The real player paired against a mirror keeps normal win income.
            if not match.mirror or winner_id == match.left:
                outcomes[winner_id].append({"win": True, "damage": 0})
            if not match.mirror or loser_id == match.left:
                outcomes[loser_id].append({"win": False, "damage": damage})
        round_record = {"round": self.round_number, "matches": [], "players": {}}
        for match in self.matches:
            round_record["matches"].append({"left": match.left, "right": match.right,
                                            "mirror": match.mirror, **(match.result or {})})
        for seat_id, player_outcomes in outcomes.items():
            player = self.players[seat_id]
            primary = player_outcomes[0] if player_outcomes else {"win": True, "damage": 0}
            if primary["win"]:
                player.wins += 1
                player.win_streak += 1
                player.loss_streak = 0
                victory_gold = 1
                streak_gold = streak_reward(player.win_streak, self.config.win_streak_reward_cap)
            else:
                player.losses += 1
                player.loss_streak += 1
                player.win_streak = 0
                victory_gold = 0
                streak_gold = streak_reward(player.loss_streak, self.config.loss_streak_reward_cap)
            # The workbook uses 100 base coins per shop gold.  Point Gold's
            # die therefore awards 1..player-count auto chess gold per copy.
            item_gold = sum(self.rng.randint(1, self.seat_count)
                            for piece in player.fielded()
                            for code in piece.equipment
                            if code == "点金手" and hero_accepts_equipment(piece.code))
            gold_gain = victory_gold + streak_gold + item_gold
            player.gold += gold_gain
            health_loss = min(max(0, player.health), sum(item["damage"] for item in player_outcomes))
            player.health -= health_loss
            round_record["players"][seat_id] = {"gold_gain": gold_gain,
                                                "victory_gold": victory_gold,
                                                "streak_gold": streak_gold,
                                                "item_gold": item_gold,
                                                "health_loss": health_loss,
                                                "health": max(0, player.health)}
        survivors = [seat_id for seat_id in outcomes if self.players[seat_id].health > 0]
        for seat_id in outcomes:
            self.players[seat_id].eliminated = seat_id not in survivors
        self.history.append(round_record)
        if getattr(self, "learning_enabled", False) and getattr(self, "learning_id", None):
            try:
                from wujiang.platform.http import runtime

                catalog = hero_catalog()
                observations = []
                for seat_id, player_outcomes in outcomes.items():
                    pieces = self.players[seat_id].fielded()
                    active = [item for item in synergy_counts(pieces, catalog) if item["tier"]]
                    gold, level = preparation_economy[seat_id]
                    economy_bucket = min(self.config.interest_cap, gold // self.config.interest_step)
                    observations.append({
                        "seat_id": seat_id,
                        "won": (player_outcomes[0]["win"] if player_outcomes else True),
                        "hero": [piece.code for piece in pieces],
                        "equipment": [code for piece in pieces for code in piece.equipment],
                        "synergy": [f"{item['category']}:{item['name']}:{item['tier']}" for item in active],
                        "pair": [f"{piece.code}:{code}" for piece in pieces for code in piece.equipment],
                        "formation": [f"{piece.code}:{'front' if piece.x >= 2 else 'back'}"
                                      for piece in pieces],
                        "economy": [f"{level}:{economy_bucket}"],
                        "preparation": {
                            "open": getattr(self, "_ai_round_open", {}).get(seat_id, {}),
                            "actions": getattr(self, "_ai_round_actions", {}).get(seat_id, []),
                            "gold": gold, "level": level,
                            "fielded": [{"code": piece.code, "x": piece.x, "y": piece.y,
                                         "equipment": list(piece.equipment)} for piece in pieces],
                        },
                    })
                runtime.MATCH_HISTORY_STORE.record_chess_round(
                    self.learning_id, self.round_number, observations)
            except Exception:
                import logging

                logging.getLogger(__name__).exception("Could not record chess preparation outcomes")
        if len(survivors) <= 1:
            self.champion = survivors[0] if survivors else None
            self.phase = "finished"
        else:
            self._begin_round()
        self._change()

    def tick(self, seats: dict[int, Any], *, now: float | None = None,
             action_budget: int = 2, prepare_budget: int = 1,
             battle_slice_seconds: float | None = None) -> bool:
        before = self.version
        if self.phase == "preparation":
            due = (now if now is not None else time.time()) >= (self.deadline_at or float("inf"))
            prepared = 0
            for seat_id in self._living():
                if prepared >= prepare_budget:
                    break
                seat = seats[seat_id]
                if self.players[seat_id].ready or not (due or seat.is_ai):
                    continue
                # 倒计时结束只托管真正缺席的席位。还在看盘的真人只锁定当前布阵，
                # 不能替他花金币买将、刷新或升级。
                if seat.is_ai or (due and self._economy_ai_for_seat(seat)):
                    self._ai_prepare(seat_id)
                elif due:
                    self._lock_present_preparation(seat_id)
                prepared += 1
            if all(self.players[seat_id].ready for seat_id in self._living()):
                self._begin_battles()
        if self.phase == "battle" and action_budget > 0:
            if battle_slice_seconds and battle_slice_seconds > 0:
                self._run_battle_slice(float(battle_slice_seconds), step_limit=action_budget)
            else:
                for _ in range(action_budget):
                    unfinished = [match for match in self.matches if match.result is None]
                    if not unfinished:
                        break
                    index = getattr(self, "next_match_cursor", 0) % len(self.matches)
                    for offset in range(len(self.matches)):
                        candidate = self.matches[(index + offset) % len(self.matches)]
                        if candidate.result is None:
                            match = candidate
                            self.next_match_cursor = (index + offset + 1) % len(self.matches)
                            break
                    self._advance_match(match)
            if self.matches and all(match.result is not None for match in self.matches):
                self._finish_round()
        return self.version != before

    def public(self, viewer_id: int | None, seats: dict[int, Any]) -> dict[str, Any]:
        catalog = hero_catalog()
        viewer = self.players.get(viewer_id) if viewer_id is not None else None
        visible_codes = {piece.code for player in self.players.values() for piece in player.fielded()}
        if viewer is not None:
            visible_codes.update(piece.code for piece in viewer.pieces)
            visible_codes.update(code for code in viewer.shop if code)
        for match in self.matches:
            battle = match.runner.battle if match.runner else None
            if battle is None:
                continue
            visible_codes.update(str(getattr(unit, "hero_code", "") or "") for unit in battle.all_units())
        visible_codes.discard("")
        visible_codes = {code for code in visible_codes if code in catalog}
        players = []
        for seat_id, player in self.players.items():
            seat = seats[seat_id]
            public = {"seat_id": seat_id, "name": seat.name, "is_ai": seat.is_ai,
                      "health": max(0, player.health), "gold": player.gold,
                      "level": player.level, "wins": player.wins, "losses": player.losses,
                      "win_streak": player.win_streak, "loss_streak": player.loss_streak,
                      "ready": player.ready, "eliminated": player.eliminated,
                      "fielded": [piece.public(catalog) for piece in player.fielded()],
                      "synergies": synergy_counts(player.fielded(), catalog)}
            if viewer_id == seat_id:
                public.update({"pieces": [piece.public(catalog) for piece in player.pieces],
                               "shop": [{"slot": index, **({"code": code, "name": catalog[code]["name"],
                                          "level": catalog[code]["level"], "cost": hero_cost(catalog[code]["level"])}
                                          if code else {})} for index, code in enumerate(player.shop)],
                               "equipment_inventory": list(player.equipment_inventory),
                               "equipment_drawn_this_round": player.equipment_drawn_round == self.round_number,
                               "owned_shop_slot_chances": self.config.owned_shop_slot_chances,
                               "budget": self.config.level_budgets[player.level - 1],
                               "budget_used": self._budget_used(player),
                               "roster_capacity": self._roster_capacity(player, self.config.level_budgets[player.level - 1]),
                               "next_roster_capacity": (self._roster_capacity(player, self.config.level_budgets[player.level])
                                                        if player.level < len(self.config.level_budgets) else None)})
            players.append(public)
        battles = []
        for index, match in enumerate(self.matches):
            battle = match.runner.battle if match.runner else None
            battles.append({"index": index, "left": match.left, "right": match.right,
                            "mirror": match.mirror, "result": match.result,
                            "battle": battle_observer_snapshot(battle) if battle is not None else None})
        return {"phase": self.phase, "round": self.round_number, "deadline_at": self.deadline_at,
                "server_time": time.time(),
                "seat_count": self.seat_count, "players": players, "matches": battles,
                "hero_previews": {code: _hero_preview(catalog[code]) for code in visible_codes},
                "history": self.history[-8:], "champion": self.champion,
                "viewer_id": viewer_id, "version": self.version,
                "equipment_available": bool(EQUIPMENT_CATALOG),
                "equipment_catalog": [{"code": code, "name": item["name"], "attributes": item["attributes"],
                                       "effect": item["effect"]} for code, item in EQUIPMENT_CATALOG.items()],
                "config": {"preparation_seconds": self.config.preparation_seconds,
                           "base_income": self.config.base_income,
                           "win_streak_reward_cap": self.config.win_streak_reward_cap,
                           "loss_streak_reward_cap": self.config.loss_streak_reward_cap,
                           "interest_step": self.config.interest_step,
                           "interest_cap": self.config.interest_cap,
                           "level_costs": self.config.level_costs,
                           "level_budgets": self.config.level_budgets,
                           "reroll_cost": self.config.reroll_cost,
                           "equipment_draw_cost": self.config.equipment_draw_cost,
                           "equipment_slots": self.config.equipment_slots,
                           "bench_capacity": self.config.bench_capacity,
                           "board_width": self.config.board_width,
                           "board_height": self.config.board_height,
                           "deployment_width": self.config.deployment_width,
                           "battle_round_limit": self.config.battle_round_limit,
                           "battle_round_max": self.config.battle_round_max}}
