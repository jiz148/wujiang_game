"""Battle BattleReactionMixin methods, retained under the Battle public API."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any, Optional


class BattleReactionMixin:
    """A cohesive Battle responsibility with no independent state."""

    def available_reaction_options(self, unit: Unit, queued_action: QueuedAction) -> list[ReactionOption]:
        from wujiang.tactical.engine.core import (
            Position,
            ReactionOption,
        )
        passive_counter_phase = bool(
            self.pending_chain is not None
            and self.pending_chain.queued_action is queued_action
            and self.pending_chain.passive_counter_phase
        )
        confirmed_damage_event = bool(queued_action.payload.get("confirmed_damage_event"))
        if (not confirmed_damage_event and self.shield_auto_blocks_chain(unit, queued_action)
                and not passive_counter_phase):
            return []
        source = self.units.get(queued_action.actor_id)
        if not confirmed_damage_event and source is not None and any(
            callable(block := getattr(component, "blocks_target_reaction", None))
            and block(self, unit, queued_action)
            for component in source.iter_components()
        ):
            return []
        bypass_free_block_counter = bool(
            queued_action.action_type == "skill" and source is not None
            and (skill := source.skill_map().get(str(queued_action.payload.get("skill_code") or ""))) is not None
            and getattr(skill, "bypasses_block_counter", False)
        )
        affected_by_source = set(queued_action.reaction_target_unit_ids)
        affected_by_source.update(target.unit_id for target in self.effect_units_at_cells(queued_action.reaction_target_cells))
        bystander_skill_locked = bool(
            queued_action.action_type in {"attack", "skill", "skill_effect"}
            and source is not None
            and any(getattr(component, "blocks_bystander_reactions", False)
                    for component in source.iter_components())
            and unit.unit_id not in affected_by_source
        )
        reaction_target = self.reaction_proxy_target(unit, queued_action)
        options: list[ReactionOption] = []
        for skill in ([] if bystander_skill_locked and not passive_counter_phase else unit.action_skills()):
            if (queued_action.payload.get("confirmed_damage_event")
                    and not getattr(skill, "reacts_to_confirmed_damage", False)):
                continue
            if passive_counter_phase and not skill.reacts_to_enemy_passive_reaction:
                continue
            if queued_action.action_type == "move" and not skill.reacts_to_enemy_move:
                continue
            ok, _ = skill.can_react_to(self, unit, queued_action)
            if not ok:
                continue
            raw_preview = skill.reaction_preview(self, unit, queued_action)
            preview = self.mounted_skill_preview(unit, skill, raw_preview)
            if (preview is not raw_preview and preview.get("requires_target")
                    and not preview.get("target_unit_ids") and not preview.get("cells")
                    and not preview.get("selection")):
                continue
            if (skill.is_displacement_skill and preview.get("requires_target") and not preview.get("cells")
                    and not preview.get("target_unit_ids") and not preview.get("selection")):
                continue
            ship = self.mounted_unit_for(unit) if skill.reaction_timing == "passive" else None
            if (ship is not None and ship.allows_multiple_riders
                    and getattr(ship, "ship_passive_claim_turn", -1) == self.turn_number
                    and getattr(ship, "ship_passive_claim_rider_id", None) != unit.unit_id):
                available_ids = [unit_id for unit_id in preview.get("target_unit_ids", [])
                                 if unit_id != ship.unit_id]
                if not available_ids:
                    continue
                preview = dict(preview, target_unit_ids=available_ids,
                               cells=[cell for cell in preview.get("cells", [])
                                      if Position(int(cell["x"]), int(cell["y"])) not in self.unit_cells(ship)])
            options.append(
                ReactionOption(
                    unit_id=unit.unit_id,
                    action_code=skill.code,
                    action_name=skill.name,
                    action_type="skill",
                    timing=skill.reaction_timing,
                    chain_speed=skill.reaction_chain_speed,
                    description=skill.description,
                    preview=preview,
                )
            )
        if (not bypass_free_block_counter and self.unit_can_use_counter(unit)
                and queued_action.speed < 2 and reaction_target is not None):
            if self.unit_can_use_block_counter(unit):
                options.append(
                    ReactionOption(
                        unit_id=unit.unit_id,
                        action_code="block",
                        action_name="格挡",
                        action_type="reaction_action",
                        timing="reaction",
                        chain_speed=2,
                        description="下一次伤害结算时守 +1，只持续到这次连锁结算结束。",
                        preview={"cells": [cell.to_dict() for cell in self.unit_cells(reaction_target)], "target_unit_ids": [], "requires_target": False},
                    )
                )
            attacker = self.units.get(queued_action.actor_id)
            if (
                attacker is not None
                and self.attack_target_allowed(unit, attacker)[0]
            ):
                counter_preview = {"cells": [cell.to_dict() for cell in self.unit_cells(attacker)],
                                   "target_unit_ids": [attacker.unit_id], "requires_target": False}
                description = "对你所连锁的攻击或技能使用者进行一次普攻式反击，需在自身攻击范围内。"
                for component in unit.iter_components():
                    presentation = getattr(component, "counter_reaction_presentation", None)
                    if callable(presentation):
                        counter_preview, description = presentation(self, unit, counter_preview, description)
                options.append(
                    ReactionOption(
                        unit_id=unit.unit_id,
                        action_code="counter",
                        action_name="反击",
                        action_type="reaction_action",
                        timing="reaction",
                        chain_speed=2,
                        description=description,
                        preview=counter_preview,
                    )
                )
        return options


    def shield_auto_blocks_chain(self, unit: Unit, queued_action: QueuedAction) -> bool:
        if queued_action.payload.get("pass_through_damage"):
            return False
        recipient = self._reaction_effect_recipient(unit, queued_action)
        anti_pierce = any(component.ignores_incoming_piercing for component in recipient.iter_components())
        target_piercing = recipient.unit_id in queued_action.payload.get("piercing_target_unit_ids", ())
        actor = self.units.get(queued_action.actor_id)
        piercing_followup = queued_action.action_type == "attack" and actor is not None and any(
            callable(hook := getattr(component, "piercing_basic_attack_followup_applies", None))
            and hook(self, actor, recipient)
            for component in actor.iter_components()
        )
        return (
            queued_action.action_type in {"attack", "skill", "skill_effect"}
            and queued_action.speed == 1
            and recipient.total_shields() > 0
            and (anti_pierce or not (target_piercing or queued_action.payload.get("ignore_shield") or queued_action.payload.get("half_ignore_shield")
                                     or queued_action.payload.get("piercing_followup") or piercing_followup))
        )


    def action_ignores_stealth(self, queued_action: QueuedAction) -> bool:
        return bool(queued_action.payload.get("ignore_stealth"))


    def _reaction_effect_recipient(self, unit: Unit, queued_action: QueuedAction) -> Unit:
        if unit.unit_id in queued_action.target_unit_ids and (
            queued_action.payload.get("target_mounted_rider_directly")
            or queued_action.payload.get("attack_mounted_rider_directly")
        ):
            return unit
        return self.effect_recipient(unit)


    def target_can_chain_against(self, unit: Unit, queued_action: QueuedAction) -> bool:
        if not unit.alive or unit.position is None or unit.banished:
            return False
        recipient = self._reaction_effect_recipient(unit, queued_action)
        checked = getattr(queued_action, "immediate_reaction_recipient_ids", None)
        if checked is not None and recipient.unit_id not in checked:
            return False
        if any(effect.blocks_action_effect(self, recipient, queued_action) for effect in self.field_effects):
            return False
        if queued_action.action_type == "skill":
            source = self.units.get(queued_action.actor_id)
            skill = source.skill_map().get(queued_action.payload.get("skill_code")) if source is not None else None
            if skill is not None:
                return skill.target_can_react_to_effect(self, source, recipient, queued_action.payload)
        return True


    def _reaction_impact_state(self, unit: Unit) -> tuple:
        stats_and_resources = (
            unit.current_hp, unit.current_mana, unit.total_shields(),
            unit.attack_actions_per_turn(), unit.normal_move_actions_per_turn(),
            unit.targeting_range(), *(unit.stat(stat) for stat in ("attack", "defense", "speed", "mana")),
        )
        restrictions = (unit.cannot_move, unit.cannot_attack, unit.cannot_heal, unit.cannot_use_skills)
        identity_and_location = (unit.player_id, unit.race, unit.position, frozenset(self.unit_cells(unit)),
                                 unit.mounted_on_unit_id)
        ignores_direct_effects = unit.direct_effects_blocked()
        components = list(unit.iter_components())
        components.extend(effect for effect in self.field_effects if not ignores_direct_effects
                          or getattr(effect, "ignores_direct_effect_immunity", False))
        blocked_skills = {skill.code for skill in unit.action_skills()
                          if any(component.blocks_skill_use(self, unit, skill)[0] for component in components)}
        negative_statuses = {}
        nonnegative_statuses = set()
        for status in unit.statuses:
            if status.is_negative_for(self, unit):
                negative_statuses[id(status)] = float("inf") if status.duration is None else status.duration
            elif (not getattr(status, "expires_after_action_token", None)
                  and not getattr(status, "expires_after_declaration_id", None)):
                nonnegative_statuses.add((type(status), status.name))
        return stats_and_resources, restrictions, identity_and_location, blocked_skills, negative_statuses, nonnegative_statuses


    def _immediate_reaction_recipients(self, queued_action: QueuedAction, units: list[Unit]) -> tuple[str, ...]:
        from wujiang.platform.id_sequence import isolated_ids
        from wujiang.tactical.engine.core import ActionError, DamageChoiceRequired
        from wujiang.tactical.prediction import (
            UncertainReactionImpact,
            deterministic_reaction_probe,
            prediction_rollback,
        )

        # Use the same settlement path as play. Stop at any dependent action
        # or choice and leave its own window to the real resolution.
        recipients = {unit.unit_id: unit for unit in units}
        try:
            with prediction_rollback(self), isolated_ids(), self.suppress_logs(), deterministic_reaction_probe():
                self.on_replay_checkpoint = None
                self._draining_followup_actions = True
                self._opening_reaction_action = None
                damage_ids: set[str] = set()
                self._reaction_probe_damage_ids = damage_ids
                before = {uid: self._reaction_impact_state(unit) for uid, unit in recipients.items()}
                self.resolve_queued_action(replace(
                    queued_action,
                    payload=deepcopy(queued_action.payload),
                    target_unit_ids=list(queued_action.target_unit_ids),
                    target_cells=list(queued_action.target_cells),
                ))
                affected = []
                for uid, (resources, restrictions, identity_and_location, blocked_skills, negative, nonnegative) in before.items():
                    unit = self.units.get(uid)
                    if uid in damage_ids or unit is None or not unit.alive or unit.banished:
                        affected.append(uid)
                        continue
                    new_resources, new_restrictions, new_identity_and_location, new_blocked, new_negative, new_nonnegative = (
                        self._reaction_impact_state(unit)
                    )
                    if (new_identity_and_location != identity_and_location
                            or any(new < old for old, new in zip(resources, new_resources))
                            or any(new and not old for old, new in zip(restrictions, new_restrictions))
                            or bool(new_blocked - blocked_skills) or bool(nonnegative - new_nonnegative)
                            or any(duration > negative.get(status, -1) for status, duration in new_negative.items())):
                        affected.append(uid)
                return tuple(affected)
        except (UncertainReactionImpact, DamageChoiceRequired, ActionError):
            # Do not remove a legal defense based on an unresolved outcome.
            return tuple(recipients)


    def reaction_affected_units(self, queued_action: QueuedAction) -> list[Unit]:
        actor = self.units.get(queued_action.actor_id)
        if actor is None and queued_action.payload.get("after_death_effect"):
            actor = next((unit for unit in self.destroyed_units if unit.unit_id == queued_action.actor_id), None)
        if not self.queued_action_source_is_available(actor, queued_action):
            return []
        affected: list[Unit] = []
        seen: set[str] = set()
        for unit_id in queued_action.reaction_target_unit_ids:
            if unit_id in seen:
                continue
            seen.add(unit_id)
            unit = self.units.get(unit_id)
            if unit is None or not unit.alive or unit.banished:
                continue
            unit = self._reaction_effect_recipient(unit, queued_action)
            if unit.unit_id != unit_id and unit.unit_id in seen:
                continue
            seen.add(unit.unit_id)
            if (unit.player_id == actor.player_id
                    and not (queued_action.payload.get("forced_friendly_reactions") and unit is not actor)):
                continue
            if not self.target_can_chain_against(unit, queued_action):
                continue
            if self.shield_auto_blocks_chain(unit, queued_action):
                continue
            affected.append(unit)
        return affected


    def create_reaction_window(self, queued_action: QueuedAction) -> Optional[ReactionWindow]:
        from wujiang.tactical.engine.core import (
            ReactionWindow,
            forecasting_active,
            prediction_note,
            random,
        )
        from wujiang.tactical.prediction import require_non_probe_execution

        require_non_probe_execution()
        if queued_action.payload.get("confirmed_damage_event"):
            candidate_ids = []
            options_by_unit = {}
            for unit in self.enemy_units(queued_action.source_player_id):
                if not unit.alive or unit.banished or unit.position is None:
                    continue
                options = [option for option in self.available_reaction_options(unit, queued_action)
                           if option.action_type == "skill" and getattr(
                               unit.skill_map().get(option.action_code), "reacts_to_confirmed_damage", False)]
                if options:
                    candidate_ids.append(unit.unit_id)
                    options_by_unit[unit.unit_id] = options
            if not candidate_ids:
                return None
            return ReactionWindow(reactive_player_id=self.units[candidate_ids[0]].player_id,
                                  queued_action=queued_action,
                                  pending_reactor_ids=candidate_ids,
                                  options_by_unit=options_by_unit)
        enemy_move = queued_action.action_type == "move" and queued_action.source_player_id in self.team_ids
        if enemy_move and not any(skill.reacts_to_enemy_move for unit in self.enemy_units(queued_action.source_player_id)
                                  for skill in unit.skills):
            return None
        global_skill_reaction = (
            queued_action.action_type in {"skill", "attack"}
            and queued_action.source_player_id in self.team_ids
            and any(skill.can_react_to(self, unit, queued_action)[0]
                    for unit in self.enemy_units(queued_action.source_player_id)
                    for skill in unit.action_skills()
                    if ((queued_action.action_type == "skill" and skill.reacts_to_unaffected_enemy_skill)
                        or getattr(skill, "reacts_to_unaffected_enemy_action", False)))
        )
        if queued_action.speed >= 3 or (not enemy_move and not global_skill_reaction
                                        and (not queued_action.hostile or not queued_action.target_unit_ids)):
            return None
        affected_units = [] if enemy_move else self.reaction_affected_units(queued_action)
        if (affected_units and queued_action.action_type in {"attack", "skill", "skill_effect"}
                and getattr(queued_action, "immediate_reaction_recipient_ids", None) is None
                and not forecasting_active() and not getattr(self, "_ai_probe_active", False)
                and not getattr(self, "_forecasting_action", False)):
            queued_action.immediate_reaction_recipient_ids = self._immediate_reaction_recipients(
                queued_action, affected_units)
            immediate_ids = queued_action.immediate_reaction_recipient_ids
            affected_units = [unit for unit in affected_units if unit.unit_id in immediate_ids]
        if not affected_units and not enemy_move and not global_skill_reaction:
            return None
        unaffected_only = global_skill_reaction and not affected_units and not enemy_move
        # Include supporters for every affected faction. Other factions only
        # receive skills explicitly reacting to an unrelated enemy action.
        affected_teams = {unit.player_id for unit in affected_units}
        reactive_teams = tuple(team for team in self.team_ids if team in affected_teams
                               or (team != queued_action.source_player_id and (enemy_move or global_skill_reaction)))
        candidate_ids: list[str] = []
        options_by_unit: dict[str, list[ReactionOption]] = {}
        candidates_by_id: dict[str, Unit] = {}
        dead_reactors = [
            unit for unit in self.destroyed_units
            if unit.player_id in reactive_teams and unit.last_position is not None
            and not unit.alive and not unit.banished
            and any(skill.can_react_after_destroyed(self, unit, queued_action) for skill in unit.skills)
        ]
        supporters = [unit for team in reactive_teams for unit in self.player_units(team)]
        for unit in [*affected_units, *supporters, *dead_reactors]:
            if unit.unit_id in candidate_ids:
                continue
            if (((not unit.alive or unit.position is None) and unit not in dead_reactors)
                    or unit.banished):
                continue
            options = self.available_reaction_options(unit, queued_action)
            if not enemy_move and unit.player_id not in affected_teams:
                options = [option for option in options if option.action_type == "skill" and (
                    getattr(unit.skill_map().get(option.action_code), "reacts_to_unaffected_enemy_skill", False)
                    or getattr(unit.skill_map().get(option.action_code),
                               "reacts_to_unaffected_enemy_action", False))]
            if options:
                candidate_ids.append(unit.unit_id)
                candidates_by_id[unit.unit_id] = unit
                options_by_unit[unit.unit_id] = options
        if forecasting_active():
            # Full-AI rules score under the public "opponent does not chain"
            # assumption. Window display order contributes no outcome utility;
            # avoid drawing live tie priorities for that unexecuted window.
            prediction_note("neutral_reaction_order_ties", len(candidate_ids))
        candidate_ids.sort(
            key=lambda unit_id: (
                -float(candidates_by_id[unit_id].stat("speed")),
                -int(candidates_by_id[unit_id].level),
                0.5 if forecasting_active() else random.random(),
            )
        )
        # Some instant skills react to an enemy *receiving* the source side's
        # damage. Keep the defensive choices first, then expose only the
        # source-side skills that explicitly opt into this shared window.
        source_side_ids: list[str] = []
        source_side_units = ([] if unaffected_only
                             else self.player_units(queued_action.source_player_id))
        for unit in source_side_units:
            if unit.unit_id in candidate_ids or not unit.alive or unit.banished or unit.position is None:
                continue
            source_options = [option for option in self.available_reaction_options(unit, queued_action)
                              if option.action_type == "skill" and getattr(
                                  unit.skill_map().get(option.action_code), "source_side_reaction", False)]
            if source_options:
                source_side_ids.append(unit.unit_id)
                candidates_by_id[unit.unit_id] = unit
                options_by_unit[unit.unit_id] = source_options
        source_side_ids.sort(key=lambda unit_id: (-float(self.units[unit_id].stat("speed")),
                                                   -int(self.units[unit_id].level), unit_id))
        candidate_ids.extend(source_side_ids)
        if not candidate_ids:
            return None
        # A passive reaction is declared after the ordinary defenders are
        # offered their choices. Give opt-in counter skills a final choice once
        # those declarations are known, before reverse-order resolution.
        deferred_counter_ids = [] if unaffected_only else [
            unit.unit_id for player_id in dict.fromkeys((*reactive_teams, queued_action.source_player_id))
            for unit in self.player_units(player_id)
            if unit.alive and unit.position is not None and not unit.banished
            and any(skill.reacts_to_enemy_passive_reaction for skill in unit.skills)
        ]
        return ReactionWindow(
            reactive_player_id=candidates_by_id[candidate_ids[0]].player_id,
            queued_action=queued_action,
            pending_reactor_ids=candidate_ids,
            options_by_unit=options_by_unit,
            deferred_passive_counter_ids=deferred_counter_ids,
        )


    def execute_reaction_option(
        self,
        option: ReactionOption,
        queued_action: QueuedAction,
        reaction_payload: Optional[dict[str, Any]] = None,
    ) -> None:
        actor = self.get_unit(option.unit_id)
        if option.action_type == "skill":
            skill = actor.get_skill(option.action_code)
            if skill.is_displacement_skill and self.field_effects:
                from copy import deepcopy

                from wujiang.tactical.heroes.ancient_orc import roar_invalidates_displacement

                if roar_invalidates_displacement(self, lambda: skill.react(
                    self, actor, deepcopy(reaction_payload or {}), deepcopy(queued_action),
                )):
                    skill.finalize_use(self, actor)
                    self.log(f"【{skill.name}】与远古怒吼冲突，发动无效。")
                    return
            skill.react(self, actor, reaction_payload or {}, queued_action)
            skill.finalize_use(self, actor)
            self.log(f"{actor.name} 连锁使用【{skill.name}】。")
            return
        self.resolve_reaction_action(actor, option.action_code, queued_action)


    def resolve_reaction_action(self, actor: Unit, action_code: str, queued_action: QueuedAction) -> None:
        from wujiang.tactical.engine.core import (
            ActionError,
            TemporaryDefenseStatus,
        )
        if action_code == "block":
            status = next((replacement for component in actor.iter_components()
                           if (replacement := component.block_status_for_reaction(self, actor)) is not None), None)
            actor.add_status(
                status or TemporaryDefenseStatus(
                    "格挡",
                    defense_delta=1,
                    description="下一次伤害结算时守 +1。",
                    expire_with_chain=True,
                )
            )
            self.log(f"{actor.name} 进入格挡姿态。")
            return
        if action_code == "counter":
            source = self.units.get(queued_action.actor_id)
            if source is None:
                return
            ok, _ = self.attack_target_allowed(actor, source)
            if not ok:
                return
            ctx = self.resolve_attack_damage(actor, source, action_name="\u53cd\u51fb", tags={"counter"})
            actor.notify_basic_attack_finished(self, {"counter": True, "reaction_attack": True},
                                               [ctx] if ctx is not None else [], missed=ctx is None)
            self.log(f"{actor.name} \u53d1\u52a8\u4e86\u53cd\u51fb\u3002")
            return
        raise ActionError("未知连锁动作。")


    def finalize_reaction_window(self) -> None:
        if self.pending_chain is None:
            return
        queued = self.pending_chain.queued_action
        reactions = list(reversed(self.pending_chain.chosen_reactions))
        queued.payload["enemy_reacted"] = any(reaction.source_player_id != queued.source_player_id for reaction in reactions)
        actor = self.units.get(queued.actor_id)
        track_prevention = queued.action_type == "attack" and actor is not None and any(
            getattr(component, "track_attack_reaction_prevention", False) for component in actor.iter_components()
        )
        queued.payload["enemy_skill_prevented_attack"] = False
        queued.payload["passive_attack_preventer_ids"] = []
        self.pending_chain = None
        chain_turn = self.turn_number
        previous_suppression = getattr(self, "_reaction_trait_suppression_action", None)
        self._reaction_trait_suppression_action = queued
        try:
            for reaction in reactions:
                enemy_skill = track_prevention and reaction.action_type == "reaction_skill" and reaction.source_player_id != queued.source_player_id
                would_hit = self.attack_would_deal_damage(queued) if enemy_skill else False
                if actor is not None and actor.alive:
                    for component in list(actor.iter_components()):
                        component.on_action_chained(self, queued, reaction)
                self.resolve_queued_action(reaction)
                if actor is not None:
                    for component in list(actor.iter_components()):
                        component.on_chain_reaction_resolved(self, queued, reaction)
                if queued.action_type == "skill" and reaction.action_type == "reaction_skill" and actor is not None:
                    actor.get_skill(queued.payload["skill_code"]).on_reaction_resolved(self, queued, reaction)
                if reaction.action_type == "reaction_skill" and reaction.payload.get("action_code") == "evasion":
                    completed = queued.payload.setdefault("completed_evasion_unit_ids", [])
                    for unit_id in reaction.payload.get("completed_evasion_unit_ids", []):
                        if unit_id not in completed:
                            completed.append(unit_id)
                if self.turn_number != chain_turn:
                    return
                if would_hit and not self.attack_would_deal_damage(queued):
                    queued.payload["enemy_skill_prevented_attack"] = True
                    reactor = self.units.get(reaction.actor_id)
                    if reactor is not None:
                        used = reactor.get_skill(reaction.payload.get("action_code") or reaction.payload["skill_code"])
                        if used.timing in {"passive", "reaction"}:
                            queued.payload["passive_attack_preventer_ids"].append(reactor.unit_id)
                if self.winner is not None:
                    return
            self._reaction_trait_suppression_action = previous_suppression
            before_source = getattr(self, "_before_reaction_source_actions", [])
            if before_source:
                self._before_reaction_source_actions = []
                queued.payload["_resume_after_reaction_action"] = True
                self.pending_followup_actions.appendleft(queued)
                for action in reversed(before_source):
                    self.pending_followup_actions.appendleft(action)
            else:
                previous_priority = getattr(self, "_priority_followup_insert_at", None)
                if queued.payload.get("_before_reaction_source_action"):
                    self._priority_followup_insert_at = 0
                try:
                    self.resolve_queued_action(queued)
                finally:
                    self._priority_followup_insert_at = previous_priority
        finally:
            self._before_reaction_source_actions = []
            self._reaction_trait_suppression_action = previous_suppression
            self.expire_chain_temporary_statuses()
            self.advance_followup_actions()


    def advance_reaction_window(self) -> None:
        if self.pending_chain is None:
            return
        while self.pending_chain.pending_reactor_ids and not self.pending_chain.options_by_unit.get(self.pending_chain.pending_reactor_ids[0]):
            self.pending_chain.pending_reactor_ids.pop(0)
        if not self.pending_chain.pending_reactor_ids and not self.pending_chain.passive_counter_phase:
            window = self.pending_chain
            window.passive_counter_phase = True
            for unit_id in window.deferred_passive_counter_ids:
                unit = self.units.get(unit_id)
                if unit is None or not unit.alive or unit.banished:
                    continue
                options = [
                    option for option in self.available_reaction_options(unit, window.queued_action)
                    if option.action_type == "skill" and unit.get_skill(
                        option.action_code).reacts_to_enemy_passive_reaction
                ]
                if options:
                    window.pending_reactor_ids.append(unit_id)
                    window.options_by_unit[unit_id] = options
        if not self.pending_chain.pending_reactor_ids:
            self.finalize_reaction_window()
        else:
            next_unit = self.get_unit(self.pending_chain.pending_reactor_ids[0])
            self.pending_chain.reactive_player_id = next_unit.player_id


