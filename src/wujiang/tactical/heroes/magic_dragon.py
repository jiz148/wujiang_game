"""R205 魔星: dice-born dragon decoys and a four-turn ancient-dragon mark."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    Stats, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ancient_dragon_family import ancient_dragon_targets
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class DragonPlushAura(BattleFieldEffect):
    """A live decoy controls target declarations from its current 7×7."""

    def __init__(self, plush_id: str) -> None:
        super().__init__("DRPLUSH诱敌", "周围7×7内敌军只能攻击或对DRPLUSH使用技能。")
        self.plush_id = plush_id
        self.source_unit_id = plush_id

    def plush(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.plush_id)
        return unit if _present(unit) and not unit.innate_traits_suppressed() else None

    def covers(self, battle: Battle, actor: Unit) -> bool:
        plush = self.plush(battle)
        return bool(plush is not None and actor.player_id != plush.player_id and _present(actor)
                    and any(abs(a.x - b.x) <= 3 and abs(a.y - b.y) <= 3
                            for a in battle.unit_cells(actor) for b in battle.unit_cells(plush)))

    def affected_cells(self, battle: Battle) -> list[Position]:
        plush = self.plush(battle)
        return square_around_cells(battle, battle.unit_cells(plush), 3) if plush is not None else []

    def _allowed(self, battle: Battle, actor: Unit) -> set[str]:
        return {effect.plush_id for effect in battle.field_effects
                if isinstance(effect, DragonPlushAura) and effect.covers(battle, actor)}

    def can_attack_target(self, battle: Battle, actor: Unit, target: Unit) -> tuple[bool, str]:
        if not self.covers(battle, actor):
            return True, ""
        allowed = self._allowed(battle, actor)
        if allowed and target.unit_id not in allowed:
            return False, "DRPLUSH诱敌：须攻击覆盖自己的绒偶。"
        return True, ""

    def can_attack_target_with_payload(self, battle: Battle, actor: Unit,
                                       target: Unit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if not self.covers(battle, actor):
            return True, ""
        allowed = self._allowed(battle, actor)
        if not allowed or not payload:
            return True, ""
        cells = battle.basic_attack_area_cells_for_payload(actor, payload)
        if cells is not None and any(unit.unit_id not in allowed
                                     for unit in battle.effect_units_at_cells(cells, ignore=actor)):
            return False, "DRPLUSH诱敌：区域普攻不得同时击中其他单位。"
        return True, ""

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if not self.covers(battle, actor):
            return False, ""
        allowed = self._allowed(battle, actor)
        if not allowed:
            return False, ""
        if skill.target_mode == "self":
            return True, "DRPLUSH诱敌：不能对自身使用技能。"
        if not payload:
            return False, ""
        try:
            recipients = skill.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return False, ""  # Partial preview payloads are checked again at declaration.
        if not recipients and payload.get("target_unit_id"):
            chosen = battle.units.get(str(payload["target_unit_id"]))
            recipients = [chosen] if chosen is not None else []
        if any(unit.unit_id not in allowed for unit in recipients):
            return True, "DRPLUSH诱敌：技能只能影响覆盖自己的绒偶。"
        return False, ""

    def ai_requires_skill_candidate_legality(self, battle: Battle, actor: Unit,
                                             skill: Skill) -> bool:
        return self.covers(battle, actor)

    def _cancel_other(self, battle: Battle, ctx: TargetContext | DamageContext) -> None:
        source = ctx.actor if isinstance(ctx, TargetContext) else ctx.source
        if (source is None or ctx.cancelled or ctx.from_field_effect
                or not (ctx.is_skill or "attack" in ctx.tags)
                or not self.covers(battle, source)):
            return
        allowed = self._allowed(battle, source)
        if allowed and ctx.target.unit_id not in allowed:
            ctx.cancelled = True
            ctx.reason = "DRPLUSH诱敌阻止该单位被影响。"

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        self._cancel_other(battle, ctx)

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        self._cancel_other(battle, ctx)


class DragonPlushAuraTrait(Trait):
    def __init__(self) -> None:
        super().__init__("DRPLUSH诱敌", "周围7×7内敌军只能攻击或对本绒偶使用技能。")
        self.field: DragonPlushAura | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = DragonPlushAura(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None


class DragonPlush(AbstractHero):
    hero_code = "dragon_plush"
    hero_name = "龙族DRPLUSH"
    role = "诱敌召唤物"
    attribute = "雷"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=4, speed=3, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0, "mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "周围7×7内敌军只能攻击或对本绒偶使用技能；视为名字中带有龙族。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [DragonPlushAuraTrait()]


class StationaryPlushTrait(Trait):
    def __init__(self) -> None:
        super().__init__("原地免费DRPLUSH", "本人进攻轮未移动时可另免费使用一次DRPLUSH。")
        self.free_used_turn = -1

    def free_available(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner and not actor.moved_this_turn and self.free_used_turn != battle.turn_number

    def consume_free_use(self, battle: Battle) -> None:
        self.free_used_turn = battle.turn_number


def _stationary_trait(actor: Unit) -> StationaryPlushTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, StationaryPlushTrait)), None)


class DragonPlushSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("dragon_plush", "DRPLUSH",
                         "费1.5魔，每3本人轮或未移动本人轮各可免费一次；公开掷六面骰后在身边逐只召出对应数量的零攻诱敌绒偶。",
                         mana_cost=1.5, target_mode="self")
        self.owner_turns_started = 0
        self.last_periodic_free_turn = -3

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.owner_turns_started += 1

    def _free_kind(self, battle: Battle, actor: Unit) -> str:
        stationary = _stationary_trait(actor)
        if stationary is not None and stationary.free_available(battle, actor):
            return "stationary"
        if self.owner_turns_started - self.last_periodic_free_turn >= 3:
            return "periodic"
        return ""

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self._free_kind(battle, actor) else super().mana_cost_for_payload(battle, actor, payload)

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        kind = self._free_kind(battle, actor)
        super().prepay_resources(battle, actor, payload)
        if kind == "stationary":
            stationary = _stationary_trait(actor)
            assert stationary is not None
            stationary.consume_free_use(battle)
        elif kind == "periodic":
            self.last_periodic_free_turn = self.owner_turns_started
        if kind:
            battle.log_public_event(f"{actor.name} 免费使用DRPLUSH（{kind}）。", source=actor)

    def legal_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        probe = DragonPlush(actor.player_id)
        cells = set(cell for body in battle.unit_cells(actor) for cell in battle.neighbors(body))
        return sorted((cell for cell in cells if battle.can_place_unit(probe, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if self.legal_cells(battle, actor) else (False, "身边没有合法绒偶落格。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.legal_cells(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": False,
                "free_use_available": bool(self._free_kind(battle, actor)),
                "mana_cost": self.mana_cost_for_payload(battle, actor, {})}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _placement_value(self, battle: Battle, actor: Unit, cell: Position) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        friends = [unit for unit in battle.player_units(actor.player_id) if _present(unit)]
        existing = [unit for unit in friends if isinstance(unit, DragonPlush)
                    and not unit.innate_traits_suppressed()]
        enemy_pressure = 0.0
        for enemy in enemies:
            if battle.unit_distance_to_cell(enemy, cell) > 3:
                continue
            covered = sum(1 for plush in existing if battle.distance_between_units(enemy, plush) <= 3)
            enemy_pressure += 1.0 if covered == 0 else (0.15 if covered == 1 else 0.0)
        friend_cover = sum(1.0 for unit in friends if battle.unit_distance_to_cell(unit, cell) <= 3)
        if not enemy_pressure:
            return -15.0
        return 24.0 * enemy_pressure + 8.0 * friend_cover - 5.0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.legal_cells(battle, actor)
        if not cells:
            return -1000.0
        values = sorted((self._placement_value(battle, actor, cell) for cell in cells), reverse=True)
        expected_count = min(3.5, len(cells))
        whole = int(expected_count)
        score = sum(values[:whole])
        if whole < len(values):
            score += (expected_count - whole) * values[whole]
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if prompt.get("kind") != "required_placement" or actor is not self.owner:
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return None
        cell = Position(x, y)
        return self._placement_value(battle, actor, cell) if cell in self.legal_cells(battle, actor) else None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        rolled = 3 if (direct_scoring() or getattr(battle, "_ai_probe_active", False)) else battle.roll_die(
            6, action_name="DRPLUSH召唤六面骰", beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的DRPLUSH掷出 {rolled}。", source=actor)
        summoned = 0
        for _ in range(rolled):
            cells = self.legal_cells(battle, actor)
            if not cells:
                break
            options = [f"{cell.x},{cell.y}" for cell in cells]
            choice = battle.optional_position_choice(
                actor, options, action_name="DRPLUSH选择绒偶落格", kind="required_placement",
                choice_context={"source_unit_id": actor.unit_id,
                                "option_labels": {key: f"在 {key} 召唤DRPLUSH" for key in options}},
            )
            if choice not in options:
                break
            destination = cells[options.index(choice)]
            plush = DragonPlush(actor.player_id)
            if not battle.can_place_unit(plush, destination):
                break
            battle.summon_unit(plush, destination, summoner=actor)
            summoned += 1
        if summoned < rolled and not (direct_scoring() or getattr(battle, "_ai_probe_active", False)):
            battle.log_public_event(f"{actor.name} 只召出了{summoned}/{rolled}只DRPLUSH，身边空格不足。",
                                    source=actor)


class DragonMarkStatus(StatModifierStatus):
    def __init__(self, *, self_cast: bool) -> None:
        super().__init__("龙纹", mana_delta=2, speed_delta=2,
                         duration=5 if self_cast else 4, tick_scope="owner_turn_end",
                         description="魔上限与当前魔+2、速+2；本人轮初自然回魔1，持续4本人轮。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        if self.owner is not None:
            gained = self.owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{self.owner.name} 因龙纹自然回魔{gained:g}。",
                                        source=self.owner, target=self.owner)


class DragonMarkSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("dragon_mark", "龙纹",
                         "大招；周围5×5双方古龙真武将及直属召唤物魔上限/当前魔+2、速+2、自然回魔，持续4本人轮。",
                         max_uses_per_battle=1, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return ancient_dragon_targets(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"dragon_mark_targets": [unit.unit_id for unit in ancient_dragon_targets(battle, actor)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {})),
                "target_unit_ids": [unit.unit_id for unit in ancient_dragon_targets(battle, actor)],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = -30.0
        for target in ancient_dragon_targets(battle, actor):
            if target.has_status("龙纹") or (target is not actor and target.magic_immunity):
                continue
            benefit = 24.0 + min(2.0, max(0.0, target.max_mana() + 2 - target.current_mana)) * 14.0
            value += benefit if target.player_id == actor.player_id else -benefit * 1.1
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared = set(payload.get("dragon_mark_targets") or
                       [unit.unit_id for unit in ancient_dragon_targets(battle, actor)])
        for target in ancient_dragon_targets(battle, actor):
            if target.unit_id not in declared:
                continue
            if target is not actor:
                checked = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                                 is_hostile=target.player_id != actor.player_id,
                                                 record_effect_on_validation=False)
                if checked.cancelled:
                    continue
            old = target.get_status("龙纹")
            if old is not None:
                target.remove_status(old, battle)
            target.add_status(DragonMarkStatus(self_cast=target is actor), source=actor)
            target.gain_mana(2)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 得到龙纹：魔和速+2，四轮自然回魔。",
                                    source=actor, target=target)
