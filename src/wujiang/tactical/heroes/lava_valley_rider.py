"""R149 熔岩谷的龙骑士：龙鹰、熔岩点和悲歌。"""

from __future__ import annotations

from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import FlyingTrait, positions_to_dict
from wujiang.tactical.heroes.mechanics.knight_mount import start_mount_cooldown, start_mounted
from wujiang.tactical.heroes.mechanics.knight_recall import KnightRecallSkill


HAWK_COOLDOWN = "龙鹰重召冷却"


class LavaPoint(StatusEffect):
    """一枚熔岩点保留放置它的龙鹰身份，供之后逐枚引爆。"""

    def __init__(self, hawk_id: str, rider_id: str, attack_at_placement: float) -> None:
        super().__init__("熔岩计数点", "由龙鹰普攻击中放置；引爆威力取该龙鹰的攻。")
        self.hawk_id = hawk_id
        self.rider_id = rider_id
        self.attack_at_placement = attack_at_placement


class LavaDefenseDown(StatusEffect):
    """每次合格普攻命中的独立守减值，最低守为一。"""

    def __init__(self) -> None:
        super().__init__("熔岩谷普攻降守", "普攻击中后守-1，到1，持续至目标下个本人回合结束。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 1.0) if stat_name == "defense" else value


class LavaBasicHit(Trait):
    """龙骑士及其龙鹰的普通攻击后附效。"""

    def __init__(self, *, hawk: bool = False) -> None:
        super().__init__("龙鹰熔岩普攻" if hawk else "熔岩谷普攻",
                         "龙鹰普攻不造成伤害，命中放熔岩点；本人及龙鹰命中令目标守-1。")
        self.hawk = hawk

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (self.hawk and ctx.source is self.owner and not ctx.is_skill
                and "attack" in ctx.tags and not ctx.from_field_effect):
            ctx.raw_damage = 0.0

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        source = self.owner
        target = ctx.target
        if (source is None or ctx.source is not source or ctx.is_skill or ctx.cancelled
                or "attack" not in ctx.tags or ctx.from_field_effect
                or target is source or not target.alive):
            return
        target.add_status(LavaDefenseDown(), source=source)
        if self.hawk:
            target.add_status(LavaPoint(source.unit_id, str(source.summoner_id or ""),
                                        source.stat("attack")), source=source)
            battle.log_public_event(f"{source.name} 的无伤普攻击中{target.name}，放置1个熔岩计数点。",
                                    source=source, target=target)

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        if not self.hawk or actor is not self.owner:
            return None
        action = next((item for item in snapshot.get("actions", [])
                       if item.get("kind") == "attack" and item.get("available")), None)
        if action is None:
            return None
        policy = getattr(actor, "ai_policy", None)
        if not isinstance(policy, LavaHawkAIPolicy):
            return None
        options = []
        for unit_id in (action.get("preview") or {}).get("target_unit_ids", []):
            target = battle.units.get(str(unit_id))
            if target is None or target.player_id == actor.player_id or target.position is None:
                continue
            payload = {"type": "attack", "unit_id": actor.unit_id,
                       "target_unit_id": target.unit_id,
                       "x": target.position.x, "y": target.position.y}
            score = policy.mark_attack_value(battle, actor, target, payload)
            if score > 0:
                options.append((score, target.unit_id, payload))
        return max(options, key=lambda item: (item[0], item[1]))[2] if options else None


class LavaHawkAIPolicy(HeroAIPolicy):
    """Only score a dragon hawk's confirmed mark/shield effect, never printed attack as HP damage."""

    @staticmethod
    def mark_attack_value(battle: Battle, actor: Unit, target: Unit,
                          payload: dict[str, Any]) -> float:
        from wujiang.tactical.rooms.ai_damage_probes import DamageProbeService

        if not battle.unit_can_be_selected(target, actor=actor)[0]:
            return -30.0
        impact = DamageProbeService.probe_attack_damage_impact(
            battle, actor, target, payload, attack_power=battle.basic_attack_preview_power(actor, payload))
        if not impact.changed_target:
            return -30.0
        if target.total_shields() > 0 or target.dodge_charges > 0:
            return 22.0
        potential = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        return 28.0 + 65.0 * min(target.current_hp, potential) + (12.0 if target.stat("defense") > 1 else 0.0)

    def attack_payload_has_hero_benefit(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return (target is not None and target.player_id != actor.player_id
                and self.mark_attack_value(battle, actor, target, payload) > 0)

    def target_attack_score(self, battle: Battle, actor: Unit, target: Unit | None,
                            payload: dict[str, Any], profile: Any, shared: Any) -> float | None:
        if target is None or target.player_id == actor.player_id:
            return None
        return self.mark_attack_value(battle, actor, target, payload)


class LavaHawkRideable(Trait):
    def __init__(self) -> None:
        super().__init__("龙鹰可乘骑", "召唤者可通过正常乘骑动作乘骑龙鹰。")

    def on_owner_removed(self, battle: Battle) -> None:
        if self.owner is not None and not self.owner.from_sad_song:
            start_mount_cooldown(battle, self.owner, HAWK_COOLDOWN)


class LavaDragonHawk(AbstractHero):
    hero_code = "lava_dragon_hawk"
    hero_name = "龙鹰"
    role = "坐骑"
    attribute = "火"
    race = "召唤物"
    level = 1
    footprint_width = 1
    footprint_height = 1
    base_stats = Stats(attack=3, defense=4, speed=4, attack_range=3, mana=0)
    stat_minimums = {"mana": 0.0}
    raw_skill_text = ""
    raw_trait_text = "占一格；可乘骑；飞行；普攻无伤，命中后放熔岩计数点。"
    ai_policy = LavaHawkAIPolicy()

    def __init__(self, player_id: int, *, from_sad_song: bool = False) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True
        self.from_sad_song = from_sad_song

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [FlyingTrait(), LavaHawkRideable(), LavaBasicHit(hawk=True)]


class LavaHawkStartTrait(Trait):
    def __init__(self) -> None:
        super().__init__("骑士开场坐骑", "出场时已召唤出自己的龙鹰，并已乘骑。龙鹰占一格。")

    def on_enter_battle(self, battle: Battle) -> None:
        rider = self.owner
        if rider is not None:
            start_mounted(battle, rider, LavaDragonHawk(rider.player_id))


def owned_lava_hawks(battle: Battle, rider: Unit) -> list[LavaDragonHawk]:
    return [unit for unit in battle.all_units()
            if isinstance(unit, LavaDragonHawk) and unit.summoner_id == rider.unit_id
            and unit.alive and not unit.banished and unit.position is not None]


def lava_hawk_cells(battle: Battle, rider: Unit, *, observer: Unit | None = None) -> list[Position]:
    """Return real legal cells, or cells legal from an observer's public view."""
    if rider.position is None:
        return []
    with isolated_ids():
        sample = LavaDragonHawk(rider.player_id, from_sad_song=True)
    cells: list[Position] = []
    for cell in battle.neighbors(rider.position):
        if not battle.can_place_unit(sample, cell, mover=sample,
                                     allow_stealth_overlap=observer is not None):
            continue
        if observer is not None and any(
            occupant.is_stealthed()
            and battle.unit_can_be_selected(occupant, actor=observer)[0]
            and battle.blocks_position_for(occupant, mover=sample)
            for occupant in battle.units_at(cell)
        ):
            continue
        cells.append(cell)
    return cells


def _summon_song_hawk(battle: Battle, rider: Unit, cell: Position) -> LavaDragonHawk:
    if cell not in lava_hawk_cells(battle, rider):
        raise ActionError("龙鹰落格已失效。")
    hawk = LavaDragonHawk(rider.player_id, from_sad_song=True)
    hawk.summoner_id = rider.unit_id
    hawk.mount_owner_id = rider.unit_id
    battle.summon_unit(hawk, cell, summoner=rider)
    # The song explicitly grants immediate action, including at turn start.
    hawk.turn_ready = True
    return hawk


def _nearest_visible_enemy(battle: Battle, actor: Unit, cell: Position) -> int:
    return min((battle.unit_distance_to_cell(enemy, cell)
                for enemy in battle.enemy_units(actor.player_id)
                if enemy.alive and not enemy.banished and enemy.position is not None
                and battle.unit_can_be_selected(enemy, actor=actor)[0]), default=10)


class SummonLavaHawkSkill(KnightRecallSkill):
    """Only the knight's primary hawk occupies the ordinary recall slot."""

    mount_type = LavaDragonHawk
    cooldown_name = HAWK_COOLDOWN
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("lava_dragon_eagle", "龙鹰",
                         "开场已乘骑占一格的龙鹰。坐骑被破坏后隔一本人回合，"
                         "可在脚下重召并乘骑。悲歌额外召唤的龙鹰单独计算。", target_mode="self")

    def owns_living_mount(self, battle: Battle, actor: Unit) -> bool:
        return any(isinstance(unit, LavaDragonHawk) and unit.alive and not unit.from_sad_song
                   and actor.unit_id in (unit.mount_owner_id, unit.summoner_id)
                   for unit in battle.all_units())

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        return 80.0 - 4.0 * _nearest_visible_enemy(battle, actor, actor.position)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class LavaSadSongSkill(Skill):
    """The song's extra hawks use an adjacent cell and can act immediately."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("lava_sad_song", "悲歌",
                         "在身边召一只龙鹰，之后五次本人进攻回合开始时各再召一只。",
                         target_mode="cell", max_uses_per_battle=1)

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        rider = self.owner
        if (rider is None or self.uses_this_battle == 0
                or rider.banished or rider.position is None):
            return
        mounted = battle.mounted_unit_for(rider)
        if not any(hawk is not mounted for hawk in owned_lava_hawks(battle, rider)):
            self.uses_this_battle = 0
            for status in list(rider.statuses):
                if isinstance(status, LavaSadSongSpawnStatus):
                    rider.remove_status(status, battle)
            battle.log_public_event(f"{rider.name} 的悲歌已重置。", source=rider)

    def cells(self, battle: Battle, actor: Unit, *, public: bool = False) -> list[Position]:
        return lava_hawk_cells(battle, actor, observer=actor if public else None)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        has_selected_cell = payload is not None and ("x" in payload or "y" in payload)
        cells = self.cells(battle, actor, public=not has_selected_cell)
        if not cells:
            return False, "身边没有龙鹰的合法落格。"
        if has_selected_cell:
            try:
                selected = Position(int(payload["x"]), int(payload["y"]))
            except (KeyError, TypeError, ValueError):
                return False, "请选择龙鹰的合法落格。"
            if selected not in cells:
                return False, "请选择龙鹰的合法落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.cells(battle, actor, public=True)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = Position(int(payload["x"]), int(payload["y"]))
        hawk = _summon_song_hawk(battle, actor, cell)
        actor.add_status(LavaSadSongSpawnStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 施放悲歌并召唤 {hawk.name}。",
                                source=actor, target=hawk)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.cells(battle, actor, public=True)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        count = sum(hawk.from_sad_song for hawk in owned_lava_hawks(battle, actor))
        if count >= 3:
            return -40.0
        cell = Position(int(payload["x"]), int(payload["y"]))
        opening = 80.0 / (1 + count) - 4.0 * _nearest_visible_enemy(battle, actor, cell)
        return opening + (22.0 if opening > 0 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class LavaSadSongSpawnStatus(StatusEffect):
    """Five future owner-turn starts may each create one persistent hawk."""

    requires_turn_start_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("悲歌召鹰", "之后五次本人进攻回合开始时，各可召一只同源龙鹰。",
                         duration=5, tick_scope="owner_turn_start")

    def _finish_turn_start(self, battle: Battle) -> None:
        self.decrement(battle)

    def on_owner_turn_start(self, battle: Battle) -> None:
        rider = self.owner
        if rider is None or not rider.alive or rider.banished or rider.position is None:
            return
        mounted = battle.mounted_unit_for(rider)
        if not any(hawk is not mounted for hawk in owned_lava_hawks(battle, rider)):
            rider.remove_status(self, battle)
            return
        cells = lava_hawk_cells(battle, rider, observer=rider)
        if not cells:
            self._finish_turn_start(battle)
            return
        codes = [f"{cell.x},{cell.y}" for cell in cells]
        context = {"lava_song_spawn_owner": rider.unit_id,
                   "source_unit_id": rider.unit_id}
        choice = battle.optional_position_choice(
            rider, codes, action_name="悲歌：选择龙鹰落格",
            kind="required_placement", choice_context=context)
        if choice not in codes and getattr(battle, "_ai_probe_active", False):
            prompt = {"kind": "required_placement", "choice_context": context}
            choice = max(codes, key=lambda option: self.ai_optional_choice_score(
                battle, rider, prompt, option) or -1000.0)
        if choice not in codes:
            raise ActionError("请选择悲歌龙鹰的合法落格。")
        x, y = (int(part) for part in choice.split(",", 1))
        hawk = _summon_song_hawk(battle, rider, Position(x, y))
        battle.log_public_event(f"{rider.name} 的悲歌召唤 {hawk.name}。",
                                source=rider, target=hawk)
        self._finish_turn_start(battle)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "required_placement"
                or (prompt.get("choice_context") or {}).get("lava_song_spawn_owner") != actor.unit_id):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError, AttributeError):
            return -1000.0
        cell = Position(x, y)
        if cell not in lava_hawk_cells(battle, actor, observer=actor):
            return -1000.0
        return 32.0 - _nearest_visible_enemy(battle, actor, cell) * 3.0


class LavaSprayBonus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("熔岩喷射", "本轮这只龙鹰的普通攻击次数+3。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + 3


class LavaSpraySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("lava_spray", "熔岩喷射", "每本人轮一次；当前乘骑的龙鹰本轮普通攻击次数+3。",
                         max_uses_per_turn=1, target_mode="self")

    @staticmethod
    def hawk(battle: Battle, actor: Unit) -> LavaDragonHawk | None:
        mount = battle.mounted_unit_for(actor)
        return (mount if isinstance(mount, LavaDragonHawk)
                and mount.summoner_id == actor.unit_id else None)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        hawk = self.hawk(battle, actor)
        if hawk is None:
            return False, "当前没有乘骑自己的龙鹰。"
        if hawk.has_status("熔岩喷射"):
            return False, "这只龙鹰本轮已经获得熔岩喷射。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        hawk = self.hawk(battle, actor)
        return {"cells": positions_to_dict(battle.unit_cells(hawk)) if hawk else [],
                "target_unit_ids": [hawk.unit_id] if hawk else [],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        hawk = self.hawk(battle, actor)
        if hawk is None:
            raise ActionError("已不再乘骑龙鹰。")
        hawk.add_status(LavaSprayBonus(), source=actor)
        battle.log_public_event(f"{actor.name} 的熔岩喷射使所乘龙鹰本轮可多普攻3次。",
                                source=actor, target=hawk)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return ([{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]
                if self.can_use(battle, actor)[0] else [])

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        hawk = self.hawk(battle, actor)
        if hawk is None or not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        nearby = any(battle.distance_between_units(hawk, enemy) <= hawk.targeting_range()
                     for enemy in battle.enemy_units(actor.player_id)
                     if enemy.alive and not enemy.banished and enemy.position is not None
                     and battle.unit_can_be_selected(enemy, actor=actor)[0])
        return 90.0 if nearby else -20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def owned_lava_points(battle: Battle, rider: Unit) -> list[tuple[Unit, LavaPoint]]:
    return [(target, status) for target in battle.all_units()
            if target.alive and target.position is not None and not target.banished
            for status in target.statuses
            if isinstance(status, LavaPoint) and status.rider_id == rider.unit_id]


def _resolve_lava_detonation(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    recipients = battle.effect_units_at_cells(queued.target_cells)
    if not recipients:
        return
    target = next((unit for unit in recipients if unit.unit_id in queued.target_unit_ids), recipients[0])
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=float(queued.payload["lava_power"]),
        is_skill=True, action_name="引爆熔岩", tags={"skill", "lava_detonate"},
    ))


class LavaDetonateSkill(Skill):
    """逐枚选择任意现存同源点，随后对每枚排独立可连锁伤害。"""

    requires_choice_replay_when_used = True
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("lava_detonate", "引爆熔岩",
                         "在龙骑士本人的回合，选中龙骑士，逐枚选择自己龙鹰放置的熔岩点。每枚按放置它的龙鹰的攻造成一次可连锁技能伤害。",
                         target_mode="self")

    @staticmethod
    def point_power(battle: Battle, point: LavaPoint) -> float:
        hawk = battle.units.get(point.hawk_id)
        return (hawk.stat("attack") if hawk is not None and hawk.alive
                else point.attack_at_placement)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if owned_lava_points(battle, actor) else (False, "场上没有自己的熔岩计数点。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        points = owned_lava_points(battle, actor)
        targets = {target.unit_id: target for target, _ in points
                   if battle.unit_can_be_selected(target, actor=actor)[0]}
        # An enemy clone can display the same counters as its source. Count
        # actual marks once, without identifying the genuine body in the label.
        return {"cells": positions_to_dict(cell for target in targets.values()
                                            for cell in battle.unit_cells(target)),
                "target_unit_ids": list(targets), "secondary_cells": [],
                "resource_label": f"{len(points)}枚",
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return ([{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]
                if self.can_use(battle, actor)[0] else [])

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def mark_value(self, battle: Battle, actor: Unit,
                   target: Unit, point: LavaPoint) -> float:
        if target.player_id != actor.player_id and not battle.unit_can_be_selected(target, actor=actor)[0]:
            # The hawk's own mark is known, but the hidden target's live HP,
            # defenses and position are not available to this AI.
            return 30.0
        if target.magic_immunity:
            return -10.0
        power = self.point_power(battle, point)
        damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
        score = min(target.current_hp, damage) * 110.0 - 16.0
        if target.total_shields():
            score = 9.0
        return score if target.player_id != actor.player_id else -1.4 * score

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        values = [self.mark_value(battle, actor, target, point)
                  for target, point in owned_lava_points(battle, actor)]
        return sum(max(0.0, value) for value in values) - 20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (actor is not self.owner or context.get("lava_detonate_actor") != actor.unit_id):
            return None
        return float((context.get("option_values") or {}).get(choice, -1000.0))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        selected: list[tuple[Unit, float]] = []
        initial_count = len(owned_lava_points(battle, actor))
        for _ in range(initial_count):
            available = owned_lava_points(battle, actor)
            if not available:
                break
            entries = [(f"{target.unit_id}:{index}", target, point)
                       for index, (target, point) in enumerate(available)]
            codes = [code for code, _, _ in entries]
            if selected:
                codes.append("done")
            labels = {code: f"取走{target.name}的1个熔岩点（龙鹰攻{self.point_power(battle, point):g}）"
                      for code, target, point in entries}
            if selected:
                labels["done"] = "完成选择，开始引爆"
            values = {code: self.mark_value(battle, actor, target, point)
                      for code, target, point in entries}
            if selected:
                values["done"] = 0.0
            chosen = battle.optional_position_choice(
                actor, codes, action_name="引爆熔岩：逐枚选择，完成后结算",
                kind="required_option_selection",
                choice_context={"lava_detonate_actor": actor.unit_id,
                                "option_labels": labels, "option_values": values},
            )
            if chosen == "done" or chosen not in values:
                break
            target, point = next((target, point) for code, target, point in entries
                                 if code == chosen)
            power = self.point_power(battle, point)
            target.remove_status(point, battle)
            selected.append((target, power))
        for index, (target, power) in enumerate(selected, 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name="引爆熔岩", effect_code="lava_detonate_point",
                effect_resolver=_resolve_lava_detonation,
                payload={"lava_power": power},
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, segment_index=index, segment_count=len(selected),
            )
