"""R295 败者的信徒。吉娜: gifts, gathering, and low-level rescue."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ashigaru import AshigaruGatherSkill
from wujiang.tactical.heroes.common import positions_to_dict


_STATS = ("attack", "defense", "speed", "attack_range", "mana")
_LABELS = {"attack": "攻", "defense": "守", "speed": "速", "attack_range": "范", "mana": "魔"}


def _low_hero(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None
                and not unit.is_summon and not unit.is_clone and unit.level <= 2)


class GinaGiftStatus(StatusEffect):
    def __init__(self, stats: tuple[str, ...], source_unit_id: str) -> None:
        super().__init__("凡人的施舍", "所选原同值能力各+1；吉娜再次对本体使用时撤销。")
        self.stats = stats
        self.source_unit_id = source_unit_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in self.stats else value

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None and "mana" in self.stats:
            self.owner.clamp_mana()

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["enhanced_stats"] = list(self.stats)
        return result


class GinaMortalGiftSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("gina_mortal_gift", "凡人的施舍",
                         "每本人轮一次；选择己方等级1或2武将的任意非空同值能力子集各+1，重复使用撤销该将的施舍。",
                         max_uses_per_turn=1, target_mode="ally")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if unit is not actor and _low_hero(unit)
                and battle.distance_between_units(actor, unit) <= actor.targeting_range()
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有等级1或2的己方武将。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {unit.unit_id for unit in targets}:
            return False, "施舍目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == payload.get("target_unit_id")]

    @staticmethod
    def options(target: Unit) -> list[tuple[str, ...]]:
        groups: dict[float, list[str]] = {}
        for stat in _STATS:
            groups.setdefault(target.stat(stat), []).append(stat)
        return [choice for same_value in groups.values() for size in range(1, len(same_value) + 1)
                for choice in combinations(same_value, size)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("施舍目标已离开合法范围。")
        target = targets[0]
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=False, damage_target=False,
                                         tags={"skill", self.code})
        if checked.cancelled or checked.target.skill_non_damage_effects_blocked():
            return
        target = checked.target
        prior = next((status for status in target.statuses if isinstance(status, GinaGiftStatus)
                      and status.source_unit_id == actor.unit_id), None)
        if prior is not None:
            target.remove_status(prior, battle)
            battle.log_public_event(f"{actor.name} 撤销了对{target.name}的凡人施舍。",
                                    source=actor, target=target)
            return
        options = self.options(target)
        encoded = [",".join(choice) for choice in options]
        labels = {",".join(choice): "、".join(_LABELS[stat] for stat in choice) + "各+1"
                  for choice in options}
        selected = battle.optional_position_choice(
            actor, encoded, action_name=f"凡人的施舍：选择{target.name}的同值能力",
            kind="required_option_selection",
            choice_context={"gina_gift_target": target.unit_id,
                            "gina_gift_actor": actor.unit_id, "option_labels": labels})
        if selected not in labels:
            return
        stats = tuple(selected.split(","))
        target.add_status(GinaGiftStatus(stats, actor.unit_id), source=actor)
        if "mana" in stats:
            target.gain_mana(1)
        battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 施舍{target.name}：{labels[selected]}。",
                                source=actor, target=target)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "required_option_selection"
                or context.get("gina_gift_actor") != actor.unit_id):
            return None
        target = battle.units.get(str(context.get("gina_gift_target") or ""))
        stats = tuple(choice.split(","))
        if target is None or stats not in self.options(target):
            return -1000.0
        weights = {"attack": 9, "defense": 8 if target.current_hp <= target.max_health / 2 else 5,
                   "speed": 6, "attack_range": 5, "mana": 4 if target.current_mana < target.max_mana() else 1}
        return float(sum(weights[stat] for stat in stats))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        if target.magic_immunity or target.skill_non_damage_effects_blocked():
            return -30.0
        if any(isinstance(status, GinaGiftStatus) and status.source_unit_id == actor.unit_id
               for status in target.statuses):
            return -24.0
        prompt = {"kind": "required_option_selection",
                  "choice_context": {"gina_gift_actor": actor.unit_id,
                                     "gina_gift_target": target.unit_id}}
        values = [self.ai_optional_choice_score(battle, actor, prompt, ",".join(option)) or 0.0
                  for option in self.options(target)]
        return 18.0 + max(values, default=0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class GinaMassesSkill(AshigaruGatherSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "gina_masses"
        self.name = "人海战术"
        self.description = "花1魔、每本人轮一次；逐名将场上任意等级1或2的武将瞬移到本人周围。"
        self.mana_cost = 1.0
        self.max_uses_per_turn = 1

    def candidates(self, battle: Battle, actor: Unit) -> list[tuple[Unit, list[Position]]]:
        if not actor.alive or actor.position is None:
            return []
        surrounding = {cell for body in battle.unit_cells(actor) for cell in battle.neighbors(body)}
        result = []
        for unit in battle.all_units():
            if unit is actor or not _low_hero(unit):
                continue
            cells = sorted((cell for cell in surrounding
                            if cell != unit.position and battle.can_place_unit(unit, cell, mover=unit)),
                           key=lambda cell: (cell.y, cell.x))
            if cells:
                result.append((unit, cells))
        return result

    def _value(self, battle: Battle, actor: Unit, unit: Unit, cell: Position) -> float:
        if unit.player_id != actor.player_id:
            return -100.0
        before = battle.distance_between_units(actor, unit)
        return 20.0 + max(0, before - 1) * 8.0 + (8.0 if before > 4 else 0.0)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        beneficial = super().ai_payload_candidates(battle, actor, action)
        if beneficial:
            return beneficial
        # The skill remains legal when only enemy low-level heroes can be moved.
        # Keep one candidate so the shared AI can score and reject it normally.
        for unit, cells in self.candidates(battle, actor):
            if cells:
                return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                         "placements": [{"id": unit.unit_id, "x": cells[0].x, "y": cells[0].y}]}]
        return []


class GinaRescueField(BattleFieldEffect):
    def __init__(self, owner_id: str) -> None:
        super().__init__("吉娜救援", "场上等级1或2的武将将被破坏时移至吉娜周围并恢复满血魔。")
        self.owner_id = owner_id

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = battle.units.get(self.owner_id)
        target = ctx.target
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or owner.innate_traits_suppressed() or not _low_hero(target)
                or ctx.raw_damage < target.current_hp):
            return
        candidates = {cell for body in battle.unit_cells(owner) for cell in battle.neighbors(body)}
        legal = sorted((cell for cell in candidates
                        if battle.can_place_unit(target, cell, mover=target)),
                       key=lambda cell: (cell.distance_to(target.position), cell.y, cell.x))
        if not legal:
            return
        destination = legal[0]
        try:
            battle.move_unit(target, destination, via_skill=True, forced=True,
                             allow_anywhere=True, tags={"gina_rescue", "movement"})
        except ActionError:
            return
        ctx.raw_damage = 0.0
        target.current_hp = target.max_health
        target.current_mana = target.max_mana()
        ctx.modifier_receipts.add("gina_rescue")
        battle.log_public_event(f"{owner.name} 将濒死的{target.name}救到身旁并恢复满状态。",
                                source=owner, target=target)


class GinaRescueTrait(Trait):
    def __init__(self) -> None:
        super().__init__("败者救援", "场上等级1或2的武将受到致命伤时，拉到本人身旁并恢复满状态。")
        self.field: GinaRescueField | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = GinaRescueField(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)

    def on_restored_by_apocalypse(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None


class GinaDefenseTrait(Trait):
    def __init__(self) -> None:
        super().__init__("低阶守护", "周围9×9内每名等级1或2武将令本人守+1。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        if stat_name != "defense" or owner is None or owner.position is None:
            return value
        battle_ref = getattr(owner, "_battle_ref", None)
        battle = battle_ref() if battle_ref is not None else None
        if battle is None:
            return value
        return value + sum(1 for unit in battle.all_units()
                           if unit is not owner and _low_hero(unit)
                           and battle.distance_between_units(owner, unit) <= 4)
