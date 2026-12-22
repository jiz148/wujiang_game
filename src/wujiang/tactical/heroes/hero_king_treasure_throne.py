"""R097's paid straight treasure ray and later mount summon."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    line_patterns, match_payload_pattern, pattern_selection_preview,
    positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.h1_line_damage import H1LineDamageSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


class HeroKingTreasureSkill(H1LineDamageSkill):
    """Spend one mana per cell and strike every unit on that straight ray."""

    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("hero_king_treasure", "无尽之宝",
                         "费N魔；选一个方向，身前连续直线N格逐受体造成按当前攻计算的破魔技能伤，N为1～7。",
                         length=7)

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        patterns = []
        for length in range(1, 8):
            patterns.extend(line_patterns(battle, actor.position, ALL_DIRECTIONS,
                                          length, min_length=length))
        return patterns

    def affordable_patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in self.patterns(battle, actor)
                if len(cells) <= actor.current_mana]

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        if payload and payload.get("cells"):
            return float(len(payload["cells"]))
        return 1.0

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload:
            try:
                match_payload_pattern(payload, self.patterns(battle, actor))
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择身前连续直线一至七格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.affordable_patterns(battle, actor)
        preview = pattern_selection_preview(patterns)
        preview.update({"target_unit_ids": [], "secondary_cells": [],
                        "requires_target": True})
        return preview

    def resolve_hit(self, battle: Battle, actor: Unit, target: Unit,
                    cells: list[Position]) -> DamageContext:
        return battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"),
            is_skill=True, action_name=self.name, ignore_shield=True,
            area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
            tags={"skill", "attack", "piercing", self.code},
        ))

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        by_recipients = {}
        for cells in self.affordable_patterns(battle, actor):
            enemies = tuple(sorted(unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                   if unit.player_id != actor.player_id and unit.alive
                                   and battle.unit_can_be_selected(unit, actor=actor)[0]))
            if enemies:
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "cells": positions_to_dict(cells)}
                key = (enemies, len(cells))
                by_recipients.setdefault(key, payload)
        if not by_recipients and self.affordable_patterns(battle, actor):
            cells = self.affordable_patterns(battle, actor)[0]
            by_recipients[((), len(cells))] = {
                "type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                "cells": positions_to_dict(cells)}
        return sorted(by_recipients.values(),
                      key=lambda payload: self.ai_payload_value(battle, actor, payload),
                      reverse=True)[:18]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if len(cells) > actor.current_mana:
            return -1000.0
        value = 0.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity:
                continue
            if target.player_id != actor.player_id and not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"),
                                                         target.stat("defense"))
            impact = min(target.current_hp, damage) * 100.0
            value += impact if target.player_id != actor.player_id else -impact * 1.3
        return value - len(cells) * 8.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class HeroKingThroneRideable(Trait):
    def __init__(self) -> None:
        super().__init__("王之座可乘骑", "己方一格单位可由普通重合移动乘骑。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and mount.alive and rider.alive
                and mount.player_id == rider.player_id
                and len(battle.unit_cells(rider)) == 1
                and battle.rider_for(mount) in (None, rider))


class HeroKingThrone(AbstractHero):
    hero_code = "hero_king_throne_summon"
    hero_name = "王之座"
    role = "坐骑"
    attribute = "光"
    race = "神器"
    level = 9
    base_stats = Stats(attack=4, defense=5, speed=7, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "可乘骑；占竖直双格；飞行"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.has_flying = True
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [HeroKingThroneRideable()]


class HeroKingThroneSkill(Skill):
    public_summon_type = HeroKingThrone
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hero_king_throne", "王之座",
                         "本场一次；在当前范内选合法竖直双格召唤可乘骑的飞行王座（攻4守5速7范1）。",
                         max_uses_per_battle=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = HeroKingThrone(actor.player_id)
        return [Position(x, y) for x in range(battle.width)
                for y in range(battle.height)
                if (all(battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                        for cell in battle.unit_cells_at(probe, Position(x, y)))
                    and battle.can_place_unit(probe, Position(x, y)))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "当前范内没有可容纳竖直双格王座的落格。"
        if payload and payload.get("x") is not None:
            if Position(int(payload["x"]), int(payload["y"])) not in cells:
                return False, "请选择当前范内的合法王座落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": context.actor.unit_id,
                 "skill_code": self.code, "x": cell.x, "y": cell.y}
                for cell in self.destinations(context.battle, context.actor)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "x": cell.x, "y": cell.y}
                for cell in self.destinations(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        distance = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies),
                       default=7)
        return 66.0 - min(distance, 7) * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        destination = Position(int(payload["x"]), int(payload["y"]))
        throne = HeroKingThrone(actor.player_id)
        throne.mount_owner_id = actor.unit_id
        if destination not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的王之座落格已经失效。", source=actor)
            return
        battle.summon_unit(throne, destination, summoner=actor)
        battle.log_public_event(f"{actor.name} 在 ({destination.x},{destination.y}) 召唤王之座。",
                                source=actor, target=throne)
