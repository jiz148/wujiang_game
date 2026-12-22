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


# Legacy skills with direct damage that have their own AI scorers. Do not
# route them through the generic AI attack scoring table above.
DECLARED_DAMAGE_EFFECTS = frozenset({
    "revenge_seed", "eagle_yasha", "friendship_strike", "love_strike", "bond_strike",
    "moon_missile_needle", "searing_arrow", "true_blade_air_slash", "red_spear",
    "cursed_gold_spear", "moon_arcana", "kamp_chain_lightning", "hell_poison_sting",
    "seahorse_spear", "crimson_true_eye", "skeleton_evil_sword", "mermaid_fork",
    "python_big_fang", "meteor_swallow", "agad_drop", "temple_grapple",
    "shadow_fire_whip", "silver_bullet",
    "erasure", "sanctuary_judgment", "shark_pulse", "saint_arrow", "medical_assassination",
    "ice_wind", "sacrifice_sword", "breath_cannon", "shockwave", "hundred_fists",
    "kanzaki_flash", "abyss_black_hole", "passion_impact", "moon_pulse", "heaven_punishment",
    "snow_avalanche", "magnetic_storm", "yokai_stab", "interference", "blizzard_r096",
    "black_ritual", "vanguard_spin", "quake_energy_blade", "hell_silver_spear",
    "hell_silver_spear_free", "tenmon_space_fist", "contract_blood_array", "ritual_airflow",
    "ritual_eight", "ritual_dragons", "fuma_pursuit", "steel_fist", "justice_descends",
    "large_dragon_breath", "large_machine_gun", "jupiter", "spirit_axe",
    "yinglong_scale_noise", "ice_wall_summon", "dimension_burst", "oppressed_catapult",
    "oppressed_redemption", "blaze_breath", "white_miracle", "fatal_horn_drill", "silver_gale",
    "kamp_lightning_blast", "strong_drill", "dark_claw", "satellite_cannon", "crimson_dragon_fire",
    "crimson_red_finger", "super_large_pierce", "mountain_collapse_slash", "mountain_axe",
    "hell_warlord_orb", "hell_warlord_orb_free", "skeleton_explosion", "skeleton_soul_explosion",
    "skeleton_bone_punch", "naga_water_wave", "poseidon_wave", "crocodile_sweep",
    "crocodile_hook_prey", "inferno_fire", "gorgeous_dance", "dragon_spear",
    "ninja_explosive_shuriken", "remote_dragon_breath_large", "astrasa_divine_blast",
    "yubert_sighing_wall", "nightmare_howl", "earth_fissure", "wrath_slash", "explosion",
    "knock_gate", "hero_king_treasure", "hill_rockfall", "star_meteor", "electric_wind",
    "black_gale", "kamui_yasha", "kamui_claw",
    "famal_antler", "arrow_rain", "hope_victory_sword", "dragon_strike", "ancient_magnitude",
    "flame_flying_fist", "flame_flyover", "abyss_trojan", "amethyst_tidal_fist",
    "koala_mountain_crush", "shadow_interference", "spirit_resonance", "spirit_void_path",
})


# These effects choose actual damage recipients separately from the parent
# skill's landing, movement path, or other non-damaging stages.
DAMAGE_SEGMENTS = frozenset({
    "area_damage", "amethyst_tidal_damage", "spirit_ember_burst", "demon_pounce_impact",
    "wind_riding_crossing", "dragon_strike_burst", "famal_antler_hit", "flame_flyover_hit",
    "ancient_magnitude", "heavy_charge_impact", "hope_victory_sword", "koala_mountain_crush",
    "shadow_interference_line", "zero_ton_charge_contact", "electronic_storm_crossing",
    "chaos_breath_damage", "spirit_resonance_hit", "spirit_void_path_hit", "moon_arcana_segment",
})


def skill_declares_damage(skill: Skill) -> bool:
    """Prefer the skill object's own declaration, then legacy catalog data."""
    owned = skill.directly_damages_on_use()
    if owned is not None:
        return owned
    return bool(getattr(skill, "ai_heuristic_damage", False)
                or float(getattr(skill, "ai_heuristic_attack_scale", 0) or 0) > 0
                or skill.code in DAMAGING_SKILL_CODES or skill.code in DECLARED_DAMAGE_EFFECTS)
