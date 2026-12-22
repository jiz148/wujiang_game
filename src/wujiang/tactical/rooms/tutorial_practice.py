"""Private, two-sided training room. Edits never run in a regular match."""
from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.rooms.multiplayer import (
    MAX_ROOM_HERO_LIMIT, RoomError, hero_lookup, normalize_board_axis,
)

if TYPE_CHECKING:
    from wujiang.tactical.rooms.multiplayer import GameRoom, PlayerSeat


def _roster(codes, catalog, label):
    if (not isinstance(codes, list) or not 1 <= len(codes) <= MAX_ROOM_HERO_LIMIT
            or any(not isinstance(code, str) or code not in catalog for code in codes)):
        raise RoomError(f"{label}请选择 1～{MAX_ROOM_HERO_LIMIT} 名可用武将。")
    return codes


def _blue_controller(room: GameRoom, ai: bool) -> None:
    if type(ai) is not bool:
        raise RoomError("请选择手动操控或 AI 陪练。")
    blue = room.seats[2]
    # A reserved local seat has no login identity or grantable player token.
    blue.controller_type = "ai" if ai else "practice"
    blue.name = "AI 陪练" if ai else "蓝方陪练"
    room.pending_simulation_action = None
    room._sync_army_ai_players()


def start_practice(room: GameRoom, token: str, payload: dict) -> None:
    """Start on the normal classic board. Only a freshly created private room is valid."""
    with room._lock:
        host = room.require_host(token)
        if (room.mode != "classic" or room.status != "lobby" or room.battle is not None
                or host.player_id != 1 or set(room.seats) != {1, 2} or room.seats[2].occupied):
            raise RoomError("请从自由练习重新选择阵容。")
        catalog = hero_lookup()
        red = _roster(payload.get("red"), catalog, "红方")
        blue = _roster(payload.get("blue"), catalog, "蓝方")
        size = normalize_board_axis(payload.get("size", 10), label="练习棋盘")
        _blue_controller(room, payload.get("ai", False))
        room.experience_kind = "practice"
        room.replay_forced = "off"
        room.turn_timeout_seconds = 0
        room.board_width = room.board_height = size
        room.classic_team_size = max(len(red), len(blue))
        room.seats[1].replace_roster(red)
        room.seats[2].replace_roster(blue)
        room.start_battle(token)
        room.battle.use_skirmish_round_limit()
        # A bound recorder would retain the room and all older snapshots in a copy.
        room.battle.on_replay_checkpoint = None
        room.practice_start = deepcopy(room.battle)
        room.practice_bookmark = None
        room._advance_simulation_due(force_steps=1)
        room.touch()


def practice_seat(room: GameRoom, seat: PlayerSeat | None) -> PlayerSeat | None:
    """Project the host into the input seat, including chain and damage prompts."""
    if (room.experience_kind == "practice" and seat is room.seats.get(room.host_player_id)
            and seat is not None and room.status == "battle" and room.battle is not None
            and not room.seats[2].is_ai and room._current_prompt_seat() is room.seats[2]):
        return room.seats[2]
    return seat


def _can_edit(room: GameRoom) -> bool:
    battle = room.battle
    return bool(battle and room.status == "battle" and battle.winner is None
                and battle.pending_chain is None and battle.pending_damage_choice is None
                and battle.current_respawn_prompt() is None and room.pending_simulation_action is None
                and not (room.seats[2].is_ai and room._current_prompt_seat() is room.seats[2]))


def public_practice(room: GameRoom) -> dict | None:
    if room.experience_kind != "practice" or not getattr(room, "practice_start", None):
        return None
    return {"ai": room.seats[2].is_ai, "editable": _can_edit(room),
            "has_bookmark": room.practice_bookmark is not None}


def _place(battle, command):
    unit = battle.units.get(str(command.get("unit_id") or ""))
    if not unit or not battle.unit_has_board_presence(unit):
        raise RoomError("请选择场上的单位。")
    x, y = command.get("x"), command.get("y")
    if type(x) is not int or type(y) is not int:
        raise RoomError("请选择一个有效落点。")
    destination = Position(x, y)
    if not battle.can_place_unit(unit, destination, ignore=unit, mover=unit):
        raise RoomError("这个位置放不下整个单位，请避开边缘、障碍和其他棋子。")
    # Placement is a board edit. It costs no action and has no movement triggers.
    # Preserve passengers' offsets, including passengers of multi-cell ships.
    dx, dy = x - unit.position.x, y - unit.position.y
    for rider in battle.riders_for(unit):
        rider.position = rider.position.offset(dx, dy)
    unit.position = destination
    battle.sync_mounts_after_landing(unit)
    battle.sync_linked_units()
    if unit.position != destination:
        raise RoomError("这个单位附在其他单位上，请移动宿主。")
    battle.enforce_sandstorm_stealth_rules()
    battle.log(f"练习摆放了{unit.name}。")


def _recharge(battle):
    for unit in battle.all_units():
        unit.move_used = False
        unit.normal_move_actions_used = unit.normal_move_steps_used = unit.attacks_used = 0
        # Independent body cells use their own normal attack pool. Starting a
        # new turn here would also trigger unrelated passives and status ticks.
        for component in unit.iter_components():
            if hasattr(component, "used_attack_offsets"):
                component.used_attack_offsets.clear()
                component.retired_attack_slots = 0
        for skill in unit.skills:
            skill.reset_turn_uses()
            skill.uses_this_battle = skill.cooldown_remaining = 0
    battle.log("练习已重置双方移动、普攻和技能次数及冷却。")


def _refill(battle):
    for unit in battle.all_units():
        if unit.alive:
            # Fill surviving body cells independently without regrowing lost cells.
            for component in unit.iter_components():
                cells = component.public_cell_health(battle)
                if cells is not None:
                    for cell in cells:
                        component.set_cell_current_hp(
                            battle, unit, Position(cell["x"], cell["y"]), cell["max_hp"],
                        )
                    break
            else:
                unit.current_hp = max(unit.current_hp, unit.max_health)
            unit.current_mana = unit.max_mana()
    battle.sync_linked_units()
    battle.log("练习已回满双方存活单位的血和魔。")


def practice_command(room: GameRoom, token: str, payload: dict) -> None:
    """Apply a local training edit under the same lock as battle input."""
    with room._lock:
        room.require_host(token)
        if not public_practice(room) or room.battle is None or room.status not in ("battle", "finished"):
            raise RoomError("当前对局不是自由练习。")
        if "input_version" in payload and payload["input_version"] != room.battle_input_version():
            raise RoomError("局面已经改变，请重新操作。")
        command = payload.get("command")
        if command in ("reset", "replay"):
            checkpoint = room.practice_start if command == "reset" else room.practice_bookmark
            if checkpoint is None:
                raise RoomError("请先记下一个练习局面。")
            room.battle = deepcopy(checkpoint)
            # Drop old client selections, postgame overlays and animation cursors.
            room.match_number += 1
            room.current_match_id = f"{room.room_id}-{room.match_number}"
            room.status = "battle"
            room.pending_simulation_action = None
            room._sync_army_ai_players()
        elif command == "ai" and room.status == "battle":
            _blue_controller(room, payload.get("ai"))
        elif not _can_edit(room):
            raise RoomError("请先完成当前响应或等待陪练行动结束。")
        elif command == "save":
            room.practice_bookmark = deepcopy(room.battle)
        elif command in ("place", "refill", "recharge"):
            # Reject an invalid placement without leaving half-edited links behind.
            edited = deepcopy(room.battle)
            try:
                if command == "place":
                    _place(edited, payload)
                elif command == "refill":
                    _refill(edited)
                else:
                    _recharge(edited)
            except ActionError as exc:
                raise RoomError(str(exc)) from exc
            room.battle = edited
        else:
            raise RoomError("未知的练习操作。")
        room.last_action_meta = None
        room.last_action_id += 1
        room._sync_turn_timer()
        if room.seats[2].is_ai:
            room._advance_simulation_due(force_steps=1)
        room.touch()
