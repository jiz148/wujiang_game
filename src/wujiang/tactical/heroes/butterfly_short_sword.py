"""R273 Butterfly Short Sword: a living one-use equipment that returns on host loss."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.engine.core import Battle, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import (
    DashMoveSkill, MagicImmunityStatus, StatModifierStatus, payload_position,
)
from wujiang.tactical.heroes.mechanics.puppet_equipment import PuppetEquipSkill, PuppetEquipmentTrait


class ButterflyReturnProtection(MagicImmunityStatus):
    """Jinchi defined invincibility as magic and physical immunity only."""

    def __init__(self) -> None:
        super().__init__(source_name="蝶剑回场", duration=1)
        self.name = "蝶剑回场无敌"
        self.description = "本全局回合内魔免、物免。"
        self.tick_scope = "any_turn_end"

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner


class ButterflyAlliedHeroImmunity(Trait):
    def __init__(self) -> None:
        super().__init__("同伴守护", "在场上有其他己方武将时，本体魔免。")

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        return (unit is self.owner and unit.position is not None and not unit.banished
                and any(other is not unit and other.player_id == unit.player_id
                        and other.alive and other.position is not None and not other.banished
                        and not other.is_summon and not other.is_clone and not is_army_soldier(other)
                        for other in battle.all_units()))


class ButterflyWingbeatSkill(DashMoveSkill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("butterfly_wingbeat", "振翅", "每本人轮一次；直线飞行恰好3格。",
                         max_distance=3, exact_distance=3, mana_cost=0,
                         max_uses_per_turn=1, straight_only=True, ignore_units=True)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.position is None:
            return -1000.0
        try:
            landing = payload_position(payload)
        except (KeyError, TypeError, ValueError):
            return -1000.0
        if landing not in battle.reachable_positions(
                actor, max_distance=3, exact_distance=3, straight_only=True, ignore_units=True):
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and not enemy.banished]
        if not enemies:
            return -100.0
        before = min(battle.unit_distance_to_cell(enemy, actor.position) for enemy in enemies)
        after = min(battle.unit_distance_to_cell(enemy, landing) for enemy in enemies)
        danger = sum(15.0 for enemy in enemies
                     if battle.unit_distance_to_cell(enemy, landing)
                     <= enemy.targeting_range() + enemy.normal_move_distance())
        return (before - after) * 18.0 - danger - 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ButterflyHostStatus(StatModifierStatus):
    """One attached sword; its owner receives the granted move, not the sword."""
    requires_damage_choice = True

    def __init__(self, sword: Unit) -> None:
        super().__init__(f"蝶之短剑·{sword.unit_id}", attack_delta=1,
                         description="攻+1；每本人轮一次直线飞行3格。")
        self.sword_id = sword.unit_id
        self.released = False
        self.wingbeat = ButterflyWingbeatSkill()

    def bind(self, owner: Unit) -> ButterflyHostStatus:
        super().bind(owner)
        self.wingbeat.bind(owner)
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return (self.wingbeat,)

    def attached_sword(self, battle: Battle) -> Unit | None:
        sword = battle.units.get(self.sword_id)
        if (sword is None or not sword.alive or self.owner is None
                or getattr(sword, "equipped_to_id", None) != self.owner.unit_id):
            return None
        return sword

    def legal_return_cells(self, battle: Battle, sword: Unit) -> list[Position]:
        host = self.owner
        center = (getattr(host, "last_position", None) or host.position) if host else None
        if center is None:
            return []
        return [Position(x, y) for y in range(max(0, center.y - 5), min(battle.height, center.y + 6))
                for x in range(max(0, center.x - 5), min(battle.width, center.x + 6))
                if battle.can_place_unit(sword, Position(x, y), ignore=host, mover=sword)]

    def _release_after_host_loss(self, battle: Battle) -> None:
        if self.released:
            return
        self.released = True
        sword = self.attached_sword(battle)
        host = self.owner
        if sword is None or host is None:
            return
        choices = self.legal_return_cells(battle, sword)
        sword.equipped_to_id = None
        if not choices:
            sword.alive = False
            sword.position = getattr(host, "last_position", None) or host.position
            battle.capture_destruction_position(sword)
            if sword.unit_id not in {unit.unit_id for unit in battle.destroyed_units}:
                battle.destroyed_units.append(sword)
            battle.remove_unit(sword)
            return
        options = [f"{cell.x},{cell.y}" for cell in choices]
        selected = (battle.optional_position_choice(
            sword, options, action_name="蝶之短剑：选择11×11回场落格",
            kind="required_placement", choice_context={"butterfly_return": True,
                                                       "source_unit_id": sword.unit_id,
                                                       "placement_cells": [cell.to_dict() for cell in choices]})
            if getattr(battle, "_damage_choice_active", False)
            and not getattr(battle, "_ai_probe_active", False) else options[0])
        if selected not in options:
            return
        x, y = (int(part) for part in selected.split(",", 1))
        sword.position = Position(x, y)
        for skill in sword.skills:
            if skill.max_uses_per_battle is not None:
                skill.uses_this_battle = 0
                skill.uses_this_turn = 0
                skill.cooldown_remaining = 0
        sword.add_status(ButterflyReturnProtection(), source=sword)
        battle.log_public_event(f"{sword.name} 在 {host.name} 毁灭后回场，大招重置并获得本回合双免。",
                                source=sword, target=host)

    def on_owner_removed(self, battle: Battle) -> None:
        self._release_after_host_loss(battle)

    def on_removed(self, battle: Battle) -> None:
        self._release_after_host_loss(battle)

    def sync_linked_state(self, battle: Battle) -> None:
        if self.owner is not None and self in self.owner.statuses and self.attached_sword(battle) is None:
            self.owner.remove_status(self, battle)


class ButterflyEquipmentTrait(PuppetEquipmentTrait):
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("蝶之短剑装备")
        self.description = "作为不占格道具时，宿主攻+1并可每本人轮振翅一次。"

    def make_host_status(self, sword: Unit) -> ButterflyHostStatus:
        return ButterflyHostStatus(sword)

    def ai_equipment_value(self, battle: Battle, host: Unit) -> float:
        return 40.0 + host.stat("attack") * 3.0

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or not (prompt.get("choice_context") or {}).get("butterfly_return"):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (AttributeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        danger = sum(20.0 for enemy in enemies
                     if cell.distance_to(enemy.position) <= enemy.targeting_range() + enemy.normal_move_distance())
        reach = min((cell.distance_to(enemy.position) for enemy in enemies), default=8)
        return 15.0 - danger - reach


class ButterflyEquipSkill(PuppetEquipSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "butterfly_equip"
        self.name = "装备"
        self.description = "本战一次；范内选己方单位，化为不占格短剑；宿主攻+1并获得振翅。"
        self.timing = "active"
        self.max_uses_per_battle = 1


class ButterflySwordAIPolicy(HeroAIPolicy):
    """Set up an equip window before the fragile sword pursues enemies."""

    @staticmethod
    def _equip_setup_value(battle: Battle, actor: Unit, destination: Position) -> float:
        skill = actor.skill_map().get("butterfly_equip")
        if (skill is None or skill.uses_this_battle or actor.position is None
                or getattr(actor, "equipped_to_id", None)):
            return 0.0
        allies = [unit for unit in battle.all_units()
                  if unit is not actor and unit.player_id == actor.player_id
                  and unit.alive and unit.position is not None and not unit.banished]
        if not allies:
            return 0.0
        current = min((actor.position.distance_to(cell) for ally in allies
                       for cell in battle.unit_cells(ally)), default=99)
        nearby = min((destination.distance_to(cell) for ally in allies
                      for cell in battle.unit_cells(ally)), default=99)
        if current <= actor.targeting_range():
            return 0.0
        if nearby <= actor.targeting_range():
            return 140.0
        return max(0.0, current - nearby) * 24.0

    def normal_move_candidate_score(self, battle: Battle, actor: Unit,
                                    destination: Position, profile: Any,
                                    score: float, shared: Any) -> float | None:
        return score + self._equip_setup_value(battle, actor, destination)

    def lightweight_normal_move_payload(self, battle: Battle, actor: Unit,
                                        cells: list[Position], *, retreating: bool = False) -> dict | None:
        if retreating:
            return None
        value, destination = max(((self._equip_setup_value(battle, actor, cell), cell)
                                  for cell in cells), default=(0.0, None), key=lambda pair: pair[0])
        if value <= 0 or destination is None:
            return None
        return {"type": "move", "unit_id": actor.unit_id, "x": destination.x, "y": destination.y}
