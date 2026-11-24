"""The one and only seam between the strategic and tactical domains.

Everything that turns a campaign conflict into a grid battle room, and
everything that writes a finished battle back into campaign state, lives
here. Neither domain imports the other directly.
"""
from __future__ import annotations

from http import HTTPStatus
from types import SimpleNamespace
from typing import Any

from wujiang.platform.auth import AuthUser
from wujiang.strategic import StrategyError
from wujiang.strategic import attach_battle_room
from wujiang.strategic import convert_pending_battle_to_siege
from wujiang.strategic import declare_city_attack
from wujiang.strategic import declare_strategic_battle
from wujiang.strategic import resolve_battle_room_result as resolve_strategy_battle_room_result
from wujiang.strategic import resolve_pending_battle
from wujiang.strategic import retreat_pending_battle
from wujiang.strategic import set_pending_battle_composition
from wujiang.strategic import set_world_crisis_showdown_resolution
from wujiang.strategic import strategy_battle_rosters
from wujiang.strategic.administration import city_has_city_defense
from wujiang.strategic.campaign_runtime import strategy_city_name
from wujiang.tactical.rooms.history import record_finished_room_history
from wujiang.tactical.rooms.launch import bind_campaign_launch, is_campaign_launch, make_launch_context
from wujiang.tactical.engine.core import ENCOUNTER_HERO_TURN_LIMIT, SIEGE_HERO_TURN_LIMIT
from wujiang.tactical.rooms.multiplayer import GameRoom
from wujiang.tactical.rooms.multiplayer import ROOMS
from wujiang.tactical.rooms.multiplayer import RoomError
from wujiang.platform.http import runtime
from wujiang.strategic import campaign_runtime

STRATEGY_BATTLE_BOARD_WIDTH = 32
STRATEGY_BATTLE_BOARD_HEIGHT = 22
STRATEGY_BATTLE_BOARD_BY_SETTLEMENT = {
    "village": (20, 16),
    "town": (26, 18),
    "city": (32, 22),
    "fortress": (32, 22),
}
STRATEGY_AI_SIMULATION_MAX_STEPS = 40000


def strategy_battle_board_size(settlement: str | None = None) -> tuple[int, int]:
    key = str(settlement or "").strip().lower()
    return STRATEGY_BATTLE_BOARD_BY_SETTLEMENT.get(key, (STRATEGY_BATTLE_BOARD_WIDTH, STRATEGY_BATTLE_BOARD_HEIGHT))


def _run_strategy_ai_simulation(room):
    return room.run_ai_simulation_to_end(max_steps=STRATEGY_AI_SIMULATION_MAX_STEPS)


def _resolve_strategy_ai_simulation(next_world, room, battle_room: dict[str, Any], battle_id: str):
    simulation_steps = _run_strategy_ai_simulation(room)
    winner_team_id = getattr(getattr(room, "battle", None), "winner", None)
    if winner_team_id not in {1, 2}:
        simulation_steps += _run_strategy_ai_simulation(room)
        winner_team_id = getattr(getattr(room, "battle", None), "winner", None)
    battle_room["status"] = room.status
    battle_room["winner"] = winner_team_id
    battle_room["simulation_steps"] = simulation_steps
    if winner_team_id in {1, 2}:
        return resolve_strategy_battle_room_result(
            next_world,
            battle_room_id=str(battle_room["room_id"]),
            winner_team_id=int(winner_team_id),
            battle_summary=strategy_room_battle_summary(room),
            surviving_grid_units_by_team=strategy_room_survivors_by_team(room),
            surviving_hero_codes_by_team=strategy_room_surviving_hero_codes_by_team(room),
        ), battle_room
    pending = next(item for item in next_world.pending_battles if item.battle_id == battle_id)
    pending.resolution_mode = "formula"
    next_world = resolve_pending_battle(next_world, battle_id=battle_id)
    settled = next(item for item in next_world.pending_battles if item.battle_id == battle_id)
    battle_room["status"] = "finished"
    battle_room["winner"] = 1 if settled.winner_faction_id == settled.attacker_faction_id else 2
    return next_world, battle_room


def siege_wall_layout(width: int, height: int) -> dict[str, Any]:
    band = max(4, min(8, width // 4))
    wall_x = max(band + 2, width - band - 2)
    gate_ys = sorted({height // 2, height // 2 - 1})
    tower_cells: list[tuple[int, int]] = []
    above = min(gate_ys) - 1
    below = max(gate_ys) + 1
    if 0 <= above < height:
        tower_cells.append((wall_x, above))
    if 0 <= below < height:
        tower_cells.append((wall_x, below))
    tower_set = set(tower_cells)
    gate = set(gate_ys)
    blocked: set[tuple[int, int]] = set()
    for y in range(1, height - 1):
        if y in gate or (wall_x, y) in tower_set:
            continue
        blocked.add((wall_x, y))
    for x, y in ((wall_x + 1, 1), (wall_x + 1, height - 2), (wall_x - 1, 2), (wall_x - 1, height - 3)):
        if 0 <= x < width and 0 <= y < height and (x, y) not in tower_set:
            blocked.add((x, y))
    return {
        "wall_x": wall_x,
        "gate_ys": gate_ys,
        "tower_cells": tower_cells,
        "blocked": blocked,
    }


def siege_wall_cells(width: int, height: int) -> set[tuple[int, int]]:
    return set(siege_wall_layout(width, height)["blocked"])


def _place_unit_near(battle, unit, prefer_x: int, prefer_y: int) -> bool:
    from wujiang.tactical.engine.core import Position

    candidates: list[tuple[int, int, int, int]] = []
    for y in range(battle.height):
        for x in range(battle.width):
            anchor = Position(x, y)
            if not battle.can_place_unit(unit, anchor):
                continue
            dist = abs(x - prefer_x) + abs(y - prefer_y)
            candidates.append((dist, y, x, 0))
    if not candidates:
        return False
    candidates.sort()
    _, y, x, _ = candidates[0]
    battle.add_unit(unit, Position(x, y))
    return True


def deploy_city_defense_structures(
    battle,
    *,
    defender_has_towers: bool,
    attacker_cannon_count: int = 0,
    defender_cannon_count: int = 0,
    attacker_bonuses: dict[str, int] | None = None,
    defender_bonuses: dict[str, int] | None = None,
    deploy_cannons: bool | None = None,
) -> dict[str, int]:
    from wujiang.tactical.engine.core import Position
    from wujiang.tactical.engine.siege import apply_siege_tech_bonuses
    from wujiang.tactical.heroes.registry import create_hero

    layout = siege_wall_layout(battle.width, battle.height)
    placed = {"towers": 0, "cannons": 0}
    if defender_has_towers:
        for x, y in layout["tower_cells"]:
            tower = create_hero("strategy_arrow_tower", 2)
            apply_siege_tech_bonuses(tower, defender_bonuses)
            anchor = Position(int(x), int(y))
            if not battle.can_place_unit(tower, anchor):
                continue
            battle.add_unit(tower, anchor)
            placed["towers"] += 1
    if deploy_cannons is True and attacker_cannon_count <= 0 and defender_cannon_count <= 0:
        attacker_cannon_count = 1
        defender_cannon_count = 1
    for _ in range(max(0, int(attacker_cannon_count or 0))):
        attacker = create_hero("strategy_cannon", 1)
        apply_siege_tech_bonuses(attacker, attacker_bonuses)
        if _place_unit_near(battle, attacker, 1, max(0, battle.height // 2 - 1)):
            placed["cannons"] += 1
    for _ in range(max(0, int(defender_cannon_count or 0))):
        defender = create_hero("strategy_cannon", 2)
        apply_siege_tech_bonuses(defender, defender_bonuses)
        if _place_unit_near(
            battle,
            defender,
            min(battle.width - 3, int(layout["wall_x"]) + 2),
            max(0, battle.height // 2 - 1),
        ):
            placed["cannons"] += 1
    return placed


def create_strategy_battle_room(
    campaign,
    auth_user,
    battle,
    resolution_mode: str,
    *,
    room_id: str | None = None,
) -> dict[str, Any]:
    rosters = strategy_battle_rosters(campaign.world, battle)
    if not rosters.attacker.roster or not rosters.defender.roster:
        raise StrategyError("战略战斗参战单位不足，无法创建真实格子战房间。", status=HTTPStatus.CONFLICT)
    source_name = strategy_city_name(campaign, battle.source_city_id)
    target_name = strategy_city_name(campaign, battle.target_city_id)
    campaign_id = getattr(campaign, "campaign_id", None)
    if campaign_id is None:
        campaign_id = getattr(campaign, "id", None)
    launch_context = make_launch_context(
        "campaign",
        campaign_id=campaign_id,
        battle_id=getattr(battle, "battle_id", ""),
    )
    source_kind = str(getattr(battle, "source_kind", "") or "legacy_city_attack")
    hero_turn_limit = ENCOUNTER_HERO_TURN_LIMIT if source_kind == "encounter" else SIEGE_HERO_TURN_LIMIT
    cities = list(getattr(getattr(campaign, "world", None), "cities", []) or [])
    target_city = next(
        (
            city
            for city in cities
            if str(getattr(city, "city_id", "") or "") == str(getattr(battle, "target_city_id", "") or "")
        ),
        None,
    )
    source_city = next(
        (
            city
            for city in cities
            if str(getattr(city, "city_id", "") or "") == str(getattr(battle, "source_city_id", "") or "")
        ),
        None,
    )
    if source_kind == "encounter":
        board_settlement = "village"
    else:
        board_settlement = str(getattr(target_city, "settlement", "") or "") or "city"
    board_width, board_height = strategy_battle_board_size(board_settlement)
    room, _player_id, player_token = ROOMS.create_preconfigured_battle_room(
        host_name=f"{auth_user.username} · {source_name}",
        opponent_name=f"{target_name}守军",
        player1_roster=rosters.attacker.roster,
        player2_roster=rosters.defender.roster,
        start_immediately=True,
        host_becomes_ai_after_start=resolution_mode in {"watch_ai", "ai_auto"},
        host_account_user_id=auth_user.user_id,
        room_id=room_id,
        board_width=board_width,
        board_height=board_height,
        experience_kind="strategy_campaign",
        launch_context=launch_context,
        hero_turn_limit=hero_turn_limit,
        turn_limit_winner=2,
    )
    bind_campaign_launch(room, campaign_id=campaign_id, battle_id=str(getattr(battle, "battle_id", "") or ""))
    if getattr(room, "battle", None) is not None and str(getattr(battle, "source_kind", "") or "legacy_city_attack") in {
        "legacy_city_attack",
        "siege",
        "",
    }:
        room.battle.blocked_cells = siege_wall_cells(room.battle.width, room.battle.height)
        factions = list(getattr(getattr(campaign, "world", None), "factions", []) or [])
        from wujiang.tactical.engine.army import cannon_ammo_options
        from wujiang.strategic.tactics import siege_tech_bonuses

        attacker_faction = next(
            (item for item in factions if item.faction_id == str(getattr(battle, "attacker_faction_id", "") or "")),
            None,
        )
        defender_faction = next(
            (item for item in factions if item.faction_id == str(getattr(target_city, "owner_faction_id", "") or "")),
            None,
        )
        attacker_bonuses = siege_tech_bonuses(attacker_faction) if attacker_faction is not None else {}
        defender_bonuses = siege_tech_bonuses(defender_faction) if defender_faction is not None else {}
        room.battle.siege_ammo_by_player = {
            1: cannon_ammo_options(int(attacker_bonuses.get("cannon_splash", 0) or 0)),
            2: cannon_ammo_options(int(defender_bonuses.get("cannon_splash", 0) or 0)),
        }
        deploy_city_defense_structures(
            room.battle,
            defender_has_towers=city_has_city_defense(target_city) if target_city is not None else False,
            attacker_cannon_count=int(getattr(source_city, "cannon_stock", 0) or 0) if source_city is not None else 0,
            defender_cannon_count=int(getattr(target_city, "cannon_stock", 0) or 0) if target_city is not None else 0,
            attacker_bonuses=attacker_bonuses,
            defender_bonuses=defender_bonuses,
        )
        from wujiang.tactical.engine.army import apply_army_order, present_army_kinds

        room.battle.siege_defender_ai = True
        for kind in present_army_kinds(room.battle, 2):
            if kind == "cannon":
                continue
            apply_army_order(
                room.battle.army_orders,
                2,
                {"order": "hold", "direction": "W", "stride": "full"},
                kind=kind,
            )
    return {
        "room_id": room.room_id,
        "invite_path": room.invite_path(),
        "invite_url": room.invite_url(None),
        "player_token": player_token if resolution_mode == "manual" else "",
        "mode": room.mode,
        "status": room.status,
        "winner": getattr(room.battle, "winner", None),
        "attacker_roster": rosters.attacker.roster,
        "defender_roster": rosters.defender.roster,
        "attacker_roster_manifest": rosters.attacker.manifest,
        "defender_roster_manifest": rosters.defender.manifest,
        "launch_context": dict(room.launch_context),
        "experience_kind": room.experience_kind,
    }


def strategy_room_battle_summary(room) -> str:
    battle = getattr(room, "battle", None)
    logs = getattr(battle, "logs", []) or []
    return " ".join(str(item) for item in logs[-5:])


def strategy_room_survivors_by_team(room) -> dict[int, int]:
    battle = getattr(room, "battle", None)
    surviving_grid_units_by_team = {1: 0, 2: 0}
    if battle is None:
        return surviving_grid_units_by_team
    for unit in battle.all_units():
        if getattr(unit, "is_summon", False) or getattr(unit, "is_clone", False):
            continue
        if not getattr(unit, "alive", False) or getattr(unit, "banished", False):
            continue
        hero_code = str(getattr(unit, "hero_code", "") or "")
        if not hero_code.startswith("strategy_"):
            continue
        if hero_code in {"strategy_arrow_tower", "strategy_cannon"}:
            continue
        player_id = int(getattr(unit, "player_id", 0))
        if player_id in surviving_grid_units_by_team:
            surviving_grid_units_by_team[player_id] += 1
    return surviving_grid_units_by_team


def strategy_room_surviving_hero_codes_by_team(room) -> dict[int, set[str]]:
    battle = getattr(room, "battle", None)
    surviving_hero_codes_by_team: dict[int, set[str]] = {1: set(), 2: set()}
    if battle is None:
        return surviving_hero_codes_by_team
    for unit in battle.all_units():
        if getattr(unit, "is_summon", False) or getattr(unit, "is_clone", False):
            continue
        if not getattr(unit, "alive", False) or getattr(unit, "banished", False):
            continue
        hero_code = str(getattr(unit, "hero_code", "") or "")
        if not hero_code or hero_code.startswith("strategy_"):
            continue
        player_id = int(getattr(unit, "player_id", 0))
        if player_id in surviving_hero_codes_by_team:
            surviving_hero_codes_by_team[player_id].add(hero_code)
    return surviving_hero_codes_by_team


def declare_strategy_attack_for_world(
    campaign,
    world,
    auth_user,
    *,
    faction_id: str,
    source_city_id: str,
    target_city_id: str,
    resolution_mode: str,
    attacker_hero_codes: list[str] | tuple[str, ...] | set[str] | None = None,
    attacker_office_id: str = "",
    committed_troops: int | None = None,
) -> tuple[Any, dict[str, Any] | None]:
    next_world = declare_city_attack(
        world,
        faction_id=faction_id,
        source_city_id=source_city_id,
        target_city_id=target_city_id,
        resolution_mode=resolution_mode,
        auto_resolve=resolution_mode in {"quick", "formula"},
        attacker_hero_codes=attacker_hero_codes,
        attacker_office_id=attacker_office_id,
        committed_troops=committed_troops,
    )
    if resolution_mode not in {"manual", "watch_ai", "ai_auto"}:
        return next_world, None

    pending_battle = next_world.pending_battles[-1]
    battle_room = create_strategy_battle_room(
        campaign=SimpleNamespace(world=next_world),
        auth_user=auth_user,
        battle=pending_battle,
        resolution_mode=resolution_mode,
    )
    next_world = attach_battle_room(
        next_world,
        battle_id=pending_battle.battle_id,
        room_id=battle_room["room_id"],
        invite_path=battle_room["invite_path"],
    )
    if resolution_mode == "ai_auto":
        room = ROOMS.get_room(str(battle_room["room_id"]))
        next_world, battle_room = _resolve_strategy_ai_simulation(
            next_world, room, battle_room, pending_battle.battle_id
        )
    return next_world, battle_room


def declare_strategy_engagement_for_world(
    campaign,
    world,
    auth_user,
    *,
    faction_id: str,
    source_kind: str,
    source_entity_id: str,
    resolution_mode: str,
) -> tuple[Any, dict[str, Any] | None]:
    next_world = declare_strategic_battle(
        world,
        faction_id=faction_id,
        source_kind=source_kind,
        source_entity_id=source_entity_id,
        resolution_mode=resolution_mode,
        auto_resolve=resolution_mode in {"quick", "formula"},
    )
    if resolution_mode not in {"manual", "watch_ai", "ai_auto"}:
        return next_world, None
    pending_battle = next_world.pending_battles[-1]
    battle_room = create_strategy_battle_room(
        campaign=SimpleNamespace(world=next_world),
        auth_user=auth_user,
        battle=pending_battle,
        resolution_mode=resolution_mode,
    )
    next_world = attach_battle_room(
        next_world,
        battle_id=pending_battle.battle_id,
        room_id=battle_room["room_id"],
        invite_path=battle_room["invite_path"],
    )
    if resolution_mode == "ai_auto":
        room = ROOMS.get_room(str(battle_room["room_id"]))
        next_world, battle_room = _resolve_strategy_ai_simulation(
            next_world, room, battle_room, pending_battle.battle_id
        )
    return next_world, battle_room


def start_world_crisis_showdown_for_world(
    campaign,
    world,
    auth_user,
    *,
    faction_id: str,
    issuer_office_id: str,
    resolution_mode: str,
) -> tuple[Any, dict[str, Any] | None]:
    next_world = set_world_crisis_showdown_resolution(
        world,
        faction_id=faction_id,
        issuer_office_id=issuer_office_id,
        resolution_mode=resolution_mode,
        auto_resolve=resolution_mode in {"quick", "formula"},
    )
    if resolution_mode not in {"manual", "watch_ai", "ai_auto"}:
        return next_world, None
    pending_battle = next(
        (
            battle
            for battle in next_world.pending_battles
            if battle.source_kind == "world_crisis" and battle.status == "pending"
        ),
        None,
    )
    if pending_battle is None:
        raise StrategyError("北境决战待处理记录不存在。", status=HTTPStatus.CONFLICT)
    battle_room = create_strategy_battle_room(
        campaign=SimpleNamespace(world=next_world),
        auth_user=auth_user,
        battle=pending_battle,
        resolution_mode=resolution_mode,
    )
    next_world = attach_battle_room(
        next_world,
        battle_id=pending_battle.battle_id,
        room_id=battle_room["room_id"],
        invite_path=battle_room["invite_path"],
    )
    if resolution_mode == "ai_auto":
        room = ROOMS.get_room(str(battle_room["room_id"]))
        next_world, battle_room = _resolve_strategy_ai_simulation(
            next_world, room, battle_room, pending_battle.battle_id
        )
    return next_world, battle_room


def strategy_battle_for_room(campaign, room_id: str):
    normalized = str(room_id or "").strip().upper()
    return next(
        (
            battle for battle in campaign.world.pending_battles
            if str(battle.battle_room_id or "").strip().upper() == normalized
        ),
        None,
    )


def strategy_room_participant_user_ids(room) -> tuple[int, ...]:
    return tuple(sorted({
        int(seat.account_user_id)
        for seat in room.seats.values()
        if seat.account_user_id is not None and int(seat.account_user_id) > 0
    }))


def persist_strategy_battle_room(
    room,
    *,
    campaign_id: int | None = None,
    battle_id: str | None = None,
    restarted: bool = False,
):
    if campaign_id is None and not is_campaign_launch(room):
        return None
    checkpoint = campaign_runtime.STRATEGY_STORE.battle_checkpoint(room.room_id)
    resolved_campaign_id = int(campaign_id) if campaign_id is not None else (
        checkpoint.campaign_id if checkpoint is not None else None
    )
    resolved_battle_id = str(battle_id or (checkpoint.battle_id if checkpoint is not None else ""))
    if resolved_campaign_id is None or not resolved_battle_id:
        return None
    participants = strategy_room_participant_user_ids(room)
    if not participants and checkpoint is not None:
        participants = checkpoint.participant_user_ids
    return campaign_runtime.STRATEGY_STORE.save_battle_checkpoint(
        campaign_id=resolved_campaign_id,
        battle_id=resolved_battle_id,
        room_id=room.room_id,
        participant_user_ids=participants,
        room_blob=room.checkpoint_bytes(),
        room_version=room.version,
        status=room.status,
        restarted=restarted,
    )


def persist_created_strategy_battle_rooms(campaign, battle_rooms: list[dict[str, Any]]) -> None:
    for battle_room in battle_rooms:
        room_id = str(battle_room.get("room_id") or "").strip().upper()
        battle = strategy_battle_for_room(campaign, room_id)
        if battle is None:
            continue
        room = ROOMS.get_room(room_id)
        persist_strategy_battle_room(
            room,
            campaign_id=campaign.campaign_id,
            battle_id=battle.battle_id,
        )


def recover_strategy_battle_room(room_id: str, auth_user: AuthUser):
    checkpoint = campaign_runtime.STRATEGY_STORE.battle_checkpoint_for_user(room_id, auth_user.user_id)
    room = GameRoom.from_checkpoint_bytes(checkpoint.room_blob)
    if room.room_id != checkpoint.room_id:
        raise StrategyError("战略战斗检查点与房间编号不匹配，不能静默恢复。", status=HTTPStatus.CONFLICT)
    ROOMS.restore_room(room)
    return room, checkpoint


def strategy_room_token_for_user(room, user_id: int) -> str:
    seat = next(
        (
            seat for seat in room.seats.values()
            if seat.account_user_id is not None and int(seat.account_user_id) == int(user_id)
        ),
        None,
    )
    return str(seat.token or "") if seat is not None and seat.is_human else ""


def require_strategy_room_mutation_allowed(
    room,
    auth_user: AuthUser,
    *,
    allow_battleplay: bool = True,
) -> None:
    if not is_campaign_launch(room):
        return
    checkpoint = campaign_runtime.STRATEGY_STORE.battle_checkpoint(room.room_id)
    if checkpoint is None:
        return
    campaign = campaign_runtime.STRATEGY_STORE.get_campaign_for_user(checkpoint.campaign_id, auth_user.user_id)
    battle = strategy_battle_for_room(campaign, room.room_id)
    if not allow_battleplay:
        raise RoomError("战略战斗房间由战役保存，不能离开、删除或用于再战。")
    if campaign.status == "archived" or str(campaign.world.campaign_conclusion.get("state") or "") == "archived":
        raise RoomError("这场战略战役已经归档，战斗只能只读查看。")
    if battle is None or battle.status != "pending":
        raise RoomError("这场战略战斗已经结算，只能查看，不能再次操作或重开。")


def sync_finished_strategy_battle_room(room, viewer_user_id: int | None = None) -> dict[str, Any] | None:
    if not is_campaign_launch(room):
        return None
    battle = getattr(room, "battle", None)
    winner_team_id = getattr(battle, "winner", None)
    if winner_team_id not in {1, 2}:
        return None
    campaign = campaign_runtime.STRATEGY_STORE.resolve_battle_room_result(
        battle_room_id=getattr(room, "room_id", ""),
        winner_team_id=int(winner_team_id),
        battle_summary=strategy_room_battle_summary(room),
        surviving_grid_units_by_team=strategy_room_survivors_by_team(room),
        surviving_hero_codes_by_team=strategy_room_surviving_hero_codes_by_team(room),
    )
    if campaign is None:
        return None
    return campaign.to_public_dict(
        resume_status=campaign_runtime.STRATEGY_STORE.resume_status(campaign.campaign_id),
        viewer_user_id=int(viewer_user_id) if viewer_user_id else None,
    )


def room_state_with_strategy_sync(
    room,
    player_token: str | None,
    *,
    base_url: str | None,
    recovered: bool = False,
    advance_due: bool = True,
) -> dict[str, Any]:
    state = room.serialize_state(player_token, base_url=base_url, advance_due=advance_due)
    if state["room"]["status"] == "finished":
        with room._lock:
            record_finished_room_history(room)
    checkpoint = persist_strategy_battle_room(room)
    if checkpoint is not None:
        bind_campaign_launch(
            room,
            campaign_id=checkpoint.campaign_id,
            battle_id=checkpoint.battle_id,
        )
        state["room"]["experience_kind"] = room.experience_kind
        state["room"]["launch_context"] = dict(room.launch_context)
        state["room"]["can_rematch"] = False
        access_mode = campaign_runtime.STRATEGY_STORE.campaign_access_mode(checkpoint.campaign_id)
        state["battle_recovery"] = {
            "status": "read_only" if access_mode == "read_only" else ("recovered" if recovered else checkpoint.status),
            "access_mode": access_mode,
            "read_only": access_mode == "read_only",
            "checkpoint_version": checkpoint.room_version,
            "updated_at": checkpoint.updated_at,
            "restart_count": checkpoint.restart_count,
            "message": (
                "归档战役已按原账号恢复；地图、复盘和已完成战斗均为只读。"
                if access_mode == "read_only"
                else (
                    "已从服务器检查点恢复到同一战斗进度。"
                    if recovered
                    else "战斗进度已保存到服务器检查点。"
                )
            ),
        }
    viewer_user_id = None
    for seat in getattr(room, "seats", {}).values():
        if str(getattr(seat, "token", "") or "") == str(player_token or "") and getattr(seat, "account_user_id", None):
            viewer_user_id = int(seat.account_user_id)
            break
    strategy_campaign = sync_finished_strategy_battle_room(room, viewer_user_id)
    if strategy_campaign is not None:
        state["strategy_campaign"] = strategy_campaign
    return state


def resolve_strategy_battle_player_choice(
    campaign,
    world,
    auth_user,
    *,
    faction_id: str,
    battle_id: str,
    choice: str,
    composition: dict[str, object] | None = None,
) -> tuple[Any, dict[str, Any] | None]:
    battle = next((item for item in world.pending_battles if item.battle_id == str(battle_id)), None)
    if battle is None or battle.status != "pending":
        raise StrategyError("没有可处理的待决战斗。")
    if faction_id != battle.attacker_faction_id:
        raise StrategyError("只有攻方可以决定这场战斗的处理方式。")
    if choice == "retreat":
        return retreat_pending_battle(world, battle_id=battle.battle_id, faction_id=faction_id), None
    if choice == "siege":
        return convert_pending_battle_to_siege(world, battle_id=battle.battle_id, faction_id=faction_id), None
    if choice not in {"manual", "ai_auto", "formula"}:
        raise StrategyError("未知的战斗处理方式。")
    next_world = set_pending_battle_composition(world, battle_id=battle.battle_id, composition=composition)
    pending = next(item for item in next_world.pending_battles if item.battle_id == battle.battle_id)
    pending.resolution_mode = choice
    if choice == "formula":
        return resolve_pending_battle(next_world, battle_id=pending.battle_id), None
    if pending.battle_room_id and choice == "ai_auto":
        room = ROOMS.get_room(str(pending.battle_room_id))
        battle_room = {
            "room_id": room.room_id,
            "invite_path": room.invite_path(),
        }
        next_world, battle_room = _resolve_strategy_ai_simulation(
            next_world, room, battle_room, pending.battle_id
        )
        return next_world, battle_room
    if pending.battle_room_id:
        return next_world, {
            "room_id": pending.battle_room_id,
            "invite_path": pending.battle_room_invite_path,
        }
    battle_room = create_strategy_battle_room(
        campaign=SimpleNamespace(world=next_world),
        auth_user=auth_user,
        battle=pending,
        resolution_mode=choice,
    )
    next_world = attach_battle_room(
        next_world,
        battle_id=pending.battle_id,
        room_id=battle_room["room_id"],
        invite_path=battle_room["invite_path"],
    )
    if choice == "ai_auto":
        room = ROOMS.get_room(str(battle_room["room_id"]))
        next_world, battle_room = _resolve_strategy_ai_simulation(
            next_world, room, battle_room, pending.battle_id
        )
    return next_world, battle_room
