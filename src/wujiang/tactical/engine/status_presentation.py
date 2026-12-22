"""Public unit effects shared by tactical battles and chess replays."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .counter_status_display import counter_status_display, empty_personal_counter
from .mana_point_display import mana_point_display

if TYPE_CHECKING:
    from .core import Battle, BattleComponent, StatusEffect, Unit


_FLAGS = {
    "cannot_move": "不能移动",
    "cannot_normal_move": "不能普通移动",
    "cannot_attack": "不能普通攻击",
    "cannot_use_skills": "不能使用技能",
    "cannot_heal": "不能恢复生命",
    "cannot_be_targeted": "不能被选为目标",
    "magic_immunity": "魔法免疫",
    "physical_immunity": "物理免疫",
}
_TICKS = {"owner_turn_start", "owner_turn_end", "any_turn_end"}


def _visible(source: Unit | None, battle: Battle) -> bool:
    return bool(source and battle.units.get(source.unit_id) is source
                and source.alive and not source.banished and source.position is not None
                and not source.is_clone and not source.is_stealthed())


def _source_text(component: BattleComponent) -> str:
    # Match actionSkillText: a bare name, even with cost/ultimate markers,
    # carries no rule text. Preserve the complete original otherwise.
    fragment = (getattr(component, "source_fragment", "") or "").strip()
    if fragment:
        title = re.sub(r"^[￥¥]\s*", "", fragment)
        title = re.sub(r"【\d+(?:\.\d+)?】?", "", title, count=1).strip()
        if title and title != component.name:
            return fragment
    return component.description


def remember_status_origin(status: StatusEffect, target: Unit, battle: Battle | None,
                           source: Unit | None, component: BattleComponent | None) -> None:
    """Keep immutable presentation metadata, separate from rule-owned source IDs.

    Never retain hidden identities for later reveal. A missing attribute on older
    saves just means that the source is unknown.
    """
    if hasattr(status, "_public_status_origin"):
        del status._public_status_origin
    if (battle is None or battle._log_suppression_depth
            or getattr(status, "hidden", False) or getattr(component, "hidden", False)):
        return
    action = battle.resolving_action
    if action is not None:
        from .core import QueuedAction
        # Lightweight rule probes may provide only an actor and action type.
        if not isinstance(action, QueuedAction) or battle.queued_action_hides_logs(action):
            return
    if component is not None:
        if component.kind == "field":
            if component not in battle.field_effects or not component.weather_is_active(battle):
                return
            holder_id = getattr(component, "owner_unit_id", None) or getattr(component, "source_unit_id", None)
            source = battle.units.get(holder_id) if holder_id else source
            if not holder_id and source is None:
                status._public_status_origin = (None, "field", component.name, component.description)
                return
        else:
            source = getattr(component, "owner", None) or source
    if not _visible(source, battle):
        return
    kind, name, text = ("self" if source is target else "unknown"), "", ""
    if component is None and action is not None and action.actor_id == source.unit_id:
        if action.action_type in {"skill", "reaction_skill", "skill_effect"}:
            code = action.payload.get("skill_code")
            component = next((skill for skill in source.skills
                              if skill.code == code and skill.name == action.display_name
                              and not getattr(skill, "hidden", False)), None)
        elif action.action_type == "attack":
            kind, name = "attack", "普通攻击"
    if component is not None:
        kind = getattr(component, "public_source_kind", component.kind)
        if kind not in {"skill", "trait", "equipment", "synergy", "field"}:
            return
        if kind == "trait" and component.kind == "trait":
            name = component.display_label()
            text = component.original_text() or component.description
        else:
            name = component.name
            text = _source_text(component)
    status._public_status_origin = (source.unit_id, kind, name, text)


def _add_source(row: dict, status: StatusEffect, battle: Battle) -> None:
    origin = getattr(status, "_public_status_origin", None)
    if not origin:
        return
    unit_id, kind, name, text = origin
    _set_source(row, battle, unit_id, kind, name, text)


def _set_source(row: dict, battle: Battle, unit_id: str | None, kind: str, name: str, text: str) -> None:
    if kind == "field" and not unit_id:
        row.update(source_kind=kind, source=name, source_text=text)
        return
    source = battle.units.get(unit_id)
    if not _visible(source, battle):
        return
    row.update(source_kind=kind, source_unit_name=source.name,
               source=f"{source.name} · {name}" if name else source.name)
    # Enemy clone views copy the genuine body's payload. Do not provide a way
    # to distinguish the bodies by following a status back to its caster.
    if not any(other.is_clone and battle.controlling_hero_id(other) == unit_id
               for other in battle.units.values()):
        row["source_unit_id"] = unit_id
    if kind == "skill":
        row["source_skill"] = name
    if text:
        row["source_text"] = text


def _expiry(unit: Unit, battle: Battle, scope: str, ticks: int) -> str:
    if scope == "any_turn_end":
        return "本回合结束时到期" if ticks == 1 else f"第 {ticks} 个回合结束时到期（含本回合）"
    if scope == "owner_turn_end" and battle.unit_belongs_to_current_turn(unit):
        if ticks == 1:
            return "本回合结束时到期"
        ticks -= 1
    when = "开始" if scope == "owner_turn_start" else "结束"
    turn = "下个" if ticks == 1 else f"第 {ticks} 个"
    return f"自己的{turn}回合{when}时到期"


def _add_duration(row: dict, status: StatusEffect, unit: Unit, battle: Battle) -> None:
    explicit = getattr(status, "public_duration_text", "")
    if explicit:
        row["duration_text"] = explicit
    elif getattr(status, "expire_with_chain", False):
        row["duration_text"] = "至本次连锁结束"
    elif (getattr(status, "expires_after_action_token", None) is not None
          or getattr(status, "expires_after_declaration_id", None)):
        row["duration_text"] = "至本次行动结算结束"
    elif status.duration is not None and status.duration > 0 and status.tick_scope in _TICKS:
        # A custom hook may skip a tick, count a different unit's turns, or
        # consume the effect on a separate event. Don't predict its deadline.
        from .core import StatusEffect
        hook = "on_" + status.tick_scope
        if getattr(type(status), hook) is not getattr(StatusEffect, hook):
            return
        row.update(duration=status.duration, tick_scope=status.tick_scope,
                   duration_text=_expiry(unit, battle, status.tick_scope, status.duration))


def _flags(status: StatusEffect, active: set[str]) -> list[str]:
    flags = set()
    flags.update(getattr(status, "locked_flags", ()))
    flags.update(getattr(status, "provided_flags", ()))
    if getattr(status, "value", False) and getattr(status, "flag_active", True):
        flags.add(getattr(status, "flag_name", None))
    if getattr(status, "flag_name", None) == "cannot_act":
        flags.update(("cannot_move", "cannot_attack", "cannot_use_skills"))
    if getattr(status, "prevents_movement", False):
        flags.add("cannot_move")
    flags.intersection_update(active)
    # Some components block an action via a hook, without changing unit flags.
    flags.update(getattr(status, "public_status_flags", ()))
    if "magic_immunity" not in active:
        flags.discard("magic_immunity")
    return sorted(flags)


def movement_block_reason(unit: Unit) -> str:
    active = {flag for flag in ("cannot_move", "cannot_normal_move") if getattr(unit, flag)}
    for status in unit.statuses:
        if getattr(status, "hidden", False):
            continue
        if {"cannot_move", "cannot_normal_move"}.intersection(_flags(status, active)):
            return f"{status.name}期间不能普通移动。"
    return "当前不能普通移动。" if active else ""


def _row(name: str, description: str, flags: list[str], duration_text: str = "") -> dict:
    return dict(name=name, description=description, flags=flags, duration_text=duration_text,
                source="", source_kind="unknown")


# Explicit public banks only. Never turn an arbitrary internal count (cooldown,
# random roll, hidden target or AI bookkeeping) into a player-facing resource.
_TRAIT_POINTS = {
    "灰烬计数点": ("灰烬", "points", "每个回合开始时获得 1 点。放置残焰消耗 1 点。"),
    "大地计数点": ("大地", "points", "每个回合开始时获得 1 点，达到上限后停止增加。"),
    "太虚计数点": ("太虚", "points", "自己的回合开始时获得 1 点。太虚之径消耗 1 点。"),
    "月下射术": ("奥义", "arcana_points", "普攻被敌方连锁时获得 1 点，每次普攻最多获得 1 点。奥义按点数逐次造成伤害，随后清零。"),
    "傀儡计数点": ("傀儡", "points", "每有一个己方同名单位被破坏，获得 1 点。傀儡的摇曳消耗 4 点，重置自身所有大招。"),
    "窃习者计数": ("窃习", "count", "每次使用大招获得 1 点。达到 3 点时自身被破坏。"),
}


def _point_row(point: dict, kind: str = "resource") -> dict:
    row = _row(point["name"], point.get("description", ""), [])
    row.update(source=point.get("source", ""), source_kind=kind,
               counter={key: point[key] for key in ("name", "short", "value", "limit") if key in point})
    return row


def _add_point_banks(rows: list[dict], unit: Unit, battle: Battle) -> None:
    mana = mana_point_display(unit, battle)
    if mana:
        rows.append(_point_row(mana))
    for trait in unit.traits:
        if getattr(trait, "hidden", False):
            continue
        if trait.name == "十二试炼" and hasattr(trait, "revival_count"):
            # The trait only exists after activation. Show remaining uses,
            # while the underlying skill counts successful revivals.
            public = trait.to_public_dict(battle)
            left, used = public["revivals_remaining"], public["revivals"]
            rows.append(_point_row(dict(name="剩余复活次数", short="复活", value=left, limit=left + used,
                                        source=trait.display_label(), description=f"已复活 {used} 次，还可复活 {left} 次。"
                                        if left else "复活次数已用尽。"), "trait"))
            continue
        if trait.name == "新能源容量" and hasattr(trait, "cap"):
            if not any(row.get("counter", {}).get("name") == "新能源计数点" for row in rows):
                rows.append(_point_row(dict(name="新能源计数点", short="能源", value=0, limit=trait.cap,
                                            source=trait.display_label(), description="用于消耗新能源的技能，与魔力点分开计算。"), "trait"))
            continue
        entry = _TRAIT_POINTS.get(trait.name)
        if not entry:
            continue
        short, field, text = entry
        value = getattr(trait, field, None)
        if value is None:
            continue
        name = "窃习者计数点" if trait.name == "窃习者计数" else short + "计数点"
        point = dict(name=name, short=short, value=value, source=trait.display_label(), description=text)
        if getattr(trait, "capacity", None) is not None:
            point["limit"] = trait.capacity
        rows.append(_point_row(point, "trait"))
    for skill in unit.skills:
        if getattr(skill, "hidden", False):
            continue
        empty = empty_personal_counter(skill.code)
        if empty and not any(row["name"] == empty["name"] for row in rows):
            rows.append(_point_row(empty))
        if skill.code == "revenge_seed" and hasattr(skill, "revenge_count"):
            rows.append(_point_row(dict(name="复仇层数", short="复仇", value=skill.revenge_count,
                                        source=skill.name, description=skill.description), "skill"))


def _active_flag_source(row: dict, flag: str, unit: Unit, battle: Battle) -> None:
    """Only credit an ongoing grant that can be checked in the current public view."""
    if flag == "cannot_move" and not getattr(unit, "_cannot_move", False):
        for effect in battle.field_effects:
            if (not getattr(effect, "hidden", False) and effect.weather_is_active(battle)
                    and effect.blocks_unit_movement(battle, unit)):
                holder_id = getattr(effect, "owner_unit_id", None) or getattr(effect, "source_unit_id", None)
                _set_source(row, battle, holder_id, "field", effect.name, effect.description)
                return
    if flag not in {"magic_immunity", "physical_immunity"} or getattr(unit, "_base_" + flag, False):
        return
    if flag == "magic_immunity" and "real_men" in getattr(battle, "special_mode_codes", ()):
        return
    for source in battle.units.values():
        if not _visible(source, battle) or source.innate_traits_suppressed():
            continue
        for trait in source.traits:
            if not getattr(trait, "hidden", False) and getattr(trait, f"grants_{flag}_to")(battle, unit):
                _set_source(row, battle, source.unit_id, "trait", trait.display_label(),
                            trait.original_text() or trait.description)
                return


def public_unit_status_effects(unit: Unit, battle: Battle, *, exclude_types: tuple[type, ...] = (),
                               public_flags: dict[str, Any] | None = None) -> list[dict]:
    """Return visible effects, coalescing identical stacks without losing timers."""
    active = {flag for flag in _FLAGS
              if (public_flags[flag] if public_flags is not None else getattr(unit, flag, False))}
    covered: set[str] = set()
    rows = []
    groups = {}
    for status in unit.statuses:
        if isinstance(status, exclude_types) or getattr(status, "hidden", False):
            continue
        flags = _flags(status, active)
        for immunity in ("magic_immunity", "physical_immunity"):
            if (immunity in active and immunity not in flags
                    and getattr(status, f"grants_{immunity}_to")(battle, unit)):
                flags.append(immunity)
        covered.update(flags)
        row = _row(status.name, getattr(status, "public_status_description", "") or status.description, flags)
        _add_source(row, status, battle)
        _add_duration(row, status, unit, battle)
        counter = counter_status_display(status)
        if counter:
            row["counter"] = {k: counter[k] for k in ("name", "short", "value", "limit") if k in counter}
            if counter.get("description"):
                row["description"] = counter["description"]
        key = (row["name"], row["description"], tuple(flags), row["source"],
               row.get("source_unit_id"), row["source_kind"], row.get("source_text"), row["duration_text"],
               status.duration, status.tick_scope, counter and counter["name"])
        if key in groups:
            previous = groups[key]
            previous["count"] = previous.get("count", 1) + 1
            if counter:
                previous["counter"]["value"] += counter["value"]
                # Hidden casters may collapse into one public row. A per-source
                # cap cannot describe their combined balance (e.g. 4 out of 2).
                previous["counter"].pop("limit", None)
        else:
            row["status_id"] = status.component_id
            groups[key] = row
            rows.append(row)
    for flag, label in _FLAGS.items():
        if flag in active and flag not in covered:
            row = _row(label, "", [flag])
            _active_flag_source(row, flag, unit, battle)
            rows.append(row)
    shields = unit.total_shields()
    if shields > 0:
        detail = f"共 {shields} 层"
        expiry = "本回合结束时清除"
        if unit.temporary_shields == shields:
            expiry = "本次连锁结束时清除"
        elif unit.temporary_shields:
            detail += f"，其中 {unit.temporary_shields} 层在连锁结束时消失"
            expiry = "其余护盾在本回合结束时清除"
        rows.append(_row("护盾", detail, ["total_shields"], expiry))
    if unit.dodge_charges > 0:
        rows.append(_row("回避", f"剩余 {unit.dodge_charges} 次", ["dodge_charges"]))
    _add_point_banks(rows, unit, battle)
    return rows
