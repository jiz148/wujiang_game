"""R269 Blade Swordsman: adjacent trait silence and lone-hero bonuses."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.engine.core import (
    Battle, BattleFieldEffect, DamageContext, Position, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and unit.position is not None and not unit.banished


def _true_hero(unit: Unit) -> bool:
    return not unit.is_summon and not unit.is_clone and not is_army_soldier(unit)


class BladeNullAura(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("刀锋无效化", "身体相邻8格内双方其他单位的特性视为无；技能和普通行动保留。")
        self.source_unit_id = source_unit_id

    def _source(self, battle: Battle) -> Unit | None:
        return battle.units.get(self.source_unit_id)

    def covers(self, battle: Battle, unit: Unit) -> bool:
        source = self._source(battle)
        return (_present(source) and _present(unit) and unit is not source
                and unit.hero_code != "excel_r269"
                and battle.distance_between_units(source, unit) <= 1)

    def suppresses_unit_traits(self, battle: Battle, unit: Unit, *, projected: bool = False) -> bool:
        return self.covers(battle, unit)

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = self._source(battle)
        if not _present(source):
            return []
        own = set(battle.unit_cells(source))
        return sorted({cell for origin in own for cell in battle.neighbors(origin)
                       if cell not in own}, key=lambda cell: (cell.y, cell.x))

    def sync_bound_trait_flags(self, battle: Battle, units: list[Unit] | None = None) -> None:
        """Recompute native flight/pass-through flags changed by this position aura."""
        from wujiang.tactical.heroes.common import FlyingTrait
        for unit in units if units is not None else battle.all_units():
            if any(isinstance(trait, FlyingTrait) for trait in unit.traits):
                FlyingTrait.refresh_flight_state(unit)
            elif any(getattr(trait, "grants_pass_through", False) for trait in unit.traits):
                unit.ignore_units_while_moving = (not unit.innate_traits_suppressed()
                                                  or any(getattr(status, "provides_temporary_flight", False)
                                                         for status in unit.statuses))

    def on_unit_entered(self, battle: Battle, unit: Unit) -> None:
        self.sync_bound_trait_flags(battle, [unit])

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        self.sync_bound_trait_flags(battle, None if ctx.unit.unit_id == self.source_unit_id else [ctx.unit])


class BladeNullAuraTrait(Trait):
    def __init__(self) -> None:
        super().__init__("刀锋无效化", "自身相邻8格内双方其他单位的特性暂视为无。")
        self.field: BladeNullAura | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = BladeNullAura(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)
        self.field.sync_bound_trait_flags(battle)

    def on_restored_by_apocalypse(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
            self.field.sync_bound_trait_flags(battle)
        self.field = None


class BladeLoneHeroTrait(Trait):
    def __init__(self) -> None:
        super().__init__("独行剑士", "没有其他己方真武将时攻守速+1、普攻破魔，并于本人轮初自然回魔。")

    def _alone(self, battle: Battle | None = None) -> bool:
        owner = self.owner
        if owner is None:
            return False
        if battle is None:
            ref = getattr(owner, "_battle_ref", None)
            battle = ref() if ref is not None else None
        if battle is None:
            return False
        return not any(unit is not owner and _present(unit) and _true_hero(unit)
                       for unit in battle.player_units(owner.player_id))

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense", "speed"} and self._alone() else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None and self._alone(battle):
            gained = self.owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{self.owner.name} 独行自然回魔{gained:g}。",
                                        source=self.owner, target=self.owner)

    def _pierces(self, source: Unit | None, is_skill: bool, tags: set[str]) -> bool:
        return source is self.owner and not is_skill and "attack" in tags and self._alone()

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._pierces(ctx.actor, ctx.is_skill, ctx.tags):
            ctx.ignore_shield = True

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._pierces(ctx.source, ctx.is_skill, ctx.tags):
            ctx.ignore_shield = True


class BladeAIPolicy(HeroAIPolicy):
    def aura_move_score_bonus(self, battle: Battle, actor: Unit,
                              destination: Position) -> float:
        if actor.position is None:
            return 0.0
        old = actor.position
        delta = 0.0
        for unit in battle.all_units():
            if unit is actor or not _present(unit) or unit.hero_code == "excel_r269":
                continue
            now = battle.distance_between_units(actor, unit) <= 1
            after = any(cell.distance_to(destination) <= 1 for cell in battle.unit_cells(unit))
            if now == after:
                continue
            value = min(3, len(unit.traits)) * (16.0 if unit.player_id != actor.player_id else -18.0)
            delta += value if after else -value
        return delta
