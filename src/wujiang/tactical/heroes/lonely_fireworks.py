"""R299–R301 Lonely Fireworks: three independent summons and shared counters."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext,
    MoveContext, Position, QueuedAction, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


FIREWORKS = {
    "skill": ("技能花火", "skill_firework", 2),
    "attack": ("攻击花火", "attack_firework", 2),
    "move": ("移动花火", "move_firework", 1),
}


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _named(unit: Unit) -> bool:
    return "孤花火" in unit.name


def _adjacent(battle: Battle, source: Unit, target: Unit) -> bool:
    return any(max(abs(a.x - b.x), abs(a.y - b.y)) == 1
               for a in battle.unit_cells(source) for b in battle.unit_cells(target))


class LonelyFireworkCounter(StatusEffect):
    def __init__(self) -> None:
        super().__init__("孤花火计数点", "可消耗一枚重置本将全部已用大招。", duration=None)


def _counter_candidates(battle: Battle) -> list[Unit]:
    # Saved Q001=b explicitly includes both sides, summons and clones.
    return sorted((unit for unit in battle.all_units() if _present(unit) and _named(unit)),
                  key=lambda unit: (unit.player_id, unit.unit_id))


def _award_counter(battle: Battle, chooser: Unit, *, reason: str) -> None:
    candidates = _counter_candidates(battle)
    if not candidates:
        return
    options = [unit.unit_id for unit in candidates]
    chosen = battle.optional_position_choice(
        chooser, options, action_name=f"{reason}选择孤花火计数受体",
        kind="required_unit_selection",
        choice_context={"lonely_firework_counter": True, "source_unit_id": chooser.unit_id},
    )
    # The noninteractive simulation and direct battle API still resolve a
    # required choice; a real player sees all candidates via the same prompt.
    target = next((unit for unit in candidates if unit.unit_id == chosen), None)
    if target is None:
        target = next((unit for unit in candidates if unit.player_id == chooser.player_id), candidates[0])
    target.add_status(LonelyFireworkCounter(), source=chooser)
    battle.log_public_event(f"{reason}：{target.name} 得到一枚孤花火计数点。",
                            source=chooser, target=target)


def _firework_hit(battle: Battle, source: Unit, queued: QueuedAction) -> None:
    if not _present(source):
        return
    power = float(queued.payload.get("attack_power", queued.payload.get("firework_damage", 0)))
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if not _present(target) or target.player_id == source.player_id:
            continue
        battle.resolve_damage(DamageContext(
            source=source, target=target, attack_power=power,
            is_skill=True, action_name=queued.display_name, ignore_shield=True,
            tags={"skill", "lonely_firework", str(queued.payload.get("firework_kind"))},
        ))


class FireworkAura(BattleFieldEffect):
    def __init__(self, source_unit_id: str, kind: str) -> None:
        self.source_unit_id = source_unit_id
        self.kind = kind
        super().__init__(f"{FIREWORKS[kind][0]}邻接", "相邻孤花火获得对应自然回复或免伤增益。")

    def source(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.source_unit_id)
        return unit if _present(unit) and not unit.innate_traits_suppressed() else None

    def covers(self, battle: Battle, target: Unit) -> bool:
        source = self.source(battle)
        return bool(source is not None and _present(target) and target is not source
                    and _named(target) and _adjacent(battle, source, target))

    def modify_unit_stat(self, battle: Battle, unit: Unit, stat_name: str, value: float) -> float:
        if self.covers(battle, unit) and ((self.kind == "skill" and stat_name == "attack")
                                         or (self.kind == "attack" and stat_name == "defense")):
            return value + 1
        return value

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if self.kind not in {"skill", "attack"} or active_unit is None:
            return
        for unit in battle.turn_bundle_units(active_unit, include_banished=False):
            if not self.covers(battle, unit):
                continue
            if self.kind == "skill":
                gained = unit.gain_mana(1)
                if gained:
                    battle.log_public_event(f"{unit.name} 邻接技能花火，自然回魔{gained:g}。",
                                            source=self.source(battle), target=unit)
            else:
                battle.heal(HealContext(source=self.source(battle), target=unit,
                                        amount=0.25, action_name="攻击花火自然回血"))

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self.kind == "move" and ctx.is_skill and self.covers(battle, ctx.target):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 邻接移动花火，不受到技能伤害。"


class FireworkNature(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self, kind: str) -> None:
        self.firework_kind = kind
        super().__init__(f"{FIREWORKS[kind][0]}特性", "全场敌方对应行动触发破魔反噬；毁后给孤花火计数点。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and not any(isinstance(effect, FireworkAura)
                                         and effect.source_unit_id == owner.unit_id
                                         for effect in battle.field_effects):
            battle.add_field_effect(FireworkAura(owner.unit_id, self.firework_kind), source=owner)

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            for effect in list(battle.field_effects):
                if isinstance(effect, FireworkAura) and effect.source_unit_id == owner.unit_id:
                    battle.remove_field_effect(effect)

    def retaliate(self, battle: Battle, target: Unit, steps: int = 1) -> None:
        owner = self.owner
        if not _present(owner) or not _present(target) or target.player_id == owner.player_id or steps <= 0:
            return
        power = FIREWORKS[self.firework_kind][2] * steps
        battle.queue_skill_effect_action(
            actor=owner, display_name=f"{owner.name}反噬", effect_code="lonely_firework_hit",
            effect_resolver=_firework_hit, target_units=[target], include_cell_units=False,
            description=f"以威力{power}结算一次破魔伤害。",
            payload={"attack_power": power, "firework_kind": self.firework_kind,
                     "ignore_shield": True},
        )

    def on_any_skill_declared(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if self.firework_kind == "skill":
            self.retaliate(battle, actor)

    def on_any_basic_attack_finished(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any], damage_contexts: list[DamageContext],
                                     missed: bool) -> None:
        if self.firework_kind == "attack":
            self.retaliate(battle, actor)

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if self.firework_kind == "move" and not ctx.cancelled:
            self.retaliate(battle, ctx.unit, steps=len(ctx.path) - 1)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit is self.owner:
            _award_counter(battle, destroyed_unit, reason=f"{destroyed_unit.name}被破坏")

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or not (prompt.get("choice_context") or {}).get("lonely_firework_counter"):
            return None
        unit = battle.units.get(choice)
        if not _present(unit) or not _named(unit):
            return -1000.0
        return (50.0 if unit.player_id == actor.player_id else -100.0) + (
            10.0 if not unit.is_summon and not unit.is_clone else 0.0)


class LonelyFirework(AbstractHero):
    hero_code = "lonely_firework_summon"
    hero_name = "花火"
    role = "召唤物"
    attribute = "木"
    race = "灵体"
    level = 1
    base_stats = Stats(attack=0, defense=2, speed=0, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0, "mana": 0.0}

    def __init__(self, player_id: int, kind: str) -> None:
        self.firework_kind = kind
        self.hero_code = f"lonely_{kind}_firework"
        self.hero_name = FIREWORKS[kind][0]
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [FireworkNature(self.firework_kind)]


class FireworkSummonSkill(Skill):
    public_summon_type = LonelyFirework

    def public_summon_overrides(self, actor):
        name = FIREWORKS[self.firework_kind][0]
        return {"name": name, "trait_text": f"{name}特性，全场敌方对应行动触发破魔反噬；毁后给孤花火计数点。"}

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_ultimate = True

    def __init__(self, kind: str) -> None:
        self.firework_kind = kind
        name, code, _ = FIREWORKS[kind]
        super().__init__(code, name, f"大招；本体外邻选合法空格召唤{name}。",
                         max_uses_per_battle=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        probe = LonelyFirework(actor.player_id, self.firework_kind)
        body = set(battle.unit_cells(actor))
        return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                       if battle.can_place_unit(probe, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "花火没有合法落格。"
        if payload and "x" in payload:
            try:
                if payload_position(payload) not in cells:
                    return False, "花火落格不合法。"
            except (ActionError, ValueError, TypeError):
                return False, "花火落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("花火落格不合法。")
        return [cell]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, ValueError, TypeError):
            return -1000.0
        enemy_count = sum(_present(enemy) for enemy in battle.enemy_units(actor.player_id))
        adjacent = sum(_named(unit) and _present(unit) and
                       any(max(abs(cell.x - body.x), abs(cell.y - body.y)) == 1
                           for body in battle.unit_cells(unit))
                       for unit in battle.player_units(actor.player_id))
        danger = sum(_present(enemy) and battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range()
                     for enemy in battle.enemy_units(actor.player_id))
        return 26.0 + enemy_count * (16.0 if self.firework_kind != "move" else 12.0) + 10.0 * adjacent - 8.0 * danger

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的{self.name}落格已失效。", source=actor)
            return
        battle.summon_unit(LonelyFirework(actor.player_id, self.firework_kind), cell, summoner=actor)


class FireworkResetSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("lonely_firework_reset", "孤花火重燃",
                         "取掉自己一枚孤花火计数点，重置所有已用大招。", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not any(status.name == "孤花火计数点" for status in actor.statuses):
            return False, "没有可消耗的孤花火计数点。"
        if not any(skill.is_ultimate and skill.uses_this_battle for skill in actor.skills):
            return False, "尚无已用大招可重置。"
        return True, ""

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 45.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        counter = next((status for status in actor.statuses if status.name == "孤花火计数点"), None)
        if counter is None:
            return
        actor.remove_status(counter, battle)
        reset = []
        for skill in actor.skills:
            if skill.is_ultimate and skill.uses_this_battle:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        battle.log_public_event(f"{actor.name} 消耗孤花火计数点，重置大招：{'、'.join(reset)}。", source=actor)


class FireworkResetRight(Trait):
    """Expose the printed trait while its chosen use is a normal skill action."""

    def __init__(self) -> None:
        super().__init__("孤花火重燃资格", "持有孤花火计数点时，可消耗一枚重置全部已用大招。")


class FireworkDeathTrait(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self, kind: str) -> None:
        self.firework_kind = kind
        super().__init__("孤花火遗志", "被对方真正破坏时原地召花火，并给场上孤花火一个计数点。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit is not self.owner or destroyed_unit.is_summon or destroyed_unit.is_clone:
            return
        source_id = getattr(destroyed_unit, "_destroying_source_unit_id", None)
        killer = battle.units.get(source_id) if source_id else None
        if killer is None or killer.player_id == destroyed_unit.player_id:
            return
        cell = destroyed_unit.last_position
        child = LonelyFirework(destroyed_unit.player_id, self.firework_kind)
        if cell is not None and battle.can_place_unit(child, cell):
            # A posthumous summon must not inherit the normal linked-summon
            # cleanup that destroys followers of the fallen hero immediately.
            battle.summon_unit(child, cell)
        _award_counter(battle, destroyed_unit, reason=f"{destroyed_unit.name}遗志")

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or not (prompt.get("choice_context") or {}).get("lonely_firework_counter"):
            return None
        unit = battle.units.get(choice)
        if not _present(unit) or not _named(unit):
            return -1000.0
        return (50.0 if unit.player_id == actor.player_id else -100.0) + (
            10.0 if not unit.is_summon and not unit.is_clone else 0.0)


class OneAttackTargetPerTurn(Trait):
    def __init__(self) -> None:
        super().__init__("每回合仅受一次攻击指定", "本单位每回合最多一次被作为普攻对象。")
        self.targeted_turn = -1

    def can_be_attack_target(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        if self.targeted_turn == battle.turn_number:
            return False, "零存本回合已被选为普攻对象。"
        return True, ""

    def on_target_action_declared(self, battle: Battle, actor: Unit,
                                  action_type: str, payload: dict[str, Any]) -> None:
        if action_type == "attack":
            self.targeted_turn = battle.turn_number
