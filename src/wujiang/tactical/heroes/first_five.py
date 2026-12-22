from __future__ import annotations

from wujiang.tactical.heroes.ai_candidate_plan import TargetDestinationCandidates
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.prediction import random, direct_scoring
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError,
    Battle,
    BattleFieldEffect,
    DamageContext,
    HeroUnit,
    Position,
    QueuedAction,
    Skill,
    Stats,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    AttackCountTrait,
    BackstepShotSkill,
    BaptismSkill,
    BlockCounterTrait,
    ChantSkill,
    CrystalBallStatus,
    CurseStatus,
    DashMoveSkill,
    DefendTwiceSkill,
    DelayedDarknessStatus,
    DrainManaSkill,
    EllieWardTrait,
    ExperimentCountdownStatus,
    FlagStatus,
    FlyingTrait,
    GreatHolyLightSkill,
    HardenSkill,
    HeadshotSkill,
    HealSkill,
    KnockbackSkill,
    MachineGunSkill,
    MagicImmuneWhenAttackOneTrait,
    MagicWallSkill,
    InvincibleUntilActionStatus,
    PassiveEvasionSkill,
    PassiveProtectionSkill,
    PierceSkill,
    PrecisionTrainingTrait,
    ShensuSkill,
    StatModifierStatus,
    StationaryRecoveryTrait,
    StealthSkill,
    dedupe_positions,
    payload_position,
    payload_target_unit,
    ensure_ally,
    ensure_distance,
    ensure_enemy,
    straight_direction,
)


class ManaPullSkill(TargetDestinationCandidates, Skill):
    pulls_mount = True
    is_displacement_skill = True

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    def ai_control_bonus(self, context: AISkillScoreContext, targets: list[Unit]) -> float:
        return 20.0 if any(unit.player_id != context.actor.player_id for unit in targets) else 6.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        battle, actor, payload = context.battle, context.actor, context.payload
        target_id = payload.get("target_unit_id")
        targets = list(context.effect_units(self))
        target = battle.mount_or_self(battle.get_unit(str(target_id))) if target_id else (targets[0] if targets else None)
        if target is None or target.position is None or payload.get("dest_x") is None or payload.get("dest_y") is None:
            return -1000.0
        destination = Position(int(payload["dest_x"]), int(payload["dest_y"]))
        change = context.move_score_for(target, destination) - context.move_score_for(target, target.position)
        return change - 12.0 if target.player_id == actor.player_id else -change + (20.0 if not target.cannot_normal_move else 0.0) - 12.0

    ai_destination_fields = ("dest_x", "dest_y")
    def __init__(self) -> None:
        super().__init__(
            "mana_pull",
            "魔力牵引",
            "将目标沿指定方向移动 1-3 格；若是敌方目标，则其下次行动时不能进行常规移动。",
            mana_cost=1,
            max_uses_per_turn=1,
            target_mode="unit",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = battle.mount_or_self(payload_target_unit(battle, payload))
        destination = payload_position(payload, "dest_x", "dest_y")
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            ensure_distance(actor, target, actor.targeting_range())
        if target.position is None:
            raise ActionError("目标不在战场上。")
        direction = straight_direction(target.position, destination)
        steps = target.position.distance_to(destination)
        if steps < 1 or steps > 3:
            raise ActionError("魔力牵引必须移动 1 到 3 格。")
        if actor.player_id != target.player_id:
            target_ctx = battle.validate_target(actor, target, action_name="魔力牵引", is_skill=True, is_hostile=True)
            if target_ctx.cancelled:
                battle.log(target_ctx.reason)
                return
        battle.move_unit(
            target,
            destination,
            via_skill=True,
            straight_only=True,
            ignore_units=True,
            max_distance=steps,
            triggered_by_reaction=True,
            tags={"mana_pull", f"dir:{direction[0]},{direction[1]}"},
        )
        if actor.player_id != target.player_id:
            target.add_status(
                FlagStatus(
                    "牵引迟滞",
                    "cannot_normal_move",
                    description="下次行动时不能进行常规移动。",
                    duration=1,
                    tick_scope="owner_turn_end",
                )
            )
            battle.log(f"{target.name} 被魔力牵引束缚，下次行动时无法进行常规移动。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.all_units() if unit is not actor and unit.position
                   and not unit.banished and battle.mounted_unit_for(unit) is None
                   and battle.distance_between_units(actor, unit) <= actor.targeting_range()]
        destinations = {
            unit.unit_id: [cell.to_dict() for cell in battle.reachable_positions(unit, max_distance=3, straight_only=True, ignore_units=True)]
            for unit in targets
        }
        targets = [unit for unit in targets if destinations[unit.unit_id]]
        return {"cells": [unit.position.to_dict() for unit in targets if unit.position], "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True, "destinations_by_target": destinations}

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        if payload.get("target_unit_id"):
            return [payload_target_unit(battle, payload)]
        return []

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        if not payload.get("target_unit_id"):
            return []
        target = payload_target_unit(battle, payload)
        if target.position is None:
            return []
        # Passing through another unit does not apply the pull to that unit.
        return battle.unit_cells(target)


class CurseSkill(Skill):
    def ai_control_bonus(self, context: AISkillScoreContext, targets: list[Unit]) -> float:
        return sum(unit.current_hp * 80.0 for unit in targets if unit.player_id != context.actor.player_id)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        actor = context.actor
        eligible = [unit for unit in context.effect_units(self)
                    if unit.player_id != actor.player_id and not unit.has_status("诅咒")]
        if actor.current_hp <= 0.5 or not eligible:
            return -1000.0
        return sum(unit.current_hp * 80.0 for unit in eligible) - 60.0 - (35.0 if actor.current_hp <= 0.75 else 0.0)

    def __init__(self) -> None:
        super().__init__("curse", "诅咒", "声明时支付固定0.5生命；目标每个己方回合开始时当前生命减半。", max_uses_per_battle=1, target_mode="enemy")

    def can_use(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.current_hp < 0.5:
            return False, "生命不足以支付诅咒的0.5生命费用。"
        return True, ""

    def prepay_resources(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> None:
        super().prepay_resources(battle, actor, payload)
        actor.take_damage_fraction(0.5)
        battle.log(f"{actor.name} 支付了诅咒的0.5生命费用。")

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_enemy(actor, target)
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            ensure_distance(actor, target, actor.targeting_range())
        target_ctx = battle.validate_target(actor, target, action_name="诅咒", is_skill=True, is_hostile=True)
        if target_ctx.cancelled:
            battle.log(target_ctx.reason)
            return
        target.add_status(CurseStatus())
        battle.log(f"{actor.name} 施加了诅咒。")
        battle.cleanup_dead_units()

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.enemy_units(actor.player_id) if unit.position and actor.position and actor.position.distance_to(unit.position) <= actor.targeting_range()]
        return {"cells": [unit.position.to_dict() for unit in targets if unit.position], "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


class ExperimentSkill(Skill):
    def ai_ally_buff_score(self, context: AISkillScoreContext, target: Unit) -> float:
        actor, battle = context.actor, context.battle
        if target.has_status("实验倒计时") or target.position is None:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished
                   and not bool(getattr(unit, "is_siege_structure", False))]
        reachable = [unit for unit in enemies if context.shared.unit_distance(battle, target, unit)
                     <= target.normal_move_distance() + target.targeting_range() + 4]
        decisive = False
        if len(enemies) == 1 and battle.unit_belongs_to_current_turn(target) and not target.cannot_attack and target.attacks_used < target.attack_actions_per_turn():
            enemy = enemies[0]
            if context.shared.unit_distance(battle, target, enemy) <= target.targeting_range() + 2:
                attack = {"type": "attack", "unit_id": target.unit_id, "target_unit_id": enemy.unit_id}
                ordinary = context.shared.attack_damage_at_power(battle, target, enemy, target.stat("attack"), attack)
                boosted = context.shared.attack_damage_at_power(battle, target, enemy, target.stat("attack") + 2, attack)
                decisive = ordinary < enemy.current_hp <= boosted
        if not reachable or (not target.is_summon and target.current_hp > 0.5 and not decisive):
            return -1000.0
        missing_hp = max(0.0, target.max_health - target.current_hp)
        target_value = context.shared.ally_value(target)
        return 45.0 + missing_hp * 55.0 + min(3, len(reachable)) * 16.0 + (180.0 if decisive else 0.0) - (0.0 if target.is_summon else target_value * 0.25)

    def __init__(self) -> None:
        super().__init__("experiment", "实验", "令一名己方单位全能力 +2，目标自己的 3 轮后死亡。", max_uses_per_battle=1, target_mode="ally")

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_ally(actor, target)
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            ensure_distance(actor, target, actor.targeting_range())
        target.add_status(
            StatModifierStatus(
                "实验",
                attack_delta=2,
                defense_delta=2,
                speed_delta=2,
                range_delta=2,
                mana_delta=2,
                duration=3,
                tick_scope="owner_turn_end",
                description="全能力 +2。",
            )
        )
        target.gain_mana(2)
        target.add_status(ExperimentCountdownStatus(duration=3))
        battle.log(f"{target.name} 接受了实验强化。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.player_units(actor.player_id) if unit.position and actor.position and actor.position.distance_to(unit.position) <= actor.targeting_range()]
        return {"cells": [unit.position.to_dict() for unit in targets if unit.position], "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


class CrystalBallSkill(Skill):
    def ai_self_buff_score(self, context: AISkillScoreContext) -> float:
        battle, actor = context.battle, context.actor
        if actor.has_status("水晶球"):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        return (62.0 if any(context.shared.unit_distance(battle, actor, enemy) > actor.targeting_range()
                            for enemy in enemies) else -8.0)

    def __init__(self) -> None:
        super().__init__("crystal_ball", "水晶球", "接下来 4轮目标范围变为全图。", max_uses_per_battle=1, target_mode="self")

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        actor.add_status(CrystalBallStatus(duration=4))
        battle.log(f"{actor.name} 展开了水晶球。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {"cells": [actor.position.to_dict()] if actor.position else [], "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}


class MedusaSummon(AbstractHero):
    hero_code = "medusa"
    hero_name = "美杜莎"
    role = "召唤物"
    attribute = "暗"
    race = "魔像"
    level = 1
    base_stats = Stats(attack=3, defense=99, speed=2, attack_range=1, mana=0)
    raw_skill_text = "瞬移"
    raw_trait_text = "攻击四次"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [
            DashMoveSkill(
                "medusa_blink",
                "瞬移",
                "瞬移到任意空格。",
                max_distance=99,
                mana_cost=0,
                max_uses_per_turn=1,
                allow_anywhere=True,
                ignore_units=True,
            )
        ]

    def build_traits(self) -> list:
        return [AttackCountTrait(4)]


class MedusaSkill(Skill):
    public_summon_type = MedusaSummon

    def __init__(self) -> None:
        super().__init__("medusa", "美杜莎", "在范围内召唤美杜莎。", max_uses_per_battle=1, target_mode="cell")

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        destination = payload_position(payload)
        if not battle.is_declared_resolution(actor, payload, {"skill"}):
            ensure_distance(actor, destination, actor.targeting_range())
        occupants = battle.units_at(destination)
        if any(not unit.is_stealthed() for unit in occupants):
            raise ActionError("召唤位置已被占用。")
        battle.summon_unit(
            MedusaSummon(actor.player_id),
            destination,
            summoner=actor,
            allow_stealth_overlap=True,
        )

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        if actor.position is None:
            return {"cells": [], "target_unit_ids": [], "secondary_cells": [], "requires_target": True}
        cells = [
            Position(x, y).to_dict()
            for x in range(battle.width)
            for y in range(battle.height)
            if actor.position.distance_to(Position(x, y)) <= actor.targeting_range()
            and not any(not unit.is_stealthed() for unit in battle.units_at(Position(x, y)))
        ]
        return {"cells": cells, "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return []

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        return []


class ParalyzingGloveSkill(Skill):
    def ai_control_bonus(self, context: AISkillScoreContext, targets: list[Unit]) -> float:
        return (sum(context.hostile_value(unit) * 0.6 for unit in targets
                    if unit.player_id != context.actor.player_id) + 45.0)

    def __init__(self) -> None:
        super().__init__(
            "paralyzing_glove",
            "麻痹手套",
            "破魔，以攻4结算伤害，并使目标3轮不能普通移动。",
            max_uses_per_battle=1,
            target_mode="enemy",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        ensure_enemy(actor, target)
        ensure_distance(actor, target, actor.targeting_range())
        target_ctx = battle.validate_target(
            actor,
            target,
            action_name="麻痹手套",
            is_skill=True,
            is_hostile=True,
            ignore_shield=True,
            damage_target=True,
        )
        if target_ctx.cancelled:
            battle.log(target_ctx.reason)
            return
        battle.resolve_damage(
            DamageContext(
                source=actor,
                target=target,
                attack_power=4,
                is_skill=True,
                action_name="麻痹手套",
                ignore_shield=True,
                tags={"skill"},
            )
        )
        target.add_status(
            FlagStatus(
                "麻痹",
                "cannot_normal_move",
                description="无法普通移动。",
                duration=3,
                tick_scope="owner_turn_end",
            )
        )
        battle.log(f"{target.name} 被麻痹手套束缚。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        targets = [unit for unit in battle.enemy_units(actor.player_id) if unit.position and actor.position and actor.position.distance_to(unit.position) <= actor.targeting_range()]
        return {"cells": [unit.position.to_dict() for unit in targets if unit.position], "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [], "requires_target": True}


    def ignores_shield_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return True


class FateKickSkill(Skill):
    is_displacement_skill = True
    def __init__(self) -> None:
        super().__init__("fate_kick", "命运飞踢", "直线冲刺至多 4 格，再判定前方单位；硬币正面则自己消失 1轮，反面则目标消失 1轮。", cooldown_turns=2, target_mode="cell")

    def ai_move_score(self, context: AISkillScoreContext, base_score: float,
                      destination: Position) -> float:
        battle, actor = context.battle, context.actor
        if actor.position is None:
            return base_score
        dx, dy = destination.x - actor.position.x, destination.y - actor.position.y
        if not (dx or dy):
            return base_score
        impact = destination.offset(0 if dx == 0 else (1 if dx > 0 else -1),
                                    0 if dy == 0 else (1 if dy > 0 else -1))
        target = battle.unit_at(impact) if battle.in_bounds(impact) else None
        if target is None or target.player_id == actor.player_id:
            return base_score
        return (base_score + 0.5 * (context.shared.hostile_value(target) - context.shared.ally_value(actor))
                - max(0, actor.attack_actions_per_turn() - actor.attacks_used) * 22.0)

    def can_use(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_move:
            return False, f"{actor.name} 当前无法移动。"
        return True, ""

    def reaction_window_timing(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> str:
        return "after"

    def resolve_dash_effect(self, battle: Battle, actor: HeroUnit, queued_action: QueuedAction) -> None:
        destination = payload_position(queued_action.payload)
        battle.move_unit(
            actor,
            destination,
            via_skill=True,
            straight_only=True,
            ignore_units=True,
            max_distance=4,
            tags={"fate_kick"},
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("单位不在战场上。")
        destination = payload_position(payload)
        direction = straight_direction(actor.position, destination)
        if actor.position.distance_to(destination) > 4:
            raise ActionError("命运飞踢最多位移 4 格。")
        dash_effect = battle.build_skill_effect_action(
            actor=actor,
            display_name="命运飞踢",
            effect_code="fate_kick_dash",
            payload={"x": destination.x, "y": destination.y},
            include_cell_units=False,
            hostile=False,
            effect_resolver=self.resolve_dash_effect,
        )
        battle.resolve_skill_effect(actor, dash_effect)
        impact = destination.offset(*direction)
        if not battle.in_bounds(impact):
            return
        target = battle.unit_at(impact)
        if target is None or target.player_id == actor.player_id:
            return
        if direct_scoring():
            actor._ai_expected_banish_probability = .5
            target._ai_expected_banish_probability = .5
            return
        if battle.roll_chance(0.5, action_name="命运飞踢掷币",
                              beneficiary_player_id=target.player_id):
            battle.banish_unit(actor, 2)
            battle.log(f"{actor.name} 的命运飞踢判定为正面，自身消失 1轮。")
        else:
            battle.log(f"{actor.name} 的命运飞踢判定为反面，{target.name} 将在此效果结算时消失 1轮。")
            battle.present_reaction_window_or_resolve(
                battle.build_skill_effect_action(
                    actor=actor,
                    display_name="命运飞踢",
                    effect_code="banish",
                    payload={
                        "banish_turns": 2,
                        "declared_target_x": impact.x,
                        "declared_target_y": impact.y,
                        "success_log": "{actor} 的命运飞踢判定为反面，{target} 消失 1轮。",
                    },
                    target_units=[target],
                    target_cells=[impact],
                    include_cell_units=False,
                    speed=self.chain_speed,
                    hostile=True,
                )
            )

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        if actor.position is None or actor.cannot_move:
            return {"cells": [], "target_unit_ids": [], "secondary_cells": [], "requires_target": True}
        cells = battle.reachable_positions(actor, max_distance=4, straight_only=True, ignore_units=True)
        return {"cells": [cell.to_dict() for cell in cells], "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        if actor.position is None:
            return []
        destination = payload_position(payload)
        direction = straight_direction(actor.position, destination)
        impact = destination.offset(*direction)
        if not battle.in_bounds(impact):
            return []
        return [impact]


class IntoDarknessSkill(Skill):
    def ai_self_buff_score(self, context: AISkillScoreContext) -> float:
        battle, actor = context.battle, context.actor
        if actor.has_status("遁入黑暗"):
            return -1000.0
        targets = battle.action_snapshot_for(actor).get("attack_targets") or []
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None and not unit.banished]
        return 180.0 if targets and actor.attacks_used < actor.attack_actions_per_turn() else (38.0 if enemies else -8.0)

    def __init__(self) -> None:
        super().__init__(
            "into_darkness",
            "遁入黑暗",
            "持续2轮：进入隐身且无法回复；若以普攻解除隐身，则那次普攻伤害 +1 且破魔。",
            cooldown_turns=4,
            target_mode="self",
        )

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        existing_darkness = actor.get_status("遁入黑暗")
        if existing_darkness is not None:
            actor.remove_status(existing_darkness, battle)
        existing_stealth = actor.get_status("隐身")
        if existing_stealth is not None:
            actor.remove_status(existing_stealth, battle)
        actor.add_status(
            DelayedDarknessStatus(
                duration=2,
                bonus_attack_on_attack=1,
                ignore_shield_on_attack=True,
                attack_buff_name="黑暗突袭",
                attack_buff_description="因遁入黑暗现身时，那次普攻伤害 +1 且破魔。",
            )
        )
        actor.add_status(
            InvincibleUntilActionStatus(
                duration=2,
                tick_scope="owner_turn_start",
            )
        )
        battle.log(f"{actor.name} 遁入了黑暗。")
        battle.enforce_sandstorm_stealth_rules()
        battle.clear_all_stealth_if_all_heroes_stealthed()

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        return {"cells": [actor.position.to_dict()] if actor.position else [], "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}


class GreatFireFuneralField(BattleFieldEffect):
    def __init__(self, owner_unit_id: str, cells: set[tuple[int, int]]) -> None:
        super().__init__("大火葬余烬", "烈焰区域会以攻 5 灼伤停留单位，并灼烧穿行单位。", duration=None)
        self.owner_unit_id = owner_unit_id
        self.cells = set(cells)

    def merge_into_existing(self, battle: Battle, existing_effects: list[BattleFieldEffect]) -> bool:
        new_cells = set(self.cells)
        for effect in existing_effects:
            if isinstance(effect, GreatFireFuneralField):
                new_cells -= effect.cells
        if not new_cells:
            battle.log("大火葬余烬已覆盖该区域，区域效果不叠加。")
            return True
        for effect in existing_effects:
            if isinstance(effect, GreatFireFuneralField) and effect.owner_unit_id == self.owner_unit_id:
                effect.cells.update(new_cells)
                battle.log("大火葬余烬范围扩大；已存在的火区不叠加。")
                return True
        self.cells = new_cells
        return False

    def in_area(self, position: Position) -> bool:
        return (position.x, position.y) in self.cells

    def get_owner_unit(self, battle: Battle) -> HeroUnit | None:
        unit = battle.units.get(self.owner_unit_id)
        if unit is None:
            return None
        return unit  # type: ignore[return-value]

    def blocks_forced_movement(self, battle: Battle, position: Position) -> bool:
        return self.in_area(position)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return [Position(x, y) for x, y in sorted(self.cells)]

    def board_marker(self, battle: Battle) -> str:
        return "火"

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        owner = self.get_owner_unit(battle)
        if owner is None or ctx.unit.unit_id == self.owner_unit_id:
            return
        if any(self.in_area(cell) for step in ctx.path[1:-1] for cell in battle.unit_cells_at(ctx.unit, step)):
            damage = round(ctx.unit.current_hp / 2, 4)
            if damage <= 0:
                return
            battle.log(f"{ctx.unit.name} 穿过了大火葬区域。")
            battle.resolve_damage(
                DamageContext(
                    source=owner,
                    target=ctx.unit,
                    attack_power=0,
                    is_skill=True,
                    from_field_effect=True,
                    action_name="大火葬余烬",
                    raw_damage=damage,
                    ignore_magic_immunity=True,
                    cannot_evade=True,
                    tags={"fire_zone"},
                )
            )

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.get_owner_unit(battle)
        if owner is None:
            return
        for unit in battle.effect_units(battle.all_units(), ignore=owner):
            if unit.position is None or unit.banished:
                continue
            if not battle.unit_belongs_to_current_turn(unit):
                continue
            if any(self.in_area(cell) for cell in battle.unit_cells(unit)):
                battle.resolve_damage(
                    DamageContext(
                        source=owner,
                        target=unit,
                        attack_power=5,
                        is_skill=True,
                        from_field_effect=True,
                        action_name="大火葬余烬",
                        ignore_magic_immunity=True,
                        tags={"fire_zone"},
                    )
                )


class GreatFireFuneralSkill(Skill):
    ai_area_bonus_codes = frozenset({"great_funeral"})

    ai_enemy_impact_requirement = False
    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.shared.great_funeral_score(context)

    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return 5.0

    excludes_caster_from_effect = True

    def __init__(self) -> None:
        super().__init__("great_funeral", "大火葬", "命中自身所在横竖列，以攻 5 结算伤害并留下烈焰区域，使用后攻击 -1。", cooldown_turns=2, target_mode="self")

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> dict[str, Any]:
        return {"great_funeral_cells": [cell.to_dict() for cell in self.get_target_cells_for_payload(battle, actor, {})]}

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("单位不在战场上。")
        declared = payload.get("great_funeral_cells")
        cells = [Position(int(cell["x"]), int(cell["y"])) for cell in declared] if declared is not None else self.get_target_cells_for_payload(battle, actor, {})
        affected = {(cell.x, cell.y) for cell in cells}
        for unit in battle.effect_units(battle.all_units(), ignore=actor):
            if unit.position is None or unit.banished:
                continue
            if any((cell.x, cell.y) in affected for cell in battle.unit_cells(unit)):
                battle.resolve_damage(
                    DamageContext(
                        source=actor,
                        target=unit,
                        attack_power=5,
                        is_skill=True,
                        action_name="大火葬",
                        ignore_magic_immunity=True,
                        tags={"fire", "skill"},
                    )
                )
        actor.base_stats.attack = max(actor.base_stats.attack - 1, 1)
        battle.add_field_effect(GreatFireFuneralField(actor.unit_id, affected))
        battle.log(f"{actor.name} 施放了大火葬，攻击降为 {actor.base_stats.attack}。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        if actor.position is None:
            return {"cells": [], "target_unit_ids": [], "secondary_cells": [], "requires_target": False}
        cells = [Position(x, actor.position.y).to_dict() for x in range(battle.width)]
        cells.extend(Position(actor.position.x, y).to_dict() for y in range(battle.height))
        targets = [unit.unit_id for unit in self.get_target_units_for_payload(battle, actor, {})]
        return {"cells": cells, "target_unit_ids": targets, "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        if actor.position is None:
            return []
        cells = [Position(x, actor.position.y) for x in range(battle.width)]
        cells.extend(Position(actor.position.x, y) for y in range(battle.height))
        return cells

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        if actor.position is None:
            return []
        return [
            unit
            for unit in battle.effect_units(battle.all_units(), ignore=actor)
            if unit.position is not None
            and not unit.banished
            and any(cell.x == actor.position.x or cell.y == actor.position.y for cell in battle.unit_cells(unit))
        ]


class JudgmentFireSkill(Skill):
    ai_area_bonus_codes = frozenset({"judgment_fire"})

    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return 6.0

    def __init__(self) -> None:
        super().__init__("judgment_fire", "审判日之火", "仅在攻击为1时可用；按当前攻守速范及魔力之和豁免所有并列最低者，对其余在场单位以攻6结算并禁疗3轮，无视魔免、不可回避。", max_uses_per_battle=1, target_mode="self")

    def can_use(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if abs(actor.stat("attack") - 1) > 1e-9:
            return False, "只有攻击为 1 时才能使用审判日之火。"
        return True, ""

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        if abs(actor.stat("attack") - 1) > 1e-9:
            raise ActionError("只有攻击为 1 时才能使用审判日之火。")
        declared = payload.get("judgment_fire_cells")
        units = battle.effect_units_at_cells([Position(int(cell["x"]), int(cell["y"])) for cell in declared]) if declared is not None else self.get_target_units_for_payload(battle, actor, payload)
        for unit in units:
            target_ctx = battle.validate_target(
                actor, unit, action_name="审判日之火", is_skill=True, is_hostile=True,
                ignore_magic_immunity=True, cannot_evade=True, ignore_targeting_restrictions=True, damage_target=True,
            )
            if target_ctx.cancelled:
                battle.log(target_ctx.reason)
                continue
            battle.resolve_damage(
                DamageContext(
                    source=actor,
                    target=unit,
                    attack_power=6,
                    is_skill=True,
                    action_name="审判日之火",
                    ignore_magic_immunity=True,
                    cannot_evade=True,
                    tags={"judgment_fire"},
                )
            )
            unit.add_status(
                FlagStatus(
                    "禁疗",
                    "cannot_heal",
                    description="无法回复生命。",
                    duration=3,
                    tick_scope="owner_turn_end",
                )
            )
        battle.log(f"{actor.name} 施放了审判日之火。")

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        affected = self.get_target_units_for_payload(battle, actor, {})
        cells = [cell.to_dict() for unit in affected for cell in battle.unit_cells(unit)]
        targets = [unit.unit_id for unit in affected]
        return {"cells": cells, "target_unit_ids": targets, "secondary_cells": [], "requires_target": False}

    def cannot_evade_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> dict[str, Any]:
        return {"judgment_fire_cells": [cell.to_dict() for cell in self.get_target_cells_for_payload(battle, actor, {})]}

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return dedupe_positions([cell for unit in self.get_target_units_for_payload(battle, actor, payload) for cell in battle.unit_cells(unit)])

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        units = [unit for unit in battle.effect_units(battle.all_units()) if unit.position is not None and not unit.banished]
        if not units:
            return []
        scores = {
            unit.unit_id: unit.stat("attack") + unit.stat("defense") + unit.stat("speed") + unit.stat("attack_range") + unit.current_mana
            for unit in units
        }
        minimum = min(scores.values())
        return [unit for unit in units if scores[unit.unit_id] != minimum]

class Ellie(AbstractHero):
    hero_code = "ellie"
    hero_name = "艾莉"
    role = "法师"
    attribute = "暗"
    race = "人类"
    level = 8
    base_stats = Stats(attack=2, defense=2, speed=1, attack_range=1, mana=5)
    raw_skill_text = "魔墙 吸魔【1魔力牵引（每回合最多使用一次；可以对对方或者己方使用，被击中单位向指定方向移动1-3格，若是对方单位，则其下次行动时不能移动）￥诅咒（将自己的血下降0.5，场上一单位每1轮血*1/2）￥美杜莎（攻3守无限范1，每回合一次瞬移，攻4次）￥实验（己方一单位全能力+2，3轮后死亡） ￥水晶球（4轮内可攻击和技能场上任何单位）"
    raw_trait_text = "使用结束过主动技能单位当回合无法对此单位造成伤害"

    raw_skill_text = "魔墙（被动技能；1魔；可选择多个当前受影响的己方目标；各获得1层临时护盾，只持续到这次连锁结束） 吸魔 【1魔力牵引（每回合最多使用一次；可以对敌方或者己方使用，被击中单位向指定方向移动1-3格，若是敌方单位，则其下次行动时不能移动）￥诅咒（将自己的血下降0.5，场上一单位在每个己方回合开始时血*1/2）￥美杜莎（攻3守无限范1，每回合一次瞬移，攻4次，登场当回合不能行动）￥实验（己方一单位全能力+2，3轮后死亡） ￥水晶球（4轮内可攻击和技能场上任何单位）"
    raw_trait_text = "\u4f7f\u7528\u7ed3\u675f\u8fc7\u4e3b\u52a8\u6280\u80fd\u5355\u4f4d\u5f53\u56de\u5408\u65e0\u6cd5\u5bf9\u6b64\u5355\u4f4d\u9020\u6210\u4f24\u5bb3"

    def build_skills(self) -> list[Skill]:
        return [MagicWallSkill(), DrainManaSkill(), ManaPullSkill(), CurseSkill(), MedusaSkill(), ExperimentSkill(), CrystalBallSkill()]

    def build_traits(self) -> list:
        return [EllieWardTrait()]


class DarkHuman(AbstractHero):
    hero_code = "dark_human"
    hero_name = "E。暗人"
    role = "刺客"
    attribute = "雷"
    race = "人类"
    level = 5
    base_stats = Stats(attack=3, defense=4, speed=4, attack_range=1, mana=4)
    raw_skill_text = "飞跃 保护 回避（被动技能；每回合最多2次；移动2格） 【1.5隐身（仅己方可见；敌方不能直接点人，但点地技能仍可能命中；直到自己下次普攻或使用技能前解除） ￥麻痹手套（破魔；伤4；被击中以后3轮不能移动）命运飞踢（2轮一次；直线移动至多4个以后向移动的方向造成以下效果：被击中的单位投硬币，如果正面，则自己消失1轮；若是反面则被击中单位消失1轮） 遁入黑暗（4轮一次；持续2轮；无法被选中且无法回复，此效果结束后的第一次攻击伤害+1并且破魔）"
    raw_trait_text = "攻击三次；飞行；使用隐身后重置“麻痹手套”;当回合没有移动的武将的主动技能对此单位无效"

    raw_skill_text = "飞跃（1魔；必须直线穿人移动3格） 保护（被动技能；1魔；只保护自己；获得2层临时护盾，只持续到这次连锁结束） 回避（被动技能；每回合最多2次；移动1格） 【1.5隐身（仅己方可见；敌方不能直接点人，但点地技能仍可能命中；直到自己第一次普攻或使用技能后解除） ￥麻痹手套（破魔；伤4；被击中以后3轮不能移动） 命运飞踢（2轮一次；直线移动至多4个以后向移动的方向造成以下效果：被击中的单位投硬币，如果正面，则自己消失1轮；若是反面则被击中单位消失1轮） 遁入黑暗（4轮一次；持续2轮；隐身且无法回复；若以普攻现身，则那次普攻伤害+1并破魔）"
    raw_trait_text = "\u653b\u51fb\u4e09\u6b21\uff1b\u98de\u884c\uff1b\u4f7f\u7528\u9690\u8eab\u540e\u91cd\u7f6e\u201c\u9ebb\u75f9\u624b\u5957\u201d"

    def build_skills(self) -> list[Skill]:
        return [
            DashMoveSkill(
                "fly_leap",
                "飞跃",
                "直线穿人移动恰好 3 格。",
                max_distance=3,
                exact_distance=3,
                mana_cost=1,
                max_uses_per_turn=1,
                straight_only=True,
                ignore_units=True,
            ),
            PassiveProtectionSkill(),
            PassiveEvasionSkill(),
            StealthSkill(),
            ParalyzingGloveSkill(),
            FateKickSkill(),
            IntoDarknessSkill(),
        ]

    def build_traits(self) -> list:
        return [AttackCountTrait(3), FlyingTrait()]


class FireFuneral(AbstractHero):
    hero_code = "fire_funeral"
    hero_name = "火葬者"
    role = "勇者"
    attribute = "火"
    race = "恶魔"
    level = 5
    base_stats = Stats(attack=4, defense=3, speed=2, attack_range=2, mana=4)
    raw_skill_text = "神速（1魔；此回合内下一次普通移动格数+3） 变硬 穿刺（1.5魔；每回合最多2次；逐格选择一段连续直线2格；只要整段里至少有一格紧贴自己就算合法；贴边时按实际存在格子结算） 震开 大火葬（2轮一次；横竖全中，伤5，使用以后攻-1；之后被攻击的区域每个玩家的己方回合结束时都会受到5的伤害；且真正穿过被此技能击中的区域的单位血*1/2；此技能的效果无视魔免；此技能不会对此单位造成伤害） ￥审判日之火（仅在攻击为1时才能使用；给与全场除了能力值最低的单位以外6的伤害；无视魔免；无法回避；3轮不能回血）"
    raw_trait_text = "此单为攻击为1时魔免；可格挡，反击"

    def build_skills(self) -> list[Skill]:
        return [
            ShensuSkill(),
            HardenSkill(),
            PierceSkill(),
            KnockbackSkill(),
            GreatFireFuneralSkill(),
            JudgmentFireSkill(),
        ]

    def build_traits(self) -> list:
        return [MagicImmuneWhenAttackOneTrait(), BlockCounterTrait()]


class EliteSoldier(AbstractHero):
    hero_code = "elite_soldier"
    hero_name = "精兵"
    role = "弓箭"
    attribute = "土"
    race = "人类"
    level = 4
    base_stats = Stats(attack=3, defense=2, speed=2, attack_range=14, mana=3)
    raw_skill_text = "机枪（每回合一次；逐格选择一段连续直线3格；只要整段里至少有一格紧贴自己就算合法；贴边时按实际存在格子结算） 神速（1魔；此回合内下一次普通移动格数+3） 爆头（一回合一次；本回合内失去周围方形普攻特性；本回合内下一次普攻伤害+2并破魔） 【0.5撤步射击（被动技能；向一个方向直线位移两格，之后可以对连锁的对象进行一次普攻；一回合最多使用2次）"
    raw_trait_text = "普攻范围是周围（范*2+1）*（范*2+1）；普攻带有以下破魔效果：1/3几率使被攻击单位下次行动时速-2，最低到1"

    def build_skills(self) -> list[Skill]:
        return [
            MachineGunSkill(),
            ShensuSkill(),
            HeadshotSkill(),
            BackstepShotSkill(),
        ]

    def build_traits(self) -> list:
        return [PrecisionTrainingTrait()]


class Bard(AbstractHero):
    hero_code = "bard"
    hero_name = "吟游诗人"
    role = "贤者"
    attribute = "木"
    race = "人类"
    level = 3
    base_stats = Stats(attack=2, defense=4, speed=2, attack_range=4, mana=5)
    raw_skill_text = "守*2（1魔；每回合一次；己方单位或自己守+1，1轮；同源不叠加） 【1回血（每回合一次；己方单位或自己血+1/4；暗属性或灵体、恶魔改为失去1/4生命） 保护（被动技能；1魔；只保护自己；获得2层护盾，持续到连锁结束） 【2洗礼（仅己方人类；魔免1轮） ￥大圣光（持续至自身第三个己方回合结束，施放回合计入；跟随自己的11*11区域；敌方普通移动结束仍在场内时按攻4结算伤害；己方单位自己的回合结束时若在场内则守+1直到其下次己方回合开始前） 吟唱（每回合一次；点一个范内目标；目标魔力点+2，不回复当前魔）"
    raw_trait_text = "原地回魔 原地回血"

    def build_skills(self) -> list[Skill]:
        return [DefendTwiceSkill(), HealSkill(), PassiveProtectionSkill(), BaptismSkill(), GreatHolyLightSkill(), ChantSkill()]

    def build_traits(self) -> list:
        return [StationaryRecoveryTrait()]
