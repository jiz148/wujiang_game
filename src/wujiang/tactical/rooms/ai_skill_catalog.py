"""Shared AI skill categories and difficulty names; data only."""

from __future__ import annotations

from wujiang.tactical.skill_damage_catalog import DAMAGING_SKILL_CODES

AI_DIFFICULTIES = {"easy", "standard", "aggressive"}

SUPPORT_HERO_CODES = {"blood_eater", "ellie", "bard", "element_hunter", "chanter", "excel_r139", "excel_r031"}
SUMMON_SKILL_CODES = {
    "quantum_separation",
    "sacrifice_ritual",
    "medusa",
    "thunder_god",
    "earth_walker",
    "split",
    "motor_horse",
    "summon_dragon",
    "summon_great_unicorn",
    "mechanical_horse",
    "summon_mage_cloak",
    "detach_mage_cloak",
    "floating_cannons",
    "judgment_stone",
    "world_seed",
    "royal_soldier",
    "summon_remi_bat",
    "sphinx_cannon",
    "summon_bicycle",
    "summon_unicycle",
    "summon_medium_stone",
    "summon_small_stone",
    "hell_dog",
    "messenger_crow",
    "chimera",
    "wyvern",
}
HEAL_SKILL_CODES = {"heal", "add_health", "heal_mount", "mech_enhancement", "ancient_repair", "ancient_vigor"}
ALLY_BUFF_SKILL_CODES = {"blood_guard", "blood_art", "blood_dance", "defend_twice", "baptism", "chant", "experiment", "fried_inspire", "agency_contract", "rainbow_mirror"}
SELF_BUFF_SKILL_CODES = {
    "fisher_stealth", "black_transformation", "enter_darkness",
    "night_sky_party",
    "shield_sword_dance", "shield_draw_blade", "barbarian_gluttony",
    "hell_war_god",
    "weapon_transfer", "red_charge", "infinite", "infinite_armor", "infinite_robe", "flying_dragon_orb",
    "red_heat", "essence", "stillness",
    "shensu",
    "harden",
    "stealth",
    "into_darkness",
    "water_wave",
    "crystal_ball",
    "headshot",
    "six_blade_style",
    "n_skill",
    "form_shift",
    "mountain_god_muro",
    "mountain_escape",
    "mountain_awakening",
    "big_shensu",
    "wuchang_mist",
    "inner_dimension_sword",
    "kings_insight",
    "nuclear_rush",
    "floating_cannon_berserk",
    "nian_spirit_pressure",
    "black_cat_form",
    "big_avalanche",
    "martial_god_seal",
    "pandemonium",
    "sky_sanctuary",
    "wetland_grassland",
    "messenger_reincarnation",
    "messenger_creation",
    "beetle_full_force",
    "tianyuan",
}
MOVE_SKILL_CODES = {"leap", "fly_leap", "chess_synergy_leap", "fate_kick", "crazy_sand", "plasma_thruster", "mounted_leap", "jirobo_follow_step"}
MOVE_SKILL_CODES |= {"zero_dash", "fuma_pursuit", "true_blade_air_slash"}
MOVE_SKILL_CODES.update({"iron_chain_path", "ghost_step", "frey_quick_flash"})
MOVE_SKILL_CODES.update({"flash_slash", "bird_soul", "bird_soul_free"})
MOVE_SKILL_CODES.update({"hell_teleport", "shield_charge", "tianyuan_breakthrough", "crow_swap"})
MOVE_SKILL_CODES.update({"true_red_free_leap", "true_red_free_dash"})
MOVE_SKILL_CODES.add("electronic_storm")
MOVE_SKILL_CODES.update({"surprise_step", "gentleman_duel"})
AREA_ESCAPE_REACTION_CODES = {"evasion", "backstep_shot", "card_transposition", "shadow_counter", "ghost_step"}
CONTROL_SKILL_CODES = {
    "great_feather_fan", "absolute_zero", "poison_feather",
    "curse",
    "mana_pull",
    "paralyzing_glove",
    "complete_burn",
    "blizzard",
    "doom_light",
    "magnetic_wave",
    "stance",
    "plant_growth",
    "paralysis_card",
    "poison_card",
    "drain_card",
    "magic_claw",
    "chain_pull",
    "dragon_slash",
    "smoke_spray",
    "heaven_punishment",
    "electric_wind",
    "snow_avalanche",
    "sacred_duel",
    "morning_holy_light",
    "gale",
    "heaven_lock",
    "hundred_bird_burial",
    "nian_roar",
    "nian_jade_flash",
    "interference",
    "noise_wave",
    "purify_mana",
    "fantasy_move",
    "thor_destroy_lightning",
    "eagle_eye",
    "cat_taunt_roar",
    "ring_taunt",
}
REACTION_SHIELD_CODES = {
    "hell_wall",
    "hell_wall_free",
    "magic_wall",
    "magic_shield",
    "light_wall",
    "fire_wall",
    "stone_wall",
    "ion_shield",
    "quantum_shield",
    "protection",
    "natsume_wind_wall",
    "floating_cannon_cover",
}

HOSTILE_EFFECT_SKILL_CODES = (
    CONTROL_SKILL_CODES
    | {
        "drain_mana",
        "large_drain_mana",
        "premature_burial",
        "erasure",
        "descent_moment",
        "great_funeral",
        "judgment_fire",
        "rock_absorb",
        "wind_sand",
        "vain_giant_shadow",
        "demon_link",
    }
) - {"stance"}

OFFENSIVE_POSITIONING_CODES = frozenset(DAMAGING_SKILL_CODES | HOSTILE_EFFECT_SKILL_CODES)
