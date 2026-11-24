"""R258 巨盾将军: weapon stances, shield warhorse, horn, and pardon."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill,
    Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.giant_shield import (
    GiantShieldAllPierceTrait, GiantShieldMovePolicy,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _owned_horse(battle: Battle, actor: Unit) -> Unit | None:
    return next((unit for unit in battle.all_units() if _present(unit)
                 and unit.hero_code == ShieldWarhorse.hero_code
                 and unit.summoner_id == actor.unit_id), None)


class ShieldGeneralPolicy(GiantShieldMovePolicy):
    def attack_followup_bonus(self, battle: Battle, actor: Unit, target: Unit,
                              payload: dict, expected_damage: float) -> float:
        if not actor.has_status("巨盾持枪"):
            return 0.0
        count = ShieldGunMode.shot_count(payload)
        return max(0, count - 1) * (expected_damage * 65.0 + 18.0)


class ShieldGeneralDefense(GiantShieldAllPierceTrait):
    """One exclusive three-way roll, never two independent 1/3 rolls."""

    def __init__(self) -> None:
        Trait.__init__(self, "巨盾将军防护", "本人伤害破魔；受到普通攻击时1/3免伤、1/3格挡、1/3正常。")

    def on_final_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is not self.owner or ctx.is_skill or ctx.from_field_effect:
            return
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            ctx.complete_block_chance = max(ctx.complete_block_chance, 2 / 3)
            ctx.complete_block_label = "巨盾将军三分防护"
            return
        rolled = battle.roll_die(3, action_name="巨盾将军三分防护", beneficiary_player_id=self.owner.player_id)
        battle.log_public_event(f"{self.owner.name} 的三分防护掷出 {rolled}。", target=self.owner)
        if rolled == 1:
            ctx.cancelled = True
            ctx.reason = f"{self.owner.name} 免疫了这次普通攻击伤害。"
        elif rolled == 2:
            ctx.complete_block_chance = 1.0
            ctx.complete_block_label = "巨盾将军格挡"

    def on_owned_summon_destroyed(self, battle: Battle, summon: Unit) -> None:
        if summon.hero_code != ShieldWarhorse.hero_code or summon.summoner_id != self.owner.unit_id:
            return
        skill = self.owner.get_skill("shield_warhorse")
        if skill is not None:
            skill.uses_this_battle = 0
            skill.cooldown_remaining = 0
            battle.log_public_event(f"{self.owner.name} 的巨盾战马真毁，召唤次数重置。", source=self.owner)


class ShieldWarhorseRide(Trait):
    def __init__(self) -> None:
        super().__init__("巨盾战马可乘骑", "己方单格单位可乘骑这匹纵向两格战马。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and _present(mount) and _present(rider)
                and mount.player_id == rider.player_id
                and len(battle.unit_cells(rider)) == 1
                and battle.rider_for(mount) in (None, rider))

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        mount = self.owner
        if mount is not ctx.target or ctx.ignore_shield or ctx.half_ignore_shield:
            return
        if "shield_warhorse_reduction" in ctx.modifier_receipts:
            return
        ctx.modifier_receipts.add("shield_warhorse_reduction")
        close = (ctx.source is not None and ctx.source.position is not None
                 and not ctx.from_field_effect and battle.distance_between_units(ctx.source, mount) <= 1)
        reduction = 1.0 if close else 2.0
        if ctx.raw_damage is None:
            ctx.attack_power = max(0.0, ctx.attack_power - reduction)
        else:
            ctx.raw_damage = max(0.0, ctx.raw_damage - reduction)


class ShieldWarhorse(AbstractHero):
    hero_code = "shield_warhorse"
    hero_name = "巨盾战马"
    role = "坐骑"
    attribute = "土"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=1, defense=4, speed=4, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可乘骑；近战伤害-1、远程伤害-2；破魔伤害不减。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [ShieldWarhorseRide()]


class ShieldWarhorseSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("shield_warhorse", "召唤巨盾战马",
                         "本场一次；在本人格召唤守4速4的纵向2格战马并乘骑；战马真毁后可再召。",
                         max_uses_per_battle=1, target_mode="self")

    @staticmethod
    def probe(actor: Unit) -> ShieldWarhorse:
        horse = ShieldWarhorse(actor.player_id)
        horse.summoner_id = actor.unit_id
        horse.mount_owner_id = actor.unit_id
        return horse

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _owned_horse(battle, actor) is not None or battle.mounted_unit_for(actor) is not None:
            return False, "本人的巨盾战马仍在场或正在乘骑。"
        if actor.position is None or not battle.can_place_unit(self.probe(actor), actor.position):
            return False, "当前位置不能召唤巨盾战马。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 58.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("巨盾战马召唤位置已失效。")
        horse = self.probe(actor)
        battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)


class ShieldGunDebuff(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("巨盾持枪降守", defense_delta=-1,
                         description="被持枪命中，守-1至最低1，持续本人一轮。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 1.0) if stat_name == "defense" else value


class ShieldGunMode(StatusEffect):
    """One attack action chooses a direction and one to three separately chained shots."""

    def __init__(self) -> None:
        super().__init__("巨盾持枪", "本轮范7；每次普攻选一个方向连续射击1至3发，命中后守-1。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return 7.0 if stat_name == "attack_range" else value

    @staticmethod
    def choice(dx: int, dy: int, shots: int) -> str:
        return f"{dx},{dy},{shots}"

    @staticmethod
    def decode(payload: dict[str, Any] | None) -> tuple[int, int, int] | None:
        try:
            dx, dy, shots = (int(part) for part in str((payload or {}).get("choice_code") or "").split(","))
        except (TypeError, ValueError):
            return None
        if (dx, dy) not in ALL_DIRECTIONS or shots not in (1, 2, 3):
            return None
        return dx, dy, shots

    @staticmethod
    def shot_count(payload: dict[str, Any] | None) -> int:
        decoded = ShieldGunMode.decode(payload)
        return decoded[2] if decoded else 1

    def line(self, battle: Battle, actor: Unit, dx: int, dy: int) -> list[Position]:
        if actor.position is None:
            return []
        return [cell for step in range(1, 8)
                if battle.in_bounds(cell := actor.position.offset(dx * step, dy * step))]

    def first_target(self, battle: Battle, actor: Unit, dx: int, dy: int) -> tuple[Unit, Position] | None:
        for cell in self.line(battle, actor, dx, dy):
            for unit in battle.units_at(cell):
                if (_present(unit) and unit.player_id != actor.player_id
                        and battle.unit_can_be_selected(unit, actor=actor)[0]
                        and battle.unit_target_in_range_and_line(actor, unit, 7)):
                    return unit, cell
        return None

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any]:
        choices: list[dict[str, Any]] = []
        target_ids: set[str] = set()
        target_cells: set[Position] = set()
        coverage: set[Position] = set()
        for dx, dy in ALL_DIRECTIONS:
            coverage.update(self.line(battle, actor, dx, dy))
            target = self.first_target(battle, actor, dx, dy)
            if target is None:
                continue
            unit, cell = target
            target_ids.add(unit.unit_id)
            target_cells.add(cell)
            for shots in (1, 2, 3):
                choices.append({"code": self.choice(dx, dy, shots),
                                "label": f"方向 {dx:+d},{dy:+d}，{shots} 发",
                                "patterns": [[cell.to_dict()]]})
        return {"cells": positions_to_dict(sorted(target_cells, key=lambda c: (c.y, c.x))),
                "target_unit_ids": sorted(target_ids),
                "secondary_cells": positions_to_dict(sorted(coverage, key=lambda c: (c.y, c.x))),
                "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False,
                              "choices": choices}}

    def can_attack_target_with_payload(self, battle: Battle, actor: Unit,
                                       target: Unit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        decoded = self.decode(payload)
        if decoded is None:
            if payload is not None and not payload.get("reaction_attack"):
                return False, "持枪普攻需选择方向和发数。"
            available = [self.first_target(battle, actor, dx, dy)
                         for dx, dy in ALL_DIRECTIONS]
            return (True, "") if any(item is not None and item[0] is target for item in available) else (
                False, "目标不是该方向第一名可击中的敌军。")
        first = self.first_target(battle, actor, decoded[0], decoded[1])
        return (True, "") if first is not None and first[0] is target else (
            False, "目标不是该方向第一名可击中的敌军。")

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        data = payload or {}
        if data.get("queued_resolution") and data.get("attack_cells"):
            return battle.payload_positions(data, "attack_cells")
        decoded = self.decode(data)
        if decoded is None:
            if data.get("reaction_attack") and data.get("target_unit_id"):
                unit = battle.units.get(str(data["target_unit_id"]))
                return battle.unit_cells(unit)[:1] if unit is not None else []
            return None
        first = self.first_target(battle, actor, decoded[0], decoded[1])
        if first is None:
            raise ActionError("该方向没有可击中的单位。")
        return [first[1]]

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.decode(payload) is None:
            return {}
        cells = self.basic_attack_area_cells(battle, actor, payload)
        return {"attack_cells": positions_to_dict(cells or []), "area_attack": True,
                "single_hit_per_recipient": True, "attack_name": "巨盾持枪"}

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        ranked: list[tuple[float, Unit, Position, int, int]] = []
        for dx, dy in ALL_DIRECTIONS:
            first = self.first_target(battle, actor, dx, dy)
            if first is None:
                continue
            target, cell = first
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            if target.physical_immunity or damage <= 0:
                continue
            ranked.append((damage, target, cell, dx, dy))
        if not ranked:
            return None
        _, target, cell, dx, dy = max(ranked, key=lambda item: item[0])
        return {"type": "attack", "unit_id": actor.unit_id,
                "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y,
                "choice_code": self.choice(dx, dy, 3)}

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.source is not self.owner or ctx.is_skill or ctx.cancelled
                or not _present(ctx.target) or ctx.target.player_id == self.owner.player_id):
            return
        ctx.target.add_status(ShieldGunDebuff(), source=self.owner)
        battle.log_public_event(f"{ctx.target.name} 被持枪命中，守-1。",
                                source=self.owner, target=ctx.target)

    def _queue_next(self, battle: Battle, actor: Unit, dx: int, dy: int, remaining: int) -> None:
        if remaining <= 0 or not _present(actor):
            return
        first = self.first_target(battle, actor, dx, dy)
        if first is None:
            return
        target, cell = first
        battle.queue_skill_effect_action(
            actor=actor, display_name="巨盾持枪追射", effect_code="shield_gun_followup",
            target_units=[target], target_cells=[cell], include_cell_units=False,
            payload={"origin_action_type": "attack", "shield_gun_direction": [dx, dy],
                     "shield_gun_remaining": remaining},
            effect_resolver=self._resolve_followup,
        )

    def _resolve_followup(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        contexts: list[DamageContext] = []
        if _present(actor) and _present(target):
            dx, dy = queued.payload["shield_gun_direction"]
            first = self.first_target(battle, actor, dx, dy)
            if first is not None and first[0] is target:
                ctx = battle.resolve_attack_damage(actor, target, action_name="巨盾持枪追射",
                                                   tags={"attack", "shield_gun_followup"},
                                                   payload={"single_hit_per_recipient": True})
                if ctx is not None:
                    contexts.append(ctx)
        actor.notify_basic_attack_finished(battle, {"shield_gun_followup": True},
                                           contexts, missed=not contexts)
        dx, dy = queued.payload["shield_gun_direction"]
        self._queue_next(battle, actor, dx, dy, int(queued.payload["shield_gun_remaining"]) - 1)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or payload.get("shield_gun_followup"):
            return
        decoded = self.decode(payload)
        if decoded is not None:
            self._queue_next(battle, actor, decoded[0], decoded[1], decoded[2] - 1)


class ShieldSwordMode(StatusEffect):
    def __init__(self) -> None:
        super().__init__("巨盾拔剑", "本轮范1、普攻2次，可格挡反击且每次反击2击。",
                         duration=1, tick_scope="owner_turn_end")
        self._old_counter = False

    def bind(self, owner: Unit) -> ShieldSwordMode:
        super().bind(owner)
        self._old_counter = owner.has_block_counter
        owner.has_block_counter = True
        return self

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.has_block_counter = self._old_counter

    def modify_stat(self, stat_name: str, value: float) -> float:
        return 1.0 if stat_name == "attack_range" else value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 2)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or not payload.get("counter") or payload.get("shield_sword_second"):
            return
        target = damage_contexts[0].target if damage_contexts else (
            battle.units.get(battle.resolving_action.actor_id)
            if battle.resolving_action is not None else None)
        if not _present(target) or not battle.attack_target_allowed(actor, target)[0]:
            return
        ctx = battle.resolve_attack_damage(actor, target, action_name="巨盾拔剑反击第二击",
                                           tags={"counter", "shield_sword_second"})
        actor.notify_basic_attack_finished(battle, {"counter": True, "reaction_attack": True,
                                                    "shield_sword_second": True},
                                           [ctx] if ctx is not None else [], missed=ctx is None)


class ShieldGunSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("shield_gun", "持枪", "本轮换枪：范7，每次沿一个方向普攻1至3发，命中守-1至1。",
                         target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (False, "已经持枪。") if ok and actor.has_status("巨盾持枪") else (ok, reason)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        return (49.0 if any(2 <= battle.distance_between_units(actor, unit) <= 7 for unit in enemies)
                else -20.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for name in ("巨盾持枪", "巨盾拔剑"):
            old = actor.get_status(name)
            if old is not None:
                actor.remove_status(old, battle)
        actor.add_status(ShieldGunMode(), source=actor)


class ShieldSwordSkill(ShieldGunSkill):
    def __init__(self) -> None:
        Skill.__init__(self, "shield_sword", "拔剑", "本轮换剑：范1，普攻2次，可反击且反击2击。",
                       target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        return (False, "已经拔剑。") if ok and actor.has_status("巨盾拔剑") else (ok, reason)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        near = [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.distance_between_units(actor, unit) <= 2]
        return 46.0 + 10.0 * len(near) if near else -20.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for name in ("巨盾持枪", "巨盾拔剑"):
            old = actor.get_status(name)
            if old is not None:
                actor.remove_status(old, battle)
        actor.add_status(ShieldSwordMode(), source=actor)


def _negative_stat_status(status: StatusEffect, unit: Unit) -> bool:
    """A horn cleanses attribute penalties, leaving action locks and other rules intact."""
    bases = unit.base_stats
    for stat, base in (("attack", bases.attack), ("defense", bases.defense),
                       ("speed", bases.speed), ("attack_range", bases.attack_range),
                       ("mana", bases.mana)):
        if status.modify_stat(stat, float(base)) < float(base):
            return True
    return False


class ShieldHornBuff(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("巨盾号角鼓舞", speed_delta=1,
                         description="速+1，持续本人三轮。", duration=3,
                         tick_scope="owner_turn_end")


class ShieldHornSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("shield_horn", "号角",
                         "每3本人轮一次；15×15内所有显示名含巨盾的单位清除负面属性状态并速+1三轮。",
                         cooldown_turns=3, target_mode="self")

    def beneficiaries(self, battle: Battle, actor: Unit) -> list[Unit]:
        area = set(square_around_cells(battle, battle.unit_cells(actor), 7))
        return [unit for unit in battle.all_units() if _present(unit)
                and "巨盾" in unit.name and any(cell in area for cell in battle.unit_cells(unit))]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        units = self.beneficiaries(battle, actor)
        return {"cells": positions_to_dict([cell for unit in units for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in units],
                "secondary_cells": positions_to_dict(square_around_cells(battle, battle.unit_cells(actor), 7)),
                "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.beneficiaries(battle, actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        score = -12.0
        for unit in self.beneficiaries(battle, actor):
            negative = sum(_negative_stat_status(status, unit) for status in unit.statuses)
            buff = 0 if unit.has_status("巨盾号角鼓舞") else 1
            value = negative * 42.0 + buff * 20.0
            score += value if unit.player_id == actor.player_id else -value
        return score if score > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for unit in self.beneficiaries(battle, actor):
            recipient = battle.effect_recipient(unit)
            checked = battle.validate_target(actor, recipient, action_name=self.name,
                                             is_skill=True, is_hostile=recipient.player_id != actor.player_id,
                                             ignore_shield=False, damage_target=False,
                                             tags={"skill", self.code})
            if checked.cancelled:
                continue
            for status in list(recipient.statuses):
                if _negative_stat_status(status, recipient):
                    recipient.remove_status(status, battle)
            old = recipient.get_status("巨盾号角鼓舞")
            if old is not None:
                recipient.remove_status(old, battle)
            recipient.add_status(ShieldHornBuff(), source=actor)
            battle.log_public_event(f"{recipient.name} 受到号角鼓舞：清除属性惩罚，速+1三轮。",
                                    source=actor, target=recipient)


class ShieldPardonFate(StatusEffect):
    def __init__(self, caster_player_id: int, outcome: int) -> None:
        description = ("下个对方英雄回合结束前，实际受伤即直接破坏。" if outcome == 1
                       else "下个对方英雄回合结束前不受伤害。")
        super().__init__("巨盾特赦令命运", description)
        self.caster_player_id = caster_player_id
        self.outcome = outcome

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and self.outcome == 2:
            ctx.raw_damage = 0.0
            ctx.modifier_receipts.add("shield_pardon_protected")

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and self.outcome == 1 and ctx.raw_damage > 0:
            ctx.raw_damage = max(ctx.raw_damage, float(ctx.target.current_hp))
            ctx.modifier_receipts.add("shield_pardon_lethal")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        active = battle.current_turn_unit()
        if (ended_player_id != self.caster_player_id and active is not None
                and active.player_id == ended_player_id and not battle.is_army_turn()
                and self.owner is not None):
            self.owner.remove_status(self, battle)


class ShieldPardonSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("shield_pardon", "特赦令",
                         "每3本人轮一次；范6无伤破魔；公开随机赋予受伤即毁、免伤或无效果到下个敌方英雄轮末。",
                         cooldown_turns=3, target_mode="unit")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 6

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, 6)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets or (payload and payload.get("target_unit_id")
                           and payload["target_unit_id"] not in {unit.unit_id for unit in targets}):
            return False, "特赦令没有合法目标。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        units = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in units for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in units],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        if target.has_status("巨盾特赦令命运"):
            return -1000.0
        nearby = sum(_present(unit) and battle.distance_between_units(target, unit) <= 2
                     for unit in battle.all_units() if unit.player_id != target.player_id)
        exposure = min(3, nearby)
        return (12.0 + exposure * 25.0 + target.level * 2.0
                if target.player_id != actor.player_id else
                8.0 + exposure * 23.0 + (target.max_health - target.current_hp) * 4.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return
        recipient = battle.effect_recipient(target)
        checked = battle.validate_target(actor, recipient, action_name=self.name,
                                         is_skill=True, is_hostile=recipient.player_id != actor.player_id,
                                         ignore_shield=True, damage_target=False,
                                         tags={"skill", self.code})
        if checked.cancelled:
            battle.log_public_event(checked.reason, source=actor, target=recipient)
            return
        # The choice affects future damage, while direct AI probes assess this
        # declaration before any such damage. Its skill-specific AI value above
        # owns that expectation; probing must never read the live die.
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return
        outcome = battle.roll_die(3, action_name="巨盾特赦令三选一",
                                  beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 对 {recipient.name} 的特赦令掷出 {outcome}。",
                                source=actor, target=recipient)
        old = recipient.get_status("巨盾特赦令命运")
        if old is not None:
            recipient.remove_status(old, battle)
        if outcome in (1, 2):
            recipient.add_status(ShieldPardonFate(actor.player_id, outcome), source=actor)
