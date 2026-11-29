"""Source-confirmed spell traits for S先生; active control rules remain pending."""

from wujiang.tactical.engine.core import Battle, QueuedAction, Unit
from wujiang.tactical.heroes.mechanics.skill_magic_immunity import AllSkillsIgnoreMagicImmunityTrait


class MrSSpellTrait(AllSkillsIgnoreMagicImmunityTrait):
    def __init__(self) -> None:
        super().__init__("S先生技能特性")
        self.description = "此单位所有技能无视魔免；敌方不能对这些技能连锁。"

    def blocks_target_reaction(self, battle: Battle, reactor: Unit,
                               queued_action: QueuedAction) -> bool:
        owner = self.owner
        return bool(owner is not None and queued_action.actor_id == owner.unit_id
                    and reactor.player_id != owner.player_id
                    and queued_action.action_type in {"skill", "skill_effect", "reaction_skill"})
