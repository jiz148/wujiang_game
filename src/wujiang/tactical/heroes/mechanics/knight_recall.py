"""A knight's ordinary mount returns at the rider's own anchor."""

from __future__ import annotations

from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import Battle, Skill, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.knight_mount import owned_mount


class KnightRecallSkill(Skill):
    """Share the placement rules for self-anchored mounts, including multi-cell bodies."""

    @property
    def public_summon_type(self):
        return self.mount_type

    mount_type: type[Unit]
    cooldown_name: str
    ai_enemy_impact_requirement = False

    def owns_living_mount(self, battle: Battle, actor: Unit) -> bool:
        return owned_mount(battle, actor, self.mount_type.hero_code) is not None

    def recall_cooldown_active(self, actor: Unit) -> bool:
        return actor.has_status(self.cooldown_name)

    def make_mount(self, actor: Unit) -> Unit:
        mount = self.mount_type(actor.player_id)
        mount.is_mount = True
        mount.summoner_id = mount.mount_owner_id = actor.unit_id
        return mount

    def _plan_recall(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any] | None) -> tuple[Unit | None, str]:
        if self.owns_living_mount(battle, actor):
            return None, f"自己的{self.name}仍在场。"
        if self.recall_cooldown_active(actor):
            return None, f"{self.name}被破坏后须隔一个完整本人回合才能重召。"
        if not battle.unit_has_board_presence(actor):
            return None, "骑士不在场。"
        if battle.mounted_unit_for(actor) is not None:
            return None, "当前已乘骑其他坐骑。"
        if payload and (payload.get("x") not in (None, actor.position.x)
                        or payload.get("y") not in (None, actor.position.y)):
            return None, f"{self.name}只能在骑士脚下重召。"
        mount = self.make_mount(actor)
        allowed, reason = battle.unit_entry_allowed(mount)
        if not allowed:
            return None, reason
        if not battle.can_place_unit(mount, actor.position, mover=mount, summoning=True):
            return None, f"当前位置无法放置完整的{self.name}。"
        return mount, ""

    def resummon_block_reason(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> str:
        with isolated_ids():
            return self._plan_recall(battle, actor, payload)[1]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return False, reason
        reason = self.resummon_block_reason(battle, actor, payload)
        return not reason, reason

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        with isolated_ids():
            mount, _ = self._plan_recall(battle, actor, None)
            cells = battle.unit_cells_at(mount, actor.position) if mount is not None else []
        return {"cells": positions_to_dict(cells), "target_unit_ids": [actor.unit_id] if cells else [],
                "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        # Recheck the current board without repeating the declaration's cost and use checks.
        mount, reason = self._plan_recall(battle, actor, payload)
        if mount is None:
            battle.log_public_event(f"{actor.name} 重召失败，{reason}", source=actor)
            return
        battle.summon_unit(mount, actor.position, summoner=actor)
        battle.set_mounted_state(actor, mount)
        battle.log_public_event(f"{actor.name} 重召并乘骑{mount.name}。", source=actor, target=mount)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)
