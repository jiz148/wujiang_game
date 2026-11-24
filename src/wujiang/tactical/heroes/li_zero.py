"""R087 李〇: escalating fixed strikes, cumulative growth, and chosen mortality."""

from __future__ import annotations

from math import floor
from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import (
    FlyingTrait, StatModifierStatus, payload_target_unit, positions_to_dict,
)


def _in_play(unit: Unit) -> bool:
    return unit.alive and unit.position is not None and not unit.banished


class LiZeroFlightTrait(FlyingTrait):
    _suppressing_name = "肌肉.介明.张"

    def __init__(self) -> None:
        super().__init__()
        self.description = "飞行；场上有肌肉.介明.张时，原生飞行暂时无效。"

    def refresh(self, battle: Battle) -> None:
        if self.owner is None:
            return
        suppressing = any(unit.name == self._suppressing_name and _in_play(unit)
                          for unit in battle.all_units())
        self.refresh_flight_state(self.owner, suppressing=suppressing)

    def on_enter_battle(self, battle: Battle) -> None:
        self.refresh(battle)

    def on_unit_entered(self, battle: Battle, unit: Unit) -> None:
        if unit.name == self._suppressing_name:
            self.refresh(battle)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit.name == self._suppressing_name:
            self.refresh(battle)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        self.refresh(battle)


class LiZeroPotionTrait(Trait):
    def __init__(self) -> None:
        super().__init__("哥布林的秘药", "首次进场获得2个独立魔力点；不改变当前魔或魔上限。")
        self.claimed = False

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.claimed:
            return
        self.claimed = True
        gained = self.owner.gain_mana_points(2)
        if gained:
            battle.log_public_event(f"{self.owner.name} 的秘药给予 {gained:g} 个魔力点。",
                                    source=self.owner, target=self.owner)


class LiZeroFixedStrike(Skill):
    ai_payload_value_owned = True

    def __init__(self, code: str, name: str, *, cannot_evade: bool = False,
                 ignore_magic_immunity: bool = False) -> None:
        self._cannot_evade = cannot_evade
        self._ignore_magic_immunity = ignore_magic_immunity
        details = "固定1伤、破魔"
        if cannot_evade:
            details += "、不可回避"
        if ignore_magic_immunity:
            details += "、无视魔免"
        super().__init__(code, name, f"本场一次；范内一名敌方单位；{details}。",
                         target_mode="enemy", max_uses_per_battle=1)

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return self._cannot_evade

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return self._ignore_magic_immunity

    def ai_raw_damage_for_impact(self, target: Unit) -> tuple[float, bool]:
        return 1.0, True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = [unit for unit in battle.enemy_units(actor.player_id)
                   if _in_play(unit) and battle.unit_target_in_range_and_line(
                       actor, unit, actor.targeting_range())]
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit_id} for unit_id in self.preview(
                     battle, actor)["target_unit_ids"]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return bool(target is not None and target.player_id != actor.player_id
                    and _in_play(target) and (self._ignore_magic_immunity
                                              or not target.magic_immunity))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target is None or not self.ai_effective_enemy_impact(battle, actor, payload):
            return -1000.0
        if not battle.unit_target_in_range_and_line(actor, target, actor.targeting_range()):
            return -1000.0
        threat = 50.0 if target.current_hp <= 1 else 0.0
        evasion = any(skill.code == "evasion" for skill in target.skills)
        if evasion and not self._cannot_evade:
            return -15.0
        return 110.0 + threat - (18.0 if self._cannot_evade else 0.0) - (
            25.0 if self._ignore_magic_immunity and not target.magic_immunity else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target.player_id == actor.player_id:
            return
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True, is_hostile=True,
            ignore_shield=True, ignore_magic_immunity=self._ignore_magic_immunity,
            cannot_evade=self._cannot_evade, damage_target=True,
            record_effect_on_validation=False,
        )
        if checked.cancelled:
            return
        battle.resolve_damage(DamageContext(
            source=actor, target=checked.target, attack_power=0, raw_damage=1,
            is_skill=True, action_name=self.name, ignore_shield=True,
            ignore_magic_immunity=self._ignore_magic_immunity,
            cannot_evade=self._cannot_evade, tags={"skill", self.code},
        ))


class FriendshipStrike(LiZeroFixedStrike):
    def __init__(self) -> None:
        super().__init__("friendship_strike", "友情一击")


class LoveStrike(LiZeroFixedStrike):
    def __init__(self) -> None:
        super().__init__("love_strike", "爱情一击", cannot_evade=True)


class BondStrike(LiZeroFixedStrike):
    def __init__(self) -> None:
        super().__init__("bond_strike", "基情一击", cannot_evade=True,
                         ignore_magic_immunity=True)


class Yuan4GrowthStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("YUAN4成长", "每层给攻、守、速、范、魔各+0.5，计算结果向下取整。")
        self.stacks = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name in {"attack", "defense", "speed", "attack_range", "mana"}:
            return value + self.stacks * 0.5
        return value

    def finalize_stat(self, stat_name: str, value: float) -> float:
        if stat_name in {"attack", "defense", "speed", "attack_range", "mana"}:
            return float(floor(value))
        return value

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["stacks"] = self.stacks
        return data


class Yuan4Skill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("yuan4", "YUAN4~~~", "每本人轮一次；双方场上显示名为李〇的单位五项能力各累积+0.5，最终向下取整。",
                         target_mode="self", max_uses_per_turn=1)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = [unit for unit in battle.all_units() if _in_play(unit) and unit.name == "李〇"]
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        score = 0.0
        for target in battle.all_units():
            if not _in_play(target) or target.name != "李〇":
                continue
            status = target.get_status("YUAN4成长")
            next_pair = status is not None and status.stacks % 2 == 1
            value = 92.0 if next_pair else 32.0
            score += value if target.player_id == actor.player_id else -value
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in list(battle.all_units()):
            if not _in_play(target) or target.name != "李〇":
                continue
            status = target.get_status("YUAN4成长")
            if status is None:
                status = Yuan4GrowthStatus()
                target.add_status(status, source=actor)
            status.stacks += 1
            battle.log_public_event(f"{target.name} 受到YUAN4成长，现有{status.stacks}层。",
                                    source=actor, target=target)


class TalkShowSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("talkshow", "TALKSHOW", "本场一次；交换本人当前攻与守。",
                         target_mode="self", max_uses_per_battle=1)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        attack, defense = actor.stat("attack"), actor.stat("defense")
        return 70.0 * (defense - attack) if actor.attacks_used < actor.attack_actions_per_turn() else -50.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        attack, defense = actor.stat("attack"), actor.stat("defense")
        actor.add_status(StatModifierStatus(
            "TALKSHOW", attack_delta=defense - attack,
            defense_delta=attack - defense, description="本场攻守交换。"), source=actor)
        battle.log_public_event(f"{actor.name} 使用TALKSHOW，当前攻守交换。", source=actor)


class HiphopGestureSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hiphop_gesture", "嘻哈手势", "本场一次；使用后本人可以被破坏。",
                         target_mode="self", max_uses_per_battle=1)

    def limit_hp_loss(self, amount: float) -> float:
        owner = self.owner
        if owner is None or self.uses_this_battle > 0:
            return amount
        return min(amount, max(0.0, owner.current_hp - 0.0001))

    def on_owner_destruction_pending(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or self.uses_this_battle > 0 or owner.alive:
            return
        owner.current_hp = max(owner.current_hp, 0.0001)
        owner.alive = True
        battle.log_public_event(f"{owner.name} 尚未使用嘻哈手势，不能被破坏。",
                                source=owner, target=owner)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.log_public_event(f"{actor.name} 使用嘻哈手势，今后可以被破坏。", source=actor)
