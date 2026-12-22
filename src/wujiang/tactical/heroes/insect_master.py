"""R075 虫师。仁 and the four insects in its summon chain."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    FlyingTrait, PassiveProtectionSkill, StealthSkill, ensure_distance, ensure_enemy,
    is_mana_drain_immune, payload_position, payload_target_unit,
)
from wujiang.tactical.heroes.f_warrior import FLargeManaDrainSkill
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def insect_root(battle: Battle, insect: Unit) -> Unit | None:
    """Find the original caster through a bug produced by the mist bug."""
    seen: set[str] = set()
    cursor: Unit | None = insect
    while cursor is not None and cursor.summoner_id and cursor.unit_id not in seen:
        seen.add(cursor.unit_id)
        cursor = battle.units.get(cursor.summoner_id)
    return cursor if cursor is not None and cursor.hero_code == "excel_r075" else None


class InsectDamageField(BattleFieldEffect):
    def __init__(self, source_id: str) -> None:
        super().__init__("虫师免伤", "虫师的召唤链每次实际受伤有1/2概率取消。")
        self.source_id = source_id

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        source = battle.units.get(self.source_id)
        if (source is None or not source.alive or source.innate_traits_suppressed()
                or ctx.raw_damage is None or ctx.raw_damage <= 0
                or ctx.target is source or insect_root(battle, ctx.target) is not source):
            return
        ctx.complete_block_chance = max(ctx.complete_block_chance, 0.5)
        ctx.complete_block_label = "虫师免伤"


class InsectDamageCoin(Trait):
    def __init__(self) -> None:
        super().__init__("虫师免伤", "自己的召唤链每次将受实际伤害有1/2概率取消该段伤害。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and not any(isinstance(effect, InsectDamageField)
                                         and effect.source_id == owner.unit_id
                                         for effect in battle.field_effects):
            battle.add_field_effect(InsectDamageField(owner.unit_id), source=owner)


class InsectUnit(AbstractHero):
    role = "召唤物"
    attribute = "土"
    race = "虫人"
    level = 1
    raw_skill_text = ""
    raw_trait_text = "虫师召唤链每次受到伤害时有1/2概率取消"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_traits(self) -> list[Trait]:
        return []


class CicadaSkillLock(StatusEffect):
    def __init__(self) -> None:
        super().__init__("巨蝉封技", "接下来两个本人进攻轮不能使用技能。",
                         duration=2, tick_scope="owner_turn_end")

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        return (True, "巨蝉封技期间不能使用技能。") if actor is self.owner else (False, "")


class CicadaAttackLock(Trait):
    def __init__(self) -> None:
        super().__init__("巨蝉啸声", "被巨蝉普攻命中的单位两本人轮不能使用技能。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if actor is not self.owner or missed:
            return
        for ctx in damage_contexts:
            target = ctx.target
            if ctx.cancelled or target is None or not target.alive or target.player_id == actor.player_id:
                continue
            prior = target.get_status("巨蝉封技")
            if prior is not None:
                target.remove_status(prior, battle)
            target.add_status(CicadaSkillLock(), source=actor)
            battle.log_public_event(f"{target.name} 被巨蝉命中，两轮不能使用技能。",
                                    source=actor, target=target)


class GiantCicada(InsectUnit):
    hero_code = "insect_master_cicada"
    hero_name = "巨蝉"
    base_stats = Stats(attack=0, defense=4, speed=4, attack_range=3, mana=0)
    stat_minimums = {"attack": 0.0, "mana": 0.0}
    raw_trait_text = "飞行；可乘骑；普攻对象两轮不能使用技能；虫师免伤"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [*super().build_traits(), FlyingTrait(), CicadaAttackLock()]


class BitterManaDrain(FLargeManaDrainSkill):
    def __init__(self) -> None:
        super().__init__()
        self.description = "吸魔（大）：选距比普通吸魔多一格；实际吸取的魔回复原召唤者。"

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_enemy(actor, target)
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            ensure_distance(actor, target, self.direct_unit_target_range(battle, actor, payload))
        ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                     is_hostile=True, record_effect_on_validation=False)
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=target)
            return
        if is_mana_drain_immune(target):
            battle.log_public_event(f"{target.name} 无法被吸魔。", source=actor, target=target)
            return
        lost = target.drain_mana(1.0)
        root = insect_root(battle, actor)
        if root is not None and root.alive:
            root.gain_mana(lost)
        if lost > 0:
            battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 吸取 {target.name} 的 {lost} 魔，交给召唤者。",
                                source=actor, target=target)


class BitterBug(InsectUnit):
    hero_code = "insect_master_bitter_bug"
    hero_name = "苦虫"
    base_stats = Stats(attack=1, defense=3, speed=4, attack_range=2, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = "吸魔（大）；实际吸魔回复召唤者"

    def build_skills(self) -> list[Skill]:
        return [BitterManaDrain()]


class OneUseBugStealth(StealthSkill):
    def __init__(self) -> None:
        super().__init__()
        self.mana_cost = 0.0
        self.max_uses_per_battle = 1
        self.description = "本场一次免费隐身；首次普攻或施技后解除。"


class StrangeBug(InsectUnit):
    hero_code = "insect_master_strange_bug"
    hero_name = "怪虫"
    base_stats = Stats(attack=3, defense=4, speed=4, attack_range=1, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = "可隐身一次"

    def build_skills(self) -> list[Skill]:
        return [OneUseBugStealth()]


class FreeMistProtection(PassiveProtectionSkill):
    def __init__(self) -> None:
        super().__init__()
        self.mana_cost = 0.0
        self.description = "每本人进攻轮可免费保护一次。"


def insect_cells(battle: Battle, actor: Unit, insect_cls: type[InsectUnit]) -> list[Position]:
    if actor.position is None:
        return []
    probe = insect_cls(actor.player_id)
    body = set(battle.unit_cells(actor))
    return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                   if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))


class MistBugAutoSpawn(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def public_choice_references(self, context, options):
        if context.get("source_unit_id") != self.owner.unit_id:
            return {}
        insects = {"bitter": BitterBug, "strange": StrangeBug}
        return {key: ("summon", None, insects[key.partition(":")[0]])
                for key in options if key.partition(":")[0] in insects}

    def __init__(self) -> None:
        super().__init__("喷霞虫繁殖", "每个本人进攻轮末选一只苦虫或怪虫在周围合法格免费召唤。")

    def options(self, battle: Battle, owner: Unit) -> list[str]:
        return [f"{kind}:{cell.x},{cell.y}"
                for kind, cls in (("bitter", BitterBug), ("strange", StrangeBug))
                for cell in insect_cells(battle, owner, cls)]

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or owner.player_id != ended_player_id
                or owner not in battle.current_turn_bundle_units()):
            return
        options = self.options(battle, owner)
        if not options:
            battle.log_public_event(f"{owner.name} 周围无合法虫群落格。", source=owner)
            return
        labels = {option: f"{'苦虫' if option.startswith('bitter:') else '怪虫'} {option.split(':')[1]}"
                  for option in options}
        choice = battle.optional_position_choice(
            owner, options, action_name="喷霞虫轮末产虫", kind="optional_unit_selection",
            choice_context={"source_unit_id": owner.unit_id, "option_labels": labels})
        if choice not in options:
            return
        kind, coords = choice.split(":", 1)
        x, y = (int(part) for part in coords.split(","))
        child_cls = BitterBug if kind == "bitter" else StrangeBug
        cell = Position(x, y)
        if cell in insect_cells(battle, owner, child_cls):
            child = child_cls(owner.player_id)
            battle.summon_unit(child, cell, summoner=owner)
            battle.log_public_event(f"{owner.name} 免费繁殖 {child.name}。", source=owner, target=child)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        owner = self.owner
        if (owner is None or actor is not owner or prompt.get("kind") != "optional_unit_selection"
                or (prompt.get("choice_context") or {}).get("source_unit_id") != owner.unit_id
                or choice not in self.options(battle, owner)):
            return None
        kind, coords = choice.split(":", 1)
        x, y = (int(part) for part in coords.split(","))
        nearest = min((battle.unit_distance_to_cell(enemy, Position(x, y))
                       for enemy in battle.enemy_units(owner.player_id)
                       if enemy.alive and not enemy.banished and enemy.position is not None), default=8)
        enemy_mana = any(enemy.current_mana > 0 for enemy in battle.enemy_units(owner.player_id)
                         if enemy.alive and not enemy.banished)
        return (55 if kind == "bitter" and enemy_mana else 35 if kind == "strange" else 15) + max(0, 5-nearest)*5


class MistBug(InsectUnit):
    hero_code = "insect_master_mist_bug"
    hero_name = "幻虫。喷霞虫"
    base_stats = Stats(attack=4, defense=5, speed=0, attack_range=4, mana=0)
    stat_minimums = {"speed": 0.0, "mana": 0.0}
    footprint_width = 2
    footprint_height = 2
    raw_skill_text = "每本人轮保护一次；每本人进攻轮末免费召一只苦虫或怪虫"

    def build_skills(self) -> list[Skill]:
        return [FreeMistProtection()]

    def build_traits(self) -> list[Trait]:
        return [*super().build_traits(), MistBugAutoSpawn()]


class InsectSummonSkill(SummonFollowerSkill):
    @property
    def public_summon_type(self):
        return self.insect_cls

    target_cells_are_geometry_only = True
    summons_units_on_use = True
    insect_cls: type[InsectUnit]
    ai_base_value = 45.0

    def __init__(self) -> None:
        super().__init__()
        self.max_uses_per_turn = None

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        return insect_cells(battle, actor, self.insect_cls)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, TypeError, ValueError):
            return -1000.0
        existing = sum(unit.alive and not unit.banished and unit.hero_code == self.insect_cls.hero_code
                       and insect_root(battle, unit) is actor for unit in battle.all_units())
        nearest = min((battle.unit_distance_to_cell(enemy, cell)
                       for enemy in battle.enemy_units(actor.player_id)
                       if enemy.alive and not enemy.banished and enemy.position is not None), default=8)
        return self.ai_base_value + max(0, 5-nearest)*6 - existing*34

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的{self.name}落格已失效。", source=actor)
            return
        child = self.insect_cls(actor.player_id)
        if child.is_mount:
            child.mount_owner_id = actor.unit_id
        battle.summon_unit(child, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤 {child.name}。", source=actor, target=child)


class SummonCicada(InsectSummonSkill):
    insect_cls = GiantCicada
    ai_base_value = 48.0

    def __init__(self) -> None:
        super().__init__()
        self.code, self.name = "giant_cicada", "巨蝉"
        self.description = "在外邻合法格免费召唤飞行可乘骑巨蝉；其普攻封技两轮。"


class SummonBitterBug(InsectSummonSkill):
    insect_cls = BitterBug
    ai_base_value = 41.0

    def __init__(self) -> None:
        super().__init__()
        self.code, self.name, self.mana_cost = "bitter_bug", "苦虫", 0.5
        self.description = "费0.5魔，外邻合法格召苦虫；大吸魔回给虫师。"

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        enemy_mana = any(enemy.current_mana > 0 for enemy in battle.enemy_units(actor.player_id)
                         if enemy.alive and not enemy.banished)
        return value if enemy_mana and actor.current_mana < actor.max_mana() else min(value, -100.0)


class SummonStrangeBug(InsectSummonSkill):
    insect_cls = StrangeBug
    ai_base_value = 45.0

    def __init__(self) -> None:
        super().__init__()
        self.code, self.name, self.mana_cost = "strange_bug", "怪虫", 0.5
        self.description = "费0.5魔，外邻合法格召怪虫；每只可免费隐身一次。"


class SummonMistBug(InsectSummonSkill):
    insect_cls = MistBug
    ai_base_value = 132.0

    def __init__(self) -> None:
        super().__init__()
        self.code, self.name = "mist_bug", "幻虫。喷霞虫"
        self.max_uses_per_battle = 1
        self.description = "本场一次，外邻合法格召2×2喷霞虫；每本人轮可保护一次且轮末免费产一虫。"
