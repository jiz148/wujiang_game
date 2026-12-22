"""R073 Xilai's mana-point economy, summoned dragon, and action renewal."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, Skill, Stats,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit) -> bool:
    return unit.alive and unit.position is not None and not unit.banished


class XilaiPointHarvest(Trait):
    def __init__(self) -> None:
        super().__init__("受伤积点", "每次实际受到生命伤害，魔力点+1。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.actual_damage > 0:
            gained = ctx.target.gain_mana_points(1)
            if gained:
                battle.log_public_event(f"{ctx.target.name} 受伤后魔力点+{gained:g}。", target=ctx.target)


class XilaiDamageSkillRenewal(Trait):
    """A committed damaging declaration restores ordinary actions, not skill uses."""

    def __init__(self) -> None:
        super().__init__("伤技续行", "每次正式使用带伤主动技能后，重置普通移动与普攻次数。")

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        owner = self.owner
        if owner is None or action_type != "skill":
            return
        skill = owner.get_skill(str(payload.get("skill_code") or ""))
        if skill is None or skill.timing != "active":
            return
        damaging = skill.directly_damages_on_use()
        if damaging is not True and skill.code not in {"dragon_breath", "great_strength"}:
            return
        owner.move_used = False
        owner.moved_this_turn = False
        owner.normal_move_steps_used = 0
        owner.normal_move_actions_used = 0
        owner.attacks_used = 0
        battle.log_public_event(f"{owner.name} 使用伤害主动技能后重置普通移动与普攻次数。", source=owner)


class XilaiSlowNextTurn(StatusEffect):
    def __init__(self) -> None:
        super().__init__("双腔龙减速", "受体下一个本人进攻回合速-1。")
        self.active_next_turn = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.active_next_turn = True

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 1) if self.active_next_turn and stat_name == "speed" else value

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.active_next_turn and self.owner is not None:
            self.owner.remove_status(self, battle)


class XilaiDragonSlowTrait(Trait):
    def __init__(self) -> None:
        super().__init__("双腔减速", "该龙实际造成生命伤后，受体下个本人回合速-1。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is not self.owner or ctx.actual_damage <= 0 or not _present(ctx.target):
            return
        if not ctx.target.has_status("双腔龙减速"):
            ctx.target.add_status(XilaiSlowNextTurn(), source=self.owner)
        battle.log_public_event(f"{ctx.target.name} 被双腔龙伤到，下个本人回合速-1。",
                                source=self.owner, target=ctx.target)


class XilaiTwinDragon(AbstractHero):
    hero_code = "xilai_twin_dragon"
    hero_name = "双腔龙"
    role = "召唤物"
    attribute = "钢"
    race = "飞龙"
    level = 1
    base_stats = Stats(attack=2, defense=3, speed=3, attack_range=3, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "造成生命伤后，受体下个本人回合速-1。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [XilaiDragonSlowTrait()]


class XilaiDivineQiSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("divine_qi", "神气", "每本人轮免费一次；魔力点+1。",
                         max_uses_per_turn=1, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        gained = actor.gain_mana_points(1)
        battle.log_public_event(f"{actor.name} 神气积累魔力点+{gained:g}。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 35.0 if actor.mana_points < 2 else 18.0 if actor.mana_points < 5 else 7.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class XilaiKingsWaySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("kings_way", "王道", "本场一次；免费获得8魔力点。",
                         max_uses_per_battle=1, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        gained = actor.gain_mana_points(8)
        battle.log_public_event(f"{actor.name} 发动王道，魔力点+{gained:g}。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 105.0 if actor.mana_points <= 1 else 55.0 if actor.mana_points <= 3 else 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class XilaiTwinDragonSkill(ManaPointCostSkill):
    public_summon_type = XilaiTwinDragon
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("twin_chamber_dragon", "双腔龙",
                         "费1魔力点；在本人范内合法空格召唤攻2守3速3范3的双腔龙。",
                         mana_point_cost=1, target_mode="cell")

    def cell_is_legal(self, battle: Battle, actor: Unit, cell: Position) -> bool:
        return (actor.position is not None
                and 0 <= cell.x < battle.width and 0 <= cell.y < battle.height
                and battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                and battle.can_place_unit(XilaiTwinDragon(actor.player_id), cell))

    def available_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if self.cell_is_legal(battle, actor, Position(x, y))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.available_cells(battle, actor)
        if not cells:
            return False, "范内没有双腔龙合法落格。"
        if payload is not None and payload.get("x") is not None and payload_position(payload) not in cells:
            return False, "请选择范内合法落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.available_cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        cell = payload_position(payload)
        return [cell] if cell is not None else []

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell is None or not self.cell_is_legal(battle, actor, cell):
            battle.log_public_event(f"{actor.name} 的双腔龙落格已不可用。", source=actor)
            return
        dragon = XilaiTwinDragon(actor.player_id)
        battle.summon_unit(dragon, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 在 ({cell.x},{cell.y}) 召唤双腔龙。",
                                source=actor, target=dragon)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = self.available_cells(battle, actor)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y}
                for cell in sorted(cells, key=lambda c: self.ai_payload_value(
                    battle, actor, {"x": c.x, "y": c.y}), reverse=True)[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cell = payload_position(payload)
        if cell is None or not self.cell_is_legal(battle, actor, cell):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        distance = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=6)
        threats = sum(battle.unit_distance_to_cell(unit, cell) <= unit.targeting_range()
                      for unit in enemies)
        return 60.0 + max(0, 4 - distance) * 8.0 - threats * 10.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class XilaiAngerStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("西莱愤怒", "攻守速范和魔上限各+1，发动时当前魔+1；持续2本人轮。",
                         duration=2, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense", "speed", "attack_range", "mana"} else value

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.clamp_mana()


class XilaiAngerSkill(ManaPointCostSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("anger", "愤怒", "费2魔力点；全能力+1且当前魔+1，持续2本人轮，不叠加。",
                         mana_point_cost=2, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or not actor.has_status("西莱愤怒") else (False, "愤怒不能叠加。")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(XilaiAngerStatus(), source=actor)
        gained = actor.gain_mana(1)
        battle.log_public_event(f"{actor.name} 愤怒，全能力+1，当前魔+{gained:g}。", source=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        threats = sum(_present(unit) and battle.distance_between_units(actor, unit) <= 4
                      for unit in battle.enemy_units(actor.player_id))
        return 38.0 + threats * 18.0 - (20.0 if actor.mana_points <= 2 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class XilaiGreatStrengthSkill(ManaPointCostSkill):
    ai_payload_value_owned = True
    ai_always_hostile_effect = True

    def __init__(self) -> None:
        super().__init__("great_strength", "怪力", "费2魔力点；周围5×5双方其他单位受当前攻技能伤，之后本人回血1/2。",
                         mana_point_cost=2, target_mode="self")

    def directly_damages_on_use(self) -> bool:
        return True

    def area(self, battle: Battle, actor: Unit) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), radius=2)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.area(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.area(battle, actor))
                if unit is not actor]

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        # The shared impact table does not know this hero-specific damage code.
        # Use the actual area and attack/defense rule before offering it to AI.
        cells = self.area(battle, actor)
        return any(
            target.player_id != actor.player_id and not target.magic_immunity
            and battle.damage_rule.calculate_damage(
                actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1),
                target.stat("defense")) > 0
            for target in self.get_target_units_for_payload(battle, actor, payload)
        )

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.get_target_units_for_payload(battle, actor, {})
        return {"cells": positions_to_dict(self.area(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = battle.payload_positions(payload, "declared_strength_cells") or self.area(battle, actor)
        ids = payload.get("declared_strength_target_ids")
        targets = ([battle.units[unit_id] for unit_id in ids if unit_id in battle.units]
                   if isinstance(ids, list) else self.get_target_units_for_payload(battle, actor, payload))
        for target in targets:
            if not _present(target) or target is actor:
                continue
            hits = battle.unit_hit_count_for_cells(target, cells)
            if hits:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=actor.stat("attack"),
                    is_skill=True, action_name=self.name,
                    area_cell_hits=hits,
                    tags={"skill", self.code}))
        if actor.alive:
            battle.heal(HealContext(source=actor, target=actor, amount=0.5,
                                    action_name=self.name, tags={"skill"}))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_strength_cells": positions_to_dict(self.area(battle, actor)),
                "declared_strength_target_ids": [unit.unit_id for unit in self.get_target_units_for_payload(
                    battle, actor, payload)]}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        score = min(0.5, actor.max_health - actor.current_hp) * 75.0 - 20.0
        cells = self.area(battle, actor)
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.magic_immunity:
                continue
            power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            loss = min(target.current_hp, battle.damage_rule.calculate_damage(power, target.stat("defense")))
            score += loss * (125.0 if target.player_id != actor.player_id else -175.0)
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
