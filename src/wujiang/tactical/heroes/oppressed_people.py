"""R171 被压迫的人民：正交增长、独立身体格与区域投石。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


class OppressedPeopleAIPolicy(HeroAIPolicy):
    def single_target_attack_bonus(self, battle: Battle, actor: Unit, target: Unit,
                                   payload: dict[str, Any], expected_damage: float) -> float:
        # Every healthy body cell owns an attack; prefer spending a useful one
        # before ending the owner's turn or replacing it with low-value setup.
        return 35.0 if payload.get("cell_origin_offset") is not None and expected_damage > 0 else 0.0


class OppressedVulnerabilityStatus(StatusEffect):
    """A real injury arms +1 damage for the owner's next action turn."""

    def __init__(self) -> None:
        super().__init__("受伤后易伤", "下个本人回合受到的每段伤害+1。")
        self.pending = True
        self.active = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.pending:
            self.active = True
            self.pending = False

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.pending:
            self.active = False
        elif self.owner is not None:
            self.owner.remove_status(self, battle)

    def modify_final_damage_amount(self, battle: Battle,
                                   ctx: DamageContext, amount: float) -> float:
        return amount + 1.0 if self.active else amount


class CellularPeopleTrait(Trait):
    """Each occupied offset owns one full health pool and one normal attack."""

    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("被压迫的人民逐格身体", "每格独立生命，每格每本人回合可普通攻击一次。")
        self.cell_hp: dict[tuple[int, int], float] = {}
        self.used_attack_offsets: set[tuple[int, int]] = set()
        self.retired_attack_slots = 0

    def can_host_equipment(self, battle: Battle, host: Unit, equipment: Unit) -> bool:
        return False

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and not self.cell_hp:
            self.cell_hp = {tuple(offset): float(owner.max_health)
                            for offset in owner.footprint_offsets}
            self.sync_total()

    def sync_total(self) -> None:
        owner = self.owner
        if owner is None:
            return
        owner.max_health = float(len(self.cell_hp))
        object.__setattr__(owner, "current_hp", round(sum(self.cell_hp.values()), 4))
        owner.alive = bool(self.cell_hp and owner.current_hp > 0)

    def offset_for(self, cell: Position) -> tuple[int, int]:
        owner = self.owner
        if owner is None or owner.position is None:
            raise ActionError("身体不在战场。")
        return cell.x - owner.position.x, cell.y - owner.position.y

    def add_cell(self, cell: Position) -> None:
        owner = self.owner
        if owner is None or owner.position is None:
            raise ActionError("身体不在战场。")
        offset = self.offset_for(cell)
        if offset in self.cell_hp:
            raise ActionError("不能重复增加身体格。")
        self.cell_hp[offset] = 1.0
        owner.set_footprint_offsets(self.cell_hp)
        self.sync_total()

    def remove_cell(self, cell: Position) -> float:
        owner = self.owner
        if owner is None:
            return 0.0
        offset = self.offset_for(cell)
        removed = self.cell_hp.pop(offset, 0.0)
        self.retire_spent_cell(offset)
        if self.cell_hp:
            owner.set_footprint_offsets(self.cell_hp)
        self.sync_total()
        return removed

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.used_attack_offsets.clear()
        self.retired_attack_slots = 0

    def retire_spent_cell(self, offset: tuple[int, int]) -> None:
        if offset in self.used_attack_offsets:
            self.used_attack_offsets.remove(offset)
            self.retired_attack_slots = getattr(self, "retired_attack_slots", 0) + 1

    def requires_heal_choice_replay_for_action(self, battle: Battle,
                                               payload: dict[str, Any]) -> bool:
        owner = self.owner
        if owner is None or len(self.cell_hp) < 2 or all(hp >= 1 for hp in self.cell_hp.values()):
            return False
        action_type = str(payload.get("type") or "")
        if action_type in {"chain_skip", "chain_react"}:
            if battle.pending_chain is None:
                return False
            payload = battle.pending_chain.queued_action.payload
            action_type = battle.pending_chain.queued_action.action_type
        if action_type != "skill":
            return False
        target_ids = battle.payload_target_unit_ids(payload)
        if target_ids:
            return owner.unit_id in target_ids
        cells = battle.payload_positions(payload, "cells")
        return bool(cells and set(cells).intersection(battle.unit_cells(owner)))

    def selected_healing_cell(self, battle: Battle,
                              explicit: Position | None = None,
                              *, allow_prompt: bool = True) -> Position:
        owner = self.owner
        if owner is None or owner.position is None or not self.cell_hp:
            raise ActionError("没有可治疗的身体格。")
        body = battle.unit_cells(owner)
        if explicit in body:
            return explicit
        action = battle.resolving_action
        if action is not None:
            declared = None
            if action.payload.get("x") is not None and action.payload.get("y") is not None:
                declared = Position(int(action.payload["x"]), int(action.payload["y"]))
            if declared in body:
                return declared
        preferred = min(body, key=lambda cell: (self.cell_hp[self.offset_for(cell)], cell.y, cell.x))
        if allow_prompt and len(body) > 1 and action is not None:
            caster = battle.units.get(action.actor_id)
            if caster is not None:
                codes = [f"{cell.x},{cell.y}" for cell in sorted(body, key=lambda cell: (cell.y, cell.x))]
                labels = {f"{cell.x},{cell.y}":
                          f"身体格 ({cell.x},{cell.y}) 血 {self.cell_hp[self.offset_for(cell)]:g}/1"
                          for cell in body}
                chosen = battle.optional_position_choice(
                    caster, codes, action_name=f"治疗{owner.name}的身体格",
                    kind="required_option_selection",
                    choice_context={"oppressed_heal_target": owner.unit_id, "board_cells": True,
                                    "source_unit_id": owner.unit_id,
                                    "option_labels": labels})
                if chosen in labels:
                    x, y = (int(part) for part in chosen.split(",", 1))
                    return Position(x, y)
        return preferred

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        owner = self.owner
        if owner is None or (prompt.get("choice_context") or {}).get("oppressed_heal_target") != owner.unit_id:
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
            hp = self.cell_hp[self.offset_for(Position(x, y))]
        except (ValueError, KeyError, TypeError):
            return None
        return 1.0 - hp

    def apply_direct_heal(self, battle: Battle, target: Unit, amount: float,
                          target_cell: Position | None = None) -> float | None:
        if target is not self.owner:
            return None
        if amount <= 0:
            return 0.0
        cell = self.selected_healing_cell(battle, target_cell)
        offset = self.offset_for(cell)
        before = self.cell_hp[offset]
        self.cell_hp[offset] = round(min(1.0, before + amount), 4)
        self.sync_total()
        return round(self.cell_hp[offset] - before, 4)

    def apply_direct_damage(self, battle: Battle, target: Unit, amount: float) -> float | None:
        if target is not self.owner:
            return None
        cell = self.selected_healing_cell(battle, allow_prompt=False)
        before = self.cell_hp[self.offset_for(cell)]
        if amount >= before:
            self.remove_cell(cell)
        else:
            self.cell_hp[self.offset_for(cell)] = round(before - amount, 4)
            self.sync_total()
        return min(before, amount)

    def multiply_current_hp(self, battle: Battle, target: Unit, ratio: float) -> bool:
        if target is not self.owner:
            return False
        for offset in list(self.cell_hp):
            scaled = round(self.cell_hp[offset] * ratio, 4)
            if scaled > 0:
                self.cell_hp[offset] = scaled
            else:
                self.cell_hp.pop(offset)
                self.retire_spent_cell(offset)
        if self.cell_hp:
            target.set_footprint_offsets(self.cell_hp)
        self.sync_total()
        return True

    def set_cell_current_hp(self, battle: Battle, target: Unit,
                            cell: Position, amount: float) -> float | None:
        if target is not self.owner or cell not in battle.unit_cells(target):
            return None
        offset = self.offset_for(cell)
        if offset not in self.cell_hp:
            return None
        value = round(max(0.0, min(1.0, amount)), 4)
        if value > 0:
            self.cell_hp[offset] = value
        else:
            self.remove_cell(cell)
        self.sync_total()
        return value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        # The engine still counts attacks spent by cells that have since been lost.
        return max(0, value - 1 + len(self.cell_hp) + getattr(self, "retired_attack_slots", 0))

    def basic_attack_action_entries(self, battle: Battle, actor: Unit) -> list[dict[str, Any]]:
        return [{"code": f"attack_cell_{dx}_{dy}", "name": f"格({dx},{dy})普攻",
                 "description": "由这一格身体发动一次普通攻击。",
                 "attack_payload": {"cell_origin_offset": [dx, dy]}, "is_attack_variant": True}
                for dx, dy in sorted(self.cell_hp)]

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        raw = payload.get("cell_origin_offset")
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            return False, "请选择尚未普攻的身体格。"
        offset = int(raw[0]), int(raw[1])
        if offset not in self.cell_hp or offset in self.used_attack_offsets:
            return False, "该格本回合已攻击或不再属于身体。"
        return True, ""

    def basic_attack_origins(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None) -> list[Position] | None:
        raw = (payload or {}).get("cell_origin_offset")
        if not isinstance(raw, (list, tuple)) or len(raw) != 2 or actor.position is None:
            return None
        return [actor.position.offset(int(raw[0]), int(raw[1]))]

    def before_basic_attack_resolution(self, battle: Battle, actor: Unit,
                                       payload: dict[str, Any]) -> bool:
        raw = payload.get("cell_origin_offset")
        if (isinstance(raw, (list, tuple)) and len(raw) == 2
                and (int(raw[0]), int(raw[1])) not in self.cell_hp):
            payload["basic_attack_failed_reason"] = "发动攻击的身体格已被破坏"
            return False
        return True

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        raw = payload.get("cell_origin_offset")
        if isinstance(raw, (list, tuple)) and len(raw) == 2 and int(payload.get("attack_cost", 1)) > 0:
            offset = int(raw[0]), int(raw[1])
            self.used_attack_offsets.add(offset)
            if offset not in self.cell_hp:
                self.retire_spent_cell(offset)

    def damage_cells_for_context(self, battle: Battle,
                                 ctx: DamageContext) -> list[Position] | None:
        if ctx.target is not self.owner or ctx.target_cell is not None:
            return None
        body = battle.unit_cells(ctx.target)
        action = battle.resolving_action
        if action is not None:
            area = battle.payload_positions(action.payload, "attack_cells") or battle.payload_positions(action.payload, "cells")
            if len(area) > 1:
                hits = [cell for cell in body if cell in area]
                if hits:
                    return hits
            declared = battle.declared_target_position(action.payload)
            if declared in body:
                return [declared]
            if len(action.target_cells) == 1 and action.target_cells[0] in body:
                return [action.target_cells[0]]
        source_cells = battle.unit_cells(ctx.source) if ctx.source is not None else []
        if source_cells:
            return [min(body, key=lambda cell: (min(cell.distance_to(src) for src in source_cells), cell.y, cell.x))]
        return body[:1]

    def context_health(self, ctx: DamageContext) -> float | None:
        return self.cell_hp.get(self.offset_for(ctx.target_cell)) if ctx.target_cell else None

    def apply_context_damage(self, battle: Battle, ctx: DamageContext) -> float | None:
        if ctx.target_cell is None:
            return None
        offset = self.offset_for(ctx.target_cell)
        before = self.cell_hp.get(offset)
        if before is None:
            return 0.0
        after = round(max(0.0, before - float(ctx.raw_damage or 0.0)), 4)
        if after > 0:
            self.cell_hp[offset] = after
        else:
            self.remove_cell(ctx.target_cell)
            battle.log_public_event(f"{ctx.target.name} 的身体格 ({ctx.target_cell.x},{ctx.target_cell.y}) 被破坏。",
                                    source=ctx.source, target=ctx.target)
        self.sync_total()
        return round(before - after, 4)

    def public_cell_health(self, battle: Battle) -> list[dict[str, float]] | None:
        owner = self.owner
        if owner is None or owner.position is None:
            return []
        return [{"x": owner.position.x + dx, "y": owner.position.y + dy,
                 "hp": hp, "max_hp": 1.0}
                for (dx, dy), hp in sorted(self.cell_hp.items())]


class OppressedInjuryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("被压迫的人民受伤易伤", "受伤后在下个本人回合承受的每段伤害+1。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or ctx.target is not owner or ctx.actual_damage <= 0 or not owner.alive:
            return
        status = owner.get_status("受伤后易伤")
        if status is None:
            owner.add_status(OppressedVulnerabilityStatus(), source=ctx.source)
        else:
            status.pending = True


def removable_body_cells(battle: Battle, actor: Unit) -> list[Position]:
    """A voluntary sacrifice may not split any still-connected body piece."""
    body = set(battle.unit_cells(actor))
    if not body:
        return []

    def component_count(cells: set[Position]) -> int:
        unseen = set(cells)
        count = 0
        while unseen:
            count += 1
            frontier = [unseen.pop()]
            while frontier:
                cell = frontier.pop()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    adjacent = cell.offset(dx, dy)
                    if adjacent in unseen:
                        unseen.remove(adjacent)
                        frontier.append(adjacent)
        return count

    before = component_count(body)
    legal = []
    for removed in sorted(body, key=lambda cell: (cell.y, cell.x)):
        remaining = body - {removed}
        if component_count(remaining) <= before:
            legal.append(removed)
    return legal


def legal_growth_cells(battle: Battle, actor: Unit) -> list[Position]:
    """Return legal orthogonal extensions of the current connected body."""
    if not actor.alive or actor.banished or actor.position is None:
        return []
    body = set(battle.unit_cells(actor))
    original_offsets = list(actor.footprint_offsets)
    candidates = {cell.offset(dx, dy) for cell in body
                  for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    legal: list[Position] = []
    try:
        for cell in sorted(candidates - body, key=lambda item: (item.y, item.x)):
            if not battle.in_bounds(cell):
                continue
            actor.set_footprint_cells([*body, cell])
            if battle.can_place_unit(actor, actor.position, ignore=actor, mover=actor):
                legal.append(cell)
    finally:
        actor.set_footprint_offsets(original_offsets)
    return legal


class RevolutionaryGrowthStatus(StatusEffect):
    requires_turn_start_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("革命军成长", "每个本人回合开始时选择一个合法正交邻格扩展身体。")

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or active_unit is not owner):
            return
        options = legal_growth_cells(battle, owner)
        if not options:
            return
        codes = [f"{cell.x},{cell.y}" for cell in options]
        selected = battle.optional_position_choice(
            owner, codes, action_name="革命军：选择增加一格身体",
            kind="required_placement", choice_context={"source_unit_id": owner.unit_id})
        if selected not in codes and getattr(battle, "_ai_probe_active", False):
            selected = max(codes, key=lambda code: self.ai_optional_choice_score(
                battle, owner, {"kind": "required_placement",
                                "action_name": "革命军：选择增加一格身体"}, code) or -1000.0)
        if selected not in codes:
            raise ActionError("请选择一个与身体正交相连且可进入的格子。")
        x, y = (int(part) for part in selected.split(",", 1))
        body = next(trait for trait in owner.traits if isinstance(trait, CellularPeopleTrait))
        body.add_cell(Position(x, y))
        battle.log_public_event(f"{owner.name} 的革命军扩展至 ({x},{y})。", source=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "required_placement"
                or prompt.get("action_name") != "革命军：选择增加一格身体"):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (ValueError, AttributeError):
            return -1000.0
        cell = Position(x, y)
        if cell not in legal_growth_cells(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        approach = min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=8)
        return 32.0 - approach * 3.0


class RevolutionaryArmySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("revolutionary_army", "革命军",
                         "本场一次；之后每个本人回合开始时选择一个合法正交邻格扩展身体。",
                         max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return ((False, "革命军已经发动。") if actor.has_status("革命军成长") else (True, ""))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(RevolutionaryGrowthStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 发动革命军。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return 64.0 + min(10, len(legal_growth_cells(battle, actor))) * 2.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class OppressedRedemptionSkill(Skill):
    """Choose one connected-body sacrifice, then one 2x2 damage area."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("oppressed_redemption", "救赎",
                         "破坏一个自身身体格；在范5内选2×2区域造成固定威力4的技能伤害，无视魔免。",
                         target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 2, 2, attack_range=5)

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any] | None = None) -> bool:
        return True

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Position, list[Position]]:
        choice = str(payload.get("choice_code") or payload.get("sacrifice_cell") or "")
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (ValueError, TypeError) as exc:
            raise ActionError("请选择一个可牺牲的身体格。") from exc
        sacrificed = Position(x, y)
        declared = battle.payload_positions(payload, "declared_redemption_cells")
        area = declared or match_payload_pattern(payload, self.patterns(battle, actor))
        if sacrificed not in removable_body_cells(battle, actor):
            raise ActionError("该身体格被破坏后必须仍保持身体连通。")
        return sacrificed, area

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not removable_body_cells(battle, actor):
            return False, "当前没有可牺牲的身体格。"
        if not self.patterns(battle, actor):
            return False, "范5内没有完整2×2区域。"
        if payload and (payload.get("choice_code") or payload.get("sacrifice_cell")):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = [positions_to_dict(cells) for cells in self.patterns(battle, actor)]
        choices = [{"code": f"{cell.x},{cell.y}",
                    "label": f"牺牲身体格 ({cell.x},{cell.y})", "patterns": patterns}
                   for cell in removable_body_cells(battle, actor)]
        return {"cells": positions_to_dict([cell for pattern in self.patterns(battle, actor)
                                            for cell in pattern]),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False,
                              "required_cells": 4, "choices": choices,
                              "choice_prompt": "先选择要牺牲的身体格。",
                              "cell_prompt": "再选择完整2×2伤害区域。"}}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        sacrificed, cells = self.selected(battle, actor, payload)
        return {"sacrifice_cell": f"{sacrificed.x},{sacrificed.y}",
                "declared_redemption_cells": positions_to_dict(cells)}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected(battle, actor, payload)[1]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.selected(battle, actor, payload)[1])

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        sacrificed, cells = self.selected(battle, actor, payload)
        body = next(trait for trait in actor.traits if isinstance(trait, CellularPeopleTrait))
        body.remove_cell(sacrificed)
        battle.log_public_event(f"{actor.name} 牺牲身体格 ({sacrificed.x},{sacrificed.y}) 发动救赎。",
                                source=actor)
        for target in remaining_area_recipients(battle, actor, payload, cells):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=4, is_skill=True,
                action_name=self.name, ignore_magic_immunity=True,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates: list[tuple[float, dict[str, Any]]] = []
        patterns = self.patterns(battle, actor)
        for sacrificed in removable_body_cells(battle, actor):
            for cells in patterns:
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code,
                           "choice_code": f"{sacrificed.x},{sacrificed.y}",
                           "cells": positions_to_dict(cells)}
                value = self._value_of_valid_sacrifice_and_area(battle, actor, sacrificed, cells)
                candidates.append((value, payload))
        candidates.sort(key=lambda entry: entry[0], reverse=True)
        return [payload for _, payload in candidates[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            sacrificed, cells = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        return self._value_of_valid_sacrifice_and_area(battle, actor, sacrificed, cells)

    def _value_of_valid_sacrifice_and_area(self, battle: Battle, actor: Unit,
                                         sacrificed: Position, cells: list[Position]) -> float:
        body = next(trait for trait in actor.traits if isinstance(trait, CellularPeopleTrait))
        sacrificed_hp = body.cell_hp.get(body.offset_for(sacrificed), 1.0)
        value = -28.0 - sacrificed_hp * 45.0
        for target in battle.effect_units_at_cells(cells):
            if target.total_shields():
                impact = 12.0
            else:
                hit_count = battle.unit_hit_count_for_cells(target, cells)
                power = 4 + max(0, hit_count - 1)
                damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
                impact = min(target.current_hp, damage) * 125.0
            value += impact if target.player_id != actor.player_id else -1.5 * impact
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def remaining_area_recipients(battle: Battle, actor: Unit, payload: dict[str, Any],
                              cells: list[Position], *, ignore: Unit | None = None) -> list[Unit]:
    targets = battle.effect_units_at_cells(cells, ignore=ignore)
    if battle.is_declared_resolution(actor, payload, {"skill"}):
        declared_ids = set(battle.resolving_action.target_unit_ids)
        return [target for target in targets if target.unit_id in declared_ids]
    return targets


class OppressedCatapultSkill(Skill):
    """在范5内选完整2×2区域，以固定威力2造成一次技能伤害。"""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("oppressed_catapult", "投石器",
                         "每本人轮一次；在范5内选择2×2区域，以固定威力2造成技能伤害。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 2, 2, attack_range=5)

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_oppressed_catapult_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_oppressed_catapult_cells": positions_to_dict(
            self.chosen_cells(battle, actor, payload))}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in remaining_area_recipients(battle, actor, payload, cells, ignore=actor):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=2, is_skill=True,
                action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -7.0
        enemy_impact = False
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            power = 2 + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            expected = max(0.0, battle.damage_rule.calculate_damage(power, target.stat("defense")))
            impact = min(target.current_hp, expected) * 65.0
            if target.total_shields():
                impact = 18.0
            if target.player_id == actor.player_id:
                value -= 1.5 * impact
            else:
                value += impact
                enemy_impact |= impact > 0
        return value if enemy_impact and value > 0 else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

