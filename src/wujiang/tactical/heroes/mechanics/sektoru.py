"""R193 Sektoru cooperation mechanics."""

from __future__ import annotations

from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.engine.core import Battle
from wujiang.tactical.engine.core import MoveContext
from wujiang.tactical.engine.core import Position
from wujiang.tactical.engine.core import Trait
from wujiang.tactical.engine.core import Unit
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


class SektoruCooperationStatus(StatModifierStatus):
    def __init__(self, duration: int) -> None:
        super().__init__("塞克托鲁协同增益", attack_delta=1, mana_delta=1,
                         description="攻+1、魔上限+1。",
                         duration=duration, tick_scope="owner_turn_end")
        self.is_skill_effect = False

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.clamp_mana()


class SektoruMovedByAllyTrait(Trait):
    requires_damage_choice = True
    ai_local_formation_position_scoring = True

    def __init__(self) -> None:
        super().__init__("塞克托鲁协同布阵", "其他友方效果搬动本人后攻魔+1、重置剑斗之魂并重排至多两名单位。")

    def placement_options(self, battle: Battle, owner: Unit, chosen: set[str]) -> list[str]:
        if owner.position is None:
            return []
        body = battle.unit_cells(owner)
        occupied = set(body)
        surrounding = sorted((cell for cell in square_around_cells(battle, body, radius=1)
                              if cell not in occupied), key=lambda cell: (cell.y, cell.x))
        owner_recipient = battle.effect_recipient(owner)
        options: list[str] = []
        recipients: dict[str, Unit] = {}
        for piece in battle.all_units():
            unit = battle.effect_recipient(piece)
            recipients.setdefault(unit.unit_id, unit)
        for unit in recipients.values():
            if (unit.unit_id == owner_recipient.unit_id or unit.unit_id in chosen or not unit.alive
                    or unit.banished or unit.position is None or getattr(unit, "attached_to_unit_id", None)
                    or getattr(unit, "standable_terrain", False) or unit.direct_effects_blocked()
                    or not battle.unit_can_be_selected(unit, actor=owner)[0]):
                continue
            riders = battle.riders_for(unit)
            for cell in surrounding:
                if cell == unit.position or not battle.can_place_unit(unit, cell, ignore=unit, mover=unit):
                    continue
                dx, dy = cell.x - unit.position.x, cell.y - unit.position.y
                if any(rider.position is not None and not battle.can_place_unit(
                        rider, rider.position.offset(dx, dy), ignore=rider, mover=rider) for rider in riders):
                    continue
                options.append(f"{unit.unit_id}@{cell.x},{cell.y}")
        return options

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if (owner is None or ctx.unit.unit_id != owner.unit_id or ctx.start == ctx.end
                or "sektoru_formation" in ctx.tags):
            return
        source_id = next((tag.removeprefix("source:") for tag in ctx.tags if tag.startswith("source:")), None)
        if source_id is None and battle.resolving_action is not None:
            source_id = battle.resolving_action.actor_id
        source = battle.units.get(source_id or "")
        if source is None or source.unit_id == owner.unit_id or source.player_id != owner.player_id:
            return
        duration = 2 if battle.unit_belongs_to_current_turn(owner) else 1
        existing = owner.get_status("塞克托鲁协同增益")
        if existing is None:
            owner.add_status(SektoruCooperationStatus(duration), source=source)
        else:
            existing.duration = duration
        soul = next((skill for skill in owner.skills if skill.code == "gladiator_soul"), None)
        if soul is not None:
            soul.cooldown_remaining = 0
            soul.uses_this_battle = 0
        battle.log_public_event(f"{owner.name} 受友方位移，攻和魔上限各+1并重置剑斗之魂。",
                                source=source, target=owner)
        chosen: set[str] = set()
        for index in range(2):
            options = self.placement_options(battle, owner, chosen)
            if not options:
                break
            selection = battle.formation_placement_choice(owner, options, index + 1)
            if selection not in options:
                continue
            unit_id, position = selection.rsplit("@", 1)
            x, y = (int(value) for value in position.split(",", 1))
            target = battle.units.get(unit_id)
            if target is None:
                continue
            chosen.add(unit_id)
            destination = Position(x, y)
            try:
                move = battle.move_unit(target, destination, via_skill=False, forced=True,
                                        allow_anywhere=True, tags={"sektoru_formation", f"source:{owner.unit_id}"})
            except ActionError:
                battle.log_public_event(f"{owner.name} 的剑斗布阵落点已不可用。", source=owner)
                continue
            if not move.cancelled and move.end == destination:
                battle.log_public_event(f"{owner.name} 将 {target.name} 布置到 ({x},{y})。",
                                        source=owner, target=target)


