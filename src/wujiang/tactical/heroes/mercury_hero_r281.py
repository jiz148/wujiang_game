"""R281 mercury forms and friendly damage immunity."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import (
    DashMoveSkill, PassiveProtectionSkill, PierceSkill, ShensuSkill,
    payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.li import ChainPullSkill
from wujiang.tactical.heroes.mechanics.directional_attack_area import queue_repeated_basic_attacks


def _human_skills() -> tuple[Skill, ...]:
    """Use the same common skill objects each time this owner enters human form."""
    return (
        ShensuSkill(),
        DashMoveSkill(
            "fly_leap", "飞跃", "普通技能：费 1 魔，每回合最多 1 次，直线飞行移动恰好 3 格。",
            max_distance=3, exact_distance=3, mana_cost=1,
            max_uses_per_turn=1, straight_only=True, ignore_units=True,
        ),
        ChainPullSkill(),
        PierceSkill(),
        PassiveProtectionSkill(),
    )


class MercuryFormTrait(Trait):
    """Own the mutually exclusive form slot and persistent granted skill resources."""

    def __init__(self) -> None:
        super().__init__("水银形态互斥", "同一时间只能开启一个形态。")
        self.human_skills = _human_skills()
        self.frog_skills = (MercuryFrogLeapSkill(),)
        self.metal_skills: tuple[Skill, ...] = ()
        self.last_switch_turn: int | None = None

    def bind(self, owner: Unit) -> MercuryFormTrait:
        super().bind(owner)
        for skill in (*self.human_skills, *self.frog_skills):
            skill.bind(owner)
        return self

    def active_form(self) -> StatusEffect | None:
        if self.owner is None:
            return None
        return next((status for status in self.owner.statuses
                     if isinstance(status, MercuryFormStatus)), None)


class MercuryFormStatus(StatusEffect):
    """Form effects may be replaced without losing owner-held skill history."""


class MercuryHumanStatus(MercuryFormStatus):
    def __init__(self, skills: tuple[Skill, ...]) -> None:
        super().__init__("人形", "开启人形时获得神速、飞跃、锁链、穿刺、保护。")
        self.skills = skills

    def provided_components(self) -> tuple[Skill, ...]:
        return self.skills


class MercuryFrogStatus(MercuryFormStatus):
    def __init__(self, skills: tuple[Skill, ...]) -> None:
        super().__init__("蛙型", "速-2；每本人回合可免费飞跃一次，落地后攻击周围5×5。")
        self.skills = skills

    def provided_components(self) -> tuple[Skill, ...]:
        return self.skills

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value - 2 if stat_name == "speed" else value


class MercuryMetalStatus(MercuryFormStatus):
    def __init__(self, skills: tuple[Skill, ...]) -> None:
        super().__init__("金属形态", "开启时攻+1、速-1、守+3。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + {"attack": 1, "speed": -1, "defense": 3}.get(stat_name, 0)


class MercuryFrogLeapSkill(DashMoveSkill):
    """The post-landing basic attack has its own reaction window."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(
            "mercury_frog_leap", "蛙型飞跃",
            "每本人回合免费一次；直线飞行恰好3格，落地后以当前攻攻击周围5×5其他单位。",
            max_distance=3, exact_distance=3, mana_cost=0,
            max_uses_per_turn=1, straight_only=True, ignore_units=True,
        )

    @staticmethod
    def landing_area(battle: Battle, destination: Position) -> list[Position]:
        return [cell for dx in range(-2, 3) for dy in range(-2, 3)
                if battle.in_bounds(cell := Position(destination.x + dx, destination.y + dy))]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        if actor.position is None:
            return
        queue_repeated_basic_attacks(
            battle, actor, cells=self.landing_area(battle, actor.position),
            count=1, name="蛙型飞跃·落地攻击", code=self.code,
        )

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            destination = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        cells = self.landing_area(battle, destination)
        score = 0.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.physical_immunity:
                continue
            power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            damage = min(target.current_hp, max(0.0, battle.damage_rule.calculate_damage(
                power, target.stat("defense"))))
            impact = damage * 100.0 + (20.0 if target.total_shields() else 0.0)
            score += impact if target.player_id != actor.player_id else -impact * 1.5
        return score - 5.0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked: list[tuple[float, dict[str, Any]]] = []
        for destination in battle.reachable_positions(
                actor, max_distance=3, exact_distance=3,
                straight_only=True, ignore_units=True):
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "x": destination.x, "y": destination.y}
            score = self.ai_payload_value(battle, actor, payload)
            if score > 0:
                ranked.append((score, payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in ranked[:6]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class MercuryFormSwitchSkill(Skill):
    """Own the shared turn-start and mutually exclusive toggle contract."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    form_status_type: type[MercuryFormStatus]
    provided_skills_attr: str
    open_message: str

    def __init__(self, code: str, name: str, description: str) -> None:
        super().__init__(
            code, name, description,
            max_uses_per_turn=1, target_mode="self",
        )

    @staticmethod
    def _form_trait(actor: Unit) -> MercuryFormTrait:
        trait = next((trait for trait in actor.traits if isinstance(trait, MercuryFormTrait)), None)
        if trait is None:
            raise ActionError("当前单位缺少切换形态所需的特性。")
        return trait

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "水银形态只能在本人回合开始时切换。"
        try:
            trait = self._form_trait(actor)
        except ActionError as exc:
            return False, str(exc)
        if trait.last_switch_turn == battle.turn_number:
            return False, "本回合已经切换过水银形态。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        trait = self._form_trait(actor)
        previous = trait.active_form()
        if previous is not None:
            actor.remove_status(previous, battle)
        if isinstance(previous, self.form_status_type):
            battle.log_public_event(f"{actor.name} 关闭{self.name}。", source=actor)
        else:
            actor.add_status(self.form_status_type(getattr(trait, self.provided_skills_attr)),
                             source=actor)
            battle.log_public_event(f"{actor.name} {self.open_message}", source=actor)
        trait.last_switch_turn = battle.turn_number


class MercuryHumanSkill(MercuryFormSwitchSkill):
    form_status_type = MercuryHumanStatus
    provided_skills_attr = "human_skills"
    open_message = "开启人形，获得五项技能。"

    def __init__(self) -> None:
        super().__init__(
            "mercury_human_form", "人形",
            "开关技能：每本人回合一次，只能在回合开始使用；开启时获得神速、飞跃、锁链、穿刺、保护。",
        )

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if isinstance(self._form_trait(actor).active_form(), MercuryHumanStatus):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        if not enemies:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, unit) for unit in enemies)
        # The granted skills add mobility, a line pull, a close attack and defense.
        return 28.0 if nearest <= actor.targeting_range() + 4 else 18.0


class MercuryFrogSkill(MercuryFormSwitchSkill):
    form_status_type = MercuryFrogStatus
    provided_skills_attr = "frog_skills"
    open_message = "开启蛙型，速-2并获得免费跃击。"

    def __init__(self) -> None:
        super().__init__(
            "mercury_frog_form", "蛙型",
            "开关技能：仅本人回合开始可用；速-2，免费飞跃后攻击周围5×5。",
        )

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if isinstance(self._form_trait(actor).active_form(), MercuryFrogStatus):
            return -1000.0
        leap = self._form_trait(actor).frog_skills[0]
        destinations = battle.reachable_positions(
            actor, max_distance=3, exact_distance=3,
            straight_only=True, ignore_units=True,
        )
        best = max((leap.ai_payload_value(battle, actor, {"x": cell.x, "y": cell.y})
                    for cell in destinations), default=-1000.0)
        return 22.0 if best > 0 else -1000.0


class MercuryMetalSkill(MercuryFormSwitchSkill):
    form_status_type = MercuryMetalStatus
    provided_skills_attr = "metal_skills"
    open_message = "开启金属形态，攻+1、速-1、守+3。"

    def __init__(self) -> None:
        super().__init__(
            "mercury_metal_form", "金属形态",
            "开关技能：只能在本人回合开始切换；开启后攻+1、速-1、守+3。",
        )

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if isinstance(self._form_trait(actor).active_form(), MercuryMetalStatus):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        if not enemies:
            return -1000.0
        near = min(battle.distance_between_units(actor, unit) for unit in enemies)
        return 42.0 if near <= actor.targeting_range() + 1 else 10.0

class MercuryFriendlyDamageImmunity(Trait):
    def __init__(self) -> None:
        super().__init__("水银免友伤", "不受到己方单位造成的生命伤害。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if (self.owner is ctx.target and ctx.source is not None
                and ctx.source.player_id == ctx.target.player_id
                and ctx.raw_damage is not None and ctx.raw_damage > 0):
            ctx.raw_damage = 0


def create_mercury_body(source: Unit) -> Unit:
    """Keep the operator, but give the independent hero its own identity and turns."""
    from wujiang.tactical.heroes.registry import create_hero

    body = create_hero("excel_r281", source.player_id)
    body.owner_seat_id = getattr(source, "owner_seat_id", None)
    return body


class MercuryDivisionTrait(Trait):
    """A destroyed body becomes two fresh independent same-name heroes."""

    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("水银分裂", "被破坏时五项能力各-1，原格及选定邻格满状态召出独立同名体；五项皆为1时终止。")

    @staticmethod
    def successor(original: Unit) -> Unit:
        child = create_mercury_body(original)
        for stat in ("attack", "defense", "speed", "attack_range", "mana"):
            setattr(child.base_stats, stat,
                    max(1.0, float(getattr(original.base_stats, stat)) - 1.0))
        child.current_mana = child.base_stats.mana
        return child

    @staticmethod
    def landings(battle: Battle, child: Unit, origin: Position) -> list[Position]:
        return sorted((cell for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       if (dx or dy) and battle.in_bounds(cell := origin.offset(dx, dy))
                       and battle.can_place_unit(child, cell, mover=child, summoning=True)),
                      key=lambda cell: (cell.y, cell.x))

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit is not self.owner or getattr(destroyed_unit, "suppress_mercury_split", False):
            return
        stats = destroyed_unit.base_stats
        if all(max(1.0, float(getattr(stats, name)) - 1.0) <= 1.0
               for name in ("attack", "defense", "speed", "attack_range", "mana")):
            battle.log_public_event(f"{destroyed_unit.name} 五项能力下降后均为1，分裂终止。",
                                    source=destroyed_unit)
            return
        origin = destroyed_unit.last_position
        if origin is None:
            return
        first = self.successor(destroyed_unit)
        if not battle.can_place_unit(first, origin, mover=first, summoning=True):
            return
        battle.summon_unit(first, origin)
        second = self.successor(destroyed_unit)
        cells = self.landings(battle, second, origin)
        successors = [first.unit_id]
        if cells:
            options = [f"{cell.x},{cell.y}" for cell in cells]
            choice = battle.optional_position_choice(
                destroyed_unit, options, action_name="水银分裂：选择第二同名体落格",
                kind="required_placement",
                choice_context={"source_unit_id": destroyed_unit.unit_id,
                                "mercury_division": destroyed_unit.unit_id})
            if choice not in options:
                choice = options[0]
            x, y = (int(part) for part in choice.split(",", 1))
            landing = Position(x, y)
            if battle.can_place_unit(second, landing, mover=second, summoning=True):
                battle.summon_unit(second, landing)
                successors.append(second.unit_id)
        battle.replace_hero_turn_slots([destroyed_unit.unit_id], successors)
        battle.log_public_event(
            f"{destroyed_unit.name} 分裂为{len(successors)}名独立同名武将。",
            source=first,
        )

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("kind") != "required_placement"
                or (prompt.get("choice_context") or {}).get("mercury_division") != actor.unit_id):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except ValueError:
            return -1000.0
        cell = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        if not enemies:
            return 1.0
        distance = min(battle.unit_distance_to_cell(unit, cell) for unit in enemies)
        return 20.0 - float(distance)
