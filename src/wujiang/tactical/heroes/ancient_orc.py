"""R201 古纹的兽人: three-hit fire, permanent growth and a moving exclusion zone."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext, Position,
    QueuedAction, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.black_flame_dragon import BlackFlameAreaSkill
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _fire_segment(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _present(actor):
        return
    cells = set(queued.target_cells)
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if (not _present(target) or target.player_id == actor.player_id
                or not any(cell in cells for cell in battle.unit_cells(target))):
            continue
        battle.resolve_damage(DamageContext(
            source=actor, target=target,
            attack_power=float(queued.payload.get("declared_power", actor.stat("attack"))),
            is_skill=True, action_name="螺旋弹。烽火", tags={"skill", "ancient_orc_fenghuo"},
        ))


class AncientOrcFireSkill(BlackFlameAreaSkill):
    """One declared 2x2 area, then three separately chainable hits."""

    size = 2

    def __init__(self) -> None:
        super().__init__(
            "ancient_orc_fenghuo", "螺旋弹。烽火",
            "每2本人轮一次；在当前范内选择2×2区域，连续造成三次独立技能伤害。",
            cooldown_turns=2, target_mode="cell",
        )

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in super().get_target_units_for_payload(battle, actor, payload)
                if unit.player_id != actor.player_id and _present(unit)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -10.0
        for target in targets:
            if target.magic_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            remaining_hits = max(0, 3 - target.total_shields())
            value += min(target.current_hp, damage * remaining_hits) * 100.0
        return value if value > 0 else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not cells or not targets:
            return
        power = actor.stat("attack")
        for index in range(1, 4):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"螺旋弹。烽火第{index}击",
                effect_code="ancient_orc_fire_segment", effect_resolver=_fire_segment,
                target_units=targets, target_cells=cells, include_cell_units=False,
                payload={"declared_power": power}, segment_index=index, segment_count=3,
            )


class AncientOrcGrowthStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("膨胀成长", "攻、守、速各+1；再次使用膨胀可以叠加。")
        self.stacks = 1

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.stacks if stat_name in {"attack", "defense", "speed"} else value


class AncientOrcGrowthSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(
            "ancient_orc_growth", "膨胀", "本场一次，攻守速各+1；远古怒吼期间本体击毁武将可重置。",
            max_uses_per_battle=1, target_mode="self",
        )

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)), "target_unit_ids": [actor.unit_id],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 36.0 if any(_present(enemy) for enemy in battle.enemy_units(actor.player_id)) else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        growth = actor.get_status("膨胀成长")
        if isinstance(growth, AncientOrcGrowthStatus):
            growth.stacks += 1
        else:
            actor.add_status(AncientOrcGrowthStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用膨胀，攻守速各+1。", source=actor, target=actor)


class AncientOrcRoarField(BattleFieldEffect):
    """The source body owns a live 7x7 exclusion zone and two full later turns."""

    ignores_direct_effect_immunity = True

    def __init__(self, source: Unit, created_turn: int) -> None:
        super().__init__("远古怒吼", "敌人不可进入当前本体周围7×7；回合开局已在区内者离开前禁普攻和技能。")
        self.source_unit_id = source.unit_id
        self.source_player_id = source.player_id
        self.created_turn = created_turn
        self.remaining_owner_turns = 2
        self.locked_unit_ids: set[str] = set()

    def source(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.source_unit_id)
        return unit if _present(unit) else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = self.source(battle)
        return square_around_cells(battle, battle.unit_cells(source), 3) if source is not None else []

    def inside(self, battle: Battle, unit: Unit, position: Position | None = None) -> bool:
        at = unit.position if position is None else position
        return (at is not None and any(cell in set(self.affected_cells(battle))
                                       for cell in battle.unit_cells_at(unit, at)))

    def allows_unit_position(self, battle: Battle, unit: Unit, position: Position) -> bool:
        if self.source(battle) is None or unit.player_id == self.source_player_id:
            return True
        # Existing occupants can move within the area or leave; outsiders
        # cannot enter by normal, skill, forced or placement paths.
        return self.inside(battle, unit) or not self.inside(battle, unit, position)

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if (active_unit is not None and active_unit.player_id != self.source_player_id
                and self.inside(battle, active_unit)):
            self.locked_unit_ids.add(active_unit.unit_id)

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit.unit_id in self.locked_unit_ids and not self.inside(battle, ctx.unit):
            self.locked_unit_ids.discard(ctx.unit.unit_id)

    def locked(self, battle: Battle, unit: Unit) -> bool:
        return (unit.unit_id in self.locked_unit_ids and self.source(battle) is not None
                and self.inside(battle, unit))

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        if self.locked(battle, actor):
            return False, "远古怒吼：离开禁区前不能先普攻。"
        return True, ""

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.locked(battle, actor):
            return True, "远古怒吼：离开禁区前不能先使用技能。"
        return False, ""

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)
            return
        if (source_unit_id != self.source_unit_id or destroyed_unit.is_summon
                or destroyed_unit.is_clone):
            return
        source = self.source(battle)
        if source is None:
            return
        growth = source.skill_map().get("ancient_orc_growth")
        if growth is not None:
            growth.uses_this_battle = 0
            growth.cooldown_remaining = 0
            battle.log_public_event(f"{source.name} 在远古怒吼期间击毁武将，膨胀已重置。", source=source)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = self.source(battle)
        if source is None:
            battle.remove_field_effect(self)
        elif battle.unit_belongs_to_current_turn(source) and battle.turn_number != self.created_turn:
            self.remaining_owner_turns -= 1
            if self.remaining_owner_turns <= 0:
                battle.remove_field_effect(self)


class AncientOrcRoarSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("ancient_orc_roar", "远古怒吼",
                         "每4本人轮一次，周围7×7形成持续两个完整本人轮的敌军禁入与开局封攻法区域。",
                         cooldown_turns=4, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = square_around_cells(battle, battle.unit_cells(actor), 3)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id) if _present(enemy)]
        if not enemies:
            return -1000.0
        distance = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        return 38.0 if distance <= 3 else (20.0 if distance <= 6 else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for old in list(battle.field_effects):
            if isinstance(old, AncientOrcRoarField) and old.source_unit_id == actor.unit_id:
                battle.remove_field_effect(old)
        effect = AncientOrcRoarField(actor, battle.turn_number)
        battle.add_field_effect(effect, source=actor)
        battle.log_public_event(f"{actor.name} 发动远古怒吼，敌军不可进入周围7×7。", source=actor)
