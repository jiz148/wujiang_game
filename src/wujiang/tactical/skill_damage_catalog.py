"""Shared declaration-time classification for skills with immediate damage."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wujiang.tactical.engine.core import Skill


DAMAGING_SKILL_CODES = {
    "gale_halberd", "black_night_shadow", "shield_charge", "barbarian_axe",
    "barbarian_harass", "barbarian_harass_free", "shield_sweep", "shield_volley",
    "shield_flat_shot", "shield_lob", "ancient_cursed_rust", "ancient_jaw",
    "ancient_arm", "hell_dragon_fire", "hell_orb", "hell_orb_free", "hell_spear",
    "hell_spear_free", "hell_ranged_spear", "hell_ranged_spear_free",
    "paralyzing_glove", "machine_gun", "pierce", "remote_pierce", "chess_synergy_pierce",
    "complete_burn", "blizzard", "great_funeral", "judgment_fire", "rending",
    "wind_sand", "crazy_sand", "dragon_breath", "rock_cannon",
    "remote_dragon_breath", "water_wave_cannon", "apocalypse", "missile", "laser",
    "magnetic_wave", "dragon_slash", "whirlwind_attack", "lao_wave_bullet",
    "lao_mage_hand", "demon_blade", "nuclear_mutation", "gravity_field",
    "migratory_bird_mark", "deadly_bow", "large_pierce_plus", "large_pierce", "contract_whirlwind",
    "hundred_bird_burial", "remi_chaos", "black_cat_paw",
    "nian_large_dragon_breath", "nian_roar", "kaiser_fist", "fuma_shuriken",
    "fantasy_move", "undead_boy_devour", "illumination_light", "hell_slash",
    "vitality_blast", "sun_slash", "thor_heavy_hammer", "thor_rage_impact",
    "thor_destroy_lightning", "beetle_spear", "electronic_laser", "solar_flame",
    "solar_judgment", "iron_chain_path", "gladiator_claw", "gladiator_gale",
    "battle_hurricane", "earth_shatter", "bird_dash", "bird_dash_free",
    "tianyuan_breakthrough", "great_crow_flock", "frey_quick_flash",
    "frey_god_stab", "frey_lion_spear",
}


def skill_declares_damage(skill: Skill) -> bool:
    """Prefer the skill object's own declaration, then legacy catalog data."""
    owned = skill.directly_damages_on_use()
    if owned is not None:
        return owned
    return bool(getattr(skill, "ai_heuristic_damage", False)
                or float(getattr(skill, "ai_heuristic_attack_scale", 0) or 0) > 0
                or skill.code in DAMAGING_SKILL_CODES)
