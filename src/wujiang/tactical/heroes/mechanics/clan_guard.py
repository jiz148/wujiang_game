"""Shared optional lethal substitution for the named Purple Flame clan."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, BattleFieldEffect, DamageContext, Trait, Unit


def present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def clan_neighbors(battle: Battle, owner: Unit) -> list[Unit]:
    return [unit for unit in battle.all_units()
            if unit is not owner and present(unit)
            and ("六武冢" in unit.name or "紫炎" in unit.name)
            and battle.distance_between_units(owner, unit) <= 5]


class ClanLethalGuardField(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("六武冢代受", "周围11×11同族受到真正致命伤时可由本体代受。")
        self.source_unit_id = source_unit_id

    def eligible_guard_target(self, battle: Battle, ctx: DamageContext) -> Unit | None:
        owner = battle.units.get(self.source_unit_id)
        if (not present(owner) or owner.innate_traits_suppressed() or ctx.target is owner
                or ctx.target not in clan_neighbors(battle, owner)):
            return None
        return owner

    def lethal_damage_substitute(self, battle: Battle, ctx: DamageContext,
                                *, clone_destruction: bool = False) -> Unit | None:
        owner = self.eligible_guard_target(battle, ctx)
        if owner is None:
            return None
        choice = battle.optional_position_choice(
            owner, ["protect"], action_name="六武冢代受致命伤", kind="optional_unit_selection",
            choice_context={"target_unit_id": ctx.target.unit_id,
                            "source_unit_id": owner.unit_id,
                            "damage": ctx.raw_damage, "clone_destruction": clone_destruction,
                            "option_labels": {"protect": f"代替{ctx.target.name}承受该次破坏"}},
        )
        return owner if choice == "protect" else None


class ClanGuardTraitBase(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self, name: str, description: str) -> None:
        super().__init__(name, description)
        self.field: ClanLethalGuardField | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = ClanLethalGuardField(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)

    def on_restored_by_apocalypse(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "optional_unit_selection" or actor is not self.owner
                or context.get("source_unit_id") != actor.unit_id or choice != "protect"):
            return None
        target = battle.units.get(str(context.get("target_unit_id") or ""))
        if target is None or target.player_id != actor.player_id:
            return -100.0
        damage = float(context.get("damage") or actor.current_hp)
        if context.get("clone_destruction"):
            damage = actor.current_hp
        saved = target.level * (42.0 if not target.is_summon and not target.is_clone else 8.0)
        sacrifice = actor.level * (45.0 if damage >= actor.current_hp else 10.0)
        return saved - sacrifice - damage * 12.0
