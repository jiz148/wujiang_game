"""R170 天地的光藓 and its separately summoned world tree."""

from __future__ import annotations

from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, MoveContext, Position, QueuedAction,
    Skill, Stats, StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    HardenSkill, StatModifierStatus, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class TreeMossDefenseTrait(Trait):
    """Permanent defense wear from a declared attack or skill."""

    def __init__(self) -> None:
        super().__init__("光藓守衰减", "被宣告攻击或技能时守永久-1，最低1。")
        self.defense_loss = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - self.defense_loss) if stat_name == "defense" else value

    def wear(self) -> None:
        if self.owner is not None and self.owner.stat("defense") > 1:
            self.defense_loss += 1


class TreeMossTurnLimitTrait(Trait):
    """Only one declared action can affect the moss during a hero turn."""

    def __init__(self) -> None:
        super().__init__("光藓限次", "每武将行动回合只承受一次被宣告的攻击或技能。")
        self.turn_number = -1
        self.first_declaration = ""
        self.blocked_declarations: set[str] = set()

    def on_target_action_declared(self, battle: Battle, actor: Unit,
                                  action_type: str, payload: dict[str, Any]) -> None:
        owner = self.owner
        if not _present(owner) or actor is owner or action_type not in {"attack", "skill"}:
            return
        if self.turn_number != battle.turn_number:
            self.turn_number = battle.turn_number
            self.first_declaration = ""
            self.blocked_declarations.clear()
        declaration = str(payload.get("declaration_id", id(payload)))
        if declaration == self.first_declaration or declaration in self.blocked_declarations:
            return
        if self.first_declaration:
            self.blocked_declarations.add(declaration)
            owner.add_status(TreeMossBlockedDeclaration(declaration, actor.unit_id), source=owner)
            battle.log_public_event(f"{owner.name} 本回合已承受一次攻击或技能，此次效果对其无效。",
                                    source=owner, target=owner)
            return
        self.first_declaration = declaration
        defense = next((trait for trait in owner.traits
                        if isinstance(trait, TreeMossDefenseTrait)), None)
        if defense is not None:
            defense.wear()
        battle.log_public_event(f"{owner.name} 首次被宣告攻击或技能，守降至 {owner.stat('defense'):g}。",
                                source=owner, target=owner)

    def _current_declaration_blocked(self, battle: Battle) -> bool:
        action = battle.resolving_action
        return bool(self.turn_number == battle.turn_number and action is not None
                    and str(action.payload.get("declaration_id", id(action.payload)))
                    in self.blocked_declarations)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.target is self.owner and self._current_declaration_blocked(battle):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 本回合已承受一次攻击或技能。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and self._current_declaration_blocked(battle):
            ctx.cancelled = True

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        if ctx.target is self.owner and self._current_declaration_blocked(battle):
            ctx.cancelled = True

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and self._current_declaration_blocked(battle):
            ctx.cancelled = True


class TreeMossBlockedDeclaration(StatusEffect):
    expire_after_followup_tree = True
    is_skill_effect = False

    def __init__(self, declaration_id: str, source_id: str) -> None:
        super().__init__("光藓限次：本次无效", "本次已声明动作对光藓的效果无效。")
        self.declaration_id = declaration_id
        self.source_id = source_id

    def blocks_declared_action_effect(self, battle: Battle, queued: QueuedAction) -> bool:
        return (queued.actor_id == self.source_id
                and str(queued.payload.get("declaration_id", id(queued.payload))) == self.declaration_id)


class WorldTreeTrait(Trait):
    def __init__(self) -> None:
        super().__init__("世界树", "此召唤物完整身体周围的己方单位动态获得魔免。")

    def grants_magic_immunity_to(self, battle: Battle, unit: Unit) -> bool:
        owner = self.owner
        if not _present(owner) or not _present(unit):
            return False
        if unit is owner or unit.player_id != owner.player_id:
            return False
        return any(cell in square_around_cells(battle, battle.unit_cells(owner), 1)
                   for cell in battle.unit_cells(unit))


def _tree_trait(actor: Unit) -> WorldTreeTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, WorldTreeTrait)), None)


class WorldTreeSkill(Skill):
    @property
    def public_summon_type(self):
        return WorldTreeSummon

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("world_tree", "世界树", "一场一次；在周围召唤守7、占3×3的世界树。世界树不能普通移动或普攻，周围友军魔免，并拥有藤蔓。",
                         max_uses_per_battle=1, target_mode="self")

    def shapes(self, battle: Battle, actor: Unit) -> dict[str, list[Position]]:
        if not _present(actor):
            return {}
        assert actor.position is not None
        choices: dict[str, list[Position]] = {}
        with isolated_ids():
            tree = WorldTreeSummon(actor.player_id)
            tree.summoner_id = actor.unit_id
            allowed, _ = battle.unit_entry_allowed(tree)
            if not allowed:
                return {}
            for left in range(actor.position.x - 3, actor.position.x + 2):
                for top in range(actor.position.y - 3, actor.position.y + 2):
                    cells = [Position(x, y) for x in range(left, left + 3)
                             for y in range(top, top + 3)]
                    if (any(battle.unit_distance_to_cell(actor, cell) <= 1 for cell in cells)
                            and battle.can_place_unit(tree, Position(left, top))):
                        choices[f"{left},{top}"] = cells
        return choices

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        shapes = self.shapes(battle, actor)
        if not shapes:
            return False, "周围没有可召唤完整3×3世界树的空格。"
        if payload and str(payload.get("option_code") or "") not in shapes:
            return False, "请选择合法的世界树召唤位置。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        shapes = self.shapes(battle, actor)
        return {"cells": [], "target_unit_ids": [], "requires_target": True,
                "secondary_cells": positions_to_dict({cell for cells in shapes.values()
                                                      for cell in cells}),
                "selection": {"mode": "option", "requires_unit": False,
                              "prompt": "选择世界树召唤物的3×3落位。",
                              "options": [{"code": code, "label": f"左上 ({code})"} for code in shapes],
                              "cells_by_option": {code: positions_to_dict(cells)
                                                  for code, cells in shapes.items()}}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": code} for code in self.shapes(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.shapes(battle, actor).get(str(payload.get("option_code") or ""))
        if cells is None:
            return -1000.0
        guard_cells = set(square_around_cells(battle, cells, 1))
        guarded = sum(1 for ally in battle.player_units(actor.player_id)
                      if _present(ally)
                      and not ally.magic_immunity and any(c in guard_cells for c in battle.unit_cells(ally)))
        nearby = sum(1 for enemy in battle.enemy_units(actor.player_id)
                     if _present(enemy) and any(c.distance_to(e) <= 3
                                                for c in cells for e in battle.unit_cells(enemy)))
        return 26.0 + 30.0 * guarded + 6.0 * nearby

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.shapes(battle, actor).get(str(payload.get("option_code") or ""))
        if cells is None:
            raise ActionError("世界树召唤位置已不合法。")
        tree = WorldTreeSummon(actor.player_id)
        battle.summon_unit(tree, Position(cells[0].x, cells[0].y), summoner=actor)
        battle.log_public_event(f"{actor.name} 召唤世界树，占3×3且守7。", source=actor, target=tree)


class TreeVineSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("tree_vine", "藤蔓", "世界树限定；范10，每本人轮一次；破魔；没有伤害；牵引一单位至树体周围。",
                         max_uses_per_turn=1, target_mode="unit")

    def directly_damages_on_use(self) -> bool:
        return False

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 10

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if not _present(actor) or _tree_trait(actor) is None:
            return []
        return [target for target in battle.all_units() if target is not actor and _present(target)
                and battle.unit_can_be_selected(target, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, target, 10)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "世界树范10内没有可牵引单位。"
        if payload is not None and payload.get("target_unit_id") and not any(
                unit.unit_id == str(payload["target_unit_id"]) for unit in targets):
            return False, "藤蔓目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict({cell for target in targets
                                            for cell in battle.unit_cells(target)}),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def pull_destination(self, battle: Battle, actor: Unit, target: Unit) -> Position | None:
        start = target.position
        if start is None or target.direct_effects_blocked() or target.skill_non_damage_effects_blocked():
            return None
        tree_cells = battle.unit_cells(actor)
        directions = set()
        for origin in battle.unit_cells(target):
            for tree_cell in tree_cells:
                dx, dy = tree_cell.x - origin.x, tree_cell.y - origin.y
                distance = max(abs(dx), abs(dy))
                if 0 < distance <= 10 and (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
                    directions.add((dx // distance, dy // distance))
        current_distance = battle.distance_between_units(actor, target)
        nearest = None
        for position in battle.reachable_positions(target, max_distance=10, straight_only=True):
            steps = start.distance_to(position)
            direction = ((position.x - start.x) // steps, (position.y - start.y) // steps)
            if direction not in directions:
                continue
            remaining = min(cell.distance_to(tree_cell) for cell in battle.unit_cells_at(target, position)
                            for tree_cell in tree_cells)
            if 1 <= remaining < current_distance:
                rank = (remaining, steps, position.y, position.x)
                if nearest is None or rank < nearest[0]:
                    nearest = (rank, position)
        return nearest[1] if nearest is not None else None

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        target = battle.effect_recipient(target)
        hostile = target.player_id != actor.player_id
        if ((hostile and target.magic_immunity) or target.direct_effects_blocked()
                or target.skill_non_damage_effects_blocked()):
            return -1000.0
        destination = self.pull_destination(battle, actor, target)
        if destination is None:
            return 10.0 if hostile and target.total_shields() else -1000.0
        distance = battle.distance_between_units(actor, target)
        remaining = min(cell.distance_to(tree_cell) for cell in battle.unit_cells_at(target, destination)
                        for tree_cell in battle.unit_cells(actor))
        return (22.0 + 6.0 * min(5, distance - remaining)) * (1.0 if hostile else -1.0)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            battle.log_public_event(f"{actor.name} 的藤蔓目标已离开射程。", source=actor)
            return
        recipient = piercing_nondamage_recipient(battle, actor, target,
                                                  action_name=self.name, code=self.code)
        if recipient is None or not _present(recipient) or not _present(actor):
            return
        destination = self.pull_destination(battle, actor, recipient)
        if destination is not None:
            try:
                move = battle.move_unit(recipient, destination, via_skill=True, forced=True,
                                        straight_only=True, max_distance=10, tags={"tree_vine"})
            except ActionError:
                pass
            else:
                if not move.cancelled:
                    battle.log_public_event(f"{recipient.name} 被藤蔓拉向 {actor.name}。",
                                            source=actor, target=recipient)
                    return
        battle.log_public_event(f"{recipient.name} 挡住了藤蔓牵引。", source=actor, target=recipient)


class WorldTreeSummon(AbstractHero):
    hero_code = "world_tree_summon"
    hero_name = "世界树"
    role = "召唤物"
    attribute = "木"
    race = ""
    level = 1
    base_stats = Stats(attack=0, defense=7, speed=0, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0, "speed": 0.0}
    footprint_width = 3
    footprint_height = 3
    raw_skill_text = "藤蔓（范10；一回合一次；破魔；没有伤害；将一个单位直线尽量移动到此单位周围）"
    raw_trait_text = "不能普通移动或普攻；此单位周围所有己方单位魔免。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.cannot_move = True
        self.cannot_attack = True

    def build_skills(self) -> list[Skill]:
        return [TreeVineSkill()]

    def build_traits(self) -> list[Trait]:
        return [WorldTreeTrait()]


class SuperHardenSkill(HardenSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "super_harden"
        self.name = "超变硬"
        self.description = "4本人轮一次；不费魔，守+2持续2本人轮。"
        self.mana_cost = 0
        self.cooldown_turns = 4

    def ai_self_buff_score(self, context: Any) -> float:
        battle, actor = context.battle, context.actor
        if context.unit_danger(actor) > 0:
            return super().ai_self_buff_score(context)
        for enemy in context.shared.hostile_units(battle, actor):
            if not enemy.cannot_use_skills:
                movement = 0 if enemy.cannot_move or enemy.cannot_normal_move else enemy.normal_move_distance()
                if battle.distance_between_units(actor, enemy) <= enemy.targeting_range() + 2 * movement:
                    return super().ai_self_buff_score(context)
        return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_self_buff_score(context)

    def apply_to_self(self, battle: Battle, actor: Unit) -> None:
        actor.add_status(StatModifierStatus("变硬", defense_delta=2, duration=2,
                                            tick_scope="owner_turn_start", description="守+2。"))
        battle.log_public_event(f"{actor.name} 超变硬，守+2，持续2本人轮。", source=actor, target=actor)
