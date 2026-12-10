"""R177 大将军。紫炎: mounted command and a no-damage imperial duel."""

from __future__ import annotations

from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    Stats, StatusEffect, Trait, Unit, battle_state_rollback,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _own_horse(battle: Battle, actor: Unit) -> DarkSteed | None:
    return next((unit for unit in battle.all_units()
                 if isinstance(unit, DarkSteed) and unit.summoner_id == actor.unit_id
                 and _present(unit)), None)


class DarkSteedRideTrait(Trait):
    def __init__(self) -> None:
        super().__init__("漆黑名马乘骑", "由召唤者乘骑的漆黑名马。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and _present(mount) and _present(rider)
                and mount.summoner_id == rider.unit_id and mount.player_id == rider.player_id
                and rider.role == "骑士" and len(battle.unit_cells(rider)) == 1
                and battle.rider_for(mount) in (None, rider))


class DarkSteed(AbstractHero):
    hero_code = "ziyan_dark_steed"
    hero_name = "漆黑的名马"
    role = "坐骑"
    attribute = "暗"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=5, speed=5, attack_range=1, mana=0)
    stat_minimums = {"attack": 0.0, "mana": 0.0}
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可被召唤者乘骑。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [DarkSteedRideTrait()]


class DarkSteedSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    recall_status = "漆黑名马召回冷却"

    def __init__(self) -> None:
        super().__init__("dark_steed", "漆黑的名马",
                         "在本人占格召唤攻0守5速5的漆黑名马，并与其乘骑。", target_mode="self")

    @staticmethod
    def _probe(actor: Unit) -> DarkSteed:
        horse = DarkSteed(actor.player_id)
        horse.summoner_id = actor.unit_id
        horse.mount_owner_id = actor.unit_id
        return horse

    def _summon_and_mount(self, battle: Battle, actor: Unit, *, opening: bool = False) -> DarkSteed:
        if actor.position is None:
            raise ActionError("漆黑的名马没有合法落格。")
        horse = self._probe(actor)
        if opening:
            horse.can_act_on_entry_turn = True
            horse.turn_ready = True
            battle.add_unit(horse, actor.position)
        else:
            battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)
        return horse

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if (_present(owner) and owner.role == "骑士" and _own_horse(battle, owner) is None
                and not owner.has_status(self.recall_status)):
            self._summon_and_mount(battle, owner, opening=True)

    def on_owned_summon_destroyed(self, battle: Battle, summon: Unit) -> None:
        owner = self.owner
        if (owner is None or owner.role != "骑士" or not isinstance(summon, DarkSteed)
                or summon.mount_owner_id != owner.unit_id):
            return
        # Losing the horse during our own action still leaves this partial turn to finish.
        own_turn_still_open = (battle.unit_belongs_to_current_turn(owner)
                               and getattr(battle, "_resolving_turn_end_player_id", None) is None)
        duration = 2 if own_turn_still_open else 1
        existing = owner.get_status(self.recall_status)
        if existing is None:
            owner.add_status(StatusEffect(self.recall_status, "隔一个完整本人轮后才可再次召唤。",
                                          duration=duration, tick_scope="owner_turn_end"))
        else:
            existing.duration = max(existing.duration or 0, duration)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.role != "骑士":
            return False, "转为剑士后不能再召漆黑的名马。"
        if _own_horse(battle, actor) is not None:
            return False, "已有本人召唤的漆黑名马。"
        if actor.has_status(self.recall_status):
            return False, "漆黑名马被破坏后需隔一个完整本人轮才能再次召唤。"
        if actor.position is None or not battle.can_place_unit(self._probe(actor), actor.position):
            return False, "当前身体位置不能放置漆黑的名马。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 68.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        horse = self._summon_and_mount(battle, actor)
        battle.log_public_event(f"{actor.name} 召唤漆黑的名马并乘骑。", source=actor, target=horse)


class ZiyanCastleWeather(BattleFieldEffect):
    weather_name = "紫炎的霞城"

    def __init__(self, owner_id: str) -> None:
        super().__init__("紫炎的霞城", "骑士周围11×11局部天气：双方名字含紫炎的单位攻+1。")
        self.owner_id = owner_id

    def source(self, battle: Battle) -> Unit | None:
        owner = battle.units.get(self.owner_id)
        return owner if _present(owner) and owner.role == "骑士" else None

    def weather_is_active(self, battle: Battle) -> bool:
        return self.source(battle) is not None

    def affected_cells(self, battle: Battle) -> list[Position]:
        owner = self.source(battle)
        if owner is None:
            return []
        body = battle.unit_cells(owner)
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if any(abs(x - cell.x) <= 5 and abs(y - cell.y) <= 5 for cell in body)]

    def board_marker(self, battle: Battle) -> str:
        return "霞"

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if (stat_name == "attack" and _present(unit) and "紫炎" in unit.name
                and battle.weather_effect_applies(self, unit)):
            return value + 1.0
        return value

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["source_unit_id"] = self.owner_id
        return data


class ZiyanCastleTrait(Trait):
    def __init__(self) -> None:
        super().__init__("移动紫炎霞城", "骑士时周围11×11形成紫炎的霞城；转剑士后消失。")
        self.field: ZiyanCastleWeather | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if _present(self.owner) and self.field is None:
            self.field = ZiyanCastleWeather(self.owner.unit_id)
            battle.add_field_effect(self.field, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field is not None and self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None


class ZiyanBloodDieTrait(Trait):
    def __init__(self) -> None:
        super().__init__("紫炎血骰", "每次真正将受到生命伤时，公开六面骰并将伤害改为点数/8生命。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is not self.owner or ctx.raw_damage is None or ctx.raw_damage <= 0:
            return
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            ctx.raw_damage = 3.5 / 8.0
            return
        rolled = battle.roll_die(6, action_name="紫炎血骰", beneficiary_player_id=ctx.target.player_id)
        ctx.raw_damage = rolled / 8.0
        battle.log_public_event(f"{ctx.target.name} 的紫炎血骰掷出 {rolled}，本次生命伤改为 {rolled}/8。",
                                source=ctx.target, target=ctx.target)


class RedLionChange(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("red_lion_change", "战场的红狮。紫炎",
                         "永久转为剑士，破坏自己的漆黑名马并不能再次召马。", target_mode="self",
                         max_uses_per_battle=1)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (False, "已转为剑士。") if ok and actor.role != "骑士" else (ok, reason)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        horse = _own_horse(battle, actor)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearby = sum(battle.distance_between_units(actor, unit) <= 3 for unit in enemies)
        return 24.0 + nearby * 16.0 - (45.0 if horse is not None else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        horse = _own_horse(battle, actor)
        actor.role = "剑士"
        if horse is not None:
            horse.current_hp = 0
            horse.alive = False
            battle.cleanup_dead_units()
        for effect in list(battle.field_effects):
            if isinstance(effect, ZiyanCastleWeather) and effect.owner_id == actor.unit_id:
                battle.remove_field_effect(effect)
        battle.log_public_event(f"{actor.name} 舍弃名马，成为剑士。", source=actor)


class BannerMarchStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("旗鼓堂堂", "本轮速+2，普攻总次数至少2。",
                         duration=1, tick_scope="owner_turn_start")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name == "speed" else value

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 2)


class BannerMarch(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("banner_march", "旗鼓堂堂", "费1魔；剑士本轮速+2、普攻总次数至少2。",
                         mana_cost=1, target_mode="self", max_uses_per_turn=1)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if actor.role == "剑士" and not actor.has_status("旗鼓堂堂") else (False, "只在剑士形态且尚未强化时使用。")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        if (actor.cannot_move or actor.cannot_normal_move) and not any(
            battle.attack_target_allowed(actor, enemy)[0] for enemy in enemies
        ):
            return -1000.0
        near = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=20)
        spare = max(0, 2 - actor.attacks_used)
        return 32.0 + (50.0 if near <= actor.normal_move_distance() + 1 else 0.0) + spare * 10.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(BannerMarchStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 旗鼓堂堂，速+2且本轮可普攻两次。", source=actor)


class ConspiracyShieldStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("阴谋之盾", "下一次真正致命伤害无效。")

    def lethal_damage_remaining_hp(self, battle: Battle, ctx: DamageContext) -> float | None:
        if ctx.target is self.owner:
            ctx.modifier_receipts.add("ziyan_conspiracy_shield")
            return ctx.target.current_hp
        return None

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and "ziyan_conspiracy_shield" in ctx.modifier_receipts
                and not direct_scoring() and not getattr(battle, "_ai_probe_active", False)):
            ctx.target.remove_status(self, battle)
            battle.log_public_event(f"{ctx.target.name} 的阴谋之盾挡住致命伤。", source=ctx.target)


class ConspiracyShield(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("conspiracy_shield", "阴谋之盾", "剑士每3本人轮一次；令下一次致命伤害无效。",
                         cooldown_turns=3, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if actor.role == "剑士" and not actor.has_status("阴谋之盾") else (False, "只在剑士形态且未持有此盾时使用。")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        threat = any(battle.distance_between_units(actor, enemy)
                     <= enemy.normal_move_distance() + enemy.targeting_range() for enemy in enemies)
        return 115.0 if threat and actor.current_hp <= 0.5 else 27.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(ConspiracyShieldStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 布下阴谋之盾。", source=actor)


class ImperialDuelStatus(StatusEffect):
    """One paired duel lasting three owner turns."""

    def __init__(self, opponent_id: str) -> None:
        super().__init__("进击的帝王", "三本人轮不能移动或使用技能，有合法普攻时必须声明一次，仅受决斗对手的普攻伤。")
        self.opponent_id = opponent_id
        self.lock_turns_left = 3
        self.protection_turns_left = 3
        self.attack_declared_turn = None

    def opponent(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.opponent_id)
        return unit if _present(unit) else None

    def forces_attack_target(self, battle: Battle) -> bool:
        return self.lock_turns_left > 0 and self.opponent(battle) is not None

    def active_opponent_ids(self, battle: Battle) -> set[str]:
        return {status.opponent_id for status in self.owner.statuses
                if isinstance(status, ImperialDuelStatus) and status.forces_attack_target(battle)}

    @property
    def prevents_movement(self) -> bool:
        return self.lock_turns_left > 0

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return (False, "进击的帝王期间不能移动。") if self.forces_attack_target(battle) else (True, "")

    def on_before_move(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit is self.owner and self.forces_attack_target(battle):
            ctx.cancelled = True
            ctx.reason = "进击的帝王期间不能移动。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "进击的帝王期间不能使用技能。") if self.forces_attack_target(battle) else (False, "")

    def can_attack_target(self, battle: Battle, actor: Unit, target: Unit) -> tuple[bool, str]:
        if self.forces_attack_target(battle) and target.unit_id not in self.active_opponent_ids(battle):
            return False, "进击的帝王期间只能普攻决斗对手。"
        return True, ""

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.forces_attack_target(battle):
            return {"restrict_area_attack_to_declared_targets": True,
                    "declared_area_target_ids": sorted(self.active_opponent_ids(battle))}
        return {}

    def on_owner_action_declared(self, battle: Battle, action_type: str, payload: dict[str, Any]) -> None:
        if action_type != "attack" or not self.forces_attack_target(battle):
            return
        declared = getattr(battle, "_currently_declaring_action", None)
        if declared is not None and self._attack_reaches_opponent(declared, self.active_opponent_ids(battle)):
            self.attack_declared_turn = battle.turn_number

    @staticmethod
    def _attack_reaches_opponent(declared: Any, opponent_ids: set[str]) -> bool:
        return (not opponent_ids.isdisjoint(declared.target_unit_ids)
                or any(segment["target_unit_id"] in opponent_ids
                       for segment in declared.payload.get("separate_attack_segments", ())))

    def required_turn_attack_payload(self, battle: Battle, actor: Unit, *,
                                     preferred: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if (not self.forces_attack_target(battle) or actor.cannot_attack
                or not actor.can_take_turn_actions(battle)
                or any(getattr(status, "attack_declared_turn", None) == battle.turn_number
                       for status in actor.statuses if isinstance(status, ImperialDuelStatus))):
            return None
        from wujiang.tactical.rooms.ai import attack_payloads_for_action

        opponents = self.active_opponent_ids(battle)
        with isolated_ids(), battle_state_rollback(battle, ai_probe=False), battle.suppress_logs():
            if preferred is not None and self._legal_duel_attack(battle, preferred, opponents):
                return preferred
            for spec in battle.basic_attack_action_specs(actor):
                attack_payload = dict(spec.get("attack_payload") or {})
                preview = battle.basic_attack_preview_for_payload(actor, attack_payload)
                action = {"kind": "attack", "attack_payload": attack_payload, "preview": preview}
                for payload in attack_payloads_for_action(battle, actor, action):
                    if self._legal_duel_attack(battle, payload, opponents):
                        return payload
        return None

    def _legal_duel_attack(self, battle: Battle, payload: dict[str, Any], opponents: set[str]) -> bool:
        try:
            return self._attack_reaches_opponent(battle.build_queued_action(payload), opponents)
        except ActionError:
            return False

    def _protects_from(self, battle: Battle, ctx: DamageContext) -> bool:
        return (ctx.target is self.owner and self.lock_turns_left > 0 and self.protection_turns_left > 0
                and not (ctx.source is not None and ctx.source.unit_id in self.active_opponent_ids(battle)
                         and not ctx.is_skill and "attack" in ctx.tags))

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._protects_from(battle, ctx):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 的进击的帝王隔绝了对手普攻以外的伤害。"

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if self._protects_from(battle, ctx):
            ctx.raw_damage = 0.0

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.lock_turns_left > 0:
            self.lock_turns_left -= 1
        self.protection_turns_left -= 1
        if self.lock_turns_left <= 0 and self.owner is not None:
            self.owner.remove_status(self, battle)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if owner is None or not owner.alive or destroyed_unit.unit_id != self.opponent_id:
            return
        if self.lock_turns_left > 0:
            owner.base_stats.attack += 1
            owner.gain_mana(1)
            owner.heal_fraction(0.5)
            battle.log_public_event(f"{owner.name} 赢得进击的帝王决斗，攻+1、魔+1、血+1/2。",
                                    source=owner, target=owner)
        owner.remove_status(self, battle)


class EmperorAdvance(Skill):
    """Move exactly two legal cells, then choose an adjacent enemy for a chainable hit."""

    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("emperor_advance", "进击的帝王",
                         "剑士每3本人轮一次；破魔、没有伤害；移动恰好两格后选择当前范内敌人，可连锁命中且无视魔免。命中后双方三轮不能移动或用技能，有合法普攻时必须声明一次对手，只受决斗对手普攻伤。三轮内一方被破坏，存活者攻+1、魔+1、血+1/2。",
                         cooldown_turns=3, target_mode="cell")

    def _targets_at(self, battle: Battle, actor: Unit, landing: Position) -> list[Unit]:
        seen: set[str] = set()
        targets: list[Unit] = []
        for enemy in battle.enemy_units(actor.player_id):
            if not _present(enemy):
                continue
            target = battle.effect_recipient(enemy)
            if target.unit_id in seen or not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            if min(landing.distance_to(cell) for cell in battle.unit_cells(target)) > actor.targeting_range():
                continue
            seen.add(target.unit_id)
            targets.append(target)
        return targets

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.cannot_move or actor.role != "剑士":
            return []
        return [cell for cell in battle.reachable_positions(actor, max_distance=2, exact_distance=2)
                if self._targets_at(battle, actor, cell)]

    def selected_destination(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> Position:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("进击的帝王须选择两格移动落格。") from exc
        if cell not in self.destinations(battle, actor):
            raise ActionError("进击的帝王落格须恰好移动两格且可命中敌人。")
        return cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.role != "剑士":
            return False, "只有剑士形态可使用进击的帝王。"
        if not self.destinations(battle, actor):
            return False, "没有可移动两格并命中敌人的落格。"
        if payload and ("x" in payload or "y" in payload):
            try:
                self.selected_destination(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.destinations(battle, actor)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": positions_to_dict(
                    {cell for landing in cells for target in self._targets_at(battle, actor, landing)
                     for cell in battle.unit_cells(target)}), "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected_destination(battle, actor, payload)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            destination = self.selected_destination(battle, actor, payload)
            moved = battle.move_unit(actor, destination, via_skill=True, max_distance=2,
                                     tags={self.code})
        except ActionError:
            battle.log_public_event(f"{actor.name} 的进击的帝王移动落空。", source=actor)
            return
        if moved.cancelled or actor.position != destination:
            return
        targets = self._targets_at(battle, actor, destination)
        if not targets:
            return
        options = [target.unit_id for target in targets]
        chosen = battle.optional_position_choice(
            actor, options, action_name="进击的帝王：选择决斗对手", kind="required_unit_selection",
            choice_context={"emperor_advance": actor.unit_id,
                            "option_labels": {target.unit_id: target.name for target in targets}},
        )
        if chosen not in options:
            return
        target = battle.units[chosen]
        battle.queue_skill_effect_action(
            actor=actor, display_name=f"进击的帝王命中{target.name}",
            effect_code="emperor_advance_hit", target_units=[target],
            target_cells=battle.unit_cells(target), include_cell_units=False,
            payload={"ignore_shield": True, "ignore_magic_immunity": True},
            effect_resolver=self._resolve_hit,
        )

    def _resolve_hit(self, battle: Battle, actor: Unit, queued: Any) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        if target is None or not _present(target) or not _present(actor):
            return
        if target.player_id == actor.player_id or not battle.unit_can_be_selected(target, actor=actor)[0]:
            return
        if (battle.distance_between_units(actor, target) > actor.targeting_range()
                or not set(queued.target_cells).intersection(battle.unit_cells(target))):
            return
        hit = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=True,
                                     ignore_shield=True, ignore_magic_immunity=True,
                                     tags={"skill", self.code})
        if hit.cancelled or hit.target is not target:
            return
        if target.total_shields() > 0:
            target.consume_one_shield()
        actor.add_status(ImperialDuelStatus(target.unit_id), source=actor)
        target.add_status(ImperialDuelStatus(actor.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 与 {target.name} 进入进击的帝王决斗（没有伤害）。",
                                source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _target_value(self, battle: Battle, actor: Unit, target: Unit) -> float:
        if target.skill_non_damage_effects_blocked():
            return -100.0
        own_attack = max(0.0, actor.stat("attack") - target.stat("defense"))
        return (45.0 + own_attack * 25.0 + 10.0 * len(target.skills)
                - max(0.0, target.stat("attack") - actor.stat("defense")) * 35.0
                - (25.0 if actor.current_hp < target.current_hp else 0.0))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            landing = self.selected_destination(battle, actor, payload)
        except ActionError:
            return -1000.0
        return max((self._target_value(battle, actor, target)
                    for target in self._targets_at(battle, actor, landing)), default=-1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("emperor_advance") != actor.unit_id:
            return None
        target = battle.units.get(str(choice))
        return self._target_value(battle, actor, target) if target is not None else -1000.0
