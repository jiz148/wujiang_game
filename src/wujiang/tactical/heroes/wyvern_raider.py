from __future__ import annotations

from typing import Any, Mapping

from wujiang.tactical.engine.core import Battle, Skill, Stats, Trait
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.hero_kit import HeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.knight_mount import start_mounted, start_mount_cooldown
from wujiang.tactical.heroes.mechanics.knight_recall import KnightRecallSkill
from wujiang.tactical.heroes.mechanics.li import SplitMovementTrait
from wujiang.tactical.heroes.mechanics.night_sky_party import NightSkyPartyAttackPolicy, NightSkyPartySkill
from wujiang.tactical.heroes.mechanics.oil_splash import OilSplashSkill
from wujiang.tactical.heroes.mechanics.soul_wraith import AttackManaDrainTrait


class WyvernRideableTrait(Trait):
    def __init__(self) -> None:
        super().__init__("可乘骑", "骑乘时由翼龙承受伤害与技能效果，骑手可替其连锁。")

    def on_owner_removed(self, battle: Battle) -> None:
        start_mount_cooldown(battle, self.owner, WyvernSkill.cooldown_name)


class WyvernMount(AbstractHero):
    hero_code = "raider_wyvern"
    hero_name = "翼龙"
    role = "坐骑"
    attribute = "风"
    race = "兽"
    level = 1
    base_stats = Stats(attack=1, defense=4, speed=7, attack_range=1, mana=0)
    footprint_width = 1
    footprint_height = 2
    raw_skill_text = ""
    raw_trait_text = "飞行；没有移动次数限制；可乘骑"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [FlyingTrait(), SplitMovementTrait(), WyvernRideableTrait()]


class WyvernMountedStartTrait(Trait):
    def __init__(self) -> None:
        super().__init__("翼龙开局乘骑", "开局已召出并乘骑第一只翼龙。")

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None:
            start_mounted(battle, self.owner, WyvernMount(self.owner.player_id))


class WyvernSkill(KnightRecallSkill):
    mount_type = WyvernMount
    cooldown_name = "翼龙重召冷却"

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.shared.wyvern_resummon_score(context)

    def __init__(self) -> None:
        super().__init__("wyvern", "翼龙", "重召并骑上自己的翼龙；真毁后隔一本人轮才可重召。", target_mode="self")


class WyvernRaiderKit(HeroKit):
    """Own R323's source skills, rider traits, and mount entry footprint."""

    code = "excel_r323"
    ai_policy = NightSkyPartyAttackPolicy()

    def special_skill(self, fragment: Mapping[str, Any]) -> Skill | None:
        name = fragment.get("name")
        if name == "翼龙":
            return WyvernSkill()
        if name == "泼油":
            return OilSplashSkill()
        if name == "夜空派对":
            return NightSkyPartySkill()
        return None

    def special_trait(self, fragment: Mapping[str, Any]) -> Trait | None:
        return AttackManaDrainTrait() if fragment.get("fragment") == "普攻吸魔" else None

    def extra_traits(self) -> list[Trait]:
        return [WyvernMountedStartTrait()]

    def unit_attributes(self) -> dict[str, Any]:
        return {"entry_footprint_width": 1, "entry_footprint_height": 2}


WYVERN_RAIDER_KIT = register_hero_kit(WyvernRaiderKit())
