"""R107 Ranger: mobile archer and source-scoped attack clones."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Unit, Trait
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import DashMoveSkill, InstantMoveReactionMixin, payload_position
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon, maybe_swap_new_clones
from wujiang.tactical.heroes.mechanics.hell_dog_hunter import HellTeleportSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.prediction import direct_scoring


class RangerCloneSkillGuard(Trait):
    def __init__(self) -> None:
        super().__init__("游侠分身抗术", "技能效果仍可影响该分身，但不能以技能伤害破坏它。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.is_skill:
            ctx.raw_damage = 0.0


class RangerClone(StandardCloneSummon):
    """An attack-capable decoy that endures contact with skill effects."""

    def __init__(self, player_id: int, source: Unit) -> None:
        super().__init__(player_id, source)
        self.cannot_attack = False

    def clone_dissolves_from_skill_effect(self) -> bool:
        return False

    def clone_dissolves_on_damage(self, ctx: DamageContext) -> bool:
        return not ctx.is_skill

    def build_traits(self) -> list[Trait]:
        return [RangerCloneSkillGuard()]

    def notify_basic_attack_finished(self, battle: Battle, payload: dict[str, Any],
                                     damage_contexts: list[DamageContext], *, missed: bool = False) -> None:
        super().notify_basic_attack_finished(battle, payload, damage_contexts, missed=missed)
        if self.alive and not payload.get("basic_attack_cancelled"):
            self.current_hp = 0.0
            self.alive = False
            battle.log_public_event(f"{self.name} 的分身攻击后消散。", source=self, target=self)
            battle.cleanup_dead_units()


class RangerMoveValue:
    """Cheap, positive only when a landing improves range or immediate safety."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_pure_movement = True

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float | None:
        if actor.position is None:
            return None
        try:
            destination = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return None
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None]
        if not enemies:
            return 0.0
        current_distance = min(battle.unit_distance_to_cell(enemy, actor.position) for enemy in enemies)
        next_distance = min(battle.unit_distance_to_cell(enemy, destination) for enemy in enemies)
        reach = actor.targeting_range()
        range_gain = max(0, current_distance - reach) - max(0, next_distance - reach)
        current_threats = sum(battle.unit_distance_to_cell(enemy, actor.position) <= enemy.targeting_range()
                              for enemy in enemies)
        next_threats = sum(battle.unit_distance_to_cell(enemy, destination) <= enemy.targeting_range()
                           for enemy in enemies)
        return 11.0 * range_gain + 13.0 * (current_threats - next_threats) - 6.0

    def ai_move_score(self, context: AISkillScoreContext, base_score: float,
                      destination: Position) -> float:
        value = self.ai_payload_value(context.battle, context.actor, destination.to_dict())
        if value is None or value <= 0:
            return -1000.0
        return base_score + 0.5 * value - 12.0 * self.mana_cost


class ArcaneStepSkill(RangerMoveValue, HellTeleportSkill):
    """Paid anywhere teleport with the common legal landing preview."""

    def __init__(self) -> None:
        super().__init__()
        self.code = "arcane_step"
        self.name = "奥术"
        self.description = "花费0.5魔，选择一个全场完整合法的空格并瞬移到那里。"
        self.mana_cost = 0.5
        self.max_uses_per_battle = None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if destination not in self.available_cells(battle, actor):
            raise ActionError("奥术落点已失效。")
        battle.move_unit(actor, destination, via_skill=True, allow_anywhere=True,
                         max_distance=max(battle.width, battle.height), tags={self.code})
        battle.log_public_event(f"{actor.name} 以奥术移动到 ({destination.x}, {destination.y})。",
                                source=actor, target=actor)


class ElectronicTrainSkill(InstantMoveReactionMixin, RangerMoveValue, DashMoveSkill):
    def __init__(self) -> None:
        super().__init__("electronic_train", "电子列车", "每2个本人回合一次；随时沿合法路径移动至多8格。",
                         max_distance=8, mana_cost=0, max_uses_per_turn=1)
        self.cooldown_turns = 2
        self.timing = "instant"

    def declared_reaction_landing_valid(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        return payload_position(payload).to_dict() in self.preview(battle, actor)["cells"]


class RangerCloneAfterAttackTrait(Trait):
    requires_damage_choice = True
    ai_optional_choice_owned = True
    ai_scores_clone_attack = True
    _prompt_name = "游侠分身：选择目标周围落格"

    def __init__(self) -> None:
        super().__init__("游侠分身", "本体普攻对方单位后，在目标周围11×11内选一个完整合法落格召唤一只可攻击分身。")

    def legal_destinations(self, battle: Battle, target: Unit, owner: Unit) -> list[Position]:
        center = target.position or target.last_position
        if center is None:
            return []
        probe = RangerClone(owner.player_id, owner)
        return [cell for cell in square_around_cells(battle, [center], radius=5)
                if battle.can_place_unit(probe, cell, mover=probe)]

    def on_basic_attack_finished(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        owner = self.owner
        if (owner is None or actor is not owner or owner.is_clone or not owner.alive or owner.position is None
                or payload.get("basic_attack_cancelled")):
            return
        target_id = str(payload.get("target_unit_id") or "")
        target = battle.units.get(target_id) or next(
            (ctx.target for ctx in damage_contexts if ctx.target.unit_id == target_id), None)
        if target is None or target.player_id == owner.player_id:
            return
        cells = self.legal_destinations(battle, target, owner)
        if not cells:
            return
        choices = [f"{cell.x},{cell.y}" for cell in cells]
        choice = battle.optional_position_choice(
            owner, choices, action_name=self._prompt_name, kind="required_placement",
            choice_context={"placement_cells": [cell.to_dict() for cell in cells]},
        )
        if choice not in choices:
            if not direct_scoring():
                return
            choice = max(choices, key=lambda option: self._placement_score(battle, owner, option))
        cell = cells[choices.index(choice)]
        clone = RangerClone(owner.player_id, owner)
        battle.summon_unit(clone, cell, summoner=owner)
        battle.log_public_event(f"{owner.name} 攻击后在 ({cell.x},{cell.y}) 召唤一个分身。",
                                source=owner, target=clone)
        maybe_swap_new_clones(battle, owner, [clone])

    def _placement_score(self, battle: Battle, actor: Unit, choice: str) -> float:
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if unit.position is not None]
        if not enemies:
            return 0.0
        distance = min(battle.unit_distance_to_cell(unit, cell) for unit in enemies)
        threats = sum(1 for unit in enemies if battle.unit_distance_to_cell(unit, cell) <= unit.targeting_range())
        return 70.0 - 7.0 * distance - 6.0 * threats

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or prompt.get("action_name") != self._prompt_name:
            return None
        return self._placement_score(battle, actor, choice)
