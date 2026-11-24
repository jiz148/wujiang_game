"""R271 指挥骑士: mounted command and the white melee weather toggle."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext,
    HeroUnit, Position, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.foundation import NaturalHealTrait
from wujiang.tactical.heroes.mechanics.status_replacement import replace_status_by_name


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _owned_horse(battle: Battle, rider: Unit) -> Unit | None:
    return next((unit for unit in battle.all_units()
                 if _present(unit) and unit.hero_code == "commander_royal_horse"
                 and unit.summoner_id == rider.unit_id), None)


class RoyalHorseCooldown(StatusEffect):
    def __init__(self, duration: int) -> None:
        super().__init__("皇家马召回冷却", "坐骑被破坏后隔一本人轮才能再召。",
                         duration=duration, tick_scope="owner_turn_end")


class RoyalHorseRideTrait(Trait):
    def __init__(self) -> None:
        super().__init__("可乘骑", "骑士可乘骑皇家马。")

    def on_owner_removed(self, battle: Battle) -> None:
        horse = self.owner
        rider = battle.units.get(str(horse.mount_owner_id or "")) if horse is not None else None
        if not _present(rider):
            return
        duration = 2 if battle.unit_belongs_to_current_turn(rider) else 1
        replace_status_by_name(battle, rider, RoyalHorseCooldown(duration))


class RoyalHorse(AbstractHero):
    hero_code = "commander_royal_horse"
    hero_name = "皇家马"
    role = "坐骑"
    attribute = "风"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=1, defense=4, speed=5, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可乘骑；自然回血"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [RoyalHorseRideTrait(), NaturalHealTrait()]


def _make_horse(rider: Unit) -> RoyalHorse:
    horse = RoyalHorse(rider.player_id)
    horse.summoner_id = rider.unit_id
    horse.mount_owner_id = rider.unit_id
    horse.is_mount = True
    horse.can_act_on_entry_turn = True
    horse.turn_ready = True
    return horse


class RoyalHorseStartTrait(Trait):
    def __init__(self) -> None:
        super().__init__("骑士开场皇家马", "按骑士通则开场已召出皇家马并乘骑。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner) or _owned_horse(battle, owner) is not None:
            return
        horse = _make_horse(owner)
        battle.add_unit(horse, owner.position)
        battle.set_mounted_state(owner, horse)


class RoyalHorseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("royal_horse", "皇家马", "召唤并骑乘守4速5的皇家马；默认1×2，攻1范1魔0，自然回血。",
                         target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _owned_horse(battle, actor) is not None:
            return False, "场上已经有自己的皇家马。"
        if actor.has_status("皇家马召回冷却"):
            return False, "皇家马仍在召回冷却中。"
        if actor.position is None or not battle.can_place_unit(_make_horse(actor), actor.position):
            return False, "当前位置无法放置皇家马。"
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

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 75.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("当前位置不能召唤皇家马。")
        horse = _make_horse(actor)
        battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)


class MeleeWarfareWeather(BattleFieldEffect):
    weather_name = "白兵战"
    global_weather = True
    ignores_direct_effect_immunity = True

    def __init__(self, source_unit_id: str) -> None:
        super().__init__("白兵战", "全场不能使用技能，物免技能和特性无效。")
        self.source_unit_id = source_unit_id

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        from wujiang.tactical.heroes.mechanics.weather_benefit import ignores_adverse_weather

        if ignores_adverse_weather(battle, actor, self.weather_name):
            return False, ""
        return True, "白兵战中不能使用技能。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        from wujiang.tactical.heroes.mechanics.weather_benefit import ignores_adverse_weather

        if not ctx.is_skill and not ignores_adverse_weather(battle, ctx.target, self.weather_name):
            ctx.ignore_physical_immunity = True


class MeleeWarfareSkill(Skill):
    ai_optional_choice_owned = True
    requires_damage_choice = True
    requires_initial_turn_choice = True

    def __init__(self) -> None:
        super().__init__("melee_warfare", "白兵战",
                         "每个敌方英雄轮初可开关一次白兵战；开启时所有单位不能用技能，物免无效。",
                         target_mode="self")

    def owned_weather(self, battle: Battle, actor: Unit) -> MeleeWarfareWeather | None:
        return next((effect for effect in battle.field_effects
                     if isinstance(effect, MeleeWarfareWeather)
                     and effect.source_unit_id == actor.unit_id), None)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "白兵战仅在敌方英雄轮开始时通过开关选择使用。"

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("白兵战只能在敌方英雄轮开始时开关。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        actor = self.owner
        if not _present(actor) or active_unit.player_id == actor.player_id:
            return
        if battle.winner is not None or getattr(actor, "_melee_warfare_prompt_turn", None) == battle.turn_number:
            return
        actor._melee_warfare_prompt_turn = battle.turn_number
        is_on = self.owned_weather(battle, actor) is not None
        choice = battle.optional_position_choice(
            actor, ["use"], action_name="关闭白兵战？" if is_on else "开启白兵战？",
            kind="optional_skill_use",
            choice_context={"skill_code": self.code, "source_unit_id": actor.unit_id,
                            "active_enemy_id": active_unit.unit_id, "turn_on": not is_on})
        if choice != "use":
            return
        if is_on:
            battle.remove_field_effect(self.owned_weather(battle, actor))
        else:
            battle.add_field_effect(MeleeWarfareWeather(actor.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} {'关闭' if is_on else '开启'}白兵战。", source=actor)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (actor is not self.owner or choice != "use" or prompt.get("kind") != "optional_skill_use"
                or context.get("skill_code") != self.code):
            return None
        active_enemy_id = str(context.get("active_enemy_id") or "")

        def blocked_skill_value(unit: Unit) -> float:
            if not _present(unit):
                return 0.0
            value = 0.0
            for skill in unit.skills:
                if skill is self or (skill.code == "royal_horse" and _owned_horse(battle, unit)):
                    continue
                if skill.cooldown_remaining > 0 or (skill.max_uses_per_battle is not None
                        and skill.uses_this_battle >= skill.max_uses_per_battle):
                    continue
                weight = 4.0 if skill.timing == "active" else 3.0
                value += weight
            return value * (1.5 if unit.unit_id == active_enemy_id else 1.0)

        enemy_value = sum(blocked_skill_value(unit)
                          for unit in battle.player_units(2 if actor.player_id == 1 else 1))
        friendly_value = sum(blocked_skill_value(unit)
                             for unit in battle.player_units(actor.player_id))
        net_value = enemy_value - friendly_value
        return net_value if context.get("turn_on") else -net_value


class CommanderAuraTrait(Trait):
    ai_optional_choice_owned = True
    requires_damage_choice = True
    requires_initial_turn_choice = True

    def __init__(self) -> None:
        super().__init__("骑士号令", "周围友军每己方英雄轮初可付1魔回血1/4；周围5×5友军攻+1。")
        self.field: CommanderAttackAura | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None and self.field not in battle.field_effects:
            self.field = CommanderAttackAura(self.owner.unit_id)
            battle.add_field_effect(self.field, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field is not None:
            battle.remove_field_effect(self.field)
            self.field = None

    def _near(self, battle: Battle, unit: Unit, radius: int) -> bool:
        owner = self.owner
        return bool(_present(owner) and _present(unit) and unit is not owner
                    and unit.player_id == owner.player_id
                    and battle.distance_between_units(owner, unit) <= radius)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if not _present(owner) or active_unit.player_id != owner.player_id:
            return
        for ally in list(battle.player_units(owner.player_id)):
            if (not self._near(battle, ally, 1) or ally.current_mana < 1
                    or ally.current_hp >= ally.max_health):
                continue
            choice = battle.optional_position_choice(
                ally, ["use"], action_name=f"{ally.name} 支付1魔回复1/4血？",
                kind="optional_skill_use",
                choice_context={"source_unit_id": owner.unit_id,
                                "commander_aura_heal": ally.unit_id})
            if choice == "use" and ally.current_mana >= 1:
                ally.spend_mana(1)
                battle.heal(HealContext(source=owner, target=ally, amount=0.25,
                                        action_name="骑士号令"))

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        owner = self.owner
        if (choice != "use" or prompt.get("kind") != "optional_skill_use"
                or context.get("commander_aura_heal") != actor.unit_id
                or owner is None or context.get("source_unit_id") != owner.unit_id):
            return None
        return 32.0 if self._near(battle, actor, 1) and actor.current_mana >= 1 and actor.current_hp < actor.max_health else -100.0


class CommanderAttackAura(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("指挥骑士攻势", "周围5×5其他己方单位攻+1。")
        self.source_unit_id = source_unit_id

    def affected_cells(self, battle: Battle) -> list[Position]:
        from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
        owner = battle.units.get(self.source_unit_id)
        return square_around_cells(battle, battle.unit_cells(owner), 2) if _present(owner) else []

    def modify_unit_stat(self, battle: Battle, unit: Unit, stat_name: str, value: float) -> float:
        owner = battle.units.get(self.source_unit_id)
        return (value + 1 if stat_name == "attack" and _present(owner) and _present(unit)
                and unit is not owner and unit.player_id == owner.player_id
                and battle.distance_between_units(owner, unit) <= 2
                and not owner.innate_traits_suppressed() else value)
