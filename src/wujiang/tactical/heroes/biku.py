"""R076 Biku: a fixed-neighbor copy summon and source-linked protection."""

from __future__ import annotations

from copy import deepcopy
from typing import Any
import weakref

from wujiang.tactical.engine.core import Battle, Position, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict


def _copied_trait(trait: Trait, battle: Battle) -> Trait:
    """Give a new summon an independent copy without recursively copying the battle."""
    memo = {id(battle): battle}
    memo.update({id(unit): unit for unit in battle.all_units()})
    replica = deepcopy(trait, memo)
    # The copy keeps the trait's rule state, but it needs its own owner and ID.
    Trait.__init__(replica, trait.name, trait.description)
    replica.inherit_source_text(trait)
    return replica


class BikuImitation(AbstractHero):
    hero_code = "biku_imitation"
    hero_name = "哔库造物"
    role = "召唤物"
    attribute = "暗"
    race = "兽人"
    level = 1
    base_stats = Stats(attack=1, defense=1, speed=1, attack_range=1, mana=0)
    raw_skill_text = ""
    raw_trait_text = ""

    def __init__(self, player_id: int, donor: Unit, battle: Battle) -> None:
        self.donor_unit_id = donor.unit_id
        self.donor_name = donor.name
        self.attribute = donor.attribute
        self.race = donor.race
        self.role = donor.role
        self.level = donor.level
        self.raw_trait_text = donor.raw_trait_text
        # Copy the raw abilities first. Copied traits then apply exactly once.
        self.base_stats = Stats(
            attack=donor.base_stats.attack, defense=donor.base_stats.defense,
            speed=donor.base_stats.speed, attack_range=donor.base_stats.attack_range,
            mana=donor.base_stats.mana,
        )
        self.base_footprint_offsets = list(donor.base_footprint_offsets)
        self.footprint_offsets = list(donor.footprint_offsets)
        self._new_traits = [_copied_trait(trait, battle) for trait in donor.traits]
        super().__init__(player_id, is_summon=True)
        self.max_health = donor.max_health
        self.current_hp = self.max_health

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return self._new_traits

    def prepare_current_abilities(self, battle: Battle, donor: Unit, destination: Position) -> None:
        """Match current donor values before entry callbacks inspect the new unit."""
        self.position = destination
        self._battle_ref = weakref.ref(battle)
        try:
            desired = {stat: donor.stat(stat) for stat in ("attack", "defense", "speed", "mana")}
            desired["attack_range"] = donor.targeting_range()
            adjustment = {stat: desired[stat] - (self.targeting_range() if stat == "attack_range"
                                                 else self.stat(stat)) for stat in desired}
            if any(abs(delta) > 1e-9 for delta in adjustment.values()):
                self.statuses.append(StatModifierStatus(
                    "能力快照补正", attack_delta=adjustment["attack"],
                    defense_delta=adjustment["defense"], speed_delta=adjustment["speed"],
                    range_delta=adjustment["attack_range"], mana_delta=adjustment["mana"],
                    description="召唤时继承左邻当前五项能力值与固有特性的差值。",
                ).bind(self))
            self.current_mana = self.max_mana()
        finally:
            self.position = None
            del self._battle_ref


class BikuSourceLinkTrait(Trait):
    def __init__(self) -> None:
        super().__init__("造物庇护", "自己召唤的单位仍在场时，本体取得物免。")

    def grants_physical_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        owner = self.owner
        return bool(owner is unit and owner.alive and not owner.banished
                    and owner.position is not None
                    and any(summon.summoner_id == owner.unit_id and summon.is_summon
                            and summon.alive and not summon.banished and summon.position is not None
                            for summon in battle.all_units()))


class BikuLeftRightSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(
            "left_right_summon", "神的左手，魔的右手",
            "每本人轮一次；左邻有单位时，在右邻召唤与其当前能力值和固有特性相同、当轮可行动的造物。",
            max_uses_per_turn=1, target_mode="self",
        )

    def _positions(self, actor: Unit) -> tuple[Position, Position] | None:
        if actor.position is None:
            return None
        return (Position(actor.position.x - 1, actor.position.y),
                Position(actor.position.x + 1, actor.position.y))

    def _donor_and_destination(self, battle: Battle, actor: Unit) -> tuple[Unit, Position] | None:
        pair = self._positions(actor)
        if pair is None or not all(battle.in_bounds(cell) for cell in pair):
            return None
        left, right = pair
        donor = battle.unit_at(left)
        if donor is None or not donor.alive or donor.banished or donor.position is None:
            return None
        imitation = BikuImitation(actor.player_id, donor, battle)
        if not battle.can_place_unit(imitation, right):
            return None
        return donor, right

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if self._donor_and_destination(battle, actor) is None:
            return False, "左邻须有单位，右邻须有足够的合法召唤空格。"
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        candidate = self._donor_and_destination(battle, actor)
        if candidate is None:
            return {}
        donor, right = candidate
        return {"biku_declared_donor_id": donor.unit_id,
                "biku_declared_left": [{"x": right.x - 2, "y": right.y}],
                "biku_declared_right": [right.to_dict()]}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared_id = payload.get("biku_declared_donor_id")
        left = battle.payload_positions(payload, "biku_declared_left")
        right = battle.payload_positions(payload, "biku_declared_right")
        if len(left) != 1 or len(right) != 1:
            battle.log_public_event(f"{actor.name} 的左右造物失去声明落点。", source=actor)
            return
        donor = battle.unit_at(left[0])
        if donor is None or donor.unit_id != declared_id or not donor.alive or donor.banished:
            battle.log_public_event(f"{actor.name} 的左邻来源已经离开，召唤落空。", source=actor)
            return
        imitation = BikuImitation(actor.player_id, donor, battle)
        if not battle.can_place_unit(imitation, right[0]):
            battle.log_public_event(f"{actor.name} 的右邻落点已被占用，召唤落空。", source=actor)
            return
        imitation.prepare_current_abilities(battle, donor, right[0])
        battle.summon_unit(imitation, right[0], summoner=actor)
        imitation.turn_ready = True
        battle.log_public_event(f"{actor.name} 借用 {donor.name} 的能力与特性，召唤了可当轮行动的造物。",
                                source=actor, target=imitation)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        candidate = self._donor_and_destination(battle, actor)
        return {
            "cells": positions_to_dict([candidate[1]]) if candidate else [],
            "target_unit_ids": [],
            "secondary_cells": positions_to_dict([self._positions(actor)[0]]) if candidate else [],
            "requires_target": False,
        }

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        candidate = self._donor_and_destination(battle, actor)
        if candidate is None:
            return -1000.0
        donor, right = candidate
        opponent_near = any(battle.unit_distance_to_cell(enemy, right) <= donor.targeting_range()
                            for enemy in battle.enemy_units(actor.player_id)
                            if enemy.alive and not enemy.banished and enemy.position is not None)
        protection = 18.0 if not actor.physical_immunity else 0.0
        strength = max(0.0, donor.stat("attack")) * 4.0 + max(0.0, donor.stat("defense")) * 2.0
        strength += min(8.0, max(0.0, donor.stat("speed"))) + min(6.0, donor.targeting_range())
        strength += min(12.0, len(donor.traits) * 2.0)
        return 12.0 + protection + strength + (12.0 if opponent_near else 0.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class BikuAIPolicy(HeroAIPolicy):
    """Plan the adjacent two-cell setup that the fixed summon needs."""

    def _setup_score(self, battle: Battle, actor: Unit, destination: Position) -> float:
        skill = actor.get_skill("left_right_summon")
        if skill is None or skill.uses_this_turn or actor.cannot_use_skills:
            return 0.0
        left, right = Position(destination.x - 1, destination.y), Position(destination.x + 1, destination.y)
        if not battle.in_bounds(left) or not battle.in_bounds(right):
            return 0.0
        donor = battle.unit_at(left)
        if donor is None or donor is actor or not donor.alive or donor.banished:
            return 0.0
        probe = BikuImitation(actor.player_id, donor, battle)
        if not battle.can_place_unit(probe, right, ignore=actor):
            return 0.0
        enemy_pressure = sum(max(0.0, enemy.stat("attack") - actor.stat("defense") + 1.0) * 10.0
                             for enemy in battle.enemy_units(actor.player_id)
                             if enemy.alive and not enemy.banished and enemy.position is not None
                             and battle.unit_distance_to_cell(enemy, destination) <= enemy.targeting_range())
        strength = donor.stat("attack") * 4.0 + donor.stat("defense") * 2.0 + len(donor.traits) * 2.0
        return max(0.0, 60.0 + strength - enemy_pressure)

    def move_candidate_score_bonus(self, battle: Battle, actor: Unit,
                                   destination: Position) -> float:
        return self._setup_score(battle, actor, destination)

    def focused_move_shortlist(self, battle: Battle, actor: Unit,
                               cells: list[Position]) -> list[Position] | None:
        setups = sorted(((self._setup_score(battle, actor, cell), cell) for cell in cells),
                        key=lambda item: item[0], reverse=True)
        return [cell for score, cell in setups if score > 0][:8] or None

    def lightweight_normal_move_payload(self, battle: Battle, actor: Unit,
                                        cells: list[Position], *, retreating: bool = False) -> dict | None:
        if retreating:
            return None
        options = [(self._setup_score(battle, actor, cell), cell) for cell in cells]
        score, destination = max(options, default=(0.0, None), key=lambda option: option[0])
        if score <= 0 or destination is None:
            return None
        return {"type": "move", "unit_id": actor.unit_id,
                "x": destination.x, "y": destination.y}
