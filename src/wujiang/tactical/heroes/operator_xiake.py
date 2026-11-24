"""R072 操作手。侠客: nonlethal capture and irreversible close pursuit."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import PierceSkill, StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.foundation import BasicAttackPierceTrait
from wujiang.tactical.prediction import direct_scoring


def _visible_enemies(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.enemy_units(actor.player_id)
            if unit.alive and not unit.banished and unit.position is not None
            and battle.unit_can_be_selected(unit, actor=actor)[0]]


def _nearest_enemies(battle: Battle, actor: Unit) -> list[Unit]:
    enemies = _visible_enemies(battle, actor)
    distance = min((battle.distance_between_units(actor, unit) for unit in enemies), default=None)
    return [unit for unit in enemies if battle.distance_between_units(actor, unit) == distance]


class CapturedByXiake(StatusEffect):
    """The captured unit keeps its original turn slot and dies after five own turns."""

    def __init__(self, caster: Unit, target: Unit) -> None:
        super().__init__("侠客俘获", "魔归零、守+3，改由侠客一方操控；第五个本人回合结束时破坏。",
                         duration=5, tick_scope="owner_turn_end")
        self.caster_id = caster.unit_id
        self.original_control = (
            target.player_id, getattr(target, "controller_hero_id", None),
            getattr(target, "owner_seat_id", None),
            getattr(target, "preserved_turn_slot_id", None),
        )
        self.granted_control = (caster.player_id, caster.unit_id)

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 3 if stat_name == "defense" else value

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or not owner.alive:
            return
        if self.duration is not None and self.duration <= 0:
            owner.current_hp = 0.0
            owner.alive = False
            owner._destroying_source_unit_id = self.caster_id
            battle.log_public_event(f"{owner.name} 的侠客俘获期限结束，被破坏。", target=owner)
            battle.cleanup_dead_units()
            return
        if (owner.player_id, getattr(owner, "controller_hero_id", None)) == self.granted_control:
            (owner.player_id, owner.controller_hero_id,
             owner.owner_seat_id, owner.preserved_turn_slot_id) = self.original_control
            battle.log_public_event(f"{owner.name} 提前脱离侠客俘获，归还原控制方。", target=owner)


class XiakeCapture(Trait):
    def __init__(self) -> None:
        super().__init__("侠客俘获", "自身造成至少1/8实际生命伤且未击毁敌军时，令其魔归零、守+3并改控五本人轮；不影响被骑乘者和李〇。")

    @staticmethod
    def eligible(battle: Battle, actor: Unit, target: Unit) -> bool:
        return (target.player_id != actor.player_id and target.alive and not target.banished
                and target.position is not None and target.current_hp > 0
                and target.hero_code != "excel_r087" and target.name != "李〇"
                and not battle.riders_for(target))

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        actor, target = self.owner, ctx.target
        if (actor is None or ctx.source is not actor or ctx.actual_damage < 0.125
                or direct_scoring() or not self.eligible(battle, actor, target)):
            return
        old = target.get_status("侠客俘获")
        if old is not None:
            target.remove_status(old, battle)
        status = CapturedByXiake(actor, target)
        target.add_status(status, source=actor)
        target.current_mana = 0.0
        battle.transfer_unit_control(target, actor)
        battle.log_public_event(f"{actor.name} 俘获 {target.name}：魔归零、守+3，五本人轮后破坏。",
                                source=actor, target=target)


class XiakeStationaryPierce(BasicAttackPierceTrait):
    def __init__(self) -> None:
        super().__init__()
        self.name = "静止破魔"
        self.description = "本轮尚未位移时，普通攻击破魔。"

    def _is_owner_basic_attack(self, ctx: Any) -> bool:
        return (super()._is_owner_basic_attack(ctx)
                and self.owner is not None and not self.owner.moved_this_turn)

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return ({"ignore_shield": True}
                if actor is self.owner and not actor.moved_this_turn else {})


class ElectronicRippleForm(StatModifierStatus):
    """A permanent, source-owned replacement for Xiake's innate traits."""

    suppresses_innate_traits = True

    def __init__(self) -> None:
        super().__init__("电子波纹形态", attack_delta=2, defense_delta=2,
                         speed_delta=2, description="永久：攻守速+2、范固定1、魔免；原生特性失效，只能以最近敌军为敌方攻技受体。")

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return 1.0 if stat_name == "attack_range" else value

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner

    def can_attack_target(self, battle: Battle, actor: Unit,
                          target: Unit) -> tuple[bool, str]:
        if actor is not self.owner or target.player_id == actor.player_id:
            return True, ""
        return ((True, "") if target in _nearest_enemies(battle, actor)
                else (False, "电子波纹形态只能攻击最近的可见敌军。"))

    def ai_requires_skill_candidate_legality(self, battle: Battle, actor: Unit,
                                             skill: Skill) -> bool:
        return actor is self.owner and skill.code == "pierce"

    def _allowed_enemy_skill_targets(self, battle: Battle, actor: Unit,
                                     skill: Skill, payload: dict[str, Any]) -> bool:
        try:
            targets = list(skill.get_target_units_for_payload(battle, actor, payload))
        except (ActionError, KeyError, TypeError, ValueError):
            return False
        enemy_targets = [unit for unit in targets if unit.player_id != actor.player_id]
        nearest = _nearest_enemies(battle, actor)
        return bool(enemy_targets and nearest and all(unit in nearest for unit in enemy_targets))

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if actor is not self.owner or skill.code != "pierce" or not payload:
            return False, ""
        if not self._allowed_enemy_skill_targets(battle, actor, skill, payload):
            return True, "电子波纹形态的穿刺只能命中最近的可见敌军。"
        return False, ""

    def modify_skill_action_entry(self, battle: Battle, actor: Unit,
                                  skill: Skill, entry: dict[str, Any]) -> None:
        if actor is not self.owner or skill.code != "pierce":
            return
        preview = entry.get("preview") or {}
        selection = preview.get("selection") or {}
        patterns = selection.get("patterns") or []
        legal = [pattern for pattern in patterns
                 if self._allowed_enemy_skill_targets(battle, actor, skill, {"cells": pattern})]
        selection["patterns"] = legal
        preview["cells"] = list(dict.fromkeys(
            (cell["x"], cell["y"]) for pattern in legal for cell in pattern))
        preview["cells"] = [{"x": x, "y": y} for x, y in preview["cells"]]
        if not legal:
            entry["available"] = False


class ElectronicRipple(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("electronic_ripple", "电子波纹",
                         "本场一次；永久攻守速+2、范变1、魔免、原生特性失效，只能攻技最近敌军。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        nearest = _nearest_enemies(battle, actor)
        if not nearest:
            return -1000.0
        distance = battle.distance_between_units(actor, nearest[0])
        danger = max(0.0, 0.75 - actor.current_hp) * 110.0
        capture_window = any(
            not actor.moved_this_turn and XiakeCapture.eligible(battle, actor, enemy)
            and battle.damage_rule.calculate_damage(actor.stat("attack"), enemy.stat("defense")) >= 0.125
            and enemy.current_hp > 0.125
            for enemy in nearest if distance <= actor.targeting_range()
        )
        return 35.0 + danger + (45.0 if distance <= 1 else -22.0) - (95.0 if capture_window else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.get_status("电子波纹形态") is None:
            actor.add_status(ElectronicRippleForm(), source=actor)
            battle.log_public_event(f"{actor.name} 永久进入电子波纹形态。", source=actor, target=actor)


class XiakePierce(PierceSkill):
    """Expose complete legal patterns to all AI routes under ripple's restriction."""

    ai_payload_value_owned = True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        preview = action.get("preview") or self.preview(battle, actor)
        patterns = (preview.get("selection") or {}).get("patterns") or []
        form = actor.get_status("电子波纹形态")
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": pattern} for pattern in patterns
                if not isinstance(form, ElectronicRippleForm)
                or form._allowed_enemy_skill_targets(battle, actor, self, {"cells": pattern})]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        impact = sum((1 if target.player_id != actor.player_id else -1.4)
                     * max(0.0, battle.damage_rule.calculate_damage(
                         actor.stat("attack"), target.stat("defense"))) * 100.0
                     for target in targets)
        return impact - 15.0


class XiakeAIPolicy(HeroAIPolicy):
    def single_target_attack_bonus(self, battle: Battle, actor: Unit, target: Unit,
                                   payload: dict[str, Any], expected_damage: float) -> float:
        if actor.innate_traits_suppressed() or not XiakeCapture.eligible(battle, actor, target):
            return 0.0
        if 0.125 <= expected_damage < target.current_hp:
            return 100.0 + target.stat("attack") * 9.0
        return 0.0
