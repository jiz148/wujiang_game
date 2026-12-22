"""Battle BattleUnitsMixin methods, retained under the public API."""

from __future__ import annotations

from typing import Any, Optional

class BattleUnitsMixin:
    """A cohesive Battle responsibility with no independent state."""

    def unit_can_host_equipment(self, host: Unit, equipment: Unit) -> bool:
        return all(component.can_host_equipment(self, host, equipment)
                   for component in host.iter_components())

    def mounted_skill_effect_sources(self, caster: Unit, skill: Skill) -> list[Unit]:
        mount = self.mounted_unit_for(caster)
        if mount is None:
            return []
        return [mount] if any(component.can_source_mounted_skill(self, mount, caster, skill)
                              for component in mount.iter_components()) else []

    def selected_skill_effect_source(self, caster: Unit | None) -> Unit | None:
        """Resolve declared attribution only; costs and caster stats remain unchanged."""
        if caster is None or self.resolving_action is None:
            return caster
        chosen_id = str(self.resolving_action.payload.get("effect_source_unit_id") or "")
        if not chosen_id or self.resolving_action.actor_id != caster.unit_id:
            return caster
        return (self.units.get(chosen_id)
                or next((unit for unit in self.destroyed_units if unit.unit_id == chosen_id), None)
                or caster)

    def unit_entry_allowed(self, unit: Unit) -> tuple[bool, str]:
        if unit.player_id in self.surrendered_teams:
            return False, "该阵营已投降。"
        if any(removed.unit_id == unit.unit_id for removed in self.erased_units):
            return False, "该单位已从战场彻底消失，不能再次入场。"
        for effect in self.field_effects:
            allowed, reason = effect.allows_unit_entry(self, unit)
            if not allowed:
                return False, reason
        return True, ""

    def add_unit(self, unit: Unit, position: Position, *, allow_stealth_overlap: bool = False,
                 trigger_enter_effects: bool = True, summoning: bool = False) -> None:
        from wujiang.tactical.engine.core import (
            ActionError,
            weakref,
        )
        allowed, reason = self.unit_entry_allowed(unit)
        if not allowed:
            raise ActionError(reason)
        if not self.can_place_unit(
            unit,
            position,
            ignore=unit,
            mover=unit,
            allow_stealth_overlap=allow_stealth_overlap,
            summoning=summoning,
        ):
            raise ActionError("目标位置已被占用。")
        unit.position = position
        unit._battle_ref = weakref.ref(self)
        if unit.is_summon and not unit.can_act_on_entry_turn and self.current_turn_unit() is not None:
            # Direct add_unit summons follow the same entry-turn delay as summon_unit.
            # Explicit entry-action exceptions set can_act_on_entry_turn before placement.
            unit.turn_ready = False
            unit.can_act_on_entry_turn = True
        if unit.is_summon and not hasattr(unit, "original_weather_race"):
            parent = self.units.get(unit.summoner_id or "")
            unit.original_weather_race = getattr(parent, "original_weather_race", parent.race if parent else unit.race)
        self.units[unit.unit_id] = unit
        if unit.player_id not in self.team_ids:
            self.team_ids = tuple(sorted((*self.team_ids, unit.player_id)))
        self.log(f"{unit.name} 进入战场。")
        for component in list(unit.iter_components()):
            if trigger_enter_effects:
                component.on_enter_battle(self)
            component.on_destroyed_hero_count_changed(self, self.destroyed_hero_count())
        for effect in list(self.field_effects):
            effect.on_unit_entered(self, unit)


    def remove_unit(self, unit: Unit) -> None:
        if unit.unit_id not in self.units or getattr(unit, "_removal_in_progress", False):
            return
        was_destroyed = not unit.alive
        self.capture_destruction_position(unit)
        if was_destroyed and unit.alive:
            return
        unit._removal_in_progress = True
        try:
            self._remove_unit(unit)
        finally:
            unit._removal_in_progress = False


    def capture_destruction_position(self, unit: Unit) -> None:
        if unit.alive or unit.position is None:
            return
        action = self.resolving_action
        skill_death = getattr(unit, "_hell_death_from_damage", None)
        if hasattr(unit, "_hell_death_from_damage"):
            delattr(unit, "_hell_death_from_damage")
        if skill_death is None:
            skill_death = action is not None and action.action_type in {"skill", "reaction_skill", "skill_effect"}
        for component in list(unit.iter_components()):
            callback = getattr(component, "on_hell_dragon_destroyed", None)
            if callable(callback):
                callback(self)
        for component in list(unit.iter_components()):
            component.on_owner_destruction_pending(self)
        if unit.alive:
            return
        if skill_death and not getattr(unit, "_suppress_hell_forced_skill_death", False):
            for component in list(unit.iter_components()):
                callback = getattr(component, "on_hell_forced_skill_death", None)
                if callable(callback):
                    callback(self)
        if hasattr(unit, "_suppress_hell_forced_skill_death"):
            delattr(unit, "_suppress_hell_forced_skill_death")
        # Damage may temporarily use the declared origin; death belongs to the real body.
        unit.last_position = getattr(unit, "_resolution_actual_position", None) or unit.position
        unit.last_destroyed_cells = unit.footprint_cells_at(unit.last_position)
        unit.destruction_count = getattr(unit, "destruction_count", 0) + 1
        unit.position = None
        self.log(f"{unit.name} 被击破。")
        for observer in list(self.all_units()):
            for component in list(observer.iter_components()):
                component.on_unit_destroyed(self, unit)
        unit._last_destroying_source_unit_id = unit.__dict__.pop("_destroying_source_unit_id", None)
        if unit.is_summon and unit.summoner_id:
            summoner = self.units.get(unit.summoner_id)
            if summoner is not None and summoner.alive:
                for component in list(summoner.iter_components()):
                    component.on_owned_summon_destroyed(self, unit)


    def _remove_unit(self, unit: Unit) -> None:
        for component in list(unit.iter_components()):
            component.on_owner_removed(self)
        for rider in self.riders_for(unit):
            self.clear_mounted_state(rider)
        if unit.mounted_on_unit_id:
            self.clear_mounted_state(unit)
        if unit.unit_id in self.units:
            del self.units[unit.unit_id]


    def add_field_effect(self, effect: BattleFieldEffect, *, source: Unit | None = None) -> None:
        if ("soft_persimmon" in getattr(self, "special_mode_codes", ())
                and not getattr(effect, "global_weather", False)
                and not hasattr(effect, "source_unit_id")):
            origin = source or (self.units.get(self.resolving_action.actor_id)
                                if self.resolving_action is not None else None)
            if origin is not None:
                effect.source_unit_id = origin.unit_id
        candidates = self.field_effects
        if getattr(effect, "global_weather", False):
            owner = source.player_id if source is not None else getattr(effect, "weather_owner_player_id", None)
            if owner is None:
                owner = getattr(effect, "source_player_id", None)
            if owner is None:
                weather_source = self.units.get(str(getattr(effect, "source_unit_id", "")))
                owner = weather_source.player_id if weather_source is not None else None
            if owner is None and self.resolving_action is not None:
                action_source = self.units.get(self.resolving_action.actor_id)
                owner = action_source.player_id if action_source is not None else None
            effect.weather_owner_player_id = owner
            effect.weather_owner_player_ids = {owner} if owner is not None else set()
            candidates = [item for item in self.field_effects if getattr(item, "global_weather", False)
                          and (owner in getattr(item, "weather_owner_player_ids", set())
                               or self.canonical_weather_name(getattr(item, "weather_name", "")) == self.canonical_weather_name(getattr(effect, "weather_name", "")))]
        if effect.merge_into_existing(self, candidates):
            if getattr(effect, "global_weather", False) and owner is not None:
                for existing in candidates:
                    if self.canonical_weather_name(getattr(existing, "weather_name", "")) == self.canonical_weather_name(getattr(effect, "weather_name", "")):
                        existing.weather_owner_player_ids = set(getattr(existing, "weather_owner_player_ids", set())) | {owner}
                        existing.weather_owner_player_id = owner
                        break
            self.enforce_sandstorm_stealth_rules()
            return
        self.field_effects.append(effect)
        if not getattr(effect, "hidden", False):
            self.log(f"场地效果【{effect.name}】生效。")
        self.enforce_sandstorm_stealth_rules()


    def remove_field_effect(self, effect: BattleFieldEffect) -> None:
        if effect in self.field_effects:
            self.field_effects.remove(effect)
            if not getattr(effect, "hidden", False):
                self.log(f"场地效果【{effect.name}】结束。")
            if getattr(effect, "weather_name", None):
                for unit in self.all_units():
                    unit.clamp_mana()


    def weather_effect_applies(self, effect: BattleFieldEffect, unit: Unit) -> bool:
        """One contribution per named weather at the recipient's real footprint."""
        name = self.canonical_weather_name(getattr(effect, "weather_name", ""))
        position = getattr(unit, "_resolution_actual_position", None) or unit.position
        cells = self.unit_cells_at(unit, position) if position is not None and not unit.banished else []
        if not cells:
            return False
        for existing in self.field_effects:
            if self.canonical_weather_name(getattr(existing, "weather_name", "")) != name:
                continue
            if not existing.weather_is_active(self):
                continue
            affected = existing.affected_cells(self)
            if (getattr(existing, "global_weather", False) and not affected) or any(cell in affected for cell in cells):
                return existing is effect
        return False


    def notify_field_basic_attack_finished(self, actor: Unit, payload: dict[str, Any], contexts: list[DamageContext], *, missed: bool = False) -> None:
        if getattr(self, "_measuring_attack_success", False):
            return
        for effect in list(self.field_effects):
            effect.on_basic_attack_finished(self, actor, payload, contexts, missed)


    def has_weather(self, name: str) -> bool:
        return any(self.canonical_weather_name(getattr(effect, "weather_name", "")) == self.canonical_weather_name(name)
                   and effect.weather_is_active(self) for effect in self.field_effects)


    def cell_has_weather(self, name: str, cell: Position) -> bool:
        for effect in self.field_effects:
            if self.canonical_weather_name(getattr(effect, "weather_name", "")) != self.canonical_weather_name(name):
                continue
            if not effect.weather_is_active(self):
                continue
            affected = effect.affected_cells(self)
            if not affected:
                if getattr(effect, "global_weather", False):
                    return True
                continue
            if any(target.x == cell.x and target.y == cell.y for target in affected):
                return True
        return False


    def unit_in_weather(self, name: str, unit: Unit) -> bool:
        position = getattr(unit, "_resolution_actual_position", None) or unit.position
        return position is not None and not unit.banished and any(self.cell_has_weather(name, cell) for cell in self.unit_cells_at(unit, position))

    def unit_passes_through_units(self, unit: Unit) -> bool:
        return unit.ignore_units_while_moving or any(
            effect.grants_pass_through_to(self, unit) for effect in self.field_effects
        )


    def enforce_sandstorm_stealth_rules(self) -> None:
        from wujiang.tactical.heroes.mechanics.weather_benefit import ignores_adverse_weather

        for unit in list(self.all_units()):
            if not unit.alive or unit.position is None or unit.banished:
                continue
            if not self.unit_in_weather("沙尘", unit):
                continue
            if ignores_adverse_weather(self, unit, "沙尘"):
                continue
            for status in list(unit.statuses):
                if status.name == "隐身" or getattr(status, "grants_stealth", False):
                    unit.remove_status(status, self)


    def all_units(self) -> list[Unit]:
        return list(self.units.values())


    def components_for(self, unit: Unit) -> list[BattleComponent]:
        from wujiang.tactical.engine.core import (
            direct_scoring,
        )
        if direct_scoring():
            from wujiang.tactical.stat_queries import cached_components
            cached = cached_components(unit)
            if cached is not None:
                return cached
            from wujiang.tactical.direct_queries import component_snapshot
            result = component_snapshot(self, unit)
            if result is not None:
                return result
        return list(unit.iter_components())


    def sync_linked_units(self) -> None:
        from wujiang.tactical.engine.core import (
            direct_scoring,
        )
        if getattr(self, "_syncing_linked_units", False):
            return
        self._syncing_linked_units = True
        try:
            if direct_scoring():
                from wujiang.tactical.direct_queries import empty_hook_pass
                if empty_hook_pass(self, "sync_linked_state"):
                    return
            for unit in self.all_units():
                for component in list(unit.iter_components()):
                    component.sync_linked_state(self)
        finally:
            self._syncing_linked_units = False


    def prepay_skill_resources(self, skill: Skill, actor: Unit, payload: dict[str, Any]) -> None:
        previous = getattr(actor, "_paying_skill_cost", False)
        payer = skill.mana_payer(self, actor)
        payer_previous = getattr(payer, "_paying_skill_cost", False)
        actor._paying_skill_cost = True
        payer._paying_skill_cost = True
        try:
            mana_before = payer.current_mana
            skill.prepay_resources(self, actor, payload)
            if skill.timing == "active":
                actor._last_active_skill_code = skill.code
            mana_paid = round(max(0.0, mana_before - payer.current_mana), 2)
            if mana_paid > 0:
                for effect in list(self.field_effects):
                    hook = getattr(effect, "on_skill_mana_paid", None)
                    if callable(hook):
                        hook(self, payer, skill, mana_paid)
                for observer in list(self.all_units()):
                    if not observer.alive or observer.banished or observer.position is None:
                        continue
                    for component in list(observer.iter_components()):
                        hook = getattr(component, "on_skill_mana_paid", None)
                        if callable(hook):
                            hook(self, payer, skill, mana_paid)
            if actor.alive:
                from wujiang.tactical.prediction import direct_scoring
                from wujiang.tactical.direct_queries import empty_hook_pass
                if direct_scoring() and empty_hook_pass(self, 'on_any_skill_declared'):
                    return
                for observer in list(self.all_units()):
                    if not observer.alive or observer.banished or observer.position is None:
                        continue
                    for component in list(observer.iter_components()):
                        component.on_any_skill_declared(self, actor, skill)
        finally:
            if previous:
                actor._paying_skill_cost = previous
            else:
                actor.__dict__.pop("_paying_skill_cost", None)
            if payer is not actor:
                if payer_previous:
                    payer._paying_skill_cost = payer_previous
                else:
                    payer.__dict__.pop("_paying_skill_cost", None)


    def mounted_unit_for(self, rider: Unit | None) -> Optional[Unit]:
        if rider is None or not rider.mounted_on_unit_id:
            return None
        mount = self.units.get(rider.mounted_on_unit_id)
        if mount is None or not mount.alive or mount.banished or mount.position is None:
            return None
        return mount

    def mount_or_self(self, unit: Unit) -> Unit:
        return self.mounted_unit_for(unit) or unit

    def skill_targets_riders_directly(self, actor: Unit, skill: Skill) -> bool:
        return not getattr(skill, "pulls_mount", False) and any(
            component.can_skill_target_mounted_rider_directly(self, actor, skill)
            for component in actor.iter_components()
        )

    def skill_can_select_rider(self, actor: Unit, skill: Skill, unit: Unit) -> bool:
        return (unit is actor or self.mounted_unit_for(unit) is None
                or self.skill_targets_riders_directly(actor, skill))

    def mounted_skill_payload(self, actor: Unit, skill: Skill, payload: dict[str, Any]) -> dict[str, Any]:
        """Resolve clicks on a passenger before validation, cost, snapshots and AI scoring."""
        if not payload.get("target_unit_id") and not payload.get("target_unit_ids"):
            return payload

        def recipient_id(unit_id):
            unit = self.units.get(unit_id) if isinstance(unit_id, str) else None
            if unit is None or self.skill_can_select_rider(actor, skill, unit):
                return unit_id
            return unit.mounted_on_unit_id

        result = payload
        target_id = payload.get("target_unit_id")
        if target_id and (actual := recipient_id(target_id)) != target_id:
            result = dict(result, target_unit_id=actual)
        ids = payload.get("target_unit_ids")
        if isinstance(ids, list) and ids:
            recipients = [recipient_id(unit_id) for unit_id in ids]
            if recipients != ids:
                result = dict(result, target_unit_ids=list(dict.fromkeys(recipients)))
        return result

    def mounted_skill_preview(self, actor: Unit, skill: Skill, preview: dict[str, Any]) -> dict[str, Any]:
        """Apply recipient restrictions after resolving who can be selected on a mount."""
        hidden = {
            unit_id for key in ("target_unit_ids", "secondary_target_unit_ids")
            for unit_id in preview.get(key) or ()
            if (unit := self.units.get(unit_id)) is not None and unit is not actor
            and unit.mounted_on_unit_id and self.mounted_unit_for(unit) is not None
        }
        if hidden and self.skill_targets_riders_directly(actor, skill):
            hidden.clear()
        if self.turn_target_rules(actor):
            excluded = self.excluded_skill_targets(actor, skill, {})
            if excluded:
                preview = self.restricted_skill_preview(actor, skill, preview, excluded)
                if not skill.target_unit_is_anchor:
                    for key in ("target_unit_ids", "secondary_target_unit_ids"):
                        hidden.update(excluded.keys() & set(preview.get(key) or ()))
        if not hidden:
            return preview
        result = dict(preview)
        for key in ("target_unit_ids", "secondary_target_unit_ids"):
            if key in result:
                result[key] = [unit_id for unit_id in result[key] if unit_id not in hidden]
        if isinstance(preview.get("selection"), dict):
            selection = result["selection"] = dict(preview["selection"])
            for key in ("targets", "candidates"):
                if isinstance(selection.get(key), list):
                    selection[key] = [item for item in selection[key] if not isinstance(item, dict)
                                      or item.get("unit_id", item.get("id")) not in hidden]
        for container in (result, result.get("selection")):
            if isinstance(container, dict):
                for key, value in container.items():
                    if key.endswith("_by_target") and isinstance(value, dict):
                        container[key] = {k: v for k, v in value.items() if k not in hidden}
        if skill.target_mode in {"ally", "enemy", "unit", "multi_unit"}:
            result["cells"] = [cell.to_dict() for unit_id in result.get("target_unit_ids", ())
                               if (target := self.units.get(unit_id)) is not None
                               for cell in self.unit_cells(target)]
        return result


    def rider_for(self, mount: Unit | None) -> Optional[Unit]:
        riders = self.riders_for(mount)
        return riders[0] if riders else None


    def riders_for(self, mount: Unit | None) -> list[Unit]:
        if mount is None:
            return []
        return [rider for rider in self.units.values()
                if rider.mounted_on_unit_id == mount.unit_id and rider.alive
                and not rider.banished and rider.position is not None]


    def set_mounted_state(self, rider: Unit, mount: Unit) -> None:
        from wujiang.tactical.engine.core import (
            ActionError,
        )
        current_mount = self.mounted_unit_for(rider)
        if current_mount is not None and current_mount.unit_id != mount.unit_id:
            self.clear_mounted_state(rider)
        if mount.allows_multiple_riders:
            if rider.player_id != mount.player_id or rider.position not in self.unit_cells(mount):
                raise ActionError("只能在己方船体内登船。")
            if any(other.unit_id != rider.unit_id and other.position == rider.position
                   for other in self.riders_for(mount)):
                raise ActionError("此船位已有骑手。")
        else:
            # A temporarily absent rider is not returned by rider_for. If
            # someone takes the seat, release its old link before they return.
            current_rider = self.units.get(mount.ridden_by_unit_id)
            if current_rider is None or current_rider.mounted_on_unit_id != mount.unit_id:
                current_rider = self.rider_for(mount)
            if current_rider is not None and current_rider.unit_id != rider.unit_id:
                self.clear_mounted_state(current_rider)
        rider.mounted_on_unit_id = mount.unit_id
        if not mount.ridden_by_unit_id or not mount.allows_multiple_riders:
            mount.ridden_by_unit_id = rider.unit_id
        rider_changed = getattr(mount, "on_rider_changed", None)
        if callable(rider_changed):
            rider_changed(self)


    def clear_mounted_state(self, rider: Unit | None) -> None:
        if rider is None:
            return
        mount = self.units.get(rider.mounted_on_unit_id) if rider.mounted_on_unit_id else None
        rider.mounted_on_unit_id = None
        if mount is not None and mount.ridden_by_unit_id == rider.unit_id:
            mount.ridden_by_unit_id = next(
                (other.unit_id for other in self.riders_for(mount)), None
            )
        if mount is not None:
            rider_changed = getattr(mount, "on_rider_changed", None)
            if callable(rider_changed):
                rider_changed(self)


    def can_board_mount(self, rider: Unit, mount: Unit) -> bool:
        """Check eligibility in one direction, independently of which unit moved."""
        if (rider is mount or rider.player_id != mount.player_id or rider.is_mount
                or getattr(rider, "standable_terrain", False)
                or getattr(rider, "attached_to_unit_id", None)):
            return False
        if mount.allows_multiple_riders:
            # A ship being summoned still needs an empty deployment area.
            return len(rider.footprint_offsets) == 1 and self.unit_has_board_presence(mount)
        owns_mount = mount.is_mount and mount.mount_owner_id == rider.unit_id
        if not owns_mount and not rider.allows_destination_overlap_with(self, mount):
            return False
        # The owner and special rideable heroes obey the same seat limit.
        return self.rider_for(mount) in (None, rider)


    def sync_mounts_after_landing(self, unit: Unit) -> None:
        """Resolve the final footprint only. Passing through a body never boards it."""
        body = self.unit_cells(unit)
        if not body:
            return
        cells = set(body)
        if unit.mounted_on_unit_id:
            mount = self.mounted_unit_for(unit)
            if mount is None or not cells.issubset(self.unit_cells(mount)):
                self.clear_mounted_state(unit)
        for rider in self.riders_for(unit):
            if not cells.issuperset(self.unit_cells(rider)):
                self.clear_mounted_state(rider)
        for other in self.units_at_cells(body):
            if other is unit or other.player_id != unit.player_id:
                continue
            if (not unit.mounted_on_unit_id and self.can_board_mount(unit, other)
                    and cells.issubset(self.unit_cells(other))):
                self.set_mounted_state(unit, other)
            elif (not other.mounted_on_unit_id and self.can_board_mount(other, unit)
                  and cells.issuperset(self.unit_cells(other))):
                self.set_mounted_state(other, unit)


    def units_can_overlap(self, left: Unit, right: Unit) -> bool:
        if left.unit_id == right.unit_id:
            return False
        if (left.mounted_on_unit_id == right.unit_id or right.mounted_on_unit_id == left.unit_id
                or getattr(left, "attached_to_unit_id", None) == right.unit_id
                or getattr(right, "attached_to_unit_id", None) == left.unit_id):
            return True
        if left.player_id != right.player_id:
            return (left.allows_destination_overlap_with(self, right)
                    or right.allows_destination_overlap_with(self, left))
        return self.can_board_mount(left, right) or self.can_board_mount(right, left)


    def effect_recipient(self, unit: Unit) -> Unit:
        action = self.resolving_action
        window = self.pending_chain
        if unit.mounted_on_unit_id and window is not None and action is None:
            incoming = window.queued_action
            if (unit.unit_id in incoming.target_unit_ids and
                    (incoming.payload.get("target_mounted_rider_directly")
                     or incoming.payload.get("attack_mounted_rider_directly"))):
                return unit
        if (unit.mounted_on_unit_id and action is not None
                and action.action_type in {"skill", "reaction_skill", "skill_effect"}
                and action.payload.get("target_mounted_rider_directly")):
            actor = self.units.get(action.actor_id)
            skill = (actor.skill_map().get(str(action.payload.get("skill_code") or action.payload.get("action_code") or ""))
                     if actor is not None else None)
            if actor is not None and skill is not None and self.skill_targets_riders_directly(actor, skill):
                return unit
        return self.mount_or_self(unit)

    def basic_attack_recipient(self, actor: Unit, unit: Unit,
                               payload: dict[str, Any] | None = None) -> Unit:
        """Resolve the declared basic-attack recipient, allowing explicit rider aim."""
        if (payload and payload.get("attack_mounted_rider_directly") and unit.mounted_on_unit_id
                and any(component.can_attack_mounted_rider_directly(self, actor)
                        for component in actor.iter_components())):
            return unit
        return self.effect_recipient(unit)

    def basic_attack_units_at_cells(self, actor: Unit, cells: list[Position],
                                    payload: dict[str, Any] | None = None) -> list[Unit]:
        """A one-cell shot targets its occupants directly. Wider attacks retain splash."""
        units = self.effect_units_at_cells(cells)
        if len(cells) > 1:
            return units
        return [unit for unit in units if not self.is_prohibited_self_attack(actor, unit, payload)]


    def effect_units(self, units: Iterable[Unit], *, ignore: Optional[Unit] = None) -> list[Unit]:
        recipients: list[Unit] = []
        seen: set[str] = set()
        ignored_id = self.effect_recipient(ignore).unit_id if ignore is not None else None
        for unit in units:
            recipient = self.effect_recipient(unit)
            if recipient.unit_id == ignored_id:
                continue
            if recipient.unit_id in seen:
                continue
            seen.add(recipient.unit_id)
            recipients.append(recipient)
        return recipients


    def effect_units_at_cells(self, cells: Iterable[Position], *, ignore: Optional[Unit] = None) -> list[Unit]:
        units = self.effect_units(self.units_at_cells(cells), ignore=ignore)
        action = self.resolving_action
        if action is None or not any(unit.statuses for unit in units):
            return units
        return [unit for unit in units if not any(
            status.blocks_declared_action_effect(self, action) for status in unit.statuses)]


    def reaction_proxy_target(self, unit: Unit, queued_action: QueuedAction) -> Optional[Unit]:
        target_ids = queued_action.reaction_target_unit_ids
        if unit.unit_id in target_ids:
            return unit
        mount = self.mounted_unit_for(unit)
        if mount is not None and mount.unit_id in target_ids:
            return mount
        if (mount is not None and mount.allows_multiple_riders
                and any(target.unit_id == mount.unit_id
                        for target in self.effect_units_at_cells(queued_action.reaction_target_cells))):
            return mount
        return None


    def passive_support_ship(self, rider: Unit, skill: Skill, queued_action: QueuedAction,
                             payload: Optional[dict[str, Any]] = None) -> Optional[Unit]:
        if skill.reaction_timing != "passive":
            return None
        ship = self.mounted_unit_for(rider)
        if ship is None or not ship.allows_multiple_riders:
            return None
        selected_ids = {str(unit_id) for unit_id in self.payload_target_unit_ids(payload or {})}
        if selected_ids:
            return ship if any(
                target_id in self.units and self.effect_recipient(self.units[target_id]).unit_id == ship.unit_id
                for target_id in selected_ids
            ) else None
        return ship if self.reaction_proxy_target(rider, queued_action) is ship else None


    def refresh_ship_passive_reaction_options(self, ship: Unit) -> None:
        window = self.pending_chain
        if window is None:
            return
        ship_cells = {(cell.x, cell.y) for cell in self.unit_cells(ship)}
        for rider in self.riders_for(ship):
            if rider.unit_id == getattr(ship, "ship_passive_claim_rider_id", None):
                continue
            filtered: list[ReactionOption] = []
            for option in window.options_by_unit.get(rider.unit_id, []):
                skill = rider.skill_map().get(option.action_code) if option.action_type == "skill" else None
                if skill is None or skill.reaction_timing != "passive" or ship.unit_id not in option.preview.get("target_unit_ids", []):
                    filtered.append(option)
                    continue
                remaining = [unit_id for unit_id in option.preview.get("target_unit_ids", [])
                             if unit_id != ship.unit_id]
                if remaining:
                    option.preview = dict(option.preview, target_unit_ids=remaining,
                                          cells=[cell for cell in option.preview.get("cells", [])
                                                 if (int(cell["x"]), int(cell["y"])) not in ship_cells])
                    filtered.append(option)
            window.options_by_unit[rider.unit_id] = filtered


    def unit_can_use_block_counter(self, unit: Unit) -> bool:
        components = list(unit.iter_components())
        if not unit.has_block_counter and not any(component.grants_block_counter(self, unit) for component in components):
            return False
        return all(component.allows_block_counter(self, unit) for component in components)


    def unit_can_use_counter(self, unit: Unit) -> bool:
        components = list(unit.iter_components())
        return (self.unit_can_use_block_counter(unit)
                or (any(component.grants_counter(self, unit) for component in components)
                    and all(component.allows_block_counter(self, unit) for component in components)))


    def player_units(self, player_id: int) -> list[Unit]:
        return [
            unit
            for unit in self.units.values()
            if unit.player_id == player_id and unit.alive
        ]


    def enemy_units(self, player_id: int) -> list[Unit]:
        return [
            unit
            for unit in self.units.values()
            if unit.player_id != player_id and unit.alive
        ]


