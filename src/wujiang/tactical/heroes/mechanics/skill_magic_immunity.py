"""Reusable owner capability for skills that bypass magic immunity."""

from wujiang.tactical.engine.core import Trait


class AllSkillsIgnoreMagicImmunityTrait(Trait):
    all_skills_ignore_magic_immunity = True

    def __init__(self, name: str = "技能无视魔免") -> None:
        super().__init__(name, "此单位的所有技能无视魔免。")
