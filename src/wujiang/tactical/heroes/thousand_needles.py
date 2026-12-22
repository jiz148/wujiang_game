"""R280 千本针: movement afterimages, speed growth, and trait switch."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, MoveContext, Position, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.base import AbstractHero


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class NeedleGrowthTrait(Trait):
    def __init__(self) -> None:
        super().__init__("逐步成长", "每次位移所在回合结束时速+1；真正受伤后重置成长。")
        self.speed_bonus = 0
        self.pending_turn = -1
        self.pending_moves = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.speed_bonus if stat_name == "speed" else value

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is not self.owner or ctx.cancelled or len(ctx.path) < 2:
            return
        if self.pending_turn != battle.turn_number:
            self.pending_turn = battle.turn_number
            self.pending_moves = 0
        self.pending_moves += 1

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if self.pending_turn != battle.turn_number or not self.pending_moves:
            return
        self.speed_bonus += self.pending_moves
        if self.owner is not None:
            battle.log_public_event(f"{self.owner.name} 因本轮{self.pending_moves}次位移，速+{self.pending_moves}。",
                                    source=self.owner)
        self.pending_moves = 0

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.actual_damage > 0:
            self.speed_bonus = 0
            if self.pending_turn == battle.turn_number:
                self.pending_moves = 0
            battle.log_public_event(f"{self.owner.name} 受伤，积累的速度重置。", source=self.owner)


class NeedleAfterimageSync(Trait):
    def __init__(self, source_id: str, attack: float, speed: float) -> None:
        super().__init__("残影同步", "攻与速实时和召唤者相同。")
        self.source_id = source_id
        self.last_attack = attack
        self.last_speed = speed

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name not in {"attack", "speed"} or self.owner is None:
            return value
        battle_ref = getattr(self.owner, "_battle_ref", None)
        battle = battle_ref() if battle_ref is not None else None
        source = battle.units.get(self.source_id) if battle is not None else None
        if source is not None:
            result = source.stat(stat_name)
            if stat_name == "attack":
                self.last_attack = result
            else:
                self.last_speed = result
            return result
        return self.last_attack if stat_name == "attack" else self.last_speed


class NeedleAfterimage(AbstractHero):
    hero_code = "needle_afterimage"
    hero_name = "残影"
    role = "召唤物"
    attribute = "木"
    race = "植物"
    level = 1
    base_stats = Stats(attack=0, defense=0.5, speed=0, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0, "defense": 0.5, "speed": 0.0, "mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "攻与速和千本针同步。"

    def __init__(self, player_id: int, *, source_id: str, attack: float, speed: float) -> None:
        self.source_id = source_id
        self.source_attack = attack
        self.source_speed = speed
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [NeedleAfterimageSync(self.source_id, self.source_attack, self.source_speed)]


class NeedleShadowSummonTrait(Trait):
    def __init__(self) -> None:
        super().__init__("移动残影", "逐格在旧位召唤残影。")
        self.enabled = True

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        actor = self.owner
        if (ctx.unit is not actor or not self.enabled or actor is None
                or actor.innate_traits_suppressed() or ctx.cancelled or len(ctx.path) < 2):
            return
        for old_cell in ctx.path[:-1]:
            shadow = NeedleAfterimage(actor.player_id, source_id=actor.unit_id,
                                      attack=actor.stat("attack"), speed=actor.stat("speed"))
            if not battle.can_place_unit(shadow, old_cell):
                continue
            battle.summon_unit(shadow, old_cell, summoner=actor)
            battle.log_public_event(f"{actor.name} 在旧位召唤残影。", source=actor, target=shadow)


class NeedleShadowImmunityTrait(Trait):
    def __init__(self) -> None:
        super().__init__("邻影无敌", "周围有友方残影时魔免且物免。")

    def protected(self, battle: Battle, unit: Unit) -> bool:
        if unit is not self.owner or not _present(unit):
            return False
        return any(shadow is not unit and shadow.player_id == unit.player_id
                   and shadow.name == "残影" and _present(shadow)
                   and battle.distance_between_units(unit, shadow) <= 1
                   for shadow in battle.all_units())

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return self.protected(battle, unit)

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return self.protected(battle, unit)


def _shadow_trait(actor: Unit) -> NeedleShadowSummonTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, NeedleShadowSummonTrait)), None)


def _immunity_trait(actor: Unit) -> NeedleShadowImmunityTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, NeedleShadowImmunityTrait)), None)


class NeedleChangeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("needle_change", "改变", "本人轮开始时开关第二项造影特性；每本人轮最多一次。",
                         target_mode="self", max_uses_per_turn=1)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn:
            return False, "改变只能在本人轮开始、其他行动前使用。"
        return (True, "") if _shadow_trait(actor) is not None else (False, "没有可切换的残影特性。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        trait = _shadow_trait(actor)
        return {"cells": [actor.position.to_dict()] if actor.position is not None else [],
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False, "second_trait_active": bool(trait and trait.enabled),
                "after_use_active": bool(trait and not trait.enabled)}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        trait = _shadow_trait(actor)
        if trait is None or trait.enabled:
            return -100.0
        enemy_near = sum(_present(enemy) and battle.distance_between_units(actor, enemy) <= 4
                         for enemy in battle.enemy_units(actor.player_id))
        return 24.0 + 18.0 * enemy_near

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        trait = _shadow_trait(actor)
        assert trait is not None
        trait.enabled = not trait.enabled
        state = "生效" if trait.enabled else "暂停"
        battle.log_public_event(f"{actor.name} 使用【改变】，{trait.display_label()}{state}。", source=actor)


class NeedleAiPolicy(HeroAIPolicy):
    def normal_move_candidate_score(self, battle: Battle, actor: Unit,
                                    destination: Position, profile: Any,
                                    score: float, shared: Any) -> float | None:
        trait = _shadow_trait(actor)
        if trait is None or not trait.enabled or actor.position is None or destination == actor.position:
            return score
        threatened = any(_present(enemy) and battle.unit_distance_to_cell(enemy, destination) <= 4
                         for enemy in battle.enemy_units(actor.player_id))
        immunity = _immunity_trait(actor)
        if not threatened or (immunity is not None and immunity.protected(battle, actor)):
            return score
        return score + 35.0
