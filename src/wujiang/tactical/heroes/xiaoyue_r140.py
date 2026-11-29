"""R140 source-confirmed attack shape, stealth ban and chain punishment."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, QueuedAction, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.mechanics.square_basic_attack import SquareAreaBasicAttackTrait


class XiaoyueSquareAttackTrait(SquareAreaBasicAttackTrait):
    def __init__(self) -> None:
        super().__init__("小月")


class XiaoyueNoStealthTrait(Trait):
    def __init__(self) -> None:
        super().__init__("不能隐身", "不能获得隐身状态，也不能主动使用隐身技能。")

    def accepts_status(self, status: StatusEffect) -> bool:
        return status.name != "隐身"

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and (skill.code == "stealth" or skill.name == "隐身"):
            return True, "小月不能隐身。"
        return False, ""


class XiaoyueChainSkillSeal(StatusEffect):
    """The reactor retains the used action; only later uses are blocked."""

    def __init__(self, skill_code: str, skill_name: str) -> None:
        super().__init__("小月连锁封技", f"{skill_name}在接下来2个本人回合内不能再使用。",
                         duration=2, tick_scope="owner_turn_end")
        self.skill_code = skill_code

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.code == self.skill_code:
            return True, "刚才用于连锁小月普攻的技能被封锁。"
        return False, ""

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["skill_code"] = self.skill_code
        return data


class XiaoyueChainPunishmentTrait(Trait):
    def __init__(self) -> None:
        super().__init__("连锁封技", "本体普通攻击被敌方技能连锁后，那个技能2轮内不能再使用。")

    def on_action_chained(self, battle: Battle, declared_action: QueuedAction,
                          reaction: QueuedAction) -> None:
        owner = self.owner
        if (owner is None or declared_action.actor_id != owner.unit_id
                or declared_action.action_type != "attack"
                or reaction.action_type != "reaction_skill"):
            return
        reactor = battle.units.get(reaction.actor_id)
        if reactor is None or reactor.player_id == owner.player_id:
            return
        code = str(reaction.payload.get("action_code") or reaction.payload.get("skill_code") or "")
        used = reactor.skill_map().get(code)
        if used is None:
            return
        for status in reactor.statuses:
            if isinstance(status, XiaoyueChainSkillSeal) and status.skill_code == code:
                status.duration = 2
                break
        else:
            reactor.add_status(XiaoyueChainSkillSeal(code, used.name), source=owner)
        battle.log_public_event(f"{reactor.name} 连锁小月普攻后，【{used.name}】接下来2本人轮不能再使用。",
                                source=owner, target=reactor)
