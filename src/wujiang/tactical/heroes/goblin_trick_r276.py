"""R276 coercion: caster declares a legal skill and recipient, victim directs it."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Skill, Unit
from wujiang.tactical.heroes.lone_traveler_watanuki import WatanukiHypnosisSkill


_DIRECTION_KEYS = frozenset({"direction", "dx", "dy"})


def _without_direction(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key not in _DIRECTION_KEYS}


def _direction_label(payload: dict[str, Any]) -> str:
    direction = payload.get("direction")
    if isinstance(direction, dict):
        return f"{int(direction['dx']):+d},{int(direction['dy']):+d}"
    if direction is not None:
        return str(direction)
    if "dx" in payload and "dy" in payload:
        return f"{int(payload['dx']):+d},{int(payload['dy']):+d}"
    cells = payload.get("cells")
    if isinstance(cells, list) and len(cells) > 1:
        return "→".join(f"({int(cell['x'])},{int(cell['y'])})" for cell in cells[1:])
    if "x" in payload and "y" in payload:
        return f"→({int(payload['x'])},{int(payload['y'])})"
    return "确定"


class GoblinTrickSkill(WatanukiHypnosisSkill):
    """Specialize the existing proxy-action engine to forced *skill* use."""

    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        Skill.__init__(self, "goblin_trick", "哄骗",
                       "每3本人轮一次；破魔命中敌人后，声明其当前合法技能及目标；"
                       "被击中方选择方向，支付自身魔并计自身次数与冷却。",
                       cooldown_turns=3, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [target for target in battle.enemy_units(actor.player_id)
                if target.alive and target.position is not None and not target.banished
                and battle.unit_can_be_selected(target, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, target, actor.targeting_range())]

    def _full_choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, dict[str, Any], str]]:
        return [(target, inner, label) for target, inner, label in super().choices(battle, actor)
                if inner.get("type") == "skill"
                and inner.get("skill_code") != self.code]

    @staticmethod
    def _base_payload(target: Unit, full: dict[str, Any]) -> dict[str, Any]:
        base = _without_direction(full)
        cells = base.get("cells")
        if isinstance(cells, list) and len(cells) > 1:
            # The caster chooses the first affected cell; the recipient chooses
            # which legal orientation extends from it.
            base["cells"] = [cells[0]]
        skill = target.get_skill(str(full.get("skill_code") or ""))
        if (getattr(skill, "is_displacement_skill", False)
                and not base.get("target_unit_id")):
            # A self-moving skill has no other recipient to aim at: its landing
            # direction belongs to the coerced unit.
            base.pop("x", None)
            base.pop("y", None)
        return base

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, dict[str, Any], str]]:
        unique: dict[tuple[str, str], tuple[Unit, dict[str, Any], str]] = {}
        for target, full, _ in self._full_choices(battle, actor):
            base = self._base_payload(target, full)
            name = target.get_skill(str(full["skill_code"])).name
            aimed = battle.units.get(str(base.get("target_unit_id") or ""))
            if aimed is not None:
                aim_label = f"→{aimed.name}"
            elif base.get("cells"):
                cell = base["cells"][0]
                aim_label = f"→({cell['x']},{cell['y']})"
            elif "x" in base and "y" in base:
                aim_label = f"→({base['x']},{base['y']})"
            else:
                aim_label = ""
            unique.setdefault((target.unit_id, self.option_code(base)),
                              (target, base, f"{name}{aim_label}"))
        return list(unique.values())

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, dict[str, Any]]:
        target_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        option = str(payload.get("option_code") or "")
        for target, base, _ in self.choices(battle, actor):
            if target.unit_id == target_id and self.option_code(base) == option:
                return target, base
        raise ActionError("哄骗须选被击中单位及其当前合法的技能和目标。")

    def _variants(self, battle: Battle, actor: Unit,
                  target: Unit, base: dict[str, Any]) -> dict[str, dict[str, Any]]:
        variants: dict[str, dict[str, Any]] = {}
        key = self.option_code(base)
        for candidate_target, full, _ in self._full_choices(battle, actor):
            if candidate_target is not target or self.option_code(self._base_payload(target, full)) != key:
                continue
            label = _direction_label(full)
            variants[label] = full
        return variants

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = super().preview(battle, actor)
        preview["selection"]["prompt"] = "先选敌人，再选其技能和目标；若有方向，由敌人选择。"
        return preview

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True}

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if "_hypnosis_value" in payload:
            return float(payload["_hypnosis_value"])
        try:
            target, base = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        variants = self._variants(battle, actor, target, base)
        return min((self._control_value(battle, actor, target, full)
                    for full in variants.values()), default=-1000.0)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        groups: dict[tuple[str, str], tuple[Unit, dict[str, Any], list[dict[str, Any]]]] = {}
        for target, full, _ in self._full_choices(battle, actor):
            base = self._base_payload(target, full)
            key = target.unit_id, self.option_code(base)
            if key not in groups:
                groups[key] = target, base, []
            groups[key][2].append(full)
        payloads = []
        for target, base, variants in groups.values():
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "target_unit_id": target.unit_id,
                       "option_code": self.option_code(base)}
            payload["_hypnosis_value"] = min(
                self._control_value(battle, actor, target, full) for full in variants)
            if payload["_hypnosis_value"] > 0:
                payloads.append(payload)
        return sorted(payloads, key=lambda item: item["_hypnosis_value"], reverse=True)[:24]

    def ai_optional_choice_score(self, battle: Battle, chooser: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "required_direction" or self.owner is None
                or context.get("source_unit_id") != self.owner.unit_id
                or context.get("skill_code") != self.code
                or chooser.unit_id != context.get("victim_unit_id")):
            return None
        variant = next((item["payload"] for item in context.get("variants", [])
                        if item["label"] == choice), None)
        return (-self._control_value(battle, self.owner, chooser, variant)
                if variant is not None else -1000.0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, base = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的哄骗因目标可用技能变化而失效。", source=actor)
            return
        checked = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=True,
                                         ignore_shield=True,
                                         ignore_magic_immunity=self.ignores_magic_immunity_for_payload(
                                             battle, actor, payload),
                                         resolve_defenses=False, damage_target=False,
                                         tags={"skill", self.code})
        if (checked.cancelled or checked.target is not target
                or target.skill_non_damage_effects_blocked()):
            return
        if target.total_shields() > 0:
            target.consume_one_shield()
            battle.log_public_event(f"{target.name} 的1层护盾被【哄骗】贯穿并打碎。",
                                    source=actor, target=target)
        if target.dodge_charges > 0 and not checked.cannot_evade:
            target.dodge_charges -= 1
            battle.log_public_event(f"{target.name} 闪避了【哄骗】。", source=actor, target=target)
            return
        if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
            return
        battle.record_skill_effect(target)
        variants = self._variants(battle, actor, target, base)
        if not variants:
            battle.log_public_event(f"{target.name} 已无可被哄骗施放的合法技能。", source=actor)
            return
        if len(variants) > 1:
            options = list(variants)
            chosen = battle.optional_position_choice(
                target, options, kind="required_direction",
                action_name=f"{target.name} 选择【{target.get_skill(str(base['skill_code'])).name}】方向",
                choice_context={"source_unit_id": actor.unit_id,
                                "skill_code": self.code,
                                "victim_unit_id": target.unit_id,
                                "variants": [{"label": label, "payload": item}
                                             for label, item in variants.items()]})
            inner = variants.get(chosen or options[0])
        else:
            inner = next(iter(variants.values()))
        if inner is None:
            return
        battle.log_public_event(f"{actor.name} 哄骗 {target.name} 使用【{target.get_skill(str(base['skill_code'])).name}】。",
                                source=actor, target=target)
        with battle.controlled_action_context(target):
            try:
                battle.start_action_or_chain(inner)
            except ActionError:
                battle.log_public_event(f"{target.name} 已无法完成被哄骗指定的技能。",
                                        source=actor, target=target)
