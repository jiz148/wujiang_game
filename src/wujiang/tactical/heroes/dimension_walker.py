"""R115 异次元行者: movable portal network and per-portal gravity pulls."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, QueuedAction, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_candidate_plan import TargetDestinationCandidates
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import FlagStatus, InstantMoveReactionMixin, StealthSkill, payload_position, positions_to_dict
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _portals(battle: Battle, *, large: bool) -> list[Unit]:
    cls = LargeDimensionPortal if large else DimensionPortal
    return [unit for unit in battle.all_units() if isinstance(unit, cls) and _present(unit)]


def _neighbor_cells(battle: Battle, unit: Unit) -> list[Position]:
    body = set(battle.unit_cells(unit))
    return sorted(set(square_around_cells(battle, body, 1)) - body,
                  key=lambda cell: (cell.y, cell.x))


def _landing_cells(battle: Battle, unit: Unit, portal: Unit) -> list[Position]:
    return [cell for cell in _neighbor_cells(battle, portal)
            if cell != unit.position and battle.can_place_unit(unit, cell, ignore=unit, mover=unit)]


def _near(battle: Battle, first: Unit, second: Unit) -> bool:
    return _present(first) and _present(second) and battle.distance_between_units(first, second) == 1


class PortalStealthOnce(StealthSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "portal_stealth"
        self.description = "本场一次；不费魔进入隐身，直到首次普攻或使用其他技能。"
        self.mana_cost = 0
        self.max_uses_per_battle = 1


class DimensionPortal(AbstractHero):
    hero_code = "dimension_portal"
    hero_name = "传送点"
    role = "召唤物"
    attribute = "暗"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=1, speed=5, attack_range=1, mana=0)
    stat_minimums = {"attack": 0}
    raw_skill_text = "隐身一次"
    raw_trait_text = "异次元行者的可移动传送锚点"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [PortalStealthOnce()]

    def build_traits(self) -> list[Trait]:
        return []


class LargePortalAuraStatus(StatusEffect):
    def __init__(self, portal_id: str) -> None:
        super().__init__("大传送点通路", "周围单位每本人回合一次可传送至另一大传送点旁。")
        self.portal_id = portal_id
        self.transfer_skill = LargePortalTransfer()

    def bind(self, owner: Unit) -> LargePortalAuraStatus:
        super().bind(owner)
        self.transfer_skill.bind(owner)
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return (self.transfer_skill,)


class LargePortalAuraTrait(Trait):
    def __init__(self) -> None:
        super().__init__("大传送点通路", "动态向周围单位授予跨大传送点技能。")

    def _clear(self, battle: Battle) -> None:
        portal = self.owner
        if portal is None:
            return
        for unit in list(battle.all_units()):
            for status in tuple(unit.statuses):
                if isinstance(status, LargePortalAuraStatus) and status.portal_id == portal.unit_id:
                    unit.remove_status(status, battle)

    def on_owner_removed(self, battle: Battle) -> None:
        self._clear(battle)

    def sync_linked_state(self, battle: Battle) -> None:
        portal = self.owner
        if portal is None:
            return
        for unit in list(battle.all_units()):
            attached = next((status for status in unit.statuses
                             if isinstance(status, LargePortalAuraStatus)
                             and status.portal_id == portal.unit_id), None)
            eligible = unit is not portal and _near(battle, unit, portal)
            if eligible and attached is None:
                unit.add_status(LargePortalAuraStatus(portal.unit_id), source=portal)
            elif not eligible and attached is not None:
                unit.remove_status(attached, battle)


class LargeDimensionPortal(AbstractHero):
    hero_code = "dimension_large_portal"
    hero_name = "大传送点"
    role = "召唤物"
    attribute = "暗"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=999, speed=0, attack_range=1, mana=0)
    stat_minimums = {"attack": 0, "speed": 0}
    raw_skill_text = ""
    raw_trait_text = "守无限；周围单位获得大传送点通路"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.cannot_attack = True
        self.cannot_move = True
        self.cannot_use_skills = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [LargePortalAuraTrait()]


class PortalSummonSkill(SummonFollowerSkill):
    portal_type: type[Unit] = DimensionPortal

    @property
    def public_summon_type(self):
        return self.portal_type

    def __init__(self) -> None:
        super().__init__()
        self.code = "dimension_portal"
        self.name = "传送点"
        self.description = "费0.5魔；在本人外邻合法格召唤攻0守1速5、可隐身一次的传送点。"
        self.mana_cost = 0.5
        self.max_uses_per_turn = None

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = self.portal_type(actor.player_id)
        return [cell for cell in _neighbor_cells(battle, actor)
                if battle.can_place_unit(probe, cell)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        existing = [unit for unit in _portals(battle, large=False)
                    if unit.summoner_id == actor.unit_id]
        return value + (14.0 if existing else 0.0) - 10.0 * len(existing)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的传送点落格已失效。", source=actor)
            return
        portal = self.portal_type(actor.player_id)
        battle.summon_unit(portal, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 在({cell.x},{cell.y})建立{portal.name}。", source=actor, target=portal)


class LargePortalSummonSkill(PortalSummonSkill):
    portal_type = LargeDimensionPortal

    def __init__(self) -> None:
        super().__init__()
        self.code = "dimension_large_portal"
        self.name = "大传送点"
        self.description = "本场最多两次；在本人外邻合法格建立守无限的大传送点，周围单位获得跨点技能。"
        self.mana_cost = 0
        self.max_uses_per_battle = 2

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        return value + (32.0 if _portals(battle, large=True) else 10.0)


class PortalTeleportBase(Skill):
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    large = False

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.cannot_move:
            return []
        return sorted({cell for portal in _portals(battle, large=self.large)
                       for cell in _landing_cells(battle, actor, portal)},
                      key=lambda cell: (cell.y, cell.x))

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Position:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError(f"{self.name}需要选择传送点旁合法落格。")
        return cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_move:
            return False, "当前不能移动或传送。"
        if not self.destinations(battle, actor):
            return False, "没有可抵达的传送点落格。"
        if payload and payload.get("x") is not None:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected(battle, actor, payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies or actor.position is None:
            return -8.0
        before = min(battle.distance_between_units(actor, unit) for unit in enemies)
        after = min(battle.unit_distance_to_cell(unit, cell) for unit in enemies)
        approach = (before - after) * 12.0
        escape = (after - before) * 14.0 if actor.current_hp <= actor.max_health / 2 else 0.0
        return max(approach, escape) + (9.0 if after <= actor.targeting_range() else 0.0) - 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            cell = self.selected(battle, actor, payload)
            battle.move_unit(actor, cell, via_skill=True, allow_anywhere=True,
                             tags={self.code, "teleport"})
        except ActionError:
            battle.log_public_event(f"{actor.name} 的{self.name}落格已失效。", source=actor)


class WalkerTeleport(InstantMoveReactionMixin, PortalTeleportBase):
    def __init__(self) -> None:
        super().__init__("dimension_teleport", "传送",
                         "随时；每本人回合额外免费一次，其余每次0.5魔，瞬移到任一传送点旁。",
                         mana_cost=0.5, timing="instant", target_mode="cell")
        self.last_free_turn = -1

    def _free(self, battle: Battle) -> bool:
        return self.last_free_turn != battle.turn_number and battle.unit_belongs_to_current_turn(self.owner)

    def queued_reaction_payload_metadata(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any]) -> dict[str, Any]:
        self.selected(battle, actor, payload)
        return {}

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0 if self._free(battle) else 0.5

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        free = self._free(battle)
        super().prepay_resources(battle, actor, payload)
        if free:
            self.last_free_turn = battle.turn_number

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_use_available"] = self._free(battle)
        result["mana_cost"] = self.mana_cost_for_payload(battle, actor, {})
        return result


class LargePortalTransfer(PortalTeleportBase):
    large = True

    def __init__(self) -> None:
        super().__init__("large_portal_transfer", "大传送点通路",
                         "每本人回合一次；在一座大传送点旁时瞬移到另一座大传送点旁。",
                         target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.cannot_move:
            return []
        origins = [portal for portal in _portals(battle, large=True) if _near(battle, actor, portal)]
        return sorted({cell for origin in origins for portal in _portals(battle, large=True)
                       if portal is not origin for cell in _landing_cells(battle, actor, portal)},
                      key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if getattr(actor, "large_portal_transfer_turn", -1) == battle.turn_number:
            return False, "本回合已使用大传送点通路。"
        return super().can_use(battle, actor, payload)

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        actor.large_portal_transfer_turn = battle.turn_number


class WalkerLargePierce(LargePierceSkill):
    def __init__(self) -> None:
        super().__init__()
        self.mana_cost = 1
        self.description = self.description.replace("费 1.5 魔", "费 1 魔")


def _gravity_pull(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    portal = battle.units.get(str(queued.payload.get("portal_id") or ""))
    target = battle.units.get(str(queued.payload.get("victim_id") or ""))
    if not isinstance(portal, DimensionPortal) or not _present(portal) or not _present(target):
        return
    recipient = piercing_nondamage_recipient(
        battle, actor, target, action_name="巨力空洞", code="gravity_void")
    if recipient is None:
        return
    if not _near(battle, recipient, portal):
        routes: list[tuple[int, int, int, Position, list[Position]]] = []
        for landing in _landing_cells(battle, recipient, portal):
            try:
                path = battle.find_path(recipient, landing,
                                        max_distance=battle.width * battle.height)
            except ActionError:
                continue
            routes.append((len(path), landing.y, landing.x, landing, path))
        for _, _, _, landing, path in sorted(routes):
            try:
                battle.move_unit(recipient, landing, via_skill=True, forced=True,
                                 max_distance=battle.width * battle.height, path=path[1:],
                                 tags={"gravity_void", "pull"})
                break
            except ActionError:
                continue
    recipient.add_status(FlagStatus("巨力空洞禁移", "cannot_move", duration=2,
                                   description="接下来两个本人回合不能移动。"), source=actor)
    battle.log_public_event(f"{recipient.name} 被{portal.name}牵引，禁移两个本人回合。",
                            source=actor, target=recipient)


class GravityVoid(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("gravity_void", "巨力空洞",
                         "每个传送点周围7×7的敌方单位分别受到可连锁破魔牵引，并禁移两轮。",
                         target_mode="self")

    def pairs(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Unit]]:
        return [(portal, target) for portal in _portals(battle, large=False)
                for target in battle.enemy_units(actor.player_id) if _present(target)
                and any(abs(cell.x - portal.position.x) <= 3 and abs(cell.y - portal.position.y) <= 3
                        for cell in battle.unit_cells(target))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or self.pairs(battle, actor) else (False, "传送点周围没有敌人。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = list(dict.fromkeys(target for _, target in self.pairs(battle, actor)))
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return list(dict.fromkeys(target for _, target in self.pairs(battle, actor)))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for unit in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(unit)]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = 0.0
        for portal, target in self.pairs(battle, actor):
            if target.magic_immunity or target.skill_non_damage_effects_blocked():
                continue
            distance = battle.distance_between_units(portal, target)
            lock = target.get_status("巨力空洞禁移")
            value += (22.0 if distance > 1 else 0.0)
            value += 26.0 if lock is None or (lock.duration or 0) < 2 else 0.0
            value += 12.0 if target.total_shields() else 0.0
        return value - 4.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        pairs = self.pairs(battle, actor)
        for index, (portal, target) in enumerate(pairs, 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"巨力空洞{index}", effect_code="gravity_void_pull",
                effect_resolver=_gravity_pull, payload={"portal_id": portal.unit_id,
                                                       "victim_id": target.unit_id,
                                                       "ignore_shield": True},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, segment_index=index, segment_count=len(pairs))


class TemporaryMobility(TargetDestinationCandidates, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_destination_fields = ("dest_x", "dest_y")
    is_displacement_skill = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("temporary_mobility", "临时移动装置",
                         "每本人回合一次；将普通传送点周围一位非本人的己方单位瞬移到另一普通点旁。",
                         max_uses_per_turn=1, target_mode="ally")

    def destinations_for(self, battle: Battle, actor: Unit, target: Unit) -> list[Position]:
        origins = [portal for portal in _portals(battle, large=False) if _near(battle, target, portal)]
        return sorted({cell for origin in origins for portal in _portals(battle, large=False)
                       if portal is not origin for cell in _landing_cells(battle, target, portal)},
                      key=lambda cell: (cell.y, cell.x))

    def choices(self, battle: Battle, actor: Unit) -> dict[str, list[Position]]:
        return {target.unit_id: cells for target in battle.player_units(actor.player_id)
                if target is not actor and _present(target)
                and (cells := self.destinations_for(battle, actor, target))}

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> tuple[Unit, Position]:
        target_id = str(payload.get("target_unit_id") or "")
        target = battle.units.get(target_id)
        if target is None or target_id not in self.choices(battle, actor):
            raise ActionError("临时移动装置须选择普通传送点旁的己方其他单位。")
        destination = payload_position(payload, "dest_x", "dest_y")
        if destination not in self.destinations_for(battle, actor, target):
            raise ActionError("临时移动装置的目的落格不合法。")
        return target, destination

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "没有可跨传送点移动的其他己方单位。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        return {"cells": positions_to_dict([cell for target_id in choices
                                              for cell in battle.unit_cells(battle.units[target_id])]),
                "target_unit_ids": list(choices), "secondary_cells": [], "requires_target": True,
                "destinations_by_target": {target_id: positions_to_dict(cells)
                                           for target_id, cells in choices.items()},
                "selection": {"mode": "unit_then_destination",
                              "cell_prompt": "先选普通传送点旁的己方单位，再选另一传送点旁的落格。"}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)[0]]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return battle.unit_cells(self.selected(battle, actor, payload)[0])

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target_id, "dest_x": cell.x, "dest_y": cell.y}
                for target_id, cells in self.choices(battle, actor).items() for cell in cells]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target, destination = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if not enemies:
            return -8.0
        before = min(battle.distance_between_units(target, enemy) for enemy in enemies)
        after = min(battle.unit_distance_to_cell(enemy, destination) for enemy in enemies)
        return (before - after) * 10.0 + (15.0 if after <= target.targeting_range() else 0.0) - 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, destination = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            battle.log_public_event(f"{actor.name} 的临时移动装置目标或落格已失效。", source=actor)
            return
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=False,
                                         damage_target=False, tags={"skill", self.code})
        if checked.cancelled or checked.target is not target:
            return
        try:
            battle.move_unit(target, destination, via_skill=True, forced=True,
                             allow_anywhere=True, tags={self.code, "teleport"})
        except ActionError:
            battle.log_public_event(f"{target.name} 的临时移动落格已失效。", source=actor, target=target)


class IdleManaRecovery(Trait):
    def __init__(self) -> None:
        super().__init__("闲置回魔", "本人回合完全不行动，轮末魔+1。")

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is not None and not self.owner.actions_taken_this_turn:
            gained = self.owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{self.owner.name} 闲置整轮，回魔 {gained:g}。", source=self.owner)
