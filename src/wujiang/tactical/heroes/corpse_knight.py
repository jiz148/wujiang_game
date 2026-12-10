"""R102 恶灵骑士: corpse soldiers, a persistent card, and shared-mana copies."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import DrainManaSkill, payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import link_clone_health
from wujiang.tactical.heroes.mechanics.status_replacement import replace_status_by_name


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _root(battle: Battle, actor: Unit) -> Unit:
    return battle.units.get(str(getattr(actor, "_shared_mana_source_id", actor.unit_id))) or actor


class ZombieHorseRideTrait(Trait):
    def __init__(self) -> None:
        super().__init__("僵尸马可乘骑", "己方单格单位可乘骑僵尸马。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and _present(mount) and _present(rider)
                and mount.player_id == rider.player_id
                and len(battle.unit_cells(rider)) == 1 and battle.rider_for(mount) in (None, rider))


class ZombieHorse(AbstractHero):
    hero_code = "corpse_zombie_horse"
    hero_name = "僵尸马"
    role = "坐骑"
    attribute = "暗"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=1, defense=5, speed=3, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可乘骑"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [ZombieHorseRideTrait()]


class ZombieHorseSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("zombie_horse", "僵尸马", "本体开场已乘骑僵尸马。使用时召唤并乘骑1×2、攻1守5速3范1魔0的僵尸马。",
                         target_mode="self")

    @staticmethod
    def probe(actor: Unit) -> ZombieHorse:
        horse = ZombieHorse(actor.player_id)
        horse.summoner_id = actor.unit_id
        horse.mount_owner_id = actor.unit_id
        return horse

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if battle.mounted_unit_for(actor) is not None:
            return False, "已经处于乘骑中。"
        if any(_present(unit) and unit.hero_code == ZombieHorse.hero_code
               and unit.summoner_id == actor.unit_id for unit in battle.all_units()):
            return False, "自己的僵尸马仍在场。"
        if actor.position is None or not battle.can_place_unit(self.probe(actor), actor.position):
            return False, "当前位置不能召唤僵尸马。"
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
        return 180.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("僵尸马召唤位置已经失效。")
        horse = self.probe(actor)
        battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)


class ZombieHorseStart(Trait):
    def __init__(self) -> None:
        super().__init__("骑士开场坐骑", "出场时已有自己的1×2僵尸马，并已乘骑。")

    def on_enter_battle(self, battle: Battle) -> None:
        rider = self.owner
        if rider is None or rider.position is None or rider.is_summon or rider.is_clone:
            return
        if any(unit.hero_code == ZombieHorse.hero_code and unit.summoner_id == rider.unit_id
               and unit.alive for unit in battle.all_units()):
            return
        horse = ZombieHorseSkill.probe(rider)
        if not battle.can_place_unit(horse, rider.position):
            return
        horse.can_act_on_entry_turn = True
        horse.turn_ready = True
        battle.add_unit(horse, rider.position)
        battle.set_mounted_state(rider, horse)


class LargeDrainManaSkill(DrainManaSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "large_drain_mana"
        self.name = "吸魔（大）"
        self.description = "普通吸魔的范围+1；其余费用、次数与吸魔量不变。"

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return actor.targeting_range() + 1


class RottenSlow(StatusEffect):
    def __init__(self) -> None:
        super().__init__("腐烂气味减速", "下个本人轮结束前速-1，可降到0。",
                         duration=1, tick_scope="owner_turn_end")
        self.previous_minimum: float | None = None

    def bind(self, owner: Unit) -> RottenSlow:
        super().bind(owner)
        self.previous_minimum = owner.stat_minimums.get("speed", 1.0)
        owner.stat_minimums["speed"] = min(self.previous_minimum, 0.0)
        return self

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value - 1 if stat_name == "speed" else value

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None and self.previous_minimum is not None:
            self.owner.stat_minimums["speed"] = self.previous_minimum


class RottenSmellSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("rotten_smell", "腐烂气味",
                         "范3、破魔、无伤；被影响的敌军下个本人轮速-1，可降至0。",
                         target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 3

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, 3)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范3内没有可被腐烂气味影响的敌军。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "请选择范3内的敌军。"
        return True, ""

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for unit in targets for cell in battle.unit_cells(unit)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": unit.unit_id}
                for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return (32.0 + 6.0 * target.stat("speed")
                if target in self.targets(battle, actor) and not target.magic_immunity
                else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            battle.log_public_event("腐烂气味目标已不在范内。", source=actor)
            return
        result = battle.validate_target(actor, target, action_name=self.name,
                                        is_skill=True, is_hostile=True,
                                        ignore_shield=True, damage_target=False)
        if result.cancelled:
            return
        duration = 2 if battle.unit_belongs_to_current_turn(target) else 1
        slow = RottenSlow()
        slow.duration = duration
        replace_status_by_name(battle, target, slow)
        battle.record_skill_effect(target)


class CorpseSoldierStrike(Trait):
    def __init__(self) -> None:
        super().__init__("腐尸兵破魔", "普攻破魔；击毁后在原格续生。")

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True} if actor is self.owner else {}

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and not ctx.is_skill:
            ctx.ignore_shield = True

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if (not _present(owner) or source_unit_id != owner.unit_id
                or destroyed_unit is owner or destroyed_unit.last_position is None):
            return
        summoner = battle.units.get(str(getattr(owner, "corpse_owner_id", "")))
        if not _present(summoner):
            return
        soldier = CorpseSoldier(owner.player_id, summoner.unit_id)
        cell = destroyed_unit.last_position
        if battle.can_place_unit(soldier, cell):
            battle.summon_unit(soldier, cell, summoner=summoner)
            battle.log_public_event(f"{owner.name} 击毁 {destroyed_unit.name} 后在原格续生腐尸兵。",
                                    source=owner, target=destroyed_unit)


class CorpseSoldier(AbstractHero):
    hero_code = "corpse_soldier"
    hero_name = "腐尸兵"
    role = "兵"
    attribute = "暗"
    race = "亡灵"
    level = 1
    base_stats = Stats(attack=5, defense=1, speed=2, attack_range=1, mana=0)
    raw_skill_text = "腐烂气味"
    raw_trait_text = "普攻破魔；击毁单位后原格续生"

    def __init__(self, player_id: int, owner_id: str) -> None:
        self.corpse_owner_id = owner_id
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [RottenSmellSkill()]

    def build_traits(self) -> list[Trait]:
        return [CorpseSoldierStrike()]


class CorpseSoldierSkill(Skill):
    """Place a soldier only on the archived origin of a genuinely destroyed body."""

    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("corpse_soldier", "腐尸兵",
                         "选择范内已毁单位留下的空格，召唤攻5守1速2范1的腐尸兵。",
                         target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = CorpseSoldier(actor.player_id, actor.unit_id)
        cells = {unit.last_position for unit in battle.destroyed_units
                 if not unit.alive and unit.last_position is not None}
        return sorted((cell for cell in cells
                       if battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                       and battle.can_place_unit(probe, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "尚无空着的真实毁灭原格。"
        if payload and payload.get("x") is not None and payload_position(payload) not in cells:
            return False, "请选择真实毁灭单位留下的空格。"
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        if payload_position(payload) not in self.destinations(battle, actor):
            raise ActionError("目标格不是可用的毁灭原格。")
        return {}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            return -1000.0
        nearest = min((cell.distance_to(enemy_cell)
                       for enemy in battle.enemy_units(actor.player_id) if _present(enemy)
                       for enemy_cell in battle.unit_cells(enemy)), default=8)
        return 45.0 + max(0.0, 6.0 - nearest) * 6.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event("腐尸兵的毁灭原格已被占用。", source=actor)
            return
        soldier = CorpseSoldier(actor.player_id, actor.unit_id)
        battle.summon_unit(soldier, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 从毁灭原格召出腐尸兵。", source=actor, target=soldier)


class CorpseKnightCopy(AbstractHero):
    """A complete acting copy whose current mana is always the original's."""

    hero_code = "corpse_knight_copy"
    sync_health_with_source = True
    hero_name = "恶灵骑士"
    base_stats = Stats(attack=3, defense=3, speed=2, attack_range=2, mana=4)

    def __init__(self, player_id: int, source: Unit, root: Unit) -> None:
        self.hero_name = source.name
        self.hero_title = source.title
        self.role = source.role
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.base_stats = Stats(
            attack=source.base_stats.attack, defense=source.base_stats.defense,
            speed=source.base_stats.speed, attack_range=source.base_stats.attack_range,
            mana=source.base_stats.mana,
        )
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.max_health = source.max_health
        self.raw_skill_text = source.raw_skill_text
        self.raw_trait_text = source.raw_trait_text
        self._copied_skills = root.build_skills()
        self._copied_traits = root.build_traits()
        self._shared_mana_source_id = root.unit_id
        super().__init__(player_id, is_summon=True)
        self.current_hp = source.current_hp
        self.current_mana = root.current_mana
        self.mana_points = root.mana_points
        self.allow_unbounded_mana = root.allow_unbounded_mana

    def build_skills(self) -> list[Skill]:
        return self._copied_skills

    def build_traits(self) -> list[Trait]:
        return self._copied_traits

    @property
    def current_mana(self) -> float:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = (battle.units.get(self._shared_mana_source_id)
                if battle is not None and hasattr(self, "_shared_mana_source_id") else None)
        return root.current_mana if root is not None else self.__dict__.get("_own_mana", 0.0)

    @current_mana.setter
    def current_mana(self, value: float) -> None:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = (battle.units.get(self._shared_mana_source_id)
                if battle is not None and hasattr(self, "_shared_mana_source_id") else None)
        if root is not None:
            root.current_mana = value
        else:
            self.__dict__["_own_mana"] = value


class RottenFeastSkill(Skill):
    """Consume one's own soldier, then place a full same-unit copy in its cell."""

    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("rotten_feast", "腐烂之宴",
                         "费2.5魔；破坏自己召唤的腐尸兵，在原格复制一名共用魔力的此单位。",
                         mana_cost=2.5, target_mode="unit")

    def materials(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if _present(unit) and unit.hero_code == CorpseSoldier.hero_code
                and unit.summoner_id == actor.unit_id]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        materials = self.materials(battle, actor)
        if not materials:
            return False, "没有此单位召唤的腐尸兵可作祭品。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in materials}:
            return False, "只能选择此单位召唤的腐尸兵。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        materials = self.materials(battle, actor)
        return {"cells": positions_to_dict(cell for unit in materials for cell in battle.unit_cells(unit)),
                "target_unit_ids": [unit.unit_id for unit in materials],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.materials(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        material = battle.units.get(str(payload.get("target_unit_id") or ""))
        if material not in self.materials(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(material, enemy) for enemy in enemies), default=8)
        return 43.0 + max(0.0, 5.0 - nearest) * 7.0 + (12.0 if material.current_hp < 0.5 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        material = battle.units.get(str(payload.get("target_unit_id") or ""))
        if material not in self.materials(battle, actor) or material.position is None:
            battle.log_public_event("腐烂之宴的腐尸兵已经离场。", source=actor)
            return
        cell = material.position
        material.alive = False
        battle.cleanup_dead_units()
        root = _root(battle, actor)
        if not _present(actor) or not _present(root):
            return
        clone = CorpseKnightCopy(actor.player_id, actor, root)
        if battle.can_place_unit(clone, cell):
            battle.summon_unit(clone, cell, summoner=root)
            link_clone_health(battle, actor, clone)
            battle.log_public_event(f"{actor.name} 献祭腐尸兵，复制出恶灵骑士。", source=actor, target=clone)


class CorpseCardEffect(BattleFieldEffect):
    def __init__(self, source_unit_id: str, player_id: int, cell: Position) -> None:
        self.source_unit_id = source_unit_id
        self.player_id = player_id
        self.cell = cell
        super().__init__("腐尸牌", "每个敌方单位回合结束时，若此格为空则召唤一名腐尸兵。")

    def affected_cells(self, battle: Battle) -> list[Position]:
        return [self.cell]

    def board_marker(self, battle: Battle) -> str:
        return "尸"

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_unit_id)
        if not _present(source):
            battle.remove_field_effect(self)
            return
        if ended_player_id == self.player_id:
            return
        soldier = CorpseSoldier(self.player_id, source.unit_id)
        if battle.can_place_unit(soldier, self.cell):
            battle.summon_unit(soldier, self.cell, summoner=source)
            battle.log_public_event("腐尸牌在空格召出腐尸兵。", source=source, target=soldier)


class CorpseCardSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("corpse_card", "腐尸牌",
                         "本场一次；在范内空格放置腐尸牌，每个敌方单位回合结束时在空格召唤腐尸兵。",
                         max_uses_per_battle=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = CorpseSoldier(actor.player_id, actor.unit_id)
        return [cell for cell in battle.cells_within_distance(actor, actor.targeting_range())
                if battle.can_place_unit(probe, cell)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.destinations(battle, actor):
            return False, "范内没有可放置腐尸牌的空格。"
        if payload and payload.get("x") is not None and payload_position(payload) not in self.destinations(battle, actor):
            return False, "腐尸牌必须放在范内空格。"
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        if payload_position(payload) not in self.destinations(battle, actor):
            raise ActionError("腐尸牌目标格不可用。")
        return {}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.destinations(battle, actor),
                        key=lambda cell: self._cell_score(battle, actor, cell), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in ranked[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _cell_score(battle: Battle, actor: Unit, cell: Position) -> float:
        nearest = min((cell.distance_to(enemy_cell)
                       for enemy in battle.enemy_units(actor.player_id) if _present(enemy)
                       for enemy_cell in battle.unit_cells(enemy)), default=9)
        bonus = 18.0 if nearest in (2, 3) else 9.0 if nearest == 1 else 0.0
        return 53.0 + bonus - 0.5 * nearest - 0.1 * battle.unit_distance_to_cell(actor, cell)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cell = payload_position(payload)
        return (self._cell_score(battle, actor, cell)
                if cell in self.destinations(battle, actor) else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event("腐尸牌落格已经失效。", source=actor)
            return
        battle.add_field_effect(CorpseCardEffect(actor.unit_id, actor.player_id, cell), source=actor)
        battle.log_public_event(f"{actor.name} 在 ({cell.x},{cell.y}) 放置腐尸牌。", source=actor)
