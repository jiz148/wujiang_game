"""Scripted tutorial matches. All declarations go through the real battle engine."""
from __future__ import annotations

import copy
import time

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import RoomError
from wujiang.tactical.rooms.tutorial_scenes import LESSONS, Step


def start_lesson(room, token, lesson_id: str) -> None:
    if not isinstance(lesson_id, str) or lesson_id not in LESSONS:
        raise RoomError("没有这个教学关卡。")
    if room.status != "lobby" or room.mode != "classic" or len(room.seats) != 2:
        raise RoomError("教学需要单独的练习房间。")
    room.experience_kind = "tutorial"
    room.set_seat_controller(token, 2, "ai")
    room.board_width = room.board_height = 10
    room.status = "battle"
    room.match_number += 1
    room.current_match_id = f"{room.room_id}-{room.match_number}"
    room.tutorial_state = {
        "tutorial_id": lesson_id, "lesson_id": lesson_id, "title": LESSONS[lesson_id].title,
        "step_index": 0, "step_id": "", "completed_step_ids": [],
        "started_at": time.time(), "first_effective_action_at": None, "completed_at": None,
        "retry_count": 0,
    }
    _enter(room)
    room.touch()


def _step(state) -> Step:
    return LESSONS[state["lesson_id"]].steps[state["step_index"]]


def _instruction(step: Step, battle: Battle) -> str:
    actor = battle.current_turn_unit()
    if not actor:
        return step.instruction
    if step.id == "finish":
        outcome = "光墙挡住了普攻。" if actor.current_hp == 1 else "没用光墙，掉了半血。"
        return outcome + step.instruction
    if step.id == "combo":
        hp = next(iter(battle.player_units(2))).current_hp
        if hp < .75:
            attack = "普攻已用" if actor.attacks_used else "还有一次普攻"
            return f"雪巨人还剩 {hp:g} 血。洁拉剩 {actor.current_mana:g} 魔，{attack}。继续攻击。"
    if step.id == "summon_three":
        count = actor.get_skill("super_messenger_crow").uses_this_turn
        return f"已召唤 {count}/3 只。用报信乌鸦选旁边的空格，前三次免费。"
    if step.id == "investigate":
        if actor.performed_active_skill:
            return "你用过主动技能，触发了艾莉特性1的免伤效果，本回合已无法伤她。点重试，换个出手顺序。"
        if actor.move_used and not battle.basic_attack_target_ids_for_payload(actor):
            return "这个落点无法普攻艾莉。点重试，找一格与她直线相距两格的位置。"
    if step.id == "chase" and actor.moved_this_turn:
        if battle.basic_attack_target_ids_for_payload(actor):
            return "已经追上了。普攻被完整回避后，次数重置，现在还能再出手。"
        if actor.current_mana < 1:
            return "魔力耗尽，无法继续移动。点重试，用更短的路径追上对方。"
    return step.instruction


def public_lesson(room) -> dict:
    state = room.tutorial_state
    lesson = LESSONS[state["lesson_id"]]
    step = _step(state)
    if state["completed_at"]:
        guide = {"id": "complete", "title": "练习完成", "instruction": lesson.summary, "allowed": []}
    else:
        guide = {"id": step.id, "title": step.title, "instruction": _instruction(step, room.battle),
                 "allowed": list(step.allowed), "hint": step.hint}
        if step.cell:
            guide["cell"] = {"x": step.cell[0], "y": step.cell[1]}
    return {**state, "step": guide, "step_count": len(lesson.steps),
            "can_retry_checkpoint": room.tutorial_checkpoint is not None}


def _load_board(room, step):
    battle = Battle(width=room.board_width, height=room.board_height)
    battle.use_skirmish_round_limit()
    order = []
    for p in step.board:
        unit = create_hero(p.code, p.team)
        unit.owner_seat_id = p.team
        battle.add_unit(unit, Position(p.x, p.y))
        order.append(unit.unit_id)
    battle.configure_turn_order(order)
    if step.id == "outnumber":
        battle.round_number = battle.round_limit
    battle.start_battle()
    for piece, uid in zip(step.board, order):
        unit = battle.get_unit(uid)
        if piece.hp is not None:
            unit.current_hp = piece.hp
        if piece.mana is not None:
            unit.current_mana = piece.mana
    for team, seat in room.seats.items():
        seat.replace_roster([p.code for p in step.board if p.team == team])
    room.battle = battle
    room.status = "battle"
    room.last_action_meta = None


def _respond(room, response=None):
    battle = room.battle
    while battle.winner is None and battle.pending_chain and room.current_input_player_id() == 2:
        action = {"type": "chain_skip"}
        if response:
            action = {**response, "unit_id": battle.pending_chain.current_unit_id()}
            response = None
        room._perform_battle_action(action, reason="tutorial_opponent")


def _enter(room):
    state = room.tutorial_state
    step = _step(state)
    state["step_id"] = step.id
    if step.board:
        _load_board(room, step)
    battle = room.battle
    for item in step.script:
        action = copy.deepcopy(item)
        if action["type"] != "end_turn":
            action["unit_id"] = battle.current_turn_unit().unit_id
        target = action.pop("target", None)
        if target:
            action["target_unit_id"] = next(u.unit_id for u in battle.player_units(1) if u.hero_code == target)
        room._perform_battle_action(action, reason="tutorial_opponent")
        _respond(room)
    room.tutorial_checkpoint = copy.deepcopy((state, battle))


def _advance(room):
    state = room.tutorial_state
    state["completed_step_ids"].append(state["step_id"])
    if state["step_index"] + 1 < len(LESSONS[state["lesson_id"]].steps):
        state["step_index"] += 1
        _enter(room)
    else:
        state["completed_at"] = time.time()
        state["step_id"] = "complete"


def select_unit(room, unit_id):
    if unit_id != room.battle.active_turn_unit_id:
        raise RoomError("先点击红方的洁拉。")
    _advance(room)
    room.touch()


def validate_lesson(room, payload):
    state = room.tutorial_state
    if state["completed_at"]:
        raise RoomError("本关已完成，可以进入下一关。")
    step = _step(state)
    kind = payload.get("type")
    code = payload.get("skill_code") if kind == "skill" else kind
    if code not in step.allowed:
        raise RoomError(step.instruction)
    if code in ("move", "fly_leap") and step.cell and (payload.get("x"), payload.get("y")) != step.cell:
        raise RoomError(step.instruction)
    if step.id in ("ride", "dismount"):
        actor = room.battle.get_unit(payload.get("unit_id"))
        if not actor or bool(actor.is_mount) != (step.id == "ride"):
            raise RoomError(step.instruction)
        if step.id == "dismount" and actor.mounted_on_unit_id:
            mount = room.battle.get_unit(actor.mounted_on_unit_id)
            if (payload.get("x"), payload.get("y")) in {(p.x, p.y) for p in room.battle.unit_cells(mount)}:
                raise RoomError("这里仍是坐骑的占地。请走到坐骑外的空格。")
    if step.target:
        target_id = payload.get("target_unit_id")
        if not isinstance(target_id, str) or room.battle.get_unit(target_id).hero_code != step.target:
            raise RoomError(step.instruction)
    raw_cells = payload.get("cells") or []
    if not isinstance(raw_cells, list):
        raise RoomError("请在棋盘上选择目标格。")
    cells = {(c["x"], c["y"]) for c in raw_cells if isinstance(c, dict)
             and isinstance(c.get("x"), int) and isinstance(c.get("y"), int)}
    if code == "remote_dragon_breath" and step.cell and step.cell not in cells:
        raise RoomError("请拖动范围，让金色目标格出现在命中区域内。")
    if step.id == "pierce" and not {(7, 4), (8, 4)} <= cells:
        raise RoomError("穿刺要沿同一排向右覆盖两名敌人。")
    if step.id == "area" and ((6, 4) not in cells or (5, 5) in cells):
        raise RoomError("保持覆盖两名对手，向上调整范围，避开下面的队友。")
    if step.id == "many_cells" and len(cells.intersection(
        (p.x, p.y) for p in room.battle.unit_cells(next(iter(room.battle.player_units(2))))
    )) != 4:
        raise RoomError("在山岗护卫身体内拖出完整的 2×2，让四格全部命中。")
    if step.id == "test_magic" and (5, 3) not in cells:
        raise RoomError("向上调整范围，让猎手和天使同时被龙息覆盖。")
    if step.id == "destroy" and step.cell not in cells:
        raise RoomError("让银角位于穿刺的直线上。")
    if step.id == "spend" and (payload.get("choice_code") or payload.get("direction") or
                               (payload.get("dx"), payload.get("dy"))) not in ("east", (1, 0)):
        raise RoomError("请朝魔战士的方向向右射击。")
    if step.id == "forge" and step.cell not in cells and (payload.get("x"), payload.get("y")) != step.cell:
        raise RoomError("把剑放在两名红方单位之间，让剑士在装备范围内。")
    if kind == "chain_react":
        expected = {"protect": "protection", "dodge": "evasion", "repel": "knockback", "store": "knockback",
                    "support": "light_wall", "together": "light_wall", "reaction": "light_wall"}
        if step.id in expected and payload.get("action_code") != expected[step.id]:
            raise RoomError(step.instruction)
        if step.id == "dodge" and (payload.get("x"), payload.get("y")) in {(4, 5), (5, 4), (5, 5)}:
            raise RoomError("这个格子也会被龙息命中。请选择亮起区域外的一格。")
        if step.id == "together":
            targets = payload.get("target_unit_ids") or []
            if not isinstance(targets, list) or len(targets) != 2 or any(
                u.unit_id not in targets for u in room.battle.player_units(1)
            ):
                raise RoomError("光墙要同时选中洁拉和队友。")


def after_action(room, payload):
    state = room.tutorial_state
    if state["first_effective_action_at"] is None:
        state["first_effective_action_at"] = time.time()
    _respond(room, _step(state).response)
    if state["step_id"] == "summon_three" and room.battle.current_turn_unit().get_skill("super_messenger_crow").uses_this_turn < 3:
        return
    if state["step_id"] == "round_end":
        room._perform_battle_action({"type": "end_turn"}, reason="tutorial_opponent")
    if state["step_id"] == "return":
        prompt = room.battle.current_respawn_prompt()
        if prompt and prompt.player_id == 2:
            destination = prompt.origin if prompt.origin in prompt.options else prompt.options[0]
            room._perform_battle_action({"type": "respawn_select", "unit_id": prompt.unit_id,
                                         **destination.to_dict()}, reason="tutorial_opponent")
    if state["step_id"] == "finish" and payload.get("type") == "attack":
        state["offer_area_retry"] = True
    if state["step_id"] in {"combo", "finish", "chase", "investigate"} and room.battle.winner != 1:
        return
    _advance(room)


def retry_lesson(room):
    count = room.tutorial_state["retry_count"]
    room.tutorial_state, room.battle = copy.deepcopy(room.tutorial_checkpoint)
    room.tutorial_state["retry_count"] = count + 1
    room.status = "battle"
    room.last_action_id += 1
    room.last_action_meta = None
    room.touch()
