"""R315 giant-shield Zero battlefield rules; shared family skills stay shared."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import pattern_signature, positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.next_five_effects import (
    apply_piercing_status_effect, remote_rectangle_patterns,
)
from wujiang.tactical.heroes.special_force_energy import energy_of, spend_energy
from wujiang.tactical.prediction import direct_scoring


class ShieldZeroEnergyField(BattleFieldEffect):
    """Protect the owner's current 5×5 neighborhood for the next global turn."""

    def __init__(self, source_id: str) -> None:
        super().__init__("能源盾领域", "下一通用回合动态保护本体及周围5×5友军。")
        self.source_id = source_id
        self.active = False
        self.single_skill_outcomes: dict[tuple[str, str], bool] = {}

    def source(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.source_id)
        return unit if unit is not None and unit.alive and not unit.banished and unit.position is not None else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = self.source(battle)
        if source is None:
            return []
        cells = {Position(body.x + dx, body.y + dy)
                 for body in battle.unit_cells(source)
                 for dx in range(-2, 3) for dy in range(-2, 3)}
        return sorted((cell for cell in cells if battle.in_bounds(cell)),
                      key=lambda cell: (cell.x, cell.y))

    def protects(self, battle: Battle, target: Unit) -> bool:
        source = self.source(battle)
        return bool(self.active and source is not None
                    and target.player_id == source.player_id and target.alive
                    and target.position is not None
                    and any(cell in self.affected_cells(battle)
                            for cell in battle.unit_cells(target)))

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if self.source(battle) is None:
            battle.remove_field_effect(self)
        else:
            self.active = True

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if self.active or self.source(battle) is None:
            battle.remove_field_effect(self)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._single_target_blocked(battle, ctx.target, ctx.actor):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 的能源盾无效化了单体指向技能。"

    @staticmethod
    def _enemy_single_target_skill(battle: Battle, target: Unit, source: Unit | None) -> bool:
        queued = battle.resolving_action
        if (source is None or source.player_id == target.player_id or queued is None
                or queued.action_type != "skill" or len(queued.target_unit_ids) != 1
                or queued.payload.get("target_unit_id") != target.unit_id):
            return False
        skill = source.skill_map().get(str(queued.payload.get("skill_code") or ""))
        return skill is not None and skill.target_mode in {"unit", "enemy", "ally"}

    def _single_target_blocked(self, battle: Battle, target: Unit,
                               source: Unit | None) -> bool:
        if not self._enemy_single_target_skill(battle, target, source) or not self.protects(battle, target):
            return False
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return False
        queued = battle.resolving_action
        key = (str(queued.payload.get("declaration_id") or ""), target.unit_id)
        if key not in self.single_skill_outcomes:
            self.single_skill_outcomes[key] = battle.roll_chance(
                1 / 3, action_name="能源盾单体技能无效判定",
                beneficiary_player_id=target.player_id,
            )
        return self.single_skill_outcomes[key]

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._single_target_blocked(battle, ctx.target, ctx.source):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 的能源盾无效化了单体指向技能。"

    def on_after_damage_modifiers(self, battle: Battle, ctx: DamageContext) -> None:
        if self.protects(battle, ctx.target):
            ctx.adjust_damage_power(-1)

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if not ctx.raw_damage or not self.protects(battle, ctx.target):
            return
        # Live single-target cancellation already rolled at declaration. A probe
        # skips that roll, so only the surviving two thirds reach the damage coin.
        survival = 0.5
        if ((direct_scoring() or getattr(battle, "_ai_probe_active", False))
                and self._enemy_single_target_skill(battle, ctx.target, ctx.source)):
            survival *= 2 / 3
        ctx.complete_block_chance = 1 - (1 - ctx.complete_block_chance) * survival
        ctx.complete_block_label = "能源盾伤害无效判定"


class ShieldZeroEnergyShield(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("zero_energy_shield", "能源盾",
                         "消耗1新能源；下一通用回合动态保护本体及周围5×5友军：伤害减1且1/2几率无效，敌方单体指向技能另有1/3几率无效。",
                         target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((True, "") if energy_of(actor) >= 1 else
                (False, "能源盾需要1个新能源计数点。"))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        field = ShieldZeroEnergyField(actor.unit_id)
        cells = field.affected_cells(battle)
        allies = [unit for unit in battle.effect_units_at_cells(cells)
                  if unit.player_id == actor.player_id]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in allies],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if energy_of(actor) < 1:
            return -1000.0
        cells = ShieldZeroEnergyField(actor.unit_id).affected_cells(battle)
        allies = [unit for unit in battle.effect_units_at_cells(cells)
                  if unit.player_id == actor.player_id]
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        threatened = [ally for ally in allies if any(
            battle.distance_between_units(enemy, ally)
            <= enemy.normal_move_distance() + enemy.targeting_range()
            for enemy in enemies)]
        if not threatened:
            return -20.0
        # The shield costs a charge. Healthy allies should let Zero accumulate
        # counters for its wave/charge; danger to a wounded ally changes that.
        vulnerability = max(1.0 - ally.current_hp / max(1.0, ally.max_health)
                            for ally in threatened)
        return 12.0 + 64.0 * vulnerability

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not spend_energy(actor, 1):
            raise ActionError("能源盾没有足够新能源。")
        for field in list(battle.field_effects):
            if isinstance(field, ShieldZeroEnergyField) and field.source_id == actor.unit_id:
                battle.remove_field_effect(field)
        battle.add_field_effect(ShieldZeroEnergyField(actor.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 布下能源盾，下一个通用回合保护当前5×5内友军。",
                                source=actor)


class ShieldZeroEnergyWave(DeclaredAreaSkillMixin, Skill):
    """Spend two counters on one fully declared straight four-cell area."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("zero_energy_wave", "能源波",
                         "消耗2个新能源计数点；在当前范内选起格，沿直线攻击完整4格，按本将当前攻造成技能伤。",
                         target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        patterns: dict[tuple[tuple[int, int], ...], list[Position]] = {}
        for origin in battle.cells_within_distance(actor, actor.targeting_range()):
            for dx, dy in ((-1, -1), (-1, 0), (-1, 1), (0, -1),
                           (0, 1), (1, -1), (1, 0), (1, 1)):
                cells = [Position(origin.x + dx * step, origin.y + dy * step)
                         for step in range(4)]
                if all(battle.in_bounds(cell) for cell in cells):
                    patterns[pattern_signature(cells)] = cells
        return list(patterns.values())

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if energy_of(actor) < 2:
            return False, "能源波需要2个新能源计数点。"
        if not self.patterns(battle, actor):
            return False, "没有合法的四格直线攻击面积。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择当前范内起始的完整四格直线。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = [{"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(cells)}
                      for cells in self.patterns(battle, actor)]
        return sorted(candidates, key=lambda row: self.ai_payload_value(battle, actor, row),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if energy_of(actor) < 2:
            return -1000.0
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -22.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity:
                continue
            power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                power, target.stat("defense")))
            impact = damage * 100.0 + (15.0 if target.total_shields() else 0.0)
            value += impact if target.player_id != actor.player_id else -impact * 1.5
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def directly_damages_on_use(self) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        if not spend_energy(actor, 2):
            raise ActionError("能源波没有足够新能源。")
        for target in list(battle.effect_units_at_cells(cells)):
            if target.alive and target.position is not None:
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=actor.stat("attack"),
                    is_skill=True, action_name=self.name,
                    area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                    tags={"skill", self.code},
                ))


class ShieldZeroUltimateResetTrait(Trait):
    """Reset every used ultimate only for a true enemy hero destroyed in 5×5."""

    def __init__(self) -> None:
        super().__init__("巨盾零式震荡重置", "本人身体周围5×5有敌方武将被破坏时重置已用大招。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or destroyed_unit.player_id == owner.player_id
                or destroyed_unit.is_summon or destroyed_unit.is_clone):
            return
        body = battle.unit_cells(owner)
        if not any(max(abs(dead.x - cell.x), abs(dead.y - cell.y)) <= 2
                   for dead in destroyed_unit.last_destroyed_cells for cell in body):
            return
        reset = []
        for skill in owner.skills:
            if skill.is_ultimate and (skill.uses_this_battle or skill.cooldown_remaining):
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        if reset:
            battle.log_public_event(f"{owner.name} 附近敌将被破坏，重置大招：{'、'.join(reset)}。",
                                    source=owner, target=destroyed_unit)


class ShieldZeroShockStatus(StatusEffect):
    prevents_movement = True
    negative_effect = True

    def __init__(self) -> None:
        super().__init__("电磁震荡禁用", "两本人轮不能移动或使用主动技能。",
                         duration=2, tick_scope="owner_turn_end")

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.timing == "active":
            return True, "电磁震荡期间不能使用主动技能。"
        return False, ""


class ShieldZeroElectromagneticShock(DeclaredAreaSkillMixin, Skill):
    """One ultimate declaration with individually defended piercing recipients."""

    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("zero_em_shock", "电磁震荡",
                         "大招：当前范内选完整2×2；破魔，没有伤害；命中者自己的两个回合内无法移动或使用主动技能。",
                         max_uses_per_battle=1, target_mode="cell")

    def directly_damages_on_use(self) -> bool:
        return False

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(battle, actor, 2, 2)
                if len(cells) == 4]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可选择的完整2×2震荡区域。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择当前范内完整2×2区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id,
                     "skill_code": self.code, "cells": positions_to_dict(cells)}
                    for cells in self.patterns(battle, actor)]
        return sorted(payloads, key=lambda row: self.ai_payload_value(battle, actor, row),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -45.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity and not self.ignores_magic_immunity_for_payload(battle, actor, payload):
                continue
            benefit = 55.0 + target.stat("speed") * 8.0 + (15.0 if target.total_shields() else 0.0)
            value += benefit if target.player_id != actor.player_id else -benefit * 1.8
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in list(battle.effect_units_at_cells(cells)):
            if target.alive and target.position is not None:
                apply_piercing_status_effect(
                    battle, actor, target, action_name=self.name,
                    status=ShieldZeroShockStatus(), is_skill=True,
                    tags={"skill", "piercing", self.code},
                    ignore_magic_immunity=self.ignores_magic_immunity_for_payload(
                        battle, actor, payload),
                )
