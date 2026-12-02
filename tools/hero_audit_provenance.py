"""Reviewed changes with a provably disjoint fixture or a known fixed duel."""
from functools import cache
import hashlib
from itertools import combinations
import json
from pathlib import Path

# Whole-file SHA-256 anchors both sides of each reviewed change. All other
# runtime, machine, binary, rule and test hashes still have to match.
REAL_WINDOW = ('src/wujiang/tools/ai_stress_fixtures.py',
               '126bd8e8bd619769d89ed6553443269d2f14ce0ef7e1e2d269a087fe34351701',
               '546ceb5eaaaf07a861410d1e29eb1a5a1c32c38676e9a8476e8a8d59406f53fa')
HORSE_ENTRY = ('src/wujiang/tactical/heroes/kits/excel_r200.py',
               '2d0fd0d8e6a160807d9b21ef656bd8a2d728a78e70e39e441e31e4e63e76bbfd',
               '9f78aeda19bea57a91e327fafea50de4f54d006df99534e6aa5fc01bb93dbce6')
DASH_PAYMENT = ('src/wujiang/tactical/heroes/common.py',
                '3f5121d5d8ccdb45934bedb0ce14edd247c32e76e9adebe9a273587597156278',
                '7052b99de8d5515b84cc84a9bb6783378eed4e50864c9b9e568afe063697acfd')
AARON_ENTRY = ('src/wujiang/tactical/heroes/kits/excel_r318.py',
               '99561740934a57292043f51c8154687786aa3ab963d20261629286d6bc285c44',
               'f1e23a3c96a87184a926f6da998533059e75c70324759aca048eced36bbf7718')
NEARBY_RECTANGLE = ('src/wujiang/tactical/heroes/mechanics/next_five_geometry.py',
                    '5289a37b6ef688476a4e10a9adfb875d482ca920a5c372aa5d177a7abd417e19',
                    '685245fc409ad4e9c20c245fb3076456f907ac2d0550ee9fb2bd924735a19d56')
CLONE_HELP_SYNC = ('docs/通用技能和特性说明.md',
                   '69a9b74c14b45a06a7e02527fb8e71d393d4f1179e81db96698d9ca6628ca0e3',
                   'ff2e0c935c513e5060243e7d0946786ca413fb76aa7a9e6baf756181f6936645')
AVALANCHE_DECLARATION = ('src/wujiang/tactical/heroes/mechanics/avalanche.py',
                         '4b6d7b8c29b6fa95c0daea09f5ce35d7309f08ed9b8b83003933a07c8e1a054d',
                         '8d33b082f5dc5d32af89f5bfc135be7a98bc3da6ea4a99a9f178af773d78ffe7')
DRILL_FIVE_STEPS = ('src/wujiang/tactical/heroes/drill_armored_rat.py',
                    'cc9ac146e0d64d2054932db034d3e423c3e3af51d0966f32cba152aa322a89b5',
                    '23b01c88ad704e1be0fcbfbea80af1c682df33a17f84415f66d40ed5a21a301b')
WHIRLWIND_DAMAGE_ENTRY = ('src/wujiang/tactical/skill_damage_catalog.py',
                          '6e95ecf214f151ac55dfece138cdd01fbfc819fc67246d16a3da53c6a17518bc',
                          '876cae57c525a6c8d8c2264721a8bdef610317205990ce318da1ccb6be6eda5c')
SILVER_ROCK_DECLARATION = ('src/wujiang/tactical/heroes/hell_horns.py',
                           '4ee610e2ae87ed8167468ce548707de408d47b2053a837ed55c5831758071dba',
                           'bd4cf9d1d125b9fbfa59a146de16d13bd13d341cab4166eec1dfb35b4f796032')
GOLD_HOLE_DECLARATION = ('src/wujiang/tactical/heroes/hell_horns.py',
                         '8c57133fd43f5015ac3559f81636e8b3e2bcc552a7e4c15c928cb80ca1facc58',
                         SILVER_ROCK_DECLARATION[1])
GOLD_HOLE_CHANGE = 'HellGoldHoleSkill'
SOUL_CONTROL_CHANGE = 'SEM-R078-01'
REVIVAL_TEXT_CHANGE = 'SEM-R151-01-rules-text'
REVIVAL_TEXT_FIX = (
    'docs/通用规则.md',
    '192171271656e4d581b04ec5d40e730d20917d5aa48f7931e46113be0aaff586',
    '849287ab84f3d7633af376a78915ebf4b46b4d714dca246be0008dfc6f4ec149',
)
REVIVAL_INITIALIZATION_CHANGE = 'SEM-R151-01-gold-and-revival-resources'
REVIVAL_INITIALIZATION_FIXES = (
    ('src/wujiang/tactical/engine/core.py',
     'c429016522d41f7cda0112715bf213bf97ea5e29ab46ce23e1b0624d4457f54f',
     'a1920b20ff1f5093081d629cb61620e4b050101248713c4f9410410e07325335'),
    ('src/wujiang/tactical/engine/battle_lifecycle.py',
     '5a1e79708fd4a977c1f25d3a760396d7bfc9615405f22f68071fe421b7973169',
     '332a6a46309a2626ba05cb259dd4d8930bf7ac3fb9ecc27d6f87c8ace914113c'),
    ('src/wujiang/tactical/heroes/l_spear.py',
     '1c7ff1ed5562164cf0a60ca75303bd440500cc3557017bfb753a6050d78f2e9e',
     '64c3a42dfa2fc58b66214d19494b55766e88509f222af6605c1c7565d767948c'),
    ('src/wujiang/tactical/heroes/mechanics/electronic_fusion.py',
     '3c32baa54e686db0d05b9fcb87ccd4cc4094eea1caecdf132f342441c067a71e',
     'cece9bb3194c759ea161c5285a71bc334e88edcbd74f4f87300ccaf56145839c'),
)
DAO_RULE_CHANGE = 'R162-spiral-nebula-sword-rules'
DAO_RULE_FIX = (
    'src/wujiang/tactical/heroes/dao_swordsman.py',
    '347c17acd471d7be6b818e190e982c7980e48b7d0b79c467bff4bd1adf3e698f',
    'e62ca29a838f5d4ca043f97b497247a77a3f86f014e971321794ab0f65b98e5d',
)
YINGLONG_RULE_CHANGE = 'R161-area-and-stationary-rules'
YINGLONG_BREATH_CHANGE = 'R161-breath-and-occupied-cells'
YINGLONG_CLONE_GUARD_CHANGE = 'R161-clone-optional-position-hook'
COMMON_SPLIT_BOND_CHANGE = 'SEM-COMMON-SPLIT-BOND-single-stat-bonus'
FAMAL_RULES_CHANGE = 'R163-antler-and-giant-form'
ADD_MANA_SCORE_CHANGE = 'add-mana-unbounded-recipient-score'
SPLIT_PLACEMENT_ID_CHANGE = 'split-placement-probes-preserve-ids'
MIRROR_MOVEMENT_SCORE_CHANGE = 'R165-mirror-movement-permanent-terrain-score'
MIRROR_REACTION_SCORE_CHANGE = 'R165-mirror-reaction-interrupted-source-score'
MIRROR_FOLLOWUP_SCORE_CHANGE = 'R165-probe-uses-formal-mirror-followup'
ELECTRIC_WIND_DECLARATION_CHANGE = 'R166-electric-wind-declared-recipients-and-auto-window'
ROOM_CHAIN_VIEW_CHANGE = 'room-pending-chain-hidden-unit-projection'
ARROW_KING_RULE_CHANGE = 'R167-arrow-rain-rope-and-binding-rules'
ARROW_KING_DEFENSE_CHANGE = 'R167-arrow-rain-defenses-and-hidden-binding-preview'
MOON_SPIRIT_RULE_CHANGE = 'R168-moon-pursuit-arcana-segments-and-wings-score'
SACRED_MAGUS_RULE_CHANGE = 'R169-entry-owner-clock-and-declared-recipients'
SACRED_MAGUS_RIDER_CHANGE = 'R169-only-hero-bodies-can-ride-the-magus-beast'
TREE_MOSS_HARDEN_PRIORITY_CHANGE = 'R170-super-harden-standard-ai-priority'
TREE_MOSS_RULE_CHANGE = 'R170-world-tree-placement-vine-and-declaration-limits'
TREE_MOSS_HARDEN_PRIORITY_FIX = (
    'src/wujiang/tactical/heroes/tree_moss.py',
    'edbd0499f0a0c06da47f47e52b8c5122dec577281d47d171fff43b4da1d4c01b',
    '019d50c0d5e958b507dcec303f50df71487ca38b04fc198d78ab5f8c8f379074',
)
TREE_MOSS_RULE_FIX = (
    TREE_MOSS_HARDEN_PRIORITY_FIX[0], TREE_MOSS_HARDEN_PRIORITY_FIX[2],
    '0495181b1f530ead009e6c0be38b4cef7a5e96704a2b2cd1025624daf3b0302d',
)
TREE_MOSS_DISJOINT_HEROES = {
    'excel_r078', 'excel_r145', 'excel_r146', 'excel_r147', 'excel_r148', 'excel_r149',
    'excel_r150', 'excel_r151', 'excel_r154', 'excel_r155', 'excel_r162', 'excel_r163',
    'excel_r164', 'excel_r165', 'excel_r166', 'excel_r167', 'excel_r168', 'excel_r169',
    'excel_r224',
}
# These rules use formal actions or standard reaction selection. None asks
# the standard turn planner to compare Super Harden with other actions.
TREE_MOSS_HARDEN_DISJOINT_RULES = {
    'moss-tree-body': 'hero_audit_tree_moss_world.TreeMossWorldAudit.world_tree_is_an_independent_delayed_summon',
    'moss-tree-aura': 'hero_audit_tree_moss_world.TreeMossWorldAudit.aura_follows_actual_ally_movement_and_ends_at_owner_death',
    'moss-vine-geometry': 'hero_audit_tree_moss_vines.TreeMossVineAudit.vine_reaches_the_true_straight_edge_and_resets_only_on_the_next_owner_turn',
    'moss-counter-support': 'hero_audit_tree_moss_edges.TreeMossEdges.a_second_allied_support_declaration_cannot_grant_an_effect',
    'moss-counter-shared': 'hero_audit_tree_moss_counter.TreeMossCounterAudit.attack_and_skill_share_one_declaration_and_wear_persists_to_floor',
    'moss-counter-segments': 'hero_audit_tree_moss_edges.TreeMossEdges.multipart_arcana_uses_the_same_declaration_as_its_parent',
    'moss-counter-hold': 'hero_audit_tree_moss_counter.TreeMossCounterAudit.standard_keeps_protection_for_a_future_declaration',
    'moss-protection': 'hero_audit_tree_moss_common.TreeMossCommonAudit.protection_stops_the_lethal_first_attacks_of_two_enemy_turns',
}
OPPRESSED_SHOP_EQUIPMENT_CHANGE = 'R171-autochess-equipment-eligibility'
OPPRESSED_ATTACK_ORIGIN_CHANGE = 'R171-resolving-attack-origin-still-present'
OPPRESSED_RULE_CHANGE = 'R171-owner-clock-cell-rights-and-declared-recipients'
OPPRESSED_SHOP_EQUIPMENT_FIXES = (
    ('src/wujiang/tactical/heroes/kits/excel_r171.py',
     'a98e043a31e915bd512c2c6454056ca40ff5812f936d4e4f1ac356a6a84842b8',
     'fbe1534b87d4ae440cb3ed4913864d59d993b3ad4a9fd23d10d9f506202759c6'),
    ('src/wujiang/tactical/rooms/autochess.py',
     '31a7a331c470015240eeadf964c6d8080d02a683c5ef0f1b7648f4a332fac905',
     '68761a7d05bf79ed05365d78390eabd98cbc7ecbcd183267ededeeecd131fac6'),
    ('src/wujiang/tactical/rooms/autochess_ai.py',
     'd1c667bea9e2d4ba44f1ab8023ba6feabbde1f7b12ef0d5e0f900372627bb7c1',
     'f1fb13ae3288e46f7ca78695efc887b76a97d4dff95c2fdae94001733c897854'),
)
OPPRESSED_ATTACK_ORIGIN_FIX = (
    'src/wujiang/tactical/heroes/oppressed_people.py',
    '94e1a3dc601b2680827cf0243b55374611cdda34506ccebc4d0beb11c296fea3',
    '02265ef9ed3b4f0fb577fe0b11e73b092a5b57f11bd954cac167a2ba49535a74',
)
OPPRESSED_RULE_FIX = (
    OPPRESSED_ATTACK_ORIGIN_FIX[0], OPPRESSED_ATTACK_ORIGIN_FIX[2],
    '1afed8893d9be259dc715f0ff4412b6df2a228997546122b19f0b3e48ec2475b',
)
# These exact R171 scripts never remove the origin of an already-declared
# attack during its reaction window. Their receipts preceded only that guard.
OPPRESSED_ORIGIN_DISJOINT_RULES = {
    'people-attack-receipts': 'hero_audit_oppressed_cell_receipts.OppressedCellReceipts.removing_a_spent_cell_keeps_other_attack_rights',
    'people-body-damage': 'hero_audit_oppressed_body.OppressedBodyAudit.area_and_targeted_damage_keep_disconnected_survivors',
    'people-catapult-receipts': 'hero_audit_oppressed_catapult.OppressedCatapultAudit.catapult_leaves_new_entrants_and_magic_immunity_untouched',
    'people-redemption-final': 'hero_audit_oppressed_redemption.OppressedRedemptionAudit.final_cell_is_lost_before_damage_to_the_original_staying_recipient',
    'people-redemption-hold': 'hero_audit_oppressed_redemption.OppressedRedemptionAudit.standard_retains_last_cell_instead_of_spending_it_on_an_ordinary_shield',
}
# This earlier receipt proves magic immunity and rejection of a living puppet
# in battle. Both declared recipients stay in the Catapult area throughout.
OPPRESSED_LIVING_EQUIPMENT_CASE = (
    'people-immunity-equipment',
    'hero_audit_oppressed_body.OppressedBodyAudit.regular_magic_is_blocked_and_equipment_cannot_attach',
)
OPPRESSED_SHOP_DISJOINT_RULES = {
    **OPPRESSED_ORIGIN_DISJOINT_RULES,
    OPPRESSED_LIVING_EQUIPMENT_CASE[0]: OPPRESSED_LIVING_EQUIPMENT_CASE[1],
    'people-body-attacks': 'hero_audit_oppressed_body.OppressedBodyAudit.standard_uses_each_legal_attack_origin_once',
    'people-body-healing': 'hero_audit_oppressed_body.OppressedBodyAudit.healer_selects_one_wounded_cell',
    'people-catapult-choice': 'hero_audit_oppressed_catapult.OppressedCatapultAudit.standard_selects_two_victims_without_hurting_the_ally',
    'people-catapult-edge': 'hero_audit_oppressed_catapult.OppressedCatapultAudit.catapult_can_cover_the_clipped_board_corner',
    'people-injury-clock': 'hero_audit_oppressed_injury.OppressedInjuryAudit.only_the_next_owner_turn_increases_real_damage_and_can_rearm',
    'people-magic-status': 'hero_audit_oppressed_protections.OppressedProtectionsAudit.magic_immunity_blocks_the_independent_freeze',
    'people-redemption-choice': 'hero_audit_oppressed_redemption.OppressedRedemptionAudit.redemption_sacrifices_weaker_endpoint_to_break_immune_enemies',
    'people-revolution-choice': 'hero_audit_oppressed_revolution.OppressedRevolutionAudit.revolution_opens_once_and_standard_grows_into_attack_range_on_the_owner_turn',
    'people-revolution-connect': 'hero_audit_oppressed_revolution.OppressedRevolutionAudit.formal_growth_can_restore_a_cell_broken_by_an_enemy',
    'people-revolution-obstacle': 'hero_audit_oppressed_revolution.OppressedRevolutionAudit.blocked_growth_resumes_on_a_later_owner_turn_when_a_neighbour_moves',
}
OPPRESSED_SHOP_DISJOINT_INPUTS = {
    ('skill', 'revolutionary_army'): 'c3a1550cd07838a4d3c46a0d2d47cbe6d1a24e01026dcc2d275db610fdaf0510',
    ('skill', 'oppressed_catapult'): 'c3a1550cd07838a4d3c46a0d2d47cbe6d1a24e01026dcc2d275db610fdaf0510',
    ('skill', 'oppressed_redemption'): '849cdc9456910ddde02592706848846ea6a06416540d722e6eec317b033bed1d',
    ('full', None): '849cdc9456910ddde02592706848846ea6a06416540d722e6eec317b033bed1d',
}
OPPRESSED_DISJOINT_TREE_MOSS_RULES = {
    **TREE_MOSS_HARDEN_DISJOINT_RULES,
    'moss-counter-area-support': 'hero_audit_tree_moss_area_support.TreeMossAreaSupport.a_blocked_moss_does_not_cancel_the_other_allys_area_support',
    'moss-harden-choice': 'hero_audit_tree_moss_common.TreeMossCommonAudit.harden_is_free_and_carries_through_the_second_own_turn',
    'moss-harden-hold': 'hero_audit_tree_moss_edges.TreeMossEdges.standard_keeps_harden_when_no_enemy_can_reach',
    'moss-sustain-attack': 'hero_audit_tree_moss_common.TreeMossCommonAudit.piercing_attack_heals_only_after_actual_life_damage',
    'moss-swordsman-bond': 'hero_audit_tree_moss_vines.TreeMossVineAudit.actual_swordsman_bond_grants_only_real_moss_one_free_pierce_for_two_kills',
    'moss-tree-choice': 'hero_audit_tree_moss_world.TreeMossWorldAudit.standard_places_tree_to_save_two_friends_from_real_magic',
    'moss-tree-owner-wear': 'hero_audit_tree_moss_identity.TreeMossIdentity.summoning_preserves_existing_defense_wear_without_transferring_it',
    'moss-vine-choice': 'hero_audit_tree_moss_vines.TreeMossVineAudit.vine_standard_uses_the_open_route_instead_of_wasting_the_pull_on_an_obstacle',
}
OPPRESSED_DISJOINT_TREE_MOSS_INPUTS = {
    'd375dba2b2985f1dd526997db9038766a70614de03eb6c6f3f3a82067086fbe2',
    'd28e6fb78dbe4e4cf02f5bc3f6fab73a0484fe8c94f2ee2d229eddbc82a0f42b',
    '9b7b23acb5c541adf111c7c24faeef33fa51efc9c0bf4dcc12e13d8292f1d537',
    '9c66c965b744a70b765e55460e1ca9ef567f3211cf7f205ffe38dba387ef7256',
    '6b6035ce51a5c46fac5d87be24229f5a51c7e82023fabb00a5c8c97d12f4227f',
}
TURN_END_SHIELD_CHANGE = 'turn-end-effects-expire-new-temporary-shields'
TURN_END_SHIELD_FIX = (
    'src/wujiang/tactical/engine/battle_turns.py',
    '6189d4a8738b886a41fd90efbecd6b094fc0b31eec495b5e3f2083a87fd4f3ff',
    'e245887fce17f6d7ce85c410bbb18e9c475448f29c9253da1da5e224f7d09df9',
)
TURN_END_PROTECTION_CHANGE = 'turn-end-effects-expire-tagged-protection-shields'
TURN_END_PROTECTION_FIX = (
    TURN_END_SHIELD_FIX[0],
    '37f1221868275251d672cb06122d0e1ca7e0d537de7ee0ad136cc3c2d1ab7448',
    TURN_END_SHIELD_FIX[1],
)
TURN_END_ORDINARY_SHIELD_CHANGE = 'turn-end-effects-expire-new-ordinary-shields'
TURN_END_ORDINARY_SHIELD_FIX = (
    TURN_END_SHIELD_FIX[0],
    '139a8aa6e17dd37bd0eeb143bd9048739fc51da66d0bbc6efbafd2026dbe2bf7',
    TURN_END_PROTECTION_FIX[1],
)
BLAZING_FIRE_RULE_CHANGE = 'R173-declared-movement-weather-and-vortex'
BLAZING_FIRE_RULE_FIXES = (
    ('src/wujiang/tactical/heroes/blazing_fire.py',
     '40a06446a412503ea285fbec93cab4f34419a2f75be4633848904d8a1f874f2c',
     '2b82f7008573b48b0ec4b83fc36c1a4fc5234154c8018c1d41c6f86d69f5c017'),
    ('src/wujiang/tactical/heroes/mechanics/sunny_weather.py',
     'cfecd5b39598000545420c1017f358517ac382003ec32348ea70d420605aaeb8',
     '416e8600dfdcb1ded0a052a496c62e5a216075543c7f587e6fbbf1ee513b5f86'),
    ('src/wujiang/tactical/rooms/ai_weather_scoring.py',
     '960f9697b4572a00c2ab72c4b7d674f31fb1ecd756bfb35ed33e649ae149f064',
     'f4a11a9ee8738aacc2399bb29f060bcae36ced4165194cf9c9b14fc68ce90d02'),
)
BLAZING_BEETLE_DISJOINT_INPUTS = {
    '92a838335ed97cbbbb1eff31b0f26de62fcae7ae71e510fcb3d435de652bcfa7',
    'bf39bf0fc0f6a678fd7f06ef9d2ebfa458fcf69e205440161d1c1c6ef40c3d8e',
    '7b48726bc17e5c273c7b56aeca28cf41a48658929565a2996476ecbe856d40fb',
    '2b137cbdcb515c589a313bc279a46f44cfda9d6519d02b7879b354b9778c64f4',
    '76949ed1565aeb4cf08d646bd8a5f3aa1f6e8f740dbce6619316e0fe91ee582e',
}
BLAZING_BEETLE_DISJOINT_RULES = (
    'hero_audit_beetle_spear.BeetleSpearAudit.',
    'hero_audit_beetle_toggle.BeetleToggleAudit.',
    'hero_audit_beetle_armor.BeetleArmorAudit.',
    'hero_audit_beetle_common.BeetleCommonAudit.',
)
BLAZING_BEETLE_LEGACY_RULES = {
    'beetle-spear-tags': 'test_behavior.DevelopedHeroReviewR19BehaviorTests.test_lines_multicell_adds_power_once_and_uses_no_attack_tag',
    'beetle-armor-gates': 'test_behavior.DevelopedHeroReviewR19BehaviorTests.test_armor_only_reacts_to_enemy_self_effect_and_sufficient_chain_speed',
}
BLAZING_PROTECTION_CASE = (
    'blazing-protection',
    'hero_audit_blazing_common.BlazingCommonAudit.standard_protects_self_in_two_real_hostile_turns',
)
# These saved cases do not use Protection in a follow-up opened after the
# turn-end shield sweep. The late-response Vortex case is deliberately absent.
BLAZING_TURN_END_DISJOINT_RULES = {
    BLAZING_PROTECTION_CASE[0]: BLAZING_PROTECTION_CASE[1],
    'blazing-sun-choice': 'hero_audit_blazing_sun.BlazingSunAudit.standard_ai_casts_sun_when_it_turns_a_real_attack_lethal',
    'blazing-sun-hold': 'hero_audit_blazing_sun.BlazingSunAudit.standard_ai_holds_sun_when_it_would_give_the_enemy_a_kill',
    'blazing-sun-clock': 'hero_audit_blazing_sun.BlazingSunAudit.sun_follows_real_turn_clock_and_only_regenerates_its_owner',
    'blazing-sun-family': 'hero_audit_blazing_sun.BlazingSunAudit.sun_applies_to_original_fire_and_water_families',
    'blazing-blast-sun': 'hero_audit_blazing_common.BlazingCommonAudit.standard_uses_the_blaze_made_lethal_by_actual_sun',
    'blazing-vortex-fire': 'hero_audit_blazing_vortex.BlazingVortexAudit.native_fire_is_immune_to_a_vortex_at_its_own_end',
    'blazing-vortex-range': 'hero_audit_blazing_vortex.BlazingVortexAudit.vortex_uses_current_range',
    'blazing-vortex-hold': 'hero_audit_blazing_vortex.BlazingVortexAudit.standard_holds_when_the_only_enemy_in_range_is_fire',
}
BLAZING_PROTECTION_TAG_DISJOINT_RULES = {
    **BLAZING_TURN_END_DISJOINT_RULES,
    'blazing-charge-displaced': 'hero_audit_blazing_charge.BlazingChargeAudit.reaction_displacement_keeps_original_damage_and_cancels_the_charge_move',
    'blazing-charge-blocked': 'hero_audit_blazing_charge.BlazingChargeAudit.blocked_landing_preserves_damage_and_the_reset',
    'blazing-charge-choice': 'hero_audit_blazing_charge.BlazingChargeAudit.standard_charge_hits_two_distant_enemies_and_resets_sky_fire',
    'blazing-vortex-terrain': 'hero_audit_blazing_vortex.BlazingVortexAudit.terrain_borders_block_walk_but_allow_skill_and_flight',
    'blazing-vortex-choice': 'hero_audit_blazing_vortex.BlazingVortexAudit.standard_selects_profitable_complete_area',
    'blazing-blast-receipts': 'hero_audit_blazing_common.BlazingCommonAudit.blaze_keeps_declared_recipients_and_allows_a_clipped_corner',
    'blazing-blast-choice': 'hero_audit_blazing_common.BlazingCommonAudit.standard_blaze_hits_two_out_of_direct_range_and_checks_resources',
    'blazing-leap': 'hero_audit_blazing_common.BlazingCommonAudit.standard_leaps_over_an_ally_to_reach_a_real_attack',
    'blazing-bond': 'hero_audit_blazing_common.BlazingCommonAudit.swordsman_teammates_grant_the_mage_one_free_pierce',
}
SCORPION_RULE_CHANGE = 'R174-eye-defense-and-choice-dig-weather-and-attack-policy'
SCORPION_RULE_FIXES = (
    ('src/wujiang/tactical/heroes/millennium_scorpion.py',
     '7b16f79f42eccb028a019778611f8086d4e3538f4370cc5d291617cd954830ce',
     '08852394527a10f44dd165bea0a8f4917c242b4f913fb9ba16f081096cce90ad'),
    ('src/wujiang/tactical/heroes/kits/excel_r174.py',
     '2e53a4304127255964b38191c1ffb55ed99ac9097079f84fa9c174848f846022',
     'fb24c706a4d1a5fda04b1f4c4cc7c0d57a248737440e185924b20da9b1a62707'),
)
SCORPION_PIERCE_GUARD_CHANGE = 'R174-eye-respects-anti-pierce-shields'
SCORPION_PIERCE_GUARD_FIX = (
    SCORPION_RULE_FIXES[0][0],
    'ba2a638504d5398e00bd6c31510d15eaeb3953b4e774f4085ad3b9139cfc8df6',
    SCORPION_RULE_FIXES[0][1],
)
# These signed R173 snapshots predate roster metadata. Their verified snapshot
# bytes contain no R174 registration or Scorpion component.
SCORPION_DISJOINT_BLAZING_INPUTS = {
    'ec66898b2208d35b6c28f47f3f0d1604c3819e969829b766f7faf16d53238a06',
    '9d47e8fef2180a2d173cc595da9a249e33822ff55da9c0d3dadc941c513eddbc',
    '735be2a05bb608df940bbf3343c2a144d1e06185858097c56b06ef4022e1084e',
    '9f76a4f925a3552379c6566d4c14d546d8e014d6195596ce346b104140b1d56c',
    '23de76963630849ecf53d5a0229836e43453dacafe848424961271a0bb9e21c6',
    'b71a05a0a203f6b3b6b0b20b45ce67e6b54625cf094c8a167476dfdd339163e5',
}
# Formal manual rules, a Protection-only reaction window, and fixed active
# fixtures with no newly scored attack or equivalent Sword-granted Pierce.
SCORPION_UNCHANGED_RULES = {
    'scorpion-pierce': 'hero_audit_scorpion_common.ScorpionCommonAudit.pierce_kills_two_enemies_and_uses_its_own_cost_and_turn_limit',
    'scorpion-pierce-edge': 'hero_audit_scorpion_common.ScorpionCommonAudit.pierce_accepts_board_clipping_and_keeps_staged_highlights',
    'scorpion-harden': 'hero_audit_scorpion_common.ScorpionCommonAudit.harden_prevents_a_real_defeat_and_ends_at_the_second_owner_start',
    'scorpion-protection': 'hero_audit_scorpion_common.ScorpionCommonAudit.standard_protection_uses_the_existing_real_two_enemy_turn_setup',
    'scorpion-dig-choice': 'hero_audit_scorpion_dig.ScorpionDigAudit.standard_digs_then_keeps_stealth_from_the_same_board',
    'scorpion-dig-clock': 'hero_audit_scorpion_dig.ScorpionDigAudit.persists_then_free_cancel_and_formal_actions_remove_only_dig',
    'scorpion-dig-react': 'hero_audit_scorpion_dig.ScorpionDigAudit.dig_allows_area_damage_and_breaks_on_a_real_reaction',
    'scorpion-trait-kills': 'hero_audit_scorpion_traits.ScorpionTraitsAudit.only_own_real_enemy_hero_destructions_add_attacks',
    'scorpion-trait-drain': 'hero_audit_scorpion_traits.ScorpionTraitsAudit.only_real_enemy_basic_damage_drains_mana',
}
# These directed rules either do not use the Eye or resolve it against an
# ordinary recipient, including the one defended by Silver's Light Wall.
SCORPION_PIERCE_GUARD_DISJOINT_RULES = {
    **SCORPION_UNCHANGED_RULES,
    'scorpion-leap': 'hero_audit_scorpion_common.ScorpionCommonAudit.leap_crosses_a_friendly_blocker_and_enables_a_real_attack',
    'scorpion-dig-weather': 'hero_audit_scorpion_dig.ScorpionDigAudit.local_sandstorm_breaks_on_entry_and_cannot_veto_uncovered_ai_dig',
    'scorpion-eye-choice': 'hero_audit_scorpion_eye.ScorpionEyeAudit.standard_eye_forces_the_victim_to_take_the_cheaper_slow',
    'scorpion-eye-move': 'hero_audit_scorpion_eye.ScorpionEyeAudit.eye_move_stops_before_a_blocker_or_after_five_cells',
    'scorpion-eye-chain': 'hero_audit_scorpion_eye.ScorpionEyeAudit.eye_keeps_legal_non_evasion_responses_and_rechecks_the_target',
    'scorpion-eye-shield': 'hero_audit_scorpion_eye.ScorpionEyeAudit.eye_breaks_one_shield_without_dealing_hp_damage',
    'scorpion-eye-survival': 'hero_audit_scorpion_eye.ScorpionEyeAudit.standard_victim_avoids_an_imminently_lethal_eye_landing',
    'scorpion-trait-play': 'hero_audit_scorpion_traits.ScorpionTraitsAudit.standard_uses_new_attacks_immediately_and_stacks_them',
    'scorpion-bond': 'hero_audit_scorpion_common.ScorpionCommonAudit.standard_uses_the_team_granted_free_pierce',
    'scorpion-fish': 'hero_audit_scorpion_bonds.ScorpionBondsAudit.fish_bond_grants_one_free_leap_at_the_real_turn_start',
}
# The intact compressed timing snapshots and exact raw inputs were checked
# for the absence of R028 and any component suppressing incoming piercing.
SCORPION_PIERCE_GUARD_DISJOINT_INPUTS = {
    ('full', None): '07dda53471964b29e21d509c8b247530f00669833f026d8f88e4de905386340d',
    ('skill', 'scorpion_eye'): '953d1e3e22495fa719d84669f21567d284afdf2eda782c1a6fbb5391d4a1017a',
    ('skill', 'pierce'): '492585c81e615471a1efe550c3c40c9f92c7c0e82be587eed0de3fd62659f4d9',
    ('skill', 'fly_leap'): '5043360a29bde7300a74e85aebe498f2e70553b1848d2e36a469d4cfcf8737e1',
    ('skill', 'harden'): '4667d6384a87e7ff5056d6f56cb0209911a54fe698818b5f998a0fb1d286f746',
    ('skill', 'scorpion_dig'): 'f9c218cdff30d843f959b2ca3906cce258fe4b63104e54e00c6a9f0d000ef01a',
    ('skill', 'chess_synergy_pierce'): '07dda53471964b29e21d509c8b247530f00669833f026d8f88e4de905386340d',
    ('skill', 'chess_synergy_leap'): 'e4164395dabe998e8bf9d3e896e7a1b459bee2e2eb07a63bf07d948b118850ab',
}
HOPE_FORM_CHANGE = 'R175-ultimate-attack-value-and-lightning-crossings'
HOPE_FORM_FIX = (
    'src/wujiang/tactical/heroes/hope_emperor_r175.py',
    'ca730ff1ed28dfb8f451058a2746d7e49068685de5fd1489b1990acb82aa6f23',
    '74d52652898a2992c86f532adeb36933dd7a59681722ead3d85acc2564d8f83d',
)
HOPE_ULTIMATE_SCORE_CHANGE = 'R175-ultimate-counts-the-whole-attack-ring'
HOPE_ULTIMATE_SCORE_FIX = (
    HOPE_FORM_FIX[0],
    '7f59509cf10e407dbb6695267a5500c45244f094e992242bc49a5d27db6a609d',
    HOPE_FORM_FIX[1],
)
HOPE_FRIENDLY_CROSSING_CHANGE = 'R175-lightning-crossings-affect-either-side'
HOPE_FRIENDLY_CROSSING_FIX = (
    HOPE_FORM_FIX[0],
    '990e99bf45c1be69140548b159a80590bc870f562cccc962a30bba7605a14b68',
    HOPE_ULTIMATE_SCORE_FIX[1],
)
# The shared actions and Victory Sword fixtures stay in base form below the
# ultimate's threshold. Flash enters ultimate manually before AI selection.
HOPE_FORM_UNCHANGED_RULES = {
    'hope-common-drain': 'hero_audit_hope_common.HopeCommonAudit.drain_wins_mana_and_can_be_stopped',
    'hope-common-harden': 'hero_audit_hope_common.HopeCommonAudit.harden_prevents_defeat_and_expires_on_owner_clock',
    'hope-common-leap': 'hero_audit_hope_common.HopeCommonAudit.leap_crosses_ally_and_reaches_attack',
    'hope-common-pierce': 'hero_audit_hope_common.HopeCommonAudit.pierce_hits_two_cells_and_keeps_its_limits',
    'hope-common-protection': 'hero_audit_hope_common.HopeCommonAudit.protection_saves_hope_in_real_consecutive_windows',
    'hope-sword-choice': 'hero_audit_hope_sword_shield.HopeSwordShieldAudit.standard_builds_resources_and_hits_the_whole_ring',
    'hope-sword-recipients': 'hero_audit_hope_sword_shield.HopeSwordShieldAudit.sword_keeps_only_original_recipients_still_in_the_ring',
    'hope-flash': 'hero_audit_hope_forms.HopeFormsAudit.flash_spends_points_stacks_and_expires_at_own_turn_end',
}
# These V1 receipts use the repaired crossing effect or the shield window;
# none asks standard AI to choose an available ultimate.
HOPE_ULTIMATE_SCORE_UNCHANGED_RULES = {
    'hope-path-evasion': 'hero_audit_hope_pass.HopePassAudit.crossing_stays_at_the_declared_cell_after_evasion',
    'hope-path-choice': 'hero_audit_hope_pass.HopePassAudit.standard_uses_a_crossing_that_can_actually_kill_and_heal',
    'hope-shield-choice': 'hero_audit_hope_sword_shield.HopeSwordShieldAudit.standard_shields_every_threatened_ally_with_one_point',
}
# The ordinary / ultimate-form boards never enter the final crossing effect.
# The verified final-form route passes two enemies; its ally stands off-path.
HOPE_FRIENDLY_CROSSING_UNCHANGED_RULES = {
    'hope-ultimate': 'hero_audit_hope_forms.HopeFormsAudit.ultimate_changes_name_and_grants_permanent_circle_attack',
    'hope-lightning': 'hero_audit_hope_forms.HopeFormsAudit.lightning_emperor_requires_marks_and_passes_through_enemies',
    'hope-shield-hold': 'hero_audit_hope_sword_shield.HopeSwordShieldAudit.standard_keeps_the_last_transformation_point_against_tiny_damage',
    'hope-pierce-ui': 'hero_audit_hope_extra.HopeExtraAudit.pierce_uses_the_shared_real_staged_preview',
    'hope-sword-live-power': 'hero_audit_hope_extra.HopeExtraAudit.victory_sword_uses_current_attack_before_and_after_real_form',
}
YAICHI_SKILL_CHANGE = 'R180-wood-routes-fence-clock-teleport-and-clan-cap'
YAICHI_REVERT_TELEPORT_PRIORITY = 'R180-retains-inherited-instant-teleport-priority'
YAICHI_SKILL_FIX = (
    'src/wujiang/tactical/heroes/yaichi.py',
    '9e7c5e3e3b73cb9f4155208a36cc58ded17032ce00df17739b7f92c40c2865a8',
    '858f3345d1db696f504b7cf7644ff096644664c60e64e8438f56476bd7898ca3',
)
YAICHI_PRIORITY_FIX = (
    YAICHI_SKILL_FIX[0],
    '131c506f48a940430ea48aeae19e42e1ed5642f2125ec08c0c40a1c8d4cb8ce0',
    YAICHI_SKILL_FIX[1],
)
YAICHI_GETATTR_CHECKPOINT = '8e35a6349289ec9b832aa83e919c49e8189c93650c42d4164eef347281b0f38f'
YAICHI_PRE_GETATTR_CHECKPOINT = 'd8bdaf76f3e38ea97464993f6f31c436fd20b80d1c71523e832390b38653b43b'
YAICHI_WOOD_PREFIX_TABLE_CHANGE = 'R180-wood-geometry-reuses-read-only-cell-queries'
YAICHI_WOOD_PREFIX_TABLE_FIX = (
    YAICHI_SKILL_FIX[0],
    '7ef1dac145f1c110c8852d948ccdfae40a57e2413329b7318c9cdd1bd04ec561',
    YAICHI_PRIORITY_FIX[1],
)
# The isolated skill samples and reaction/move triggers never time bow
# geometry. The sword choice is behavioral evidence; its whole-turn timing
# still describes the previous implementation and was measured separately.
YAICHI_RESUMED_INDEPENDENT_RECEIPTS = {
    '61132b245015b273bfbe8347de6b4d1b8c6e16d2c737abedae806dbd13c27500': 'yaichi-teleport-choice',
    '1eab4d41eab511d47f6d1fe416795bf3bd57ad23ef316492601eb719ce28fb8a': 'yaichi-terrain-choice',
    '725f774bea46f10c9e102322a360dc720f9e3b5d8dc1d2ed5f6807cc3739e26a': 'yaichi-teleport-react',
    'ec57594e2486ccfefaad1f5fb51d9a1970743069e8582c99a2b3f747254417a2': 'remote_pierce',
    'c0072e3922f919a8fe7649c367a4bf2f936a3e662cf62487a4744ec22c7e7f78': 'shensu',
    '2c124956d92df1dd07f4316c6a28c2b76ee8995e84a82d9a22c3c9060fd3570f': 'yaichi_teleport',
    '17ef8c70a22c1e7aebef2aa53d0e33469f4ec96c4970aa8228339c2770b5c1c8': 'yaichi-sword-bond',
}
IRO_EYE_AND_PIERCE_CHANGE = 'R181-eye-target-settlement-and-equivalent-free-pierce'
DAO_SWORD_AREA_ANSWER_CHANGE = "SEM-R162-01"
DAO_SWORD_AREA_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/dao_swordsman.py",
     "3968d225a68a6c0b1d5ed8bcc79fad136d492e1449155741890e43abe347b9d5",
     "347c17acd471d7be6b818e190e982c7980e48b7d0b79c467bff4bd1adf3e698f"),
)
GALE_LINES_ANSWER_CHANGE = "AI-R195-01"
GALE_LINES_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/mechanics/gladiator_core.py",
     "de46febda67ce217dfe0504a3ae32c44baa5013bc6ed71b8a9128af84195add0",
     "544fe4734d430785545d009a3adc3dec8b8f32df96a1786bd89ecac41ca1c461"),
)
ALEXANDER_POSITION_ANSWER_CHANGE = "AI-R194-01"
ALEXANDER_POSITION_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/mechanics/alexander.py",
     "fc65e33d4e9f3ef4e6eb471c635ee945ec07da4c0c0c200defe501bf48459b30",
     "bb1f1dd376c0fa6a30527238e2e7c2653670993ab424120e279b512d53ac9669"),
    ("src/wujiang/tactical/rooms/ai_decisions.py",
     "c7e079c73cae962b9daad9dea300213cccda8d95dbb67a08073adc603bba483d",
     "20c10fe57dc792b335c2f782290892c577e51c543d9ea2bae9602cd8bb8ceb76"),
    ("src/wujiang/tactical/rooms/ai_skill_entry_scoring.py",
     "6e366265fae349d7ed0d16ca4acb6c5dcdf79fc342c4144b4d2afb91f9b1b4c4",
     "65cec7e8ee2d712454eeeaa0ba3d6e8fe50d1d68c52185910c146d37d0e60dac"),
)
SEKTORU_POSITION_ANSWER_CHANGE = "AI-R193-01"
SEKTORU_POSITION_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/mechanics/sektoru.py",
     "16eb9189096dbd80c9ae965f661be470838975dd24b9207379d88eb3e38aab4c",
     "984ccbb58172e6e92b5f96d0159dea36cc820e3c8efbf712f6bf824914c2a681"),
    ("src/wujiang/tactical/rooms/ai_decisions.py",
     "20c10fe57dc792b335c2f782290892c577e51c543d9ea2bae9602cd8bb8ceb76",
     "9709201946c8942a659e37f8ebc179ea9c50c0f1a6143c5a81b501ba741f05a2"),
)
ANDREW_POSITION_ANSWER_CHANGE = "AI-R192-01-and-AI-R192-02"
ANDREW_POSITION_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/mechanics/gladiator_cooperation.py",
     "dba0dd0b1354fb89c78e896456aa5340dc7c673737930fa5f4976955d87af4db",
     "6d04637d0627df447d616cb4686175ed88d94fc0ed691d08de21da862404fcac"),
    ("src/wujiang/tactical/rooms/ai_decisions.py",
     "9709201946c8942a659e37f8ebc179ea9c50c0f1a6143c5a81b501ba741f05a2",
     "d497d185c35329f926c393ea273393f54bb581e6b029a5303941ac93a430974c"),
    ("src/wujiang/tactical/rooms/ai_late_scoring.py",
     "847fd2897ddc963ee818cde77552b7a186a0a5e30d6b160ff1c5e7e3a02b8af9",
     "e545e7b8a40d7914f03361347ea4e8e8a748c18341cfd475f718112dd1da7c5b"),
)
ALLIED_MAGIC_DISPLACEMENT_ANSWER_CHANGE = "SEM-COMMON-01-and-AI-R191-01"
ALLIED_MAGIC_DISPLACEMENT_ANSWER_FIXES = (
    ("docs/通用规则.md",
     "58c5d40ac49c735e67459c8509af6ca1e6bd3913df38f5d02f083a8fd26adc64",
     "192171271656e4d581b04ec5d40e730d20917d5aa48f7931e46113be0aaff586"),
    ("src/wujiang/tactical/engine/battle_movement.py",
     "98cc186e8b558a8cc5e67972141c5d2d076b649cda8b2592be30bb358a1b264a",
     "330fc9954c467e96de396c3b2d7452e4faa411da06f3ad9a75c6f337ac24d35e"),
    ("src/wujiang/tactical/heroes/common.py",
     "ae91d69648379b46c2ba6b994758232d8f56dddc47835c74835ca258ce9a83fc",
     "dcd232445cd063ce0532487213de9c5b4b0a5aae0674eb6731003c87e59b9bd0"),
    ("src/wujiang/tactical/heroes/mechanics/gladiator_core.py",
     "544fe4734d430785545d009a3adc3dec8b8f32df96a1786bd89ecac41ca1c461",
     "6228127a49299feb9e915ac107867795e2fb39dd7ea1377aad88b7161c54f475"),
    ("src/wujiang/tactical/heroes/mechanics/li.py",
     "a287617c5633315aaec22a8786eaa4e18340eff918482afcc8e02a86c581b762",
     "576522b4994c332f7dcb89f5559719eff94a3b1d2e5ae3c94ba63b8a65c032fd"),
    ("src/wujiang/tactical/heroes/mechanics/spartacus.py",
     "a9aa16026af5aadf95adf1652aa0337c2e6a71aae7e153773dde178ace7af294",
     "74d57e91f4b9674cb4b215e643eb0e67248f231319237fcc4f5634f262f087d6"),
    ("src/wujiang/tactical/heroes/opossum.py",
     "4cce390f646636f917a5137ee35611e46d60ed5121669c33631471dd8c3601b8",
     "22e98d627447a9180093bb54edf91abacf6e9fbdd94ba6de0cf6817a9e89535a"),
)
WHITE_HORN_ATTACK_LOCK_ANSWER_CHANGE = "SEM-R190-02-permanent-attack-lock"
WHITE_HORN_ATTACK_LOCK_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/white_horn_dragon.py",
     "c02e8c4bcda86ac38b8e343db1e4bb4824ab60276ec0e712be07ca875fdd3a6d",
     "3f701e5c143e8331c760d8590440ba79f94036e1ed221d0d12dfe659eddcd915"),
)
RACIAL_WEATHER_WINDOW_ANSWER_CHANGE = "AI-R187-01-three-action-slots"
RACIAL_WEATHER_WINDOW_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/mechanics/electric_wind.py",
     "42d2b6d43a0ee173404e6ec05f47e23a09ce0fc3808f6f4b223c76b14bb32fb5",
     "13a602a33c6eda7cdb0a7c8b106b3c85eb0321e00fdae7506b2fbc53828c036b"),
    ("src/wujiang/tactical/heroes/mechanics/racial_weather.py",
     "148fe8eab6fd3ef900f77938024991969904fb8a75c300aa932dca03e968dae6",
     "f7f0d1d4022d6997ff6de8e8df7aa338a9c3cdc00e59c0cc5fe62d23083a2a6a"),
    ("src/wujiang/tactical/rooms/ai_weather_scoring.py",
     "ea230a8e5e881dbc608a3928717bb4041405eb2c6d16165a75ae80452730bb4a",
     "d467bd1ba4fad2ae3eeb1b2ee7af019f34e5f13363c375577b106a92f89a805a"),
)
OPOSSUM_HANDOFF_ANSWER_CHANGE = "SEM-R186-01-handoff-own-turn"
OPOSSUM_HANDOFF_ANSWER_FIXES = (
    ("src/wujiang/tactical/heroes/excel_roster_data.py",
     "17fce9a0bd30c2dc76d28f6be25ec50c4e93cdff6cd7e82a9cb5aef90b5be5a7",
     "4aa221a1132f77a7db2162ee185fea33a99ff1a0af94cf270c0f6f94879b007a"),
    ("src/wujiang/tactical/heroes/opossum.py",
     "22e98d627447a9180093bb54edf91abacf6e9fbdd94ba6de0cf6817a9e89535a",
     "38ec7e1d96007fd15b7c3d817b7794bb2eceb6c392719bd7851c6de092ade3ae"),
)
SPARTACUS_NATIVE_FIX_CHANGE = 'R196-scoped-shatter-placement-swap-cooperation-and-ai'
SPARTACUS_NATIVE_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/spartacus.py',
     '74d57e91f4b9674cb4b215e643eb0e67248f231319237fcc4f5634f262f087d6',
     'f3ba77ea9aee6f82a3124b2cd03b9e09abaa1af5eb200a60e8367679aad81706'),
    ('src/wujiang/tactical/heroes/kits/excel_r196.py',
     '3d1e60a004e38b1fdc144c10033c40e8d37cc179241081d165250a84533e35a4',
     '19e9d43edc025536bda0c8bb5fd7d51010582849b96e91138792680961e3d15f'),
    ('src/wujiang/tactical/rooms/ai_decisions.py',
     'd497d185c35329f926c393ea273393f54bb581e6b029a5303941ac93a430974c',
     'e3d94324dde84c20b83acc995be670a3b5ac0ac13ff1d4500c1d64cbe21c3f5f'),
    ('data/武将yoo.xlsx',
     'f11b5765cb78248340e29bde1f9d0b41c5a04081a2274ae31c18117eca6a2d01',
     '4024ce789d5aeb6beceee805b78e2b33fc46f67e19581da6571d6a5ea1d07248'),
)
GLADIATOR_EYE_BIND_SWAP_CHANGE = 'R195-common-swap-respects-active-iro-eye-bind'
GLADIATOR_EYE_BIND_SWAP_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/gladiator_core.py',
     '6228127a49299feb9e915ac107867795e2fb39dd7ea1377aad88b7161c54f475',
     '2a8285b5931a3838678895db346644e8834e05f8538b6a568736e55ee9302f32'),
)
ALEXANDER_SWAP_RESCUE_CHANGE = 'R194-scoped-lethal-pierce-swap-rescue'
ALEXANDER_SWAP_RESCUE_FIXES = (
    ('src/wujiang/tactical/rooms/ai_skill_entry_scoring.py',
     '65cec7e8ee2d712454eeeaa0ba3d6e8fe50d1d68c52185910c146d37d0e60dac',
     '61cbbd13f747d89828bfe3dc3f9146a515131bd6ff87e1c0aa46bc6fa03aae30'),
)
ALEXANDER_NATIVE_FIX_CHANGE = 'R194-hurricane-segments-attack-swap-and-cooperation-clock'
ALEXANDER_NATIVE_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/alexander.py',
     'bb1f1dd376c0fa6a30527238e2e7c2653670993ab424120e279b512d53ac9669',
     '394958b47c71632abd5d64d840856fb574c41378f821bca8900c16c1172eea14'),
    ('src/wujiang/tactical/rooms/ai_skill_entry_scoring.py',
     '61cbbd13f747d89828bfe3dc3f9146a515131bd6ff87e1c0aa46bc6fa03aae30',
     'c62e8eb4281b2caeb830879fc4045cfa159b77ab2f176ff9f1f24688b61e429d'),
)
SEKTORU_SINGLE_FORMATION_FIX_CHANGE = 'R193-mandatory-single-formation-exact-choice'
SEKTORU_SINGLE_FORMATION_FIXES = (
    ('src/wujiang/tactical/rooms/ai_decisions.py',
     'e3d94324dde84c20b83acc995be670a3b5ac0ac13ff1d4500c1d64cbe21c3f5f',
     '1e6bb769effbc97c2a3fea6806c7e0673344bc8c3e7a572973114f1723fd40ea'),
)
SEKTORU_FORMATION_FIX_CHANGE = 'R193-formation-mounted-recipient-cancellation-and-casualty-value'
SEKTORU_FORMATION_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/sektoru.py',
     '984ccbb58172e6e92b5f96d0159dea36cc820e3c8efbf712f6bf824914c2a681',
     '40a741b2d63e51f4b19fc138ad04ffbc753d114aa3acb9ab3dfc08d4d7e16d0d'),
    ('src/wujiang/tactical/rooms/ai_decisions.py',
     '1e6bb769effbc97c2a3fea6806c7e0673344bc8c3e7a572973114f1723fd40ea',
     '88aca58b8c76baed0b98e84a987b266014035744df9948ec85b6f5779685eb20'),
)
SEKTORU_SOUL_COOPERATION_FIX_CHANGE = 'R193-soul-declared-recipients-and-cooperation-mana-clock'
SEKTORU_SOUL_COOPERATION_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/gladiator_core.py',
     '2a8285b5931a3838678895db346644e8834e05f8538b6a568736e55ee9302f32',
     'a5fe8805e936efa820b420faeedd585a505fc830f3634e37a06981394229baf6'),
    ('src/wujiang/tactical/heroes/mechanics/sektoru.py',
     '40a741b2d63e51f4b19fc138ad04ffbc753d114aa3acb9ab3dfc08d4d7e16d0d',
     '0a1831bd994cfa5e24a643fef3671bdfcf8ae5ef8f22cc0575b40e92bc7af620'),
)
ANDREW_ROTATION_COHORT_FIX_CHANGE = 'R192-andrew-rotation-cohort-casualty-value'
ANDREW_ROTATION_COHORT_FIXES = (
    ('src/wujiang/tactical/rooms/ai.py',
     'e15492885223627ffb38b91d5da39169263c8a307a9d353e75b08e60f08d8812',
     'c978c22305193f20b285d1578afca1aeefcf22edd3a619cd4aadddba2aba8fff'),
    ('src/wujiang/tactical/rooms/ai_decisions.py',
     '88aca58b8c76baed0b98e84a987b266014035744df9948ec85b6f5779685eb20',
     '1278fb389a300ac639afa0ba27d2e5cce947efed515f3c41268e19659a364847'),
    ('src/wujiang/tactical/rooms/ai_mobility_effect_scoring.py',
     'a6f9589ccb2d92af5a4dfa9798211855b7071102501ac89c30208b6c00d9eaf5',
     '189ab65c0dd33fb42b961105bbf57fdfe30509afca28a37d086549c8b2698ac1'),
)
ANDREW_ROAR_SCORE_FIX_CHANGE = 'R192-andrew-roar-real-delayed-harm-and-casualty-value'
ANDREW_ROAR_SCORE_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/gladiator_cooperation.py',
     '6d04637d0627df447d616cb4686175ed88d94fc0ed691d08de21da862404fcac',
     '362990c2443576f854f7c05f1284c29c72aefb8fdb545846818fce328a81dd41'),
    ('src/wujiang/tactical/rooms/ai_late_scoring.py',
     'e545e7b8a40d7914f03361347ea4e8e8a748c18341cfd475f718112dd1da7c5b',
     '8ee17ff22db4ac8dcc8f0ccde1370f54483351676878718c03690ce6cc3db261'),
)
ANDREW_ROTATION_FIX_CHANGE = 'R192-andrew-rotation-displacement-and-mounted-recipient'
ANDREW_ROTATION_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/gladiator_cooperation.py',
     '362990c2443576f854f7c05f1284c29c72aefb8fdb545846818fce328a81dd41',
     'fc6f1f8db9c141ffb1661aa8b0bac4a3c5b9e62156a01812f538d684af48655f'),
)
ANDREW_COOPERATION_FIX_CHANGE = 'R192-andrew-allied-cooperation-mana-cap-and-owner-slot'
ANDREW_COOPERATION_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/gladiator_cooperation.py',
     'fc6f1f8db9c141ffb1661aa8b0bac4a3c5b9e62156a01812f538d684af48655f',
     '3e99814b1815f1bcf39e412a5a9b269afa4be7ed7815b748118cf01379fc4f8c'),
)
GLADIATOR_DECLARATION_FIX_CHANGE = 'R191-gladiator-declared-area-physical-swap-and-cooperation'
GLADIATOR_DECLARATION_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/gladiator_core.py',
     'a5fe8805e936efa820b420faeedd585a505fc830f3634e37a06981394229baf6',
     '3c86f7cf1aef83eae4f6172cc19221f74ce65b8d20c563635b4c64f6cd9b9e70'),
    ('src/wujiang/tactical/heroes/mechanics/gladiator_cooperation.py',
     '3e99814b1815f1bcf39e412a5a9b269afa4be7ed7815b748118cf01379fc4f8c',
     'e3e4832161792ff974bddb5ae619d0389cbe0c2cbb3add141589f42a3e83171c'),
)
WHITE_HORN_LOCAL_FIX_CHANGE = 'R190-white-horn-declared-area-and-miracle-ai'
WHITE_HORN_LOCAL_FIXES = (
    ('src/wujiang/tactical/heroes/white_horn_dragon.py',
     '3f701e5c143e8331c760d8590440ba79f94036e1ed221d0d12dfe659eddcd915',
     'd1419073873d7e38f2c292e420a9153a59d470b875839f19c2ab42686430b0d3'),
)
STRAW_LOCAL_FIX_CHANGE = 'R189-actual-harm-turn-stop-and-corn-boundaries'
STRAW_LOCAL_FIXES = (
    ('src/wujiang/tactical/heroes/quick_strawman.py',
     'c3e41f881bcec88b06fda76ddd0e93a28527fec69f282d5f5e2b8f00d0ef708b',
     '21f8f6a43abfef43fb98186d3eca96e8e79396fdba6841bd60d3a26ad3002bab'),
)
JELA_LOCAL_FIX_CHANGE = 'R188-blast-casualty-scoring-and-companion-travel'
JELA_LOCAL_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/sanctuary.py',
     '92ebf2c4aa1f333033fbb77f5f0aa688a5af3ffc52081bffb7c1c8405200c1d7',
     '9c3a58101c2a9e667c9b5f682bceba60b1113c52bca61bc1fb7f7a2af2fd7e22'),
    ('src/wujiang/tactical/rooms/ai_mobility_effect_scoring.py',
     '189ab65c0dd33fb42b961105bbf57fdfe30509afca28a37d086549c8b2698ac1',
     '809c4309e905bc9a2cb8f3b0fb631d44b12393da1fa0887bc0e68483153d795f'),
    ('src/wujiang/tactical/heroes/leopard_man.py',
     '3f290e5c545054758d2cf39545099079e6d9456388b6851de36c477ee7806c60',
     'a94edbc4726e6150417d2898fc20556f28df8227a4adcf384c5b20bc6c47bef0'),
)
LOCKED_SHENSU_SCORE_CHANGE = 'R187-shensu-values-only-available-normal-movement'
LOCKED_SHENSU_SCORE_FIX = (
    'src/wujiang/tactical/heroes/common.py',
    'dcd232445cd063ce0532487213de9c5b4b0a5aae0674eb6731003c87e59b9bd0',
    'd0eb99b8bfc39670e0c9c3f2f0f66e6de992cc176868a8311489f7f2c11f7cef',
)
PANDEMONIUM_BREATH_AI_CHANGE = 'R187-pandemonium-native-breath-valuation'
PANDEMONIUM_BREATH_AI_FIXES = (
    ('src/wujiang/tactical/rooms/ai_weather_scoring.py',
     'd467bd1ba4fad2ae3eeb1b2ee7af019f34e5f13363c375577b106a92f89a805a',
     'b691765c4dad303330703c7d882bea5a8c56d3da9761afcb67d66f9d3fd1b79f'),
    ('src/wujiang/tactical/heroes/mechanics/racial_weather.py',
     'f7f0d1d4022d6997ff6de8e8df7aa338a9c3cdc00e59c0cc5fe62d23083a2a6a',
     'e7d0f8c7117713abab6e5a4e55208c6baca88b70e45e2c12f017ef9327264153'),
)
OPOSSUM_RULE_CHANGE = 'R186-opossum-signed-rules-and-ai'
OPOSSUM_RULE_FIXES = (
    (
        'src/wujiang/tactical/engine/core.py',
        'f1a5128cbd9a29ce033e45633c213f2f1a6e57b99506af1328f3fbba26a49bee',
        'e5de0d221825cf376b41f336843e3dd438428d9711d70578f7e4c7bbcf9154d9',
    ),
    (
        'src/wujiang/tactical/engine/battle_execution.py',
        'd0f81781b7e5d9133dc890dd85b5fea9c209af9aa66d1124863742921ba2ed6d',
        'fecacb3a054d244301ec9f6a08259229bc7050f042c84f1942385e130eaba44c',
    ),
    (
        'src/wujiang/tactical/heroes/opossum.py',
        '38ec7e1d96007fd15b7c3d817b7794bb2eceb6c392719bd7851c6de092ade3ae',
        '02829d891ecc011a1bd00b94160a44377779f73e81c2ad1c5f987048337aa98a',
    ),
)
BLAZING_SUN_IMMEDIATE_CHANGE = 'R173-approved-best-ready-attack-window'
BLAZING_SUN_IMMEDIATE_FIX = (
    'src/wujiang/tactical/rooms/ai_weather_scoring.py',
    'b691765c4dad303330703c7d882bea5a8c56d3da9761afcb67d66f9d3fd1b79f',
    '6c4bea06e2bf63bf900e96e92146f948cf267c49b80f36e8fa5f3132c7e1c278',
)
SEA_EMPEROR_APPROVED_AI_CHANGE = 'R176-approved-area-shortlist'
SEA_EMPEROR_APPROVED_AI_FIXES = (
    (
        'src/wujiang/tactical/heroes/sea_emperor.py',
        '887fe6385cc54711267f5a8b2bcbb53b84e50921ef00e8b303944be37fa474a6',
        'ca30959085b93e43ddceb56992cfcbfd8c2bbaabc68b55261a4e822746f8be7c',
    ),
    (
        'src/wujiang/tactical/rooms/ai_skill_candidates.py',
        '796e6b372f9e1b532f7c3b6f8b684127ccf0dc3644833f0e55bf9a7961a6aa49',
        'e7c8a5505e8e947c38ba3d4271fd592a80016979a46a1d8e44ea4e08ff315e94',
    ),
)
BLAZING_SUN_APPROVED_AI_CHANGE = 'R173-approved-sky-fire-action-slots'
BLAZING_SUN_APPROVED_AI_FIXES = (
    (
        'src/wujiang/tactical/engine/battle_turns.py',
        '847c10a6e85c86828db24af637a731e6f3fec6898a8871ce54b2b081ef23590d',
        '139a8aa6e17dd37bd0eeb143bd9048739fc51da66d0bbc6efbafd2026dbe2bf7',
    ),
    (
        'src/wujiang/tactical/heroes/mechanics/sunny_weather.py',
        'b8c50a8d00a3f941b3bebfa1ac360f3da62c04d21aaa28bf0f74d572afd94eb1',
        'cfecd5b39598000545420c1017f358517ac382003ec32348ea70d420605aaeb8',
    ),
    (
        'src/wujiang/tactical/rooms/ai_weather_scoring.py',
        '6c4bea06e2bf63bf900e96e92146f948cf267c49b80f36e8fa5f3132c7e1c278',
        '960f9697b4572a00c2ab72c4b7d674f31fb1ecd756bfb35ed33e649ae149f064',
    ),
    (
        'src/wujiang/tactical/rooms/ai_mobility_effect_scoring.py',
        '809c4309e905bc9a2cb8f3b0fb631d44b12393da1fa0887bc0e68483153d795f',
        'd49c1cf16cc2c52a510efbf1453fc0e1ac83d0a5cc5d22f76c2fca8383a1835f',
    ),
)
BEETLE_APPROVED_AI_CHANGE = 'R172-approved-spear-and-full-force-position-estimation'
BEETLE_APPROVED_AI_FIXES = (
    (
        'src/wujiang/tactical/heroes/mechanics/beetle.py',
        '62550310822685e2908577b65d0200907ec4ce1e82ef12118773264b76e7cee0',
        '5df8c5a1805459e7fee60041ff3dd9b16c1acf7f33dc4684eb0c60385f760b69',
    ),
    (
        'src/wujiang/tactical/rooms/ai_mobility_effect_scoring.py',
        'd49c1cf16cc2c52a510efbf1453fc0e1ac83d0a5cc5d22f76c2fca8383a1835f',
        '4ef5bb3a587d43320dc54eb22105b362bfbf29cee1786646eaa35f92d04b0cc8',
    ),
    (
        'src/wujiang/tactical/rooms/ai_effect_late_scoring.py',
        '031a06d77534e8bf05df9baf770f13e152576b45b8b7e237c6d679f0dca25594',
        '31f0a1ce9a65b28e85e1ebecf6f8119cb615d728ac353b1b46e776defefe359f',
    ),
)
ORCA_CRAFT_CHANGE = 'R185-shell-path-and-craft-rules'
ORCA_CRAFT_FIX = (
    'src/wujiang/tactical/heroes/orca_ship.py',
    'bf09cf3473721b8c35ec50e292f14ee2075c69a9a499da550a084928fb6114c0',
    '7612e6f3356034684e41d73a351867ea67a8d2e0786084f4148dcf1a87bff4b4',
)
ASHIGARU_GATHER_CHANGE = 'R184-gather-movement-eligibility-and-declared-cells'
ASHIGARU_GATHER_FIX = (
    'src/wujiang/tactical/heroes/ashigaru.py',
    'e64c67210f26e0f228725bbc3b4f31b9c66803d31bf77031c0048ee5094b4b44',
    '5975a13941166f091e24e5e433bde83ba0d9e2dd6cfa69a9d54bf180b4ef530b',
)
NIZO_JUSTICE_CHANGE = 'R183-justice-uses-its-two-new-attack-opportunities'
NIZO_JUSTICE_FIX = (
    'src/wujiang/tactical/heroes/nizo.py',
    '84949d9908ab2daed6fec2024eb5126952161a31189d9a058138df2568458060',
    '12f6ebccc3cdd45ab25abcf9e69445bd23499f73b190e5bfe4a2d2a854fcff49',
)
FIREGATE_RULE_CHANGE = 'R182-clan-mana-clamp-and-formal-detonation-rules'
FIREGATE_RULE_FIX = (
    'src/wujiang/tactical/heroes/firegate.py',
    'cc98270f1befb021186aade57d7332aaff2192788a7decf9e1963ff9247f1255',
    '767da7115a8e34f5c5b98cbcaa6adf62865e8104aa7a39115bb359c87f7b68ee',
)
IRO_EYE_AND_PIERCE_FIXES = (
    ('src/wujiang/tactical/heroes/iro.py',
     'ef48d46a6ff02b0172a42fdc16d7385819e49f76fb8bde961eda6c627f869e5a',
     'c7e0734e6cfbfa3e461d4407bd2f075f7cfe36ff8d35c1d02bffc576f41a1c53'),
    ('src/wujiang/tactical/heroes/kits/excel_r181.py',
     'd57b402cc4ca6fe35d310ac8e7a8c0d6657aa87c44c40002ef84b8c394eed983',
     '5b1f2cf572e629a8000e76458904617c79f502e0a82c343fdb08347fa1f7c5f2'),
)


@cache
def iro_reviewed_yaichi_receipts():
    # The previously pinned cohorts and these 33 Yaichi receipts were all
    # rescreened for Iro/Eye in their signed boards and executed test scope.
    data = Path(__file__).with_name('hero_audit_r181_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '51feebd284d83dd09aa22881f188548afeb9fc3d6bb9b01e35086071d74f7a9a':
        raise RuntimeError('R181 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def firegate_reviewed_disjoint_receipts():
    # Each signature was current before the Firegate edit and was screened
    # using its signed artifacts and exact executed test scope. The single
    # Ziyan receipt supplies two shared Pierce assertions for Iro.
    data = Path(__file__).with_name('hero_audit_r182_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'e9d4bc96fb605b1ecb3bd231a1323759119bfa30adff11ca44301cc4e4ce90e5':
        raise RuntimeError('R182 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def nizo_reviewed_disjoint_receipts():
    # The signed tests and saved boards omit Nizo. Retain the one shared
    # Ziyan Pierce receipt as well as receipts from the earlier gates.
    data = Path(__file__).with_name('hero_audit_r183_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '4fb898daa5dfd94d37914501cf26ba1edc5c49292d5fefdd9099a8908c1061e6':
        raise RuntimeError('R183 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def ashigaru_reviewed_disjoint_receipts():
    # The earlier gates and the one shared Pierce case used signed tests
    # and boards without Ashigaru or the revised Gather behavior.
    data = Path(__file__).with_name('hero_audit_r184_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '60775dd7170d67fbbee20e4c217b895cc526b30bf651a7b37817b8ae8002e86c':
        raise RuntimeError('R184 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def orca_reviewed_disjoint_receipts():
    # The earlier gates and shared Pierce case did not contain the Orca carrier
    # or craft in the reviewed test sources or signed battle snapshots.
    data = Path(__file__).with_name('hero_audit_r185_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '739461ce5d6933684969de9e39ca415fe5471ef7a431f5420a9f1e6aacafcfe1':
        raise RuntimeError('R185 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def beetle_reviewed_prior_receipts():
    # Earlier gates use reviewed signatures. The few boards that contain
    # R172 use its unchanged rules or Sword tag, without its updated AI.
    data = Path(__file__).with_name('hero_audit_r172_approved_ai_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '08d7d72cbea82b1b980b24a066aacaa0ab4a646e23ba0f5f81eab4cef2a10f36':
        raise RuntimeError('R172 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def blazing_sun_reviewed_prior_receipts():
    # Full SHA and selector checks admit only evidence reviewed against
    # the opt-in Sky Fire scorer. Live turn filtering and every other
    # weather scorer are unchanged. The Sea Emperor linked fixture used
    # Fire Vortex and formal turns, with no Sky Fire or AI selection.
    data = Path(__file__).with_name('hero_audit_r173_approved_ai_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '9fb6eea9c046858bf315635e3da594aeabc1a05e6865a6edad536c5766c35b56':
        raise RuntimeError('R173 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def sea_emperor_shortlist_reviewed_prior_receipts():
    # The shortlist is owned by R176 and reached only by its two area spells.
    # Orca uses generic Water Wave. The R178 shared board uses R176 only
    # as a manually reacting Knockback defender, so its evidence carries.
    data = Path(__file__).with_name('hero_audit_r176_approved_ai_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '08675b0dd5e9bd6ec74fd176812185815ab842e23765d217fc8b0ddfe084dc3d':
        raise RuntimeError('R176 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def blazing_sun_immediate_reviewed_prior_receipts():
    # Only Sky Fire reachably uses the changed window estimate. The linked
    # R176 receipt uses a manually declared Fire Vortex and formal turns.
    data = Path(__file__).with_name('hero_audit_r173_immediate_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '7f13ab263abe2b2d4083566b9018bb1530095bc3500dcfaced3fc296d46ffc39':
        raise RuntimeError('R173 immediate reviewed receipt inventory changed')
    return json.loads(data)


@cache
def opossum_reviewed_prior_receipts():
    # Exact signed scope verified against the R186 fixes and unchanged shared defaults.
    data = Path(__file__).with_name('hero_audit_r186_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'cdcfe155fc11b67f06840ac569931cc5440b0f75b6e38ca6c9892206e7c9f94a':
        raise RuntimeError('R186 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def pandemonium_breath_reviewed_prior_receipts():
    # Only the Pandemonium weather action opts into the additional stationary
    # Dragon Breath score. These receipts cannot reach that scored action.
    data = Path(__file__).with_name('hero_audit_r187_breath_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '57a3a90f979cad1bed16e6b9397b740497c19f80bed041360ed0a514e88f2773':
        raise RuntimeError('R187 Dragon Breath reviewed receipt inventory changed')
    return json.loads(data)


@cache
def locked_shensu_reviewed_prior_receipts():
    # Legal candidates and settlement are unchanged. The added guard only
    # lowers the score of a currently locked unit whose Shensu was unusable
    # for moving. Any affected rule-case winner was a different positive skill.
    data = Path(__file__).with_name('hero_audit_r187_shensu_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'b6c04e56e90305c99d13dba58c129879157db78ed84bb1e2be518ca4a2293207':
        raise RuntimeError('R187 Shensu reviewed receipt inventory changed')
    return json.loads(data)


@cache
def jela_local_reviewed_prior_receipts():
    # Ordinary R18 and formal native blast effects retain their behavior.
    # These exact receipts did not score a changed blast or travel, or restore a donor.
    data = Path(__file__).with_name('hero_audit_r188_local_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'eeed68a99d270e72abef8b9aa9b5ad7a9049fcb02b9362af6ce95a13412c4fa8':
        raise RuntimeError('R188 local reviewed receipt inventory changed')
    return json.loads(data)


@cache
def straw_local_reviewed_prior_receipts():
    # Only the R189 native skills and damage trigger can access these changes.
    # Every reviewed signed board or exact case scope excludes those objects.
    data = Path(__file__).with_name('hero_audit_r189_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '0a90f3e87f896d7c4d37d0043334ccb28664e6f21b3bff5688d39b116a9f2593':
        raise RuntimeError('R189 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def white_horn_local_reviewed_prior_receipts():
    # Only the R190 native Miracle, Drill and Gales can access these changes.
    # Eight R154 boards use R190 as recipient or background without scoring or executing the patched actions.
    data = Path(__file__).with_name('hero_audit_r190_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'd55f84709e0376f52c4cee8e21946540ea699bed93f1e6b68b39c46208ef8474':
        raise RuntimeError('R190 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def gladiator_declaration_reviewed_prior_receipts():
    # Exact reviewed prior receipts exclude changed Gladiator settlement or cooperation access.
    data = Path(__file__).with_name('hero_audit_r191_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '3c9d6f14e2dabfdd8d0263f2dda07967b0918734ada1c5e5356a71d1eef8a1de':
        raise RuntimeError('R191 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def andrew_cooperation_reviewed_prior_receipts():
    # Exact earlier receipts reviewed for disjoint Andrew allied cooperation behavior.
    data = Path(__file__).with_name('hero_audit_r192_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '2ddb8586e0c42495cb7298c9ea068a59ebda9dd2d88ade7b851ca2ece6a1f4a6':
        raise RuntimeError('R192 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def sektoru_soul_cooperation_reviewed_prior_receipts():
    # Exact prior receipts screened for R193 Soul and allied cooperation usage.
    data = Path(__file__).with_name('hero_audit_r193_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'fce4004a2580b5e1eb577eed92ec1308f000f2f9b83ab81ee30a059d2b365a99':
        raise RuntimeError('R193 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def dao_sword_area_answer_prior_receipts():
    # Exact receipts checked for absence of the changed summoned Dao sword area attack.
    data = Path(__file__).with_name("hero_audit_r162_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "a8be63044b29ed94306fe1eaf2ae89a2f70fdcedcfec32839551e2dbafe41dd2":
        raise RuntimeError("R162 answered receipt inventory changed")
    return json.loads(data)


@cache
def gale_lines_answer_prior_receipts():
    # Exact receipts checked for absence of the changed Gale shortlist.
    data = Path(__file__).with_name("hero_audit_r195_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "d67a351581f252c0750f101064df03c76ae7ad1a777776b8e991637620468df3":
        raise RuntimeError("R195 answered receipt inventory changed")
    return json.loads(data)


@cache
def alexander_position_answer_prior_receipts():
    # Exact receipts checked for absence of the changed Alexander attack-swap scoring paths.
    data = Path(__file__).with_name("hero_audit_r194_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "47a2f65f8500fed2064fdc3bb341e73cbf6efaa92c1a56c72707127345d4f4a4":
        raise RuntimeError("R194 answered receipt inventory changed")
    return json.loads(data)


@cache
def sektoru_position_answer_prior_receipts():
    # Exact receipts checked for absence of the changed Sektoru formation scoring path.
    data = Path(__file__).with_name("hero_audit_r193_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "8394814620013e9258cbc21413337375d780f9ee93d1ac625ccc1e191b3554e8":
        raise RuntimeError("R193 answered receipt inventory changed")
    return json.loads(data)


@cache
def andrew_position_answer_prior_receipts():
    # Exact receipts checked for absence of a changed Andrew reaction or rotation scoring path.
    data = Path(__file__).with_name("hero_audit_r192_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "75e0cd83bd346ebf0c020c9ac58bf2a7be1c72f8989a92288e5f029f00535272":
        raise RuntimeError("R192 answered receipt inventory changed")
    return json.loads(data)


@cache
def allied_magic_displacement_prior_receipts():
    # Exact receipts checked for the absence of an interacting magic-immune skill move or the scoped Claw planner.
    data = Path(__file__).with_name("hero_audit_r191_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "7fc8f41af96b6420497a97dc78b4421266791f38ab04a388341c0e65a8dffc15":
        raise RuntimeError("R191 answered receipt inventory changed")
    return json.loads(data)


@cache
def white_horn_attack_lock_prior_receipts():
    # Exact receipts checked for the absence of the three scoped White Horn native actions.
    data = Path(__file__).with_name("hero_audit_r190_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "0aa8b8bdc9afa696d20fd77bae7d2869d1f1f3e38720a3878169b01e6497c855":
        raise RuntimeError("R190 answered receipt inventory changed")
    return json.loads(data)


@cache
def racial_weather_window_prior_receipts():
    # Exact receipts checked for the absence of the two scoped weather choices.
    data = Path(__file__).with_name("hero_audit_r187_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "defdbb2ec14853f369773ee5c814241735ea85d67f99dcaae7c7a839268cf72c":
        raise RuntimeError("R187 answered receipt inventory changed")
    return json.loads(data)


@cache
def opossum_handoff_answer_prior_receipts():
    # Exact receipts checked for the absence of the opossum and its handoff.
    data = Path(__file__).with_name("hero_audit_r186_answered_prior_receipts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != "9733577ce1973c7d7b9a433cd4c055db5a699e8531dbfc92c2cf83dedc7b8d7e":
        raise RuntimeError("R186 answered receipt inventory changed")
    return json.loads(data)


@cache
def spartacus_native_reviewed_prior_receipts():
    # Exact prior receipts checked for any R196 actor, native action or effect.
    data = Path(__file__).with_name('hero_audit_r196_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '1e4a71166872c42162a62ababcf436d97f16278a8afac0667e83991da59635af':
        raise RuntimeError('R196 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def gladiator_eye_bind_swap_reviewed_prior_receipts():
    # Exact prior receipts screened for either shared swap participant being Eye-bound.
    data = Path(__file__).with_name('hero_audit_r195_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '6df65041c84d73f1ae8809f6c6df44d9e86477b5962b084c9ea1e59de7afc879':
        raise RuntimeError('R195 reviewed receipt inventory changed')
    return json.loads(data)


@cache
def alexander_native_reviewed_prior_receipts():
    # Exact prior receipts screened for R194 Hurricane, swap and allied movement usage.
    data = Path(__file__).with_name('hero_audit_r194_prior_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'ff7c1f10bffa91b97a5a9d6292a03f94ad28305b026d4d25e397b95d0bc3b708':
        raise RuntimeError('R194 reviewed receipt inventory changed')
    return json.loads(data)


OFFICE_OWNER_FILE_CHANGE = 'audit-source-walk-ignores-office-owner-files'
OFFICE_OWNER_FILE_FIX = (
    'src/wujiang/tools/ai_stress.py',
    'b62168196e5f0474d1313e17323436ba8c988b81a32e4049c0b24b513272e8b1',
    '4cc9196ee45b48d2701ba68acbee6ef020d096a4ed49b56487f3b7cc1b91b1bf',
)
ZIYAN_WORKBOOK_DUEL_CLOCK_CHANGE = 'R177-worksheet-changes-exclusive-damage-to-three-turns'
ZIYAN_WORKBOOK_DUEL_CLOCK_FIX = (
    'data/武将yoo.xlsx',
    '4024ce789d5aeb6beceee805b78e2b33fc46f67e19581da6571d6a5ea1d07248',
    'bcadcb5f2e8a5938d24a80d2bd6a456a11e427886b878cfd4667e353cf61802e',
)
# The only changed stored value was 最新武将!K177. The following R177
# selectors were reviewed on their exact receipts: their assertions cover
# separate abilities or reach only the start and first window of the duel.
ZIYAN_UNCHANGED_AFTER_WORKBOOK = {
    'inventory', 'dark_steed', 'red_lion_change', 'banner_march',
    'conspiracy_shield', 'chain_pull', 'pierce',
    'ziyan-horse-choice', 'ziyan-horse-entry', 'ziyan-horse-footprint',
    'ziyan-horse-recharge', 'ziyan-horse-follow-ai', 'ziyan-red-lion',
    'ziyan-banner', 'ziyan-shield-die', 'ziyan-shield-pull', 'ziyan-castle-move',
    'ziyan-castle-dedup', 'ziyan-common-pierce', 'ziyan-common-protection',
    'ziyan-common-arc', 'ziyan-common-chain', 'ziyan-duel-arc',
    'ziyan-duel-choice', 'ziyan-duel-evasion', 'ziyan-duel-pass-observed',
}


@cache
def yaichi_reviewed_receipts():
    # Earlier cohorts had no Yaichi or wood fence in the selected tests or
    # signed boards. Only previously applicable green receipts were screened.
    # Local V0 controls did not rely on the changed cleanup, selection or
    # availability. The six V1 records never exercised the getattr fallback.
    # Local V2 wood and chain results do not rely on the reverted direct score.
    data = Path(__file__).with_name('hero_audit_r180_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'f979d697e39a003fb665439a713d1b3a6b7e5a42f01f1bda857bc88cd48ee06d':
        raise RuntimeError('R180 reviewed receipt inventory changed')
    return json.loads(data)


SPEAR_LEFT_RULE_CHANGE = 'R179-rush-receipts-shields-and-dance-reaction-metadata'
SPEAR_LEFT_RULE_FIXES = (
    ('src/wujiang/tactical/heroes/spear_left.py',
     'f92618613407069db057525ab8cbfa2d0587991018b8f1e9d3edcace40a1734f',
     'c25f6b2acc3a6ea2a9cf6bba8bef6236eb8ec01ac287388eb5564a4b0dc1a488'),
    ('src/wujiang/tactical/engine/core.py',
     'e5de0d221825cf376b41f336843e3dd438428d9711d70578f7e4c7bbcf9154d9',
     '29ddf9ce948ab17d1ff0fc8af0633bb5233edf7de80b765a4ec233d4a899f9ac'),
    ('src/wujiang/tactical/engine/battle_reactions.py',
     '3d1a472e74e14ef619ddab8f3f3ac35d2dd40467bc60019d402023aec347c60f',
     '3b7bd86a191a7c4d4f42b308d7d03466f86f29e6c7e17feb1ea4b462634af7f0'),
    ('src/wujiang/tactical/engine/battle_units.py',
     '15969a89ce44ab53c591bb82abbf776925b1c9e6d461aff536381687ac9fd3a1',
     '7779c98f0161f50639c12f12c7e64a2bfdb6bc1e7a84b34be28df894ed81f670'),
)
SPEAR_LEFT_RUSH_RANK_CHANGE = 'R179-ranks-profitable-rush-before-the-candidate-limit'
SPEAR_LEFT_RUSH_RANK_FIX = (
    SPEAR_LEFT_RULE_FIXES[0][0],
    '9cee3fa26737b57694300e72a90e3e391c6100cbbf822f5b1a8c65bb4779155d',
    SPEAR_LEFT_RULE_FIXES[0][1],
)


@cache
def spear_left_reviewed_receipts():
    # The R177/R178 exact inventories were rescreened for R179. In the three
    # R178 Time Stop packets with an R179 unit, the ally contributes only its
    # name/speed. It never acts and any reaction to the normal attack is skipped.
    # Local V1 Rush measurements share the 48-payload corridor. The Shensu
    # input has no profitable Rush payload; other skills and reactive cases do
    # not rely on the candidate prefix. The open-board red is excluded.
    data = Path(__file__).with_name('hero_audit_r179_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'ff56e8aee552849e5757cbe630a56023317e2ab98a599d8909d6943625ecae21':
        raise RuntimeError('R179 reviewed receipt inventory changed')
    return json.loads(data)


ZANCI_AMBUSH_CHANGE = 'R178-ambush-anchor-footprint-and-declared-ring'
ZANCI_AMBUSH_FIX = (
    'src/wujiang/tactical/heroes/zanci.py',
    '25736dff419a5d5ce2d38ac5dcdea3f893e1a7dd3010898cd93184d4d82eda45',
    'ed639c3031bc9a1f7f1b9a52a208a9e3f513e066f8dfb5c409407c71bb891f7b',
)
ZANCI_ATTACK_CHANGE = 'R178-arc-value-shield-recoil-and-half-pierce-chain'
ZANCI_ATTACK_FIXES = (
    (ZANCI_AMBUSH_FIX[0], '3c76791adb57dbae630b9939ef10dc1c9bd5ba6d1198e29a17d321c4658a02bf',
     ZANCI_AMBUSH_FIX[1]),
    ('src/wujiang/tactical/heroes/kits/excel_r178.py',
     'c6d300cf3a6b15c8a9918d08e1e7484c045a9927a704fc48015128d9246ea94e',
     '184ab1cc8f8dad15137027135e6b6648a9155c2fc490d66c16f9089f6d5b1a2d'),
)


@cache
def zanci_reviewed_receipts():
    # The earlier exact R177 disjoint inventory was audited again for R178.
    # This file covers the additional R177 cohort and the limited R178 V1
    # cases with no changed selection or shield outcome. Fresh arc choices,
    # hot evasion, the sword bond and inventory still require current evidence.
    data = Path(__file__).with_name('hero_audit_r178_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '98a82118e6bf5f53fd55b09ba6b5193128ce828419067b33349fd4cae9c797b3':
        raise RuntimeError('R178 reviewed receipt inventory changed')
    return json.loads(data)


ZIYAN_MOUNT_CHANGE = 'R177-mounted-entry-footprint-recall-and-destruction'
ZIYAN_MOUNT_FIXES = (
    ('src/wujiang/tactical/heroes/ziyan_general.py',
     '3c4ccfdb72c06822c0fe15c8304d81d15b404f35cdca6793e6313bf7cd2b1df6',
     '7f6f467e31caf9c2e0c7fec2ee4c64d1adf6b7e630c34ce2eac85ab3ecf46cf9'),
    ('src/wujiang/tactical/heroes/kits/excel_r177.py',
     'd18563565a9cc5a05b5dcefbd8f244ab1f6da7d0f0fc0d0a79dcdeca897f3169',
     'ac7ba064257c24ed600ac283768b60c320e715e99f40f952d27bbf2c861233e5'),
)
ZIYAN_ARC_CHANGE = 'R177-locks-area-attacks-to-the-duel-opponent'
ZIYAN_ARC_FIXES = (
    (ZIYAN_MOUNT_FIXES[0][0], '3963f1276821296db2bed6316ed0d26965fe9135b92a315c971e537ccc726efd',
     ZIYAN_MOUNT_FIXES[0][1]),
    ('src/wujiang/tactical/engine/battle_declarations.py',
     '0c18f27c25fd79304baff9636865165c11ce43ffcb93b7fceacf97d9d21fe8e6',
     'f7277454431936569421052ea518abff9427514180dd5008ede8cb77dc21cdf7'),
)
ZIYAN_SCOPED_ARC_CHANGE = 'R177-opt-in-duel-recipients-and-immobile-banner-score'
ZIYAN_SCOPED_ARC_FIXES = (
    (ZIYAN_ARC_FIXES[0][0], '335fe0de91c3f3329d9834ad640e244ca2379c3e08d46f2962aa1ffbdcf3449a',
     ZIYAN_ARC_FIXES[0][1]),
    (ZIYAN_ARC_FIXES[1][0], '952e054b0d41015211f06f2873385967481e3bc22261ce47e076763000b5de60',
     ZIYAN_ARC_FIXES[1][1]),
)


@cache
def ziyan_reviewed_receipts():
    # Exact packets from the 21 published cohorts. Their fixtures exclude
    # R177, the named mount and the R060 area-declaration provider. These
    # labels only admit crossing the R177 stages of otherwise signed receipts.
    data = Path(__file__).with_name('hero_audit_r177_receipts.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != '53931f091d21e18ae3885e06d420f05cea96b55b7671843273cad8c4c6030bde':
        raise RuntimeError('R177 reviewed receipt inventory changed')
    return json.loads(data)


SEA_EMPEROR_RULE_CHANGE = 'R176-only-sea-entitlement-and-real-area-damage-score'
SEA_EMPEROR_RULE_FIX = (
    'src/wujiang/tactical/heroes/sea_emperor.py',
    'ca30959085b93e43ddceb56992cfcbfd8c2bbaabc68b55261a4e822746f8be7c',
    'e7292dccb92fdb8a128fe2e3ada1fa7fde6c505ffd643ae023a8c463d49b25dd',
)
# No Sea Emperor or Sea Spine Fish occurs in these signed Hope timing boards.
SEA_EMPEROR_DISJOINT_HOPE_INPUTS = {
    ('full', None): '2a3d1bb2f46623d953c8ee483f48389d56f9e8ef7d46960b170afcb5f637f6f9',
    ('skill', 'hope_ultimate'): '2a3d1bb2f46623d953c8ee483f48389d56f9e8ef7d46960b170afcb5f637f6f9',
    ('skill', 'hope_flash'): '9a9e5753c05b76cdc27afd28b90b1bcc5da70610ae050ad9d70450caf52f438c',
    ('skill', 'hope_lightning_emperor'): '318d9bf5972833b597b96be93229a02cc32d8504d861dc701cb7aeda8b3071be',
    ('skill', 'hope_victory_sword'): '512e9933f3c5269935606cf6157d41bd0a8f28aee98f7f5b759b5427aae057de',
    ('skill', 'drain_mana'): '6339880e28825b4c8c4e80d1316cd4e8f0f4e6c7fa6df474547e56de59a07666',
    ('skill', 'harden'): '904dced3d13156c5e13e40499c7c4f1a9581a7196eb9819db3165c5465ad9e88',
    ('skill', 'fly_leap'): 'fd675a7a7e8af91ce365753b638483192a931e387d36906260b6fddceda118f8',
    ('skill', 'pierce'): 'cfe806ac134934d3d81eb647498522f8132fb75811d1bf0d45f91a810b67602c',
}
# The dry fish board offers neither area spell. The manual area case uses
# ordinary evasion on both declarations. Knockback is an unrelated reaction.
SEA_EMPEROR_UNCHANGED_RULES = {
    'sea-fish-choice': 'hero_audit_sea_fish.SeaFishAudit.standard_summons_on_the_near_side_and_fish_fights_next_owner_turn',
    'sea-area-recipients': 'hero_audit_sea_common.SeaCommonAudit.areas_keep_only_declared_recipients_still_inside',
    'sea-knockback-choice': 'hero_audit_sea_common.SeaCommonAudit.knockback_shields_and_pushes_in_the_real_enemy_window',
}
# Earlier directed fixtures and measurement inputs admitted by the Sea
# bridge were reviewed for leftover ordinary shields after a late response.
# Gold Horn uses Hell Pressure in an ordinary action window. The retained
# Rock God boards do not finish a turn with a late Knockback response.
TURN_END_ORDINARY_SHIELD_REVIEWED_HEROES = {
    'excel_r078', 'excel_r145', 'excel_r147', 'excel_r148', 'excel_r149',
    'excel_r150', 'excel_r151', 'excel_r154', 'excel_r155', 'excel_r166',
    'excel_r167', 'excel_r168', 'excel_r169', 'excel_r170', 'excel_r171',
    'excel_r172', 'excel_r173', 'excel_r174', 'excel_r175', 'excel_r224',
}
TURN_END_ORDINARY_SHIELD_SEA_RULES = {
    **SEA_EMPEROR_UNCHANGED_RULES,
    'sea-atlantis-choice': 'hero_audit_sea_weather.SeaWeatherAudit.atlantis_adds_global_sea_and_outlasts_local_weather',
    'sea-natural-clock': 'hero_audit_sea_weather.SeaWeatherAudit.natural_mana_and_sea_free_skill_follow_only_the_owners_turn',
    'sea-wave-choice': 'hero_audit_sea_common.SeaCommonAudit.wave_hits_remote_targets_with_paid_and_clipped_limits',
    'sea-bomb-choice': 'hero_audit_sea_common.SeaCommonAudit.bomb_chooses_the_full_long_rectangle_once',
    'sea-fish-clock': 'hero_audit_sea_fish.SeaFishAudit.intrinsic_free_charge_and_sea_slot_are_spent_independently',
    'sea-global-mix': 'hero_audit_sea_weather.SeaWeatherAudit.coexisting_weather_does_not_grant_the_only_sea_free_skill',
    'sea-local-mix': 'hero_audit_sea_entitlement.SeaEntitlementAudit.local_nonsea_weather_blocks_only_inside_its_coverage',
    'sea-free-wave': 'hero_audit_sea_entitlement.SeaEntitlementAudit.free_wave_adds_one_real_cast_without_spending_the_two_paid_uses',
    'sea-wave-lethal': 'hero_audit_sea_entitlement.SeaEntitlementAudit.standard_values_a_wave_whose_real_sea_bonus_makes_it_lethal',
    'sea-area-defense': 'hero_audit_sea_defense.SeaDefenseAudit.standard_defender_protects_against_both_area_skills',
    'sea-fish-follow': 'hero_audit_sea_fish_ai.SeaFishAIAudit.standard_moves_the_summoned_fish_then_attacks_at_range',
    'sea-fish-hold': 'hero_audit_sea_fish_ai.SeaFishAIAudit.standard_uses_an_existing_fish_instead_of_adding_a_fourth',
    'sea-free-gates': 'hero_audit_sea_gates.SeaFreeGates.the_free_slot_cannot_bypass_skill_ban_cooldown_or_spent_ultimate',
    # Fire Vortex applies field damage and spends this new shield before cleanup.
    'sea-knockback-late': 'hero_audit_sea_knockback_edges.SeaKnockbackEdges.late_knockback_respects_an_occupied_cell_and_drops_the_unused_shield',
}
SACRED_MAGUS_RIDER_FIX = (
    'src/wujiang/tactical/heroes/sacred_magus_king.py',
    '2c90a425b8241d8049abcd1b8b62b490f6202356812949e9cdd7cfc9819609dd',
    '9d27964013048e6e2ba14a0fc987d382a87ce3123c9faa10461ce111034cb5f6',
)
SACRED_MAGUS_RULE_FIXES = (
    (SACRED_MAGUS_RIDER_FIX[0], SACRED_MAGUS_RIDER_FIX[2],
     'b4d5f7cd2e2241a53a59b122855f7dc4af9df5db836b9f8de21a0bd3700c04f5'),
    ('src/wujiang/tactical/heroes/grand_magus_astrasa.py',
     '2563b7eab4663acbcf8c4f6b93452a2c46af08397da041b678c98df3f91f81b1',
     '8343ee105dbc45f0085dbb882e6f9740160ba79d006eb63b8ac71026cee2f197'),
    ('src/wujiang/tactical/heroes/magus_cleric.py',
     '190315024d160bae818e0fcb65ae515a05ca6420509dc8ddce82a2c8b03ccf0f',
     'cf01a1f89871d5cf64e3c48d53874eb927677a48000644af283fb2a3d035ff11'),
)
SACRED_MAGUS_CHANGED_USERS = {'excel_r054', 'excel_r169', 'excel_r361', 'sacred_magus_beast'}
SACRED_MAGUS_INDEPENDENT_RULES = {
    'magus-shield-choice': 'hero_audit_sacred_magus_defenses.SacredMagusDefenses.magic_shield_saves_the_exposed_ally',
    'magus-shield-targets': 'hero_audit_sacred_magus_defenses.SacredMagusDefenses.magic_shield_targets_and_piercing_window',
    'magus-dice-choice': 'hero_audit_sacred_magus_arcana.SacredMagusArcana.standard_recovers_missing_mana_without_previewing_the_die',
    'magus-ice-passage': 'hero_audit_sacred_magus_ice.SacredMagusIceAudit.owner_and_summon_cross_terrain_and_others_cannot',
    'magus-ice-rules': 'hero_audit_sacred_magus_ice.SacredMagusIceAudit.shape_damage_new_terrain_and_own_turn_reset',
    'magus-mage-wall-choice': 'hero_audit_sacred_magus_defenses.SacredMagusDefenses.standard_prefers_mage_wall_to_shields_against_piercing',
    'magus-burst-choice': 'hero_audit_sacred_magus_arcana.SacredMagusArcana.standard_bursts_three_hostiles_without_the_friendly_casualty',
    'magus-blink-choice': 'hero_audit_sacred_magus_arcana.SacredMagusArcana.standard_blinks_out_of_reach_when_normal_move_is_spent',
}
# No named summon or clone attempts to ride on these reviewed cases and boards.
SACRED_MAGUS_RIDER_DISJOINT_RULES = {
    **SACRED_MAGUS_INDEPENDENT_RULES,
    'magus-beast-entry': 'hero_audit_sacred_magus_beast.SacredMagusBeastAudit.entry_turn_beast_can_attack_and_standard_places_it_to_feed_mana',
    'magus-beast-cadence': 'hero_audit_sacred_magus_beast.SacredMagusBeastAudit.two_owner_turns_reset_free_use_without_waiving_paid_casts',
    'magus-beast-owner-clock': 'hero_audit_sacred_magus_beast.SacredMagusBeastAudit.only_owner_start_prunes_a_mounted_choice_and_owner_death_removes_it',
    'magus-beast-owner-ice': 'hero_audit_sacred_magus_beast.SacredMagusBeastAudit.owner_ice_accepts_a_real_summon_but_foreign_ice_does_not',
    'magus-ice-receipts': 'hero_audit_sacred_magus_ice_receipts.SacredMagusIceReceipts.only_original_staying_recipients_are_hurt_but_terrain_checks_current_occupants',
    'magus-ice-choice': 'hero_audit_sacred_magus_ice.SacredMagusIceAudit.standard_casts_and_carries_mount_into_the_ice_opening',
    'magus-burst-receipts': 'hero_audit_sacred_magus_arcana.SacredMagusArcana.burst_only_hurts_original_recipients_that_stay_in_area',
    'magus-mage-wall-mounted': 'hero_audit_sacred_magus_defenses.SacredMagusDefenses.mage_wall_distinguishes_mounted_rider_from_beast',
}
SACRED_MAGUS_RIDER_DISJOINT_INPUTS = {
    ('skill', 'ice_wall_summon'): '1eb5cf5283869ab20da515da0c80c50855c56664086fac837f9afdc8651c28b1',
    ('skill', 'magic_beast'): 'ef4f9da6ce0d08a697c06962b38320b42f45c7b04fffb77e88e700deea81cac2',
    ('skill', 'dimension_burst'): 'd5abc76b8a92131cdedeea7f1556ae9e884d1e968cb121394b62eb4b44015039',
    ('skill', 'magic_attraction'): 'e3d29b69fd13127da8d523f69b0c7148b220ffcfbe59e11902a59809cd31e628',
    ('skill', 'magic_shield'): 'b7fb611bdc5576bea64878c6ceb4977eb03948899e77bb8c33d251086a9d27dc',
    ('skill', 'astrasa_mage_wall'): '5b56b4a12e4240865bdb464427c087f3ce2d809af5de098e3d1bfc5dd61651d6',
    ('skill', 'sacred_blink'): 'd4972cc409609b7a5619991a8ce142fc88c1d14f14d303119e8155c3ece9852c',
    ('full', None): 'd4972cc409609b7a5619991a8ce142fc88c1d14f14d303119e8155c3ece9852c',
}
SACRED_MAGUS_DISJOINT_MOON_RULES = {
    'moon-chain-count-contrast': 'hero_audit_moon_spirit_chain_points.MoonSpiritChainPoints.one_attack_two_paid_enemy_reactions',
    'moon-chain-points-owners': 'hero_audit_moon_spirit_chain_points.MoonSpiritChainPoints.skips_other_actions_and_own_turn_clock',
    'moon-evasion-fatal': 'hero_audit_moon_spirit_common.MoonSpiritCommonAudit.standard_evades_a_real_fatal_attack_for_half_a_mana',
    'moon-remote-pierce-choice': 'hero_audit_moon_spirit_common.MoonSpiritCommonAudit.standard_pierces_two_targets_with_one_legal_ranged_line',
    'moon-remote-pierce-limit': 'hero_audit_moon_spirit_common.MoonSpiritCommonAudit.piercing_respects_defenses_and_the_owner_turn_usage_limit',
    'moon-arcana-clock': 'hero_audit_moon_spirit_arcana.MoonArcanaAudit.shields_damage_early_destruction_and_owner_cooldown',
    'moon-arcana-choice': 'hero_audit_moon_spirit_arcana.MoonArcanaAudit.standard_uses_the_charged_arcana_to_finish_a_target',
    'moon-shot-real-pursuit': 'hero_audit_moon_spirit_shots.MoonSpiritShotAudit.tracks_a_real_evasion_beyond_range_with_or_without_a_late_entrant',
    'moon-arcana-evaded': 'hero_audit_moon_spirit_arcana.MoonArcanaAudit.evading_the_declared_cell_breaks_arcana_but_still_spends_charge',
    'moon-wings-rule': 'hero_audit_moon_spirit_wings.MoonSpiritWingsAudit.wings_flight_range_piercing_and_owner_clock',
    'moon-wings-choice': 'hero_audit_moon_spirit_wings.MoonSpiritWingsAudit.standard_spends_wings_for_a_real_kill_and_holds_empty_window',
    'existing-test_behavior.NewBatch168MoonSpiritBehaviorTests.test_mount_rider_can_be_direct_attack_recipient':
        'test_behavior.NewBatch168MoonSpiritBehaviorTests.test_mount_rider_can_be_direct_attack_recipient',
    'moon-shot-choice': 'hero_audit_moon_spirit_shots.MoonSpiritShotAudit.standard_finishes_an_enemy_off_the_attack_lines',
    'moon-evasion-limit': 'hero_audit_moon_spirit_evasion_cap.MoonSpiritEvasionCap.evasion_rejects_occupied_cells_and_reopens_for_the_next_enemy',
    'moon-normal-defenses': 'hero_audit_moon_spirit_defenses.MoonSpiritDefenseAudit.normal_hits_respect_block_and_physical_immunity',
    'moon-arcana-immunity': 'hero_audit_moon_spirit_defenses.MoonSpiritDefenseAudit.arcana_spends_charge_against_magic_immunity',
    'moon-friendly-reaction': 'hero_audit_moon_spirit_defenses.MoonSpiritDefenseAudit.a_friendly_protection_does_not_charge_arcana',
}
SACRED_MAGUS_DISJOINT_MOON_INPUTS = {
    ('skill', 'moon_arcana'): '0126cf163dce86b455b2f53bae9ebac8731548933c1764d0355360173fc22568',
    ('skill', 'silver_moon_wings'): '6c61330da3abbf497fb7f83431762f04222a42a3eeeaac6665a6c1ee5c64fb46',
    ('skill', 'remote_pierce'): '145ec943b2f529e553d104ee8894b3addc94aeb2226f5c2d8a9a0a02cae95f3a',
    ('skill', 'evasion'): 'fce0c290d243eec06c00dcd1fca48449d0eee77754346a6db1075088ced4f1d0',
    ('full', None): '9bd728a0cf1246a17755a545065c7a1f4f1396d3f74e32ffea464a1a421a946e',
}
MOON_SPIRIT_RULE_FIX = (
    'src/wujiang/tactical/heroes/moon_spirit.py',
    '9d4f527390be4e1bb5321c6aec248c12992c23500dc382c870dfcbedb9b39ae3',
    '2c9c8b439a38be4176a89f536bd8edb5cf0b16089562307d9e9bc29046af375d',
)
ARROW_KING_RULE_FIX = (
    'src/wujiang/tactical/heroes/arrow_king.py',
    '7880fee9e35f0db8b0660e859a3191035523d520f4cccc00702e6be650afde7a',
    '988067562167a30f00e49077b7958a5119f18980d9bcdc757f4f96bdd411c315',
)
ARROW_KING_DEFENSE_FIX = (
    ARROW_KING_RULE_FIX[0],
    'f4bdb389d396e4c9cdb92ad1c62be0e237f8b400e5ae3cfed6d493db5409a779',
    ARROW_KING_RULE_FIX[1],
)
ROOM_CHAIN_VIEW_FIX = (
    'src/wujiang/tactical/rooms/multiplayer.py',
    'f09ff3c4b2891c6aad60ac8aa58b282457fdf1e91fbcd59baf453ace131e384b',
    '2121f8f533fd4db9e05307d622a59f50b7a8d7f527ba7d070fe2333a81afd15a',
)
ROOM_VIEW_AUDIT_TESTS = {
    'hero_audit_black_god_view.BlackGodViewAudit.cloned_bodies_match_the_source_in_enemy_display',
    'hero_audit_electric_edge_targets.ElectricEdgeTargets.opposing_view_keeps_hidden_recipients_private_during_the_wind_chain',
    'hero_audit_electric_edge_targets.ElectricEdgeTargets.hidden_defender_can_protect_without_exposing_the_pending_reaction',
}
ELECTRIC_WIND_DECLARATION_FIX = (
    'src/wujiang/tactical/heroes/mechanics/electric_wind.py',
    '13a602a33c6eda7cdb0a7c8b106b3c85eb0321e00fdae7506b2fbc53828c036b',
    '29f9b59559fc2be282f85c9f03b23f088870d78215f1e76ecc805d1987a0c547',
)
MIRROR_MOVEMENT_SCORE_FIX = (
    'src/wujiang/tactical/heroes/mirror_mage.py',
    '570605cf512e5cc715415968faa15f17133ae25008aa91a1055d0a1b9fdf03dd',
    'c5dcef15ca6188fa47128d21a4d431f0ad3027fe7ff6569f6380c2a761b4f9a1',
)
MIRROR_REACTION_SCORE_FIX = (
    MIRROR_MOVEMENT_SCORE_FIX[0],
    'f55ff91404ad326dce6270f1d5bdd4458b39106230b9a1fa8a7b4acb58296452',
    MIRROR_MOVEMENT_SCORE_FIX[1],
)
MIRROR_FOLLOWUP_SCORE_FIX = (
    MIRROR_REACTION_SCORE_FIX[0],
    'cc0232c82e5e2993e532f555764bb4a481c23c7a884353271316fbaf3c26e597',
    MIRROR_REACTION_SCORE_FIX[1],
)
ADD_MANA_SCORE_FIX = (
    'src/wujiang/tactical/heroes/flying_dragon_ship.py',
    '60ba83b678f9a4619cdbecb6453d4e4084a06b4ff7d02f474d79a1164dcb30ec',
    '648c622edb147a6bddcf314d54001a5319936a7d90d12f6bd64bd6cee7c42270',
)
# Other units can inherit unbounded mana from one of these registrations.
UNBOUNDED_MANA_PROVIDERS = {'n', 'excel_r035', 'excel_r163'}
FAMAL_ISOLATED_ADD_MANA_BOARDS = {
    'large_mana_drain': 'e310c0609d6b6cdab292ccb52272b50219b51a08c335a4e659f12ba04ce0862b',
    'famal_giant_form': 'e310c0609d6b6cdab292ccb52272b50219b51a08c335a4e659f12ba04ce0862b',
    'dragon_breath': 'd5d65037fe2b691b5cea79abe2840aab4cd2aeafdab9c7d6bccd6d13389502b1',
    'shensu': '8b8798d69218d58331bc339b159d57a32e373b121b2bd146318d6166894a697b',
    'famal_antler': '297d32004470e5d9d7b6d3c9d909dad121941068fa44484bd1f7d3b89ee87dc9',
}
FAMAL_RULES_FIX = (
    'src/wujiang/tactical/heroes/famal.py',
    'e9edcfc84e9caa16ff4d7f01208558190c6d73653b0e5950c3f7c6a69432cf32',
    '006e9e2f6ff78059285cc21adaf794a0f96de6e05bd6ef7ba35cc929eb889d4e',
)
YINGLONG_CLONE_GUARD_FIX = (
    'src/wujiang/tactical/heroes/mechanics/clone_split.py',
    'f5c72d314d848455f6e4ce031ff2ac72362e9dcc4ec387a5ac7f4f880c221b66',
    '55745171534f2819a5633bf8e88d91d40636c52062bd7d96158aa74c77aa1c23')
COMMON_SPLIT_BOND_FIXES = (
    (YINGLONG_CLONE_GUARD_FIX[0],
     '432fcedf964298d81981ab06a71888e7406f423de87466437c691572902f7ee8',
     YINGLONG_CLONE_GUARD_FIX[1]),
    ('src/wujiang/tactical/rooms/synergy_effects.py',
     '03cba7102a8c460c050414730fbb77d68ed7386e14fef17f3a6dffb52948d9d4',
     'd2d71580142528810ec0742d9681192fb7132b3745b60ae16672d470dd3c4a79'),
    ('src/wujiang/tactical/engine/core.py',
     '29ddf9ce948ab17d1ff0fc8af0633bb5233edf7de80b765a4ec233d4a899f9ac',
     'c429016522d41f7cda0112715bf213bf97ea5e29ab46ce23e1b0624d4457f54f'),
)
SPLIT_PLACEMENT_ID_FIXES = (
    (YINGLONG_CLONE_GUARD_FIX[0],
     'c7e8b24aeff563603cfe86d1d308e3bda6fb453d20723b5a9f33d6486ffc3cfc',
     COMMON_SPLIT_BOND_FIXES[0][1]),
    ('src/wujiang/tactical/heroes/black_god.py',
     '7533dea95307873bdeb991a25a853693589cb31aa54b15a09ea6669b0d50b0a5',
     'cc8994a4ea1c78cd0639609d9296a005f3ac794eabf885105923868c72e7dd96'),
)
# Registrations on the reviewed pressure fixtures which cannot cast a split.
# These cover initial allies and enemies, including sources of copied skills.
SPLIT_PLACEMENT_DISJOINT_ROSTER = {
    'bard', 'dao_sword', 'elite_soldier', 'lava_dragon_hawk',
    'excel_r031', 'excel_r041', 'excel_r047', 'excel_r055', 'excel_r059', 'excel_r078',
    'excel_r102', 'excel_r145', 'excel_r146', 'excel_r147', 'excel_r148', 'excel_r149', 'excel_r150',
    'excel_r151', 'excel_r154', 'excel_r155', 'excel_r158', 'excel_r162', 'excel_r163',
    'excel_r190', 'excel_r224',
}
SPLIT_PLACEMENT_RULE_FIXTURES = {
    'excel_r078': ('hero_audit_soul_', 'hero_audit_raider_stealth.', 'hero_audit_protection.',
                   'hero_audit_turn_traits.', 'hero_audit_opportunities.',
                   'test_behavior.NewBatch078SoulManipulatorBehaviorTests.'),
    'excel_r145': ('hero_audit_raider', 'test_behavior.NewBatch145RaiderBehaviorTests.'),
    # The R146 defense fixture makes N declare fixed attacks; only R146 uses AI.
    'excel_r146': ('hero_audit_miracle_choices.', 'hero_audit_miracle_defense.',
                   'hero_audit_miracle_boundaries.', 'hero_audit_miracle_flight.',
                   'hero_audit_miracle_wavelength_timing.', 'hero_audit_turn_traits.Recovery.turn'),
    'excel_r147': ('hero_audit_great_god', 'test_behavior.NewBatch210HotBloodTridentBehaviorTests.'),
    'excel_r148': ('hero_audit_gold_', 'hero_audit_silver_defenses.'),
    'excel_r149': ('hero_audit_lava_', 'test_r149_partial.R149ConfirmedHawkRules.'),
    'excel_r150': ('hero_audit_mana_', 'test_behavior.NewBatch150ManaMessengerBehaviorTests.'),
    'excel_r151': ('hero_audit_l_', 'hero_audit_mana_interactions.', 'hero_audit_protection.'),
    'excel_r154': ('hero_audit_giant_', 'test_behavior.NewBatch154GiantDragonBehaviorTests.'),
    'excel_r155': ('hero_audit_rose_',),
    'excel_r162': ('hero_audit_dao_common.', 'hero_audit_dao_edges.', 'hero_audit_dao_nebula.',
                   'hero_audit_dao_spiral.', 'hero_audit_dao_sword.', 'hero_audit_dao_sword_trigger.'),
    'excel_r163': ('hero_audit_famal_',),
    'excel_r224': ('hero_audit_laser_',
                   'test_battle.BattleSmokeTests.test_electronic_dragons_apply_alias_damage_bonus_and_nonstacking_aura',
                   'test_battle.BattleSmokeTests.test_excel_roster_magic_warrior_hell_slash_hits_line',
                   'test_battle.BattleSmokeTests.test_machine_gun_can_hit_stealthed_enemy_with_cell_targeting'),
}
SPLIT_PLACEMENT_SETTLEMENT_BOARDS = {
    'excel_r154': '6c0942ed80ff9f5372b164a500a7a4f5448535a1b5debbb3a8f3c04d1c1ecdea',
    'excel_r155': 'f997fb347daff24b28737b1e49b5997e83205a005211f8b4f55989dda6a0e57d',
}
MIRACLE_LIGHT_WALL_INPUT = 'da9402f66a55f5d67d99432f03f1346350b591ea9da6c6c576ea32c1978887cb'
FAMAL_REVIEWED_TIMING_INPUTS = frozenset(FAMAL_ISOLATED_ADD_MANA_BOARDS.values()) | {
    '5cb6abdfd6894fc4aa0cc3aafe05a72be88d9aa2d97298d851557294b7e95379',
}
# Older saved opportunities have a signed input digest without a roster receipt.
BLACK_GOD_MIRROR_DISJOINT_INPUTS = {
    '5adb242afb2e77e5f376d6ed196c2e91caaf251f6b6cb7e6b2bcab1077e718f5',
    'e6c64e24b552952436e8550838e1a20b7db6be07a61f1d41c4b3228a2036e270',
    'cfa8b5e96f57a4e799be80dd07fd99d994b38c9f191146dcde85641b477a63df',
    'bda8a2460606053003086340e90041f6d64e690d9124d628f5a6d267d7109a2c',
    '4d842e1e25f64a9a3df3c83637f50d1ded75ae79ac89fd16cf5a714524829189',
}
MIRROR_DISJOINT_SKILL_INPUTS = {
    'remote_dragon_breath': '664feb4c34eeaa8f5e3a7d2222cf167e3d0896636f9481f9fdece2548342e862',
    'shensu': '2c447142c9068bc16112d35e405bec3b153bfa2b2d5cb13f2080a60b58f56314',
}
MIRROR_REACTION_SCORE_DISJOINT_INPUTS = MIRROR_DISJOINT_SKILL_INPUTS | {
    'mirror_movement': '506f839c4efb1ac8f089a5361fce5885febb32c16630a5f4dc5aee5b7059979a',
    'light_wall': 'dde8fb6d0ae1c7792126482324005f865b2a9f529363ab9ac86ef707a48313d3',
}
MIRROR_MOVEMENT_SCORE_DISJOINT_RULES = {
    'mirror-bent-path', 'mirror-reciprocal-relay', 'mirror-movement-geometry', 'mirror-movement-owner-cycle',
    'mirror-reaction-order', 'mirror-reaction-choice', 'mirror-reaction-owner-cycle',
    'mirror-fixed-loss', 'mirror-copied-followups', 'mirror-light-wall-choice',
    # Cannot move on the Breath board; Movement is on cooldown on the Haste board.
    'mirror-breath-choice', 'mirror-haste-choice',
}
MIRROR_FOLLOWUP_DISJOINT_RULES = {
    'mirror-native-breath-limits': 'hero_audit_mirror_native_limits.MirrorNativeLimits.breath_respects_defenses_and_two_uses_then_resets',
    'mirror-native-wall-multiple': 'hero_audit_mirror_native_limits.MirrorNativeLimits.wall_charges_one_per_actual_target_and_checks_a_valid_line',
    'mirror-reaction-negative': 'hero_audit_mirror_native_limits.MirrorNativeLimits.mirrored_response_requires_damage_and_enough_mana_to_copy',
    'mirror-wall-unused-expires': 'hero_audit_mirror_native_limits.MirrorNativeLimits.wall_shield_expires_after_the_protected_unit_evades',
    'mirror-reaction-dynamic-damage': 'hero_audit_mirror_dynamic_damage.MirrorDynamicDamageAudit.copy_eligibility_depends_on_actual_conditional_damage',
}
# The signed R165 boards contain neither a wind source nor a copied wind skill.
MIRROR_ELECTRIC_WIND_DISJOINT_INPUTS = frozenset(MIRROR_REACTION_SCORE_DISJOINT_INPUTS.values()) | {
    '67d169a12fa17167ca36d03de5ccca2989bcdd935375884fb366fa8a8543eb3b',
    'e5119cc2cafc230efc3a8b16c4d83619632356f5afe72283735a06775f543bc2',
    '2d52e87fcc202aa3209b3c3c247b538fec23770dc4dc37168e7253f700dd86a3',
}
MIRROR_ELECTRIC_WIND_DISJOINT_REPLAYS = {
    'cases/ba4ab97f86314d0fbdb93d5249cea2fa',
    'cases/e811fbc6127843a7b594fd711d0cd386',
}
# R166's signed opportunities predate the roster receipt. These frozen
# boards were checked for registered actors and arrow-specific components.
ELECTRIC_ARROW_DISJOINT_INPUTS = {
    '232491d618987c6a1a22ef6f60f2b90e7b6e6ef06e73a4968f01cd75ecf0ec24',
    '2f24294d45a89848d537344f8e2898147f16de90e04e06340b5ea8606f177c6f',
    'fbf7781068e84d0948cf0141694a65f03d11bf11c05aa2093494a37d120882e5',
    '1f8abd5a3ea1114d456a736b45656e4f03e24e239177a9dbeada5ee32637ad0f',
    '4c82d6662a4b05aba3b461eeeb987d5e3515826955a630d83b374554f0e6b80e',
}
ARROW_KING_DEFENSE_DISJOINT_RULES = {
    'arrow-evasion-limits': 'hero_audit_arrow_evasion_limits.ArrowEvasionLimits.evasion_is_paid_twice_per_incoming_turn_and_reopens_next_turn',
    'arrow-rope-placement': 'hero_audit_arrow_rope.ArrowRopeAudit.rope_anchor_replaces_and_returns_to_legal_cells',
    'arrow-rope-fatal': 'hero_audit_arrow_rope.ArrowRopeAudit.standard_returns_through_a_lethal_attack_window',
    'arrow-anchor-choice': 'hero_audit_arrow_anchor_choice.ArrowAnchorChoice.standard_leaves_an_anchor_far_from_the_pursuer',
    'arrow-binding-choice': 'hero_audit_arrow_binding.ArrowBindingAudit.standard_binds_two_enemies_instead_of_a_short_or_friendly_lock',
    'arrow-binding-clock': 'hero_audit_arrow_binding.ArrowBindingAudit.anchored_cooldown_and_recipient_turns_are_independent',
    'arrow-binding-independent-evasion': 'hero_audit_arrow_binding_defense.ArrowBindingDefenseAudit.primary_evasion_does_not_erase_the_original_collateral',
    'existing-test_behavior.NewBatch167ArrowKingBehaviorTests.test_binding_shot_uses_terrain_or_ally_behind_target':
        'test_behavior.NewBatch167ArrowKingBehaviorTests.test_binding_shot_uses_terrain_or_ally_behind_target',
    'arrow-rain-shield': 'test_behavior.NewBatch167ArrowKingBehaviorTests.test_arrow_rain_expires_after_three_caster_cycles_and_shield_blocks_slow',
    'arrow-rain-slow-clock': 'hero_audit_arrow_rain_clock.ArrowRainClockAudit.slow_expires_on_the_wounded_units_next_own_turn_end',
}
# Additional Arrow King rules replayed after his second fix. These fixed
# fixtures do not instantiate Moon Spirit or install his unique components.
MOON_DISJOINT_ARROW_RULES = {
    'arrow-binding-hidden': 'hero_audit_arrow_binding_hidden.ArrowBindingHidden.hidden_collateral_is_a_real_anchor_without_a_public_preview',
    'arrow-rain-choice': 'hero_audit_arrow_rain_choice.ArrowRainChoiceAudit.standard_prefers_the_enemy_cluster_without_hitting_an_ally',
    'arrow-rain-defense': 'hero_audit_arrow_rain_defense.ArrowRainDefense.actual_damage_slows_to_one_and_a_new_tick_refreshes_the_status',
    'arrow-rain-edge': 'hero_audit_arrow_rain_geometry.ArrowRainGeometryAudit.edge_clips_only_at_the_board_and_checks_range_and_footprints',
    'arrow-rain-evasion': 'hero_audit_arrow_rain_geometry.ArrowRainGeometryAudit.declared_recipient_can_evade_outside_but_not_inside_the_rain',
    'arrow-rain-field-clock': 'hero_audit_arrow_rain_clock.ArrowRainClockAudit.rain_field_uses_caster_cycles_but_ticks_each_enemy_slot',
    'arrow-rain-source-destroyed': 'hero_audit_arrow_rain_source.ArrowRainSource.the_destroyed_casters_old_rain_no_longer_ticks',
}
# These frozen inputs contain no ongoing rain field or active stealth. The
# standard worker only selects an action on them; it does not execute it.
ARROW_KING_DEFENSE_DISJOINT_TIMINGS = {
    ('skill', 'arrow_rain'): '38e9cefe4ececd8e03f2430b85354c6fcd038539a4ae9c4358eb6a6818f5ed38',
    ('full', None): '38e9cefe4ececd8e03f2430b85354c6fcd038539a4ae9c4358eb6a6818f5ed38',
    ('skill', 'binding_shot'): '90507e588007202d1887d43dd7bc79957021a323561ec667e4493dd224afe40c',
    ('skill', 'rope_anchor'): '81ea7c737c057a6d47a133b9e43f8df91ae0786d279086c2ebdd7035ec25b5cc',
    ('skill', 'rope_return'): '1e0d8c4baafd4f3946b58460d5afad6d99093061cb5b65912c73d418f1c7745d',
    ('skill', 'evasion'): '87caedfa30764eb9aa4fe3ffbdb651b89561f9328342e2b11f02a7c891a5a97e',
}
YINGLONG_BREATH_FIXES = (
    ('src/wujiang/tactical/heroes/yinglong.py',
     'aea065edefbc8118cda7d2b85093d01afc9b77cb9763148c3f1a2032624a924a',
     'cf65efae9152e2280d6377dce4d4b19a0935b0ad2231d0477055ae3fdd3954d3'),
    (YINGLONG_CLONE_GUARD_FIX[0], YINGLONG_CLONE_GUARD_FIX[2],
     '1693e71309282b66f1ccc7492cbaf9cfda60411ec19e4c24dec2017fe964acf7'),
)
YINGLONG_RULE_FIX = (YINGLONG_BREATH_FIXES[0][0], YINGLONG_BREATH_FIXES[0][2],
                     '74467e15278651e1fd47dfca4f9d072eecc1c08af6bb777849a93f0a70e599a7')
SACRIFICE_ROUTE_CHANGE = 'R160-sacrifice-legal-movement-route'
REWIND_FIELD_AI_CHANGE = 'SEM-R160-rewind-effective-stat-score'
SPIRIT_AXE_RECIPIENTS_CHANGE = 'R160-spirit-axe-declared-recipients'
SPIRIT_AXE_RECIPIENTS_FIX = (
    'src/wujiang/tactical/heroes/dead_soul_echo.py',
    '740fd0059aa16c8a2e084310e71520620a471b819f00bf9b1d5d28948b126a3a',
    '24d70671e4ec4a5b118e55ca468f2ab3fb546211a8aee43a04fc16d50096b438')
SACRIFICE_ROUTE_FIX = (
    SPIRIT_AXE_RECIPIENTS_FIX[0],
    '5443bf30226aab43eea9c1f78dbeef52d33feaae0071bb24970a402349a83b00',
    SPIRIT_AXE_RECIPIENTS_FIX[1])
REWIND_FIELD_AI_FIX = (
    SPIRIT_AXE_RECIPIENTS_FIX[0],
    '4f5b644e7ede4730f38041565eb19c96c8b3c1c3ac35c27145944c073f1014e8',
    SACRIFICE_ROUTE_FIX[1])
SIR_DECLARATION_CHANGE = 'R159-skill-control-and-guidance'
EXPERIMENT_EXPIRY_CHANGE = 'experiment-only-destroys-on-natural-expiry'
SIR_DECLARATION_FIX = (
    'src/wujiang/tactical/heroes/mr_s_completion.py',
    'de093ef3c144b488bfcfed6cd3dc4c823e119fe39300e28cca8a2293c2f95e45',
    '0ae04d70013e60539a1cd002410c1d1436188464aac6dfbd1d797e8d66fe788f')
EXPERIMENT_EXPIRY_FIX = (
    'src/wujiang/tactical/heroes/common.py',
    'd0eb99b8bfc39670e0c9c3f2f0f66e6de992cc176868a8311489f7f2c11f7cef',
    '18ab96dc60ea473a035893892799f1e2f32770aeae28c53130c23a06362269bd')
MARTIAL_SEAL_AND_PROTECTION_CHANGE = 'R158-mana-cap-and-protection-recipient'
MARTIAL_SEAL_AND_PROTECTION_FIXES = (
    ('src/wujiang/tactical/heroes/mechanics/martial_seal.py',
     '11f03d36e8653d0010f998e29333e073106768f59241d141b015046b075869d8',
     '6d989778fce1379829f41bf66c8e7ef8a6f8e8a594aebda652bea03c06a20bc7'),
    ('src/wujiang/tactical/heroes/common.py',
     '18ab96dc60ea473a035893892799f1e2f32770aeae28c53130c23a06362269bd',
     '544a3c2c6f0dabf0188fcd2a18c518a38ee6c2179a8e3d7f1be3c025212fb8aa'),
)
LEV_DANCE_EDGE_CHANGE = 'R157-clipped-dance'
LEV_JUPITER_DECLARATION_CHANGE = 'R157-jupiter-declared-recipients'
LEV_DECISIONS_CHANGE = 'SEM-R157-dance-prelude-jupiter'
REMOTE_PIERCE_DAMAGE_CHANGE = 'remote-pierce-damage-classification'
LEV_DANCE_EDGE_FIX = ('src/wujiang/tactical/heroes/battle_dance_lev.py',
                      'f8f635965bf3d3b1333dae0b886701a6018448f6c399c5a92ac4b2e9b092e6a0',
                      '756f3e1a21c310d4b2acc48e2b2d6ad8c31b8f4cdcd27ef4147162c351ff95c9')
LEV_JUPITER_DECLARATION_FIX = (
    LEV_DANCE_EDGE_FIX[0], 'b32b5dc42844ca8093fdc144789f6323225c3090c1082473157fc93b0c80a797',
    LEV_DANCE_EDGE_FIX[1])
LEV_DECISIONS_FIX = (
    LEV_DANCE_EDGE_FIX[0], 'dc93ede441ed5e1c9df29a207c421e11011a91bb4918b5ebc7fc0542d75cd2f4',
    LEV_JUPITER_DECLARATION_FIX[1])
REMOTE_PIERCE_DAMAGE_FIX = (
    WHIRLWIND_DAMAGE_ENTRY[0], '20be0c44f32d96962423e6c8c423ceaabe7578b3b67318b914a033be8044c79a',
    WHIRLWIND_DAMAGE_ENTRY[1])
REMOTE_PIERCE_USERS = {
    'excel_r039', 'excel_r042', 'excel_r091', 'excel_r131', 'excel_r139',
    'excel_r157', 'excel_r168', 'excel_r180', 'excel_r245', 'excel_r263',
    'excel_r282', 'excel_r290', 'excel_r295', 'excel_r310', 'excel_r326',
    'excel_r360', 'excel_r362', 'excel_r376', 'excel_r388',
}
HISOKA_DECLARATIONS_CHANGE = 'R156-control-range-trap-source-and-mirage'
HISOKA_STICKY_CHANGE = 'R156-sticky-normal-movement'
HISOKA_REACTION_CHANGE = 'R156-standard-reaction-movement'
HISOKA_DECLARATION_FIXES = (
    ('src/wujiang/tactical/heroes/hisoka_completion.py',
     'dc5ca3c5219ce59add2adab3a953d0d985ebaa9bef65d1ee95e7251199c40ad9',
     '1940cfb6248462aa578c6acfffb66e24b2f1a639679f1e46cb087eb25a603009'),
    ('src/wujiang/tactical/heroes/hisoka_r156.py',
     'cac3810c031b39c09242adc49982679398bb87bc57852689a2f5e8d1f1e899db',
     '070c74123b5c8ea2d436095e372510b4b834887e3cd2a1fac7c27e934d287658'),
)
HISOKA_STICKY_FIX = (HISOKA_DECLARATION_FIXES[1][0],
                     '5ce268b046c2b8d87fea54af9ee0e2bb216270c8320e1cbc367d9774a25eceb1',
                     HISOKA_DECLARATION_FIXES[1][1])
HISOKA_REACTION_FIX = (HISOKA_DECLARATION_FIXES[0][0],
                       'a5a09bf2136a1fa4655dfa9b68602c203ab944c8af15e1803bce45fe909d2f23',
                       HISOKA_DECLARATION_FIXES[0][1])
ROSE_PERSISTENCE_CHANGE = 'R155-storm-pulse-after-destruction'
ROSE_GEOMETRY_CHANGE = 'R155-exact-selected-storm-rectangle'
ROSE_PERSISTENCE_FIX = (
    'src/wujiang/tactical/heroes/chainsaw_rose.py',
    'b6416303677fabdfce63a8d8ad0ea24b39fc184e633677b235a5ab83d3757a3d',
    'c8c8a1984cbac91ec3707c97bcd6df05bae899ad895a49dacb976a19ab90ea8f',
)
ROSE_GEOMETRY_FIX = (
    ROSE_PERSISTENCE_FIX[0],
    'c78792e30473288b717ba3a4c3800bf78ddf568b9beaca5a8d8b481f8e25b69e',
    ROSE_PERSISTENCE_FIX[1],
)
GIANT_BREATH_CHANGE = 'R154-breath-cost-and-half-pierce'
GIANT_SUPPORT_CHANGE = 'R154-guard-regeneration-and-free-reaction'
GIANT_BREATH_FIX = (
    'src/wujiang/tactical/heroes/giant_dragon.py',
    '1d303f635d94a9b52b1696f1d499df5e31094200146c57dae6b01ff6dc31b02c',
    'a9e0c8a316a0f2691a1235878034562cd5387684e1cde40989cb42ed13936d72',
)
GIANT_SUPPORT_FIXES = (
    (GIANT_BREATH_FIX[0],
     'c0dbe135a36e77a58e6b28f0f02cb27878fb056993f58fd5851656d1f5d2e26c',
     GIANT_BREATH_FIX[1]),
    ('src/wujiang/tactical/rooms/ai_reaction_candidates.py',
     '515a98903bcb04a6f4feb058de1270e7b1ceae76b7859498213e5e681c9ece95',
     'c72bca60c0fb32b912e96d9f5ea483b0fbb3706417fe3755498f1a87a57ce58e'),
)
FREE_REACTION_PROVIDERS = {'excel_r154', 'excel_r186', 'excel_r288', 'excel_r358'}
WALL_GHOST_RULE_CHANGE = 'R153-terrain-cost-and-preview'
WALL_GHOST_CHECKPOINT_CHANGE = 'R153-old-checkpoint-and-profile'
WALL_GHOST_SPEED_CHANGE = 'R153-reuse-legal-exit-footprints'
WALL_GHOST_ANSWERS_CHANGE = 'SEM-R153-01-allow-empty-regions'
WALL_GHOST_ANSWERS_FIX = (
    'src/wujiang/tactical/heroes/wall_ghost.py',
    'ab05d0ca9c73c71a650015b3bebae15c0a0166c8c2a9fcb74b222ad995b6e304',
    '60caf3db1fc071f68d3fa1fff643820164ed4f187522337575102385cabeabfd',
)
WALL_GHOST_RULE_FIXES = (
    ('src/wujiang/tactical/heroes/wall_ghost.py',
     '1e1a5aaa7c88965b5997ccc57f8cfb6e33422150257438558d6f0eead7db301d',
     'de997ee9fc946894b74d241a71058c948e39984afce578edb4e81237d84e6021'),
    ('src/wujiang/tactical/heroes/kits/excel_r153.py',
     'c816e608524370c1582197c2a1f985b1b9459d91e6acf74103a3c16d8aef1ab0',
     'f4e8d91e06d86bd07dc9d30155ca662e4b1637bb300d000c9d15cb7d89380575'),
)
WALL_GHOST_CHECKPOINT_FIXES = (
    (WALL_GHOST_RULE_FIXES[0][0],
     'b61068c6b028404d595951d67051ef84f459c94204a1f58c19bc26e0bbf0effd',
     WALL_GHOST_RULE_FIXES[0][1]),
    ('src/wujiang/tools/ai_stress_worker.py',
     '7c84fd7ee6cc20f68377242d6551223d2fd643bbda8e9e5618bef6379c28ba8f',
     'cea83a85574d198b1cfc1182b106ce1784fa08b750e40b8be6066fda9966e9eb'),
)
WALL_GHOST_SPEED_FIX = (
    WALL_GHOST_RULE_FIXES[0][0],
    '60caf3db1fc071f68d3fa1fff643820164ed4f187522337575102385cabeabfd',
    WALL_GHOST_CHECKPOINT_FIXES[0][1],
)
MAGIC_SHIELD_CHANGE = 'MagicShieldSkill.one-recipient-per-reaction'
MAGIC_SHIELD_FIX = (
    'src/wujiang/tactical/heroes/mechanics/blood_eater.py',
    '096fac20d37bd09e21f79c175834bf5d6c922f987a9f88edd79c05b42c0d55a9',
    '27a097c7990ecab4e78c2662d57b1644c61b5966f5fe732676484103d2391092',
)
MAGIC_SHIELD_HOLDERS = {'excel_r027', 'excel_r152', 'excel_r169', 'blood_eater'}
R152_SHIELD_INDEPENDENT_BOARDS = {
    'bb1b2989887a42eff4d2ec9d494a2f224b3e5f8c654044b0bb9480fd77a059b7',
    '572d496616489f1fc61d2f25d2bfd4580fded76cc7f7794aa13b882277369127',
    '31b75c0f7a0817cf361a521029164e97954464146aa7f9044006fbbcd5bfc811',
    '14a3051c388def5d34fb247053da704f0342db22fb70a9a5fdf61d0645858033',
    '7232c08463363bc91f95f1c1ab59898f3b5316aa8fa55f91cf840f4bab4eea0c',
}
MIND_SUPPRESSION_CHANGE = 'MindSuppressSkill.declared-recipients'
MIND_SUPPRESSION_FIX = (
    'src/wujiang/tactical/heroes/mind_demon.py',
    'df6d7f34c26d365f43be002a63afa0390f87536f2f62a390015cf88823d6772a',
    'a261838723c6fc70bdebade631d92f0625c0b3c3d97e861cfb575997d00360f8',
)
L_STEALTH_CHANGE = 'R151-stealth-before-lethal-attack'
L_STEALTH_FIXES = (
    ('src/wujiang/tactical/heroes/l_spear.py',
     '64c3a42dfa2fc58b66214d19494b55766e88509f222af6605c1c7565d767948c',
     '1a268167b06b0d6e96332d11a120c94e1610e8c5b1ac5c9dd2e1d5c95c51297d'),
    ('src/wujiang/tactical/heroes/kits/excel_r151.py',
     '19ddc5602674ba2dc2be39fbf512060bec000581608bb7a46a54cf07d6e4e5d7',
     'a4eb5be4c47134a116682a2a01e04471d31e2bf1a3a9353dedab9d61664362f8'),
)
L_MOBILITY_AND_TARGET_CHANGE = 'R151-mobility-and-spear-targets'
L_MOBILITY_AND_TARGET_FIX = (
    'src/wujiang/tactical/heroes/l_spear.py',
    '1a268167b06b0d6e96332d11a120c94e1610e8c5b1ac5c9dd2e1d5c95c51297d',
    '70523dbdbbdc242edd175a53e264f783d3cc3b56f87eb54d183d400eb1264998',
)
CONTROL_QUERY_CHANGE = 'SoulControlStatus.blocks_skill_payload'
CONTROL_QUERY_FIX = (
    'src/wujiang/tactical/heroes/soul_manipulator.py',
    '7aa659f0838894a562c7f04e73fd747e6eec0b29b78e405f6ceb82aaa7e7af5a',
    '2e90684f5ec5f1229b19797ad939b672dac6e30fec32d80aa5ae30abbe5e3d23',
)
MESSENGER_EFFECT_CHANGE = 'R150-mana-and-spear-effects'
MESSENGER_EFFECT_CHANGES = (
    ('src/wujiang/tactical/heroes/mana_messenger.py',
     'e9315f6e97de293f23a111231b5496c8b694373ac4e7b6d33c43ef11458d1bef',
     'b40840ae97d3b02e861e00cb0099b8a0042ffd24743f2fe079af5af1ae40b6ef'),
    ('src/wujiang/tactical/heroes/l_spear.py',
     '70523dbdbbdc242edd175a53e264f783d3cc3b56f87eb54d183d400eb1264998',
     'b335fff69ef8bb1bf2b27d169623f41311c63b571432ec56c98f2f913bd9a7ba'),
    ('src/wujiang/tactical/heroes/common.py',
     '544a3c2c6f0dabf0188fcd2a18c518a38ee6c2179a8e3d7f1be3c025212fb8aa',
     '2b961e55e78216d80dee5a8f48b7cb78a03e2e61c8f9bb9d9a9a73608dbf31b1'),
    ('src/wujiang/tactical/heroes/mechanics/foundation.py',
     'c4ea8e470018c435bf32d9045d33a9896e0d874be0414713ab03e3ca58934655',
     '0e197656688cc919fd30f95e356c3a70c9b73bdc22fc87ca24c36b5676014eac'),
)
LAVA_DETONATION_CHANGE = 'LavaDetonateSkill'
LAVA_DETONATION_FIX = (
    'src/wujiang/tactical/heroes/lava_valley_rider.py',
    '19209fa42319bc69ec9b3424e08744b45127971f56fca28e05bc649c8aa77ed4',
    'f1419c4248c164db7560b7d93e00f0c5ac05eb6461bc8cd95c3c1637f8814dc7',
)
LASER_LINE_CHANGE = 'R224-machine-gun-and-laser'
LASER_LINE_CHANGES = (
    ('src/wujiang/tactical/heroes/common.py',
     '2b961e55e78216d80dee5a8f48b7cb78a03e2e61c8f9bb9d9a9a73608dbf31b1',
     '7e74721bc342a85c12cc871a8cdabdd07af8015109d784468fc7d61b652de824'),
    ('src/wujiang/tactical/rooms/ai_skill_candidates.py',
     'e7c8a5505e8e947c38ba3d4271fd592a80016979a46a1d8e44ea4e08ff315e94',
     'c87c243c92fd74937ca271513fce3135600a7b3a3fca183f8183cf8313622b64'),
    ('src/wujiang/tactical/heroes/mechanics/hell_slash.py',
     '74051f6257582677b44041f55289617d65a94a1b624259a99df4c79d8fad36f0',
     '5f04fcfc5f9d815815b9fad0b94aaa2853ee791b5327d518c9a26a1c31d1d010'),
)
SOUL_CONTROL_CHANGES = (
    ('src/wujiang/tactical/heroes/common.py',
     '7e74721bc342a85c12cc871a8cdabdd07af8015109d784468fc7d61b652de824',
     '3f5121d5d8ccdb45934bedb0ce14edd247c32e76e9adebe9a273587597156278'),
    ('src/wujiang/tactical/heroes/raider.py',
     '7ee5ca36f1c29596a3484c670ffe569be40b49c321a6b42920eefd9414c33657',
     '6d38a8c8dd9614c6b3a7be3bd236958b65b4765c08459b3184cc95ca01d06fd7'),
    ('src/wujiang/tactical/heroes/soul_manipulator.py',
     '2e90684f5ec5f1229b19797ad939b672dac6e30fec32d80aa5ae30abbe5e3d23',
     'c649fc87565663ffd041e754493ed97fcb6e6adeaa110509d6c4fed3264447e1'),
    ('src/wujiang/tactical/engine/battle_lifecycle.py',
     '332a6a46309a2626ba05cb259dd4d8930bf7ac3fb9ecc27d6f87c8ace914113c',
     'be28a8147af4fc240789b266ffe7ea2bc1f0f952c4173ca6322ee91fbf624f62'),
    ('docs/通用规则.md',
     '849287ab84f3d7633af376a78915ebf4b46b4d714dca246be0008dfc6f4ec149',
     '10602023968c54f65ca3bbee1075eaa241d815060b2edccf52c552b208e2a095'),
    ('docs/新武将规则答复.md',
     'e31a03b27088813a7bdb7fdd57357e951ee12c2883d69f466167f465c18cae77',
     'e2231226481b67b25c4f89bbd7cd18db08b0603c7e60965019ca708937627aa6'),
)
CAT_TAUNT_DECLARATION = ('src/wujiang/tactical/heroes/mechanics/cat_taunt.py',
                         '035b4aec08e45334b413063ebc59615ec6ca53e95d57668b550a3fac73b42f50',
                         '2d096e1eeed3cd4bdf0775b7323ad2b839b20ed54bd98cdb879baba02c5737e8')
THOR_LINE_DECLARATION = ('src/wujiang/tactical/heroes/mechanics/thor.py',
                         '024bb97d5086cba728b7b4d50c21325fca6111c6ee43d8da5b65c7850eb757eb',
                         '1a49101536ba28070d5a99e0aa03ba2e07e0adef15dba7fc41d4d287e3aa1157')
EVIL_DOCTOR_RECIPIENTS = ('src/wujiang/tactical/heroes/evil_doctor.py',
                         '69194a87524e739caacc5044be45c6685c3d1ccee5795e134a2d49a9529ecf3f',
                         '1bd8ff9e31c91217b48c99ae5928c813a7d471c826a61b5d03f5864cad827315')
NO_EVIL_DOCTOR_FIXTURES = (
    'hero_audit_factory_entry.', 'hero_audit_factory_race.', 'hero_audit_repair_ownership.',
    'hero_audit_ion_expiry.',
    'hero_audit_thor_lines.', 'hero_audit_thor_choice.', 'hero_audit_thor_defense.',
    'hero_audit_thor_limits.',
)
RAIDER_CHANGES = (
    ('src/wujiang/tactical/heroes/raider.py',
     '6d38a8c8dd9614c6b3a7be3bd236958b65b4765c08459b3184cc95ca01d06fd7',
     'e163088a7752b384ca316457bc1de76bc99ee808359ca70c832caf9a11413c5f'),
    ('src/wujiang/tactical/heroes/kits/excel_r145.py',
     '67340e63cdcd34370c7a28141b59e0a9682333963f385e6541b47873e698697f',
     'e7ca7c6753b277a555b08ca7d0cffa1679e2f82424386439a12f0521ba4cfdb5'),
    ('src/wujiang/tactical/rooms/ai_decisions.py',
     '1278fb389a300ac639afa0ba27d2e5cce947efed515f3c41268e19659a364847',
     'e74b8888607c5536ad4474f9091ee4a8c3dced61fb1449cce549f0f384025cfb'),
)
NO_RAIDER_FIXTURES = NO_EVIL_DOCTOR_FIXTURES + (
    'hero_audit_evil_doctor.', 'hero_audit_evil_doctor_turns.', 'hero_audit_evil_doctor_choices.',
    'hero_audit_evil_doctor_shared.', 'hero_audit_evil_doctor_boundaries.',
    'hero_audit_evil_doctor_interactions.', 'hero_audit_evil_doctor_controls.',
)
MIRACLE_RECIPIENTS = ('src/wujiang/tactical/heroes/miracle_mage.py',
                     '3c7731706b6d883fe9f9f246d755be3eee9471e16bbb66cf1e7158fc6c131b54',
                     '7864e3056876cb13d9a9493aa315327ee6c43bafce06f5d11e38073cad697195')
NO_MIRACLE_FIXTURES = NO_RAIDER_FIXTURES + (
    'hero_audit_raider.', 'hero_audit_raider_shared.', 'hero_audit_raider_stealth.',
    'hero_audit_raider_boundaries.', 'hero_audit_raider_evasion.',
)
GREAT_GOD_CHANGES = (
    ('src/wujiang/tactical/heroes/great_god.py',
     '5fe4fefddceeb06e1bc660b08561bc6580191eea43baa81d817ddb3a16b87f11',
     'b0207e97f6c0443a8193f623f614cb402e4b5431d720eeb460da3d4f484d2d9a'),
    ('src/wujiang/tactical/heroes/hot_blood_trident.py',
     'fec36324eae88c47871674097b37a63d2a366a833906fc0a86ac2bf2803de8d3',
     '1c7be79841d4aaf8e4c7844ba8ed3f7d0de90508a25f7d414d5c7fdef8657e91'),
)
# The previous source differs only by the unused callback retained to load
# battle checkpoints written by the old two-window implementation.
GOD_CHECKPOINT_METHOD_ONLY = '9b0fbbdab9b1a5597e161b9ef06e1c2b569bfbb571cec6b4f5aba9da3297c95a'
FLAME_CHARGE_USERS = {'excel_r058', 'excel_r147', 'excel_r173', 'excel_r210', 'excel_r313'}
NO_GREAT_GOD_FIXTURES = NO_MIRACLE_FIXTURES + (
    'hero_audit_repair_factory.', 'hero_audit_turn_traits.Recovery.',
    'test_behavior.NewBatch221222RepairFactoryBehaviorTests.',
    'test_behavior.NewBatch145RaiderBehaviorTests.',
    'hero_audit_miracle_flight.', 'hero_audit_miracle_choices.', 'hero_audit_miracle_defense.',
    'hero_audit_miracle_boundaries.', 'hero_audit_miracle_wavelength_timing.',
    'test_behavior.NewBatch146MiracleMageBehaviorTests.',
)
# These fixtures use a fixed cast list or the subject with fixed opponents.
# A classification change for one skill cannot affect them when R121 is absent.
DISJOINT_DECLARATION_FIXTURES = (
    'hero_audit_area_recipients.', 'hero_audit_avalanche.', 'hero_audit_dream_choice.',
    'hero_audit_dream_yawn.', 'hero_audit_mana_cap.', 'hero_audit_protection.',
    'hero_audit_soul_control.', 'hero_audit_sword_synergy.', 'hero_audit_xilai_points.',
    'hero_audit_yokai_move.', 'hero_audit_contract_choice.', 'hero_audit_whirlwind_choice.',
    'hero_audit_silver_rebirth.', 'hero_audit_silver_choice.', 'hero_audit_silver_defenses.',
    'hero_audit_cat_taunt.', 'hero_audit_cat_choice.', 'hero_audit_cat_traits.',
    'hero_audit_cat_speed.', 'hero_audit_cat_defense.',
    'test_hero_audit_star.', 'test_dragon_breath_declaration.',
)
DISJOINT_DUEL_CASES = {'finish-control', 'finish-free', 'haste'}
AREA_RECIPIENT_FIXES = (
    ('src/wujiang/tactical/heroes/moon_beast.py',
     '528ab7449fb35323615747a82808f7e8e0f1460f507a941ec12b5c7fd085009f',
     '8c7e3fbb053597efd48cbdf94d9d39f9b351ea852e80b3849c3786cd64648dd1', 'excel_r069'),
    ('src/wujiang/tactical/heroes/incompetent_king.py',
     'a7eb9f5fae15f0ae723bbb88b0b31196ea1fd3a126a40350783eedd597db61f0',
     'a060819d5fc65eb207fc7d25dc056d5e6f5cfa8340808be9a95f0f37b0601f9f', 'excel_r073'),
    ('src/wujiang/tactical/heroes/mechanics/avalanche.py',
     '81146b6d1adee5a9c07e72224f0cdf02c3af72861681ded6dcec9c6546ea11aa',
     '4b6d7b8c29b6fa95c0daea09f5ce35d7309f08ed9b8b83003933a07c8e1a054d', 'excel_r071'),
)
# Reconstructed the complete prior context by substituting the HEAD bytes of all
# 20 changed rules/engine files, plus the two amended rules documents. These IDs
# also bind the other game sources, binaries, machine and limits.
NOV30_CONTEXT = '540f79f0f800309c677a37844d47eb8265bab1ad658dfbe563d52d682e8a2129'
NOV29_CONTEXT = '3c468802a984ccd21809b8f90356bd8a5936354d4b1e0679f4125c4ca2bdd28d'
NOV30_CHANGED_HEROES = {'excel_r' + row for row in ('058','060','068','085','102','164','171','228','268','306','376','381')}
NOV30_UNAFFECTED_RULE_CASES = {
    'excel_r048': {'existing-test_behavior.NewBatch048PhotonLangBehaviorTests.test_drive_stops_before_first_unit_or_at_edge_and_locks_next_turn'},
    'excel_r074': {'cut-move', 'cut-area', 'cut-attached', 'cut-passive', 'cut-cooldown', 'common-protection', 'sword-synergy'},
    'excel_r114': {'second-move', 'step-cooldown', 'injury-charge', 'meteor-control',
                   'existing-test_r114_completion.R114Completion.test_meteor_starts_in_current_range_and_hits_selected_six_cells'},
    'excel_r222': {'repair-identity', 'repair-board', 'enemy-entry', 'ion-incoming', 'ion-limits', 'ion-expiry',
                   'race-at-death', 'repair-independent', 'repair-free', 'compare-react-ion_shield'},
}
FIXED_DUELS = {
    'excel_r114': {'second-move', 'step-cooldown', 'injury-charge', 'clone-expiry', 'meteor-control', 'meteor-free-choice',
                   'existing-test_r114_completion.R114Completion.test_meteor_starts_in_current_range_and_hits_selected_six_cells',
                   'existing-test_r114_completion.R114Completion.test_clone_expiry_survives_form_removal',
                   'existing-test_r114_completion.R114Completion.test_phantom_preserves_clones_for_three_owner_rounds',
                   'existing-test_r114_partial.R114ConfirmedRules.test_dragon_form_prepays_points_and_replaces_stats_body_and_traits',
                   'existing-test_r114_partial.R114ConfirmedRules.test_dragon_form_removal_restores_body_and_flight_state'},
    'ellie': {'curse-payment', 'pull-landing', 'experiment-owner-turns', 'crystal-other-turns'},
    'dark_human': {'existing-test_battle.BattleSmokeTests.test_stealth_resets_paralyzing_glove_usage',
                   'existing-test_battle.BattleSmokeTests.test_paralyzing_glove_breaks_one_shield_and_applies_effect'},
}


def runtime_fingerprinter(context, runtime, variable_paths, fingerprint):
    """Hash the normal JSON representation while reusing unchanged prefixes."""
    encode = json.JSONEncoder(sort_keys=True, ensure_ascii=True).encode
    envelope = encode(context | {'runtime': None})
    head, separator, tail = envelope.partition('"runtime": null')
    if not separator or not variable_paths <= runtime.keys():
        return lambda changes: fingerprint(context | {'runtime': runtime | changes})

    fields = []
    fixed = [head, '"runtime": {']
    for index, path in enumerate(sorted(runtime)):
        if index:
            fixed.append(', ')
        fixed.extend((encode(path), ': '))
        if path in variable_paths:
            fields.append((path, runtime[path], ''.join(fixed).encode(), {}))
            fixed = []
        else:
            fixed.append(encode(runtime[path]))
    fixed.extend(('}', tail))
    suffix = ''.join(fixed).encode()
    initial = hashlib.sha256()

    def digest(changes):
        current = initial
        for path, original, prefix, cache in fields:
            value = changes.get(path, original)
            key = (current, value)
            if key not in cache:
                advanced = current.copy()
                advanced.update(prefix)
                advanced.update(encode(value).encode())
                cache[key] = advanced
            current = cache[key]
        final = current.copy()
        final.update(suffix)
        return final.hexdigest()

    if digest({}) != fingerprint(context | {'runtime': runtime}):
        return lambda changes: fingerprint(context | {'runtime': runtime | changes})
    return digest


def alternate_contexts(context, fingerprint, supervisor_versions):
    result = []
    stages = [(context['runtime'], [])]
    # These changes followed the already signed versions, so older stages
    # never ran with either newer implementation still present.
    for label, replacements in ((DAO_SWORD_AREA_ANSWER_CHANGE, DAO_SWORD_AREA_ANSWER_FIXES),
                                (GALE_LINES_ANSWER_CHANGE, GALE_LINES_ANSWER_FIXES),
                                (ALEXANDER_POSITION_ANSWER_CHANGE, ALEXANDER_POSITION_ANSWER_FIXES),
                                (SEKTORU_POSITION_ANSWER_CHANGE, SEKTORU_POSITION_ANSWER_FIXES),
                                (ANDREW_POSITION_ANSWER_CHANGE, ANDREW_POSITION_ANSWER_FIXES),
                                (ALLIED_MAGIC_DISPLACEMENT_ANSWER_CHANGE, ALLIED_MAGIC_DISPLACEMENT_ANSWER_FIXES),
                                (WHITE_HORN_ATTACK_LOCK_ANSWER_CHANGE, WHITE_HORN_ATTACK_LOCK_ANSWER_FIXES),
                                (RACIAL_WEATHER_WINDOW_ANSWER_CHANGE, RACIAL_WEATHER_WINDOW_ANSWER_FIXES),
                                (OPOSSUM_HANDOFF_ANSWER_CHANGE, OPOSSUM_HANDOFF_ANSWER_FIXES),
                                (SPARTACUS_NATIVE_FIX_CHANGE, SPARTACUS_NATIVE_FIXES),
                                (GLADIATOR_EYE_BIND_SWAP_CHANGE, GLADIATOR_EYE_BIND_SWAP_FIXES),
                                (ALEXANDER_SWAP_RESCUE_CHANGE, ALEXANDER_SWAP_RESCUE_FIXES),
                                (ALEXANDER_NATIVE_FIX_CHANGE, ALEXANDER_NATIVE_FIXES),
                                (SEKTORU_SINGLE_FORMATION_FIX_CHANGE, SEKTORU_SINGLE_FORMATION_FIXES),
                                (SEKTORU_FORMATION_FIX_CHANGE, SEKTORU_FORMATION_FIXES),
                                (SEKTORU_SOUL_COOPERATION_FIX_CHANGE, SEKTORU_SOUL_COOPERATION_FIXES),
                                (ANDREW_ROTATION_COHORT_FIX_CHANGE, ANDREW_ROTATION_COHORT_FIXES),
                                (ANDREW_ROAR_SCORE_FIX_CHANGE, ANDREW_ROAR_SCORE_FIXES),
                                (ANDREW_ROTATION_FIX_CHANGE, ANDREW_ROTATION_FIXES),
                                (ANDREW_COOPERATION_FIX_CHANGE, ANDREW_COOPERATION_FIXES),
                                (GLADIATOR_DECLARATION_FIX_CHANGE, GLADIATOR_DECLARATION_FIXES),
                                (WHITE_HORN_LOCAL_FIX_CHANGE, WHITE_HORN_LOCAL_FIXES),
                                (STRAW_LOCAL_FIX_CHANGE, STRAW_LOCAL_FIXES),
                                (JELA_LOCAL_FIX_CHANGE, JELA_LOCAL_FIXES),
                                (LOCKED_SHENSU_SCORE_CHANGE, (LOCKED_SHENSU_SCORE_FIX,)),
                                (PANDEMONIUM_BREATH_AI_CHANGE, PANDEMONIUM_BREATH_AI_FIXES),
                                (OPOSSUM_RULE_CHANGE, OPOSSUM_RULE_FIXES),
                                (BLAZING_SUN_IMMEDIATE_CHANGE, (BLAZING_SUN_IMMEDIATE_FIX,)),
                                (SEA_EMPEROR_APPROVED_AI_CHANGE, SEA_EMPEROR_APPROVED_AI_FIXES),
                                (BLAZING_SUN_APPROVED_AI_CHANGE, BLAZING_SUN_APPROVED_AI_FIXES),
                                (BEETLE_APPROVED_AI_CHANGE, BEETLE_APPROVED_AI_FIXES),
                                (ORCA_CRAFT_CHANGE, (ORCA_CRAFT_FIX,)),
                                (ASHIGARU_GATHER_CHANGE, (ASHIGARU_GATHER_FIX,)),
                                (NIZO_JUSTICE_CHANGE, (NIZO_JUSTICE_FIX,)),
                                (FIREGATE_RULE_CHANGE, (FIREGATE_RULE_FIX,)),
                                (IRO_EYE_AND_PIERCE_CHANGE, IRO_EYE_AND_PIERCE_FIXES),
                                (YAICHI_WOOD_PREFIX_TABLE_CHANGE, (YAICHI_WOOD_PREFIX_TABLE_FIX,)),
                                (OFFICE_OWNER_FILE_CHANGE, (OFFICE_OWNER_FILE_FIX,)),
                                (ZIYAN_WORKBOOK_DUEL_CLOCK_CHANGE, (ZIYAN_WORKBOOK_DUEL_CLOCK_FIX,)),
                                (YAICHI_REVERT_TELEPORT_PRIORITY, (YAICHI_PRIORITY_FIX,)),
                                (YAICHI_SKILL_CHANGE, (YAICHI_SKILL_FIX,)),
                                (SPEAR_LEFT_RUSH_RANK_CHANGE, (SPEAR_LEFT_RUSH_RANK_FIX,)),
                                (SPEAR_LEFT_RULE_CHANGE, SPEAR_LEFT_RULE_FIXES),
                                (ZANCI_ATTACK_CHANGE, ZANCI_ATTACK_FIXES),
                                (ZANCI_AMBUSH_CHANGE, (ZANCI_AMBUSH_FIX,)),
                                (ZIYAN_SCOPED_ARC_CHANGE, ZIYAN_SCOPED_ARC_FIXES),
                                (ZIYAN_ARC_CHANGE, ZIYAN_ARC_FIXES),
                                (ZIYAN_MOUNT_CHANGE, ZIYAN_MOUNT_FIXES),
                                (TURN_END_ORDINARY_SHIELD_CHANGE, (TURN_END_ORDINARY_SHIELD_FIX,)),
                                (SEA_EMPEROR_RULE_CHANGE, (SEA_EMPEROR_RULE_FIX,)),
                                (HOPE_FRIENDLY_CROSSING_CHANGE, (HOPE_FRIENDLY_CROSSING_FIX,)),
                                (HOPE_ULTIMATE_SCORE_CHANGE, (HOPE_ULTIMATE_SCORE_FIX,)),
                                (HOPE_FORM_CHANGE, (HOPE_FORM_FIX,)),
                                (SCORPION_PIERCE_GUARD_CHANGE, (SCORPION_PIERCE_GUARD_FIX,)),
                                (SCORPION_RULE_CHANGE, SCORPION_RULE_FIXES),
                                (TURN_END_PROTECTION_CHANGE, (TURN_END_PROTECTION_FIX,)),
                                (TURN_END_SHIELD_CHANGE, (TURN_END_SHIELD_FIX,)),
                                (BLAZING_FIRE_RULE_CHANGE, BLAZING_FIRE_RULE_FIXES),
                                (OPPRESSED_SHOP_EQUIPMENT_CHANGE, OPPRESSED_SHOP_EQUIPMENT_FIXES),
                                (OPPRESSED_ATTACK_ORIGIN_CHANGE, (OPPRESSED_ATTACK_ORIGIN_FIX,)),
                                (OPPRESSED_RULE_CHANGE, (OPPRESSED_RULE_FIX,)),
                                (TREE_MOSS_HARDEN_PRIORITY_CHANGE, (TREE_MOSS_HARDEN_PRIORITY_FIX,)),
                                (TREE_MOSS_RULE_CHANGE, (TREE_MOSS_RULE_FIX,)),
                                (SACRED_MAGUS_RIDER_CHANGE, (SACRED_MAGUS_RIDER_FIX,)),
                                (SACRED_MAGUS_RULE_CHANGE, SACRED_MAGUS_RULE_FIXES),
                                (MOON_SPIRIT_RULE_CHANGE, (MOON_SPIRIT_RULE_FIX,)),
                                (ARROW_KING_DEFENSE_CHANGE, (ARROW_KING_DEFENSE_FIX,)),
                                (ARROW_KING_RULE_CHANGE, (ARROW_KING_RULE_FIX,)),
                                (ROOM_CHAIN_VIEW_CHANGE, (ROOM_CHAIN_VIEW_FIX,)),
                                (ELECTRIC_WIND_DECLARATION_CHANGE, (ELECTRIC_WIND_DECLARATION_FIX,)),
                                (MIRROR_FOLLOWUP_SCORE_CHANGE, (MIRROR_FOLLOWUP_SCORE_FIX,)),
                                (MIRROR_REACTION_SCORE_CHANGE, (MIRROR_REACTION_SCORE_FIX,)),
                                (MIRROR_MOVEMENT_SCORE_CHANGE, (MIRROR_MOVEMENT_SCORE_FIX,)),
                                (SPLIT_PLACEMENT_ID_CHANGE, SPLIT_PLACEMENT_ID_FIXES),
                                (ADD_MANA_SCORE_CHANGE, (ADD_MANA_SCORE_FIX,)),
                                (FAMAL_RULES_CHANGE, (FAMAL_RULES_FIX,)),
                                (COMMON_SPLIT_BOND_CHANGE, COMMON_SPLIT_BOND_FIXES),
                                (REWIND_FIELD_AI_CHANGE, (REWIND_FIELD_AI_FIX,)),
                                (LEV_DECISIONS_CHANGE, (LEV_DECISIONS_FIX,)),
                                (WALL_GHOST_ANSWERS_CHANGE, (WALL_GHOST_ANSWERS_FIX,)),
                                (REVIVAL_TEXT_CHANGE, (REVIVAL_TEXT_FIX,)),
                                (REVIVAL_INITIALIZATION_CHANGE, REVIVAL_INITIALIZATION_FIXES),
                                (DAO_RULE_CHANGE, (DAO_RULE_FIX,)),
                                (YINGLONG_CLONE_GUARD_CHANGE, (YINGLONG_CLONE_GUARD_FIX,)),
                                (YINGLONG_BREATH_CHANGE, YINGLONG_BREATH_FIXES),
                                (YINGLONG_RULE_CHANGE, (YINGLONG_RULE_FIX,)),
                                (SACRIFICE_ROUTE_CHANGE, (SACRIFICE_ROUTE_FIX,)),
                                (SPIRIT_AXE_RECIPIENTS_CHANGE, (SPIRIT_AXE_RECIPIENTS_FIX,)),
                                (SIR_DECLARATION_CHANGE, (SIR_DECLARATION_FIX,)),
                                (EXPERIMENT_EXPIRY_CHANGE, (EXPERIMENT_EXPIRY_FIX,)),
                                (MARTIAL_SEAL_AND_PROTECTION_CHANGE, MARTIAL_SEAL_AND_PROTECTION_FIXES),
                                (REMOTE_PIERCE_DAMAGE_CHANGE, (REMOTE_PIERCE_DAMAGE_FIX,)),
                                (LEV_JUPITER_DECLARATION_CHANGE, (LEV_JUPITER_DECLARATION_FIX,)),
                                (LEV_DANCE_EDGE_CHANGE, (LEV_DANCE_EDGE_FIX,)),
                                (HISOKA_REACTION_CHANGE, (HISOKA_REACTION_FIX,)),
                                (HISOKA_STICKY_CHANGE, (HISOKA_STICKY_FIX,)),
                                (HISOKA_DECLARATIONS_CHANGE, HISOKA_DECLARATION_FIXES),
                                (ROSE_GEOMETRY_CHANGE, (ROSE_GEOMETRY_FIX,)),
                                (ROSE_PERSISTENCE_CHANGE, (ROSE_PERSISTENCE_FIX,)),
                                (GIANT_SUPPORT_CHANGE, GIANT_SUPPORT_FIXES),
                                (GIANT_BREATH_CHANGE, (GIANT_BREATH_FIX,)),
                                (WALL_GHOST_SPEED_CHANGE, (WALL_GHOST_SPEED_FIX,)),
                                (WALL_GHOST_CHECKPOINT_CHANGE, WALL_GHOST_CHECKPOINT_FIXES),
                                (WALL_GHOST_RULE_CHANGE, WALL_GHOST_RULE_FIXES),
                                (MAGIC_SHIELD_CHANGE, (MAGIC_SHIELD_FIX,)),
                                (MIND_SUPPRESSION_CHANGE, (MIND_SUPPRESSION_FIX,)),
                                (L_STEALTH_CHANGE, L_STEALTH_FIXES),
                                (L_MOBILITY_AND_TARGET_CHANGE, (L_MOBILITY_AND_TARGET_FIX,)),
                                (CONTROL_QUERY_CHANGE, (CONTROL_QUERY_FIX,)),
                                (MESSENGER_EFFECT_CHANGE, MESSENGER_EFFECT_CHANGES),
                                (LAVA_DETONATION_CHANGE, (LAVA_DETONATION_FIX,)),
                                (LASER_LINE_CHANGE, LASER_LINE_CHANGES)):
        base, labels = stages[0]
        if all(base.get(path) == digest for path, digest, _ in replacements):
            earlier = base | {path: old for path, _, old in replacements}
            notes = [*labels, label]
            if label == YAICHI_SKILL_CHANGE and fingerprint(context | {'runtime': base}) == YAICHI_GETATTR_CHECKPOINT:
                # V1 exists as an exact signed checkpoint. It is never
                # extrapolated to a different runtime, machine or limits.
                result.append((YAICHI_PRE_GETATTR_CHECKPOINT, notes))
            result.append((fingerprint(context | {'runtime': earlier}), notes))
            stages = [(earlier, notes)]
    previous = {path: old for path, _, old in SOUL_CONTROL_CHANGES}
    stages.extend((base | previous, [*labels, SOUL_CONTROL_CHANGE]) for base, labels in tuple(stages)
                  if all(base.get(path) == digest for path, digest, _ in SOUL_CONTROL_CHANGES))
    hell_horns, gold_release, before_gold = GOLD_HOLE_DECLARATION
    if context['runtime'].get(hell_horns) == gold_release:
        god_file, god_release, _ = GREAT_GOD_CHANGES[0]
        for base, changes in tuple(stages):
            prior = base | {hell_horns: before_gold}
            previous_changes = [*changes, GOLD_HOLE_CHANGE]
            stages.append((prior, previous_changes))
            if prior.get(god_file) == god_release:
                result.append((fingerprint(context | {'runtime': prior | {god_file: GOD_CHECKPOINT_METHOD_ONLY}}),
                               previous_changes))
    if all(context['runtime'].get(path) == digest for path, digest, _, _ in AREA_RECIPIENT_FIXES):
        # These three changes landed together. Only reconstruct the actual
        # prior checkpoint, not all permutations of the three files.
        earlier = {path: old for path, _, old, _ in AREA_RECIPIENT_FIXES}
        stages.extend((base | earlier, [*paths, *earlier]) for base, paths in tuple(stages))
    # The Raider's source can already have been restored by a later change.
    earlier = {path: old for path, _, old in RAIDER_CHANGES}
    for base, paths in tuple(stages):
        if all(base.get(path) == digest for path, digest, _ in RAIDER_CHANGES):
            stages.append((base | earlier, [*paths, *earlier]))
    if all(context['runtime'].get(path) == digest for path, digest, _ in GREAT_GOD_CHANGES):
        earlier = {path: old for path, _, old in GREAT_GOD_CHANGES}
        stages.extend((base | earlier, [*paths, *earlier]) for base, paths in tuple(stages))
    for base, staged_changes in stages:
        reviewed = [c for c in (REAL_WINDOW, HORSE_ENTRY, DASH_PAYMENT, AARON_ENTRY, NEARBY_RECTANGLE,
                                CLONE_HELP_SYNC, AVALANCHE_DECLARATION, DRILL_FIVE_STEPS,
                                WHIRLWIND_DAMAGE_ENTRY, SILVER_ROCK_DECLARATION, CAT_TAUNT_DECLARATION,
                                THOR_LINE_DECLARATION, EVIL_DOCTOR_RECIPIENTS, MIRACLE_RECIPIENTS)
                    if base.get(c[0]) == c[1]]
        variable_paths = {path for path, _, _ in reviewed}
        variable_paths.update(path for supervisor in supervisor_versions for path in supervisor)
        digest = runtime_fingerprinter(context, base, variable_paths, fingerprint)
        for count in range(0 if staged_changes else 1, len(reviewed) + 1):
            for changes in combinations(reviewed, count):
                changed_runtime = {path: old for path, _, old in changes}
                paths = [*staged_changes, *(change[0] for change in changes)]
                for supervisor in supervisor_versions:
                    result.append((digest(supervisor | changed_runtime), list(dict.fromkeys(paths))))
    return result


def eligible(context, spec, fixture_codes=None, *, target_version=None, revival_timing_unchanged=False,
             split_bond_unchanged=False, receipt_sha256=None):
    versions = [context['validity'], *context.get('compatible', [])]
    if target_version in versions:
        return [target_version]
    kind, hero = spec['kind'], spec.get('hero')
    isolated_rule = (
        (kind == 'rule_case' and (
            spec.get('case_id') in NOV30_UNAFFECTED_RULE_CASES.get(hero, set()) or
            spec.get('test', '').startswith(('hero_audit_repair_factory.', 'hero_audit_crow_turns.',
                                                'hero_audit_turn_traits.', 'hero_audit_common_active.')))))
    additive_changes = {CLONE_HELP_SYNC[0], REVIVAL_TEXT_CHANGE, OFFICE_OWNER_FILE_CHANGE}
    if hero != 'excel_r177' or kind == 'catalog':
        additive_changes.add(ZIYAN_WORKBOOK_DUEL_CLOCK_CHANGE)
    if kind == 'catalog':
        additive_changes.update({DAO_SWORD_AREA_ANSWER_CHANGE, GALE_LINES_ANSWER_CHANGE, ALEXANDER_POSITION_ANSWER_CHANGE, SEKTORU_POSITION_ANSWER_CHANGE, ANDREW_POSITION_ANSWER_CHANGE, ALLIED_MAGIC_DISPLACEMENT_ANSWER_CHANGE, WHITE_HORN_ATTACK_LOCK_ANSWER_CHANGE, RACIAL_WEATHER_WINDOW_ANSWER_CHANGE, OPOSSUM_HANDOFF_ANSWER_CHANGE, SPARTACUS_NATIVE_FIX_CHANGE, GLADIATOR_EYE_BIND_SWAP_CHANGE,
                                 ALEXANDER_SWAP_RESCUE_CHANGE,
                                 ALEXANDER_NATIVE_FIX_CHANGE,
                                 SEKTORU_SINGLE_FORMATION_FIX_CHANGE,
                                 SEKTORU_FORMATION_FIX_CHANGE,
                                 SEKTORU_SOUL_COOPERATION_FIX_CHANGE,
                                 ANDREW_ROTATION_COHORT_FIX_CHANGE,
                                 ANDREW_ROAR_SCORE_FIX_CHANGE,
                                 ANDREW_ROTATION_FIX_CHANGE,
                                 ANDREW_COOPERATION_FIX_CHANGE,
                                 GLADIATOR_DECLARATION_FIX_CHANGE,
                                 WHITE_HORN_LOCAL_FIX_CHANGE,
                                 STRAW_LOCAL_FIX_CHANGE, JELA_LOCAL_FIX_CHANGE,
                                 LOCKED_SHENSU_SCORE_CHANGE, PANDEMONIUM_BREATH_AI_CHANGE})
        additive_changes.update({ZIYAN_MOUNT_CHANGE, ZIYAN_ARC_CHANGE, ZIYAN_SCOPED_ARC_CHANGE,
                                 ZANCI_AMBUSH_CHANGE, ZANCI_ATTACK_CHANGE,
                                 SPEAR_LEFT_RULE_CHANGE, SPEAR_LEFT_RUSH_RANK_CHANGE,
                                 YAICHI_SKILL_CHANGE, YAICHI_REVERT_TELEPORT_PRIORITY,
                                 YAICHI_WOOD_PREFIX_TABLE_CHANGE, IRO_EYE_AND_PIERCE_CHANGE})
    elif receipt_sha256 is not None:
        reviewed = ziyan_reviewed_receipts()
        zanci_receipts = zanci_reviewed_receipts()
        spear_receipts = spear_left_reviewed_receipts()
        yaichi_receipts = yaichi_reviewed_receipts()
        label = spec.get('case_id') or spec.get('skill') or kind
        if dao_sword_area_answer_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(DAO_SWORD_AREA_ANSWER_CHANGE)
        if gale_lines_answer_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(GALE_LINES_ANSWER_CHANGE)
        if alexander_position_answer_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(ALEXANDER_POSITION_ANSWER_CHANGE)
        if sektoru_position_answer_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(SEKTORU_POSITION_ANSWER_CHANGE)
        if andrew_position_answer_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(ANDREW_POSITION_ANSWER_CHANGE)
        if allied_magic_displacement_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(ALLIED_MAGIC_DISPLACEMENT_ANSWER_CHANGE)
        if white_horn_attack_lock_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(WHITE_HORN_ATTACK_LOCK_ANSWER_CHANGE)
        if racial_weather_window_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(RACIAL_WEATHER_WINDOW_ANSWER_CHANGE)
        if opossum_handoff_answer_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(OPOSSUM_HANDOFF_ANSWER_CHANGE)
        if spartacus_native_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(SPARTACUS_NATIVE_FIX_CHANGE)
        if gladiator_eye_bind_swap_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(GLADIATOR_EYE_BIND_SWAP_CHANGE)
        if alexander_native_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.update({ALEXANDER_NATIVE_FIX_CHANGE, ALEXANDER_SWAP_RESCUE_CHANGE})
        if sektoru_soul_cooperation_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            # Three independently checked R193 scopes retain this exact prior receipt set.
            additive_changes.update({SEKTORU_SOUL_COOPERATION_FIX_CHANGE, SEKTORU_FORMATION_FIX_CHANGE,
                                     SEKTORU_SINGLE_FORMATION_FIX_CHANGE})
        if andrew_cooperation_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            # Separate R192 scope reviews produced this exact prior-only receipt set.
            additive_changes.update({ANDREW_COOPERATION_FIX_CHANGE, ANDREW_ROTATION_FIX_CHANGE,
                                     ANDREW_ROAR_SCORE_FIX_CHANGE, ANDREW_ROTATION_COHORT_FIX_CHANGE})
        if gladiator_declaration_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(GLADIATOR_DECLARATION_FIX_CHANGE)
        if white_horn_local_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(WHITE_HORN_LOCAL_FIX_CHANGE)
        if straw_local_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(STRAW_LOCAL_FIX_CHANGE)
        if jela_local_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(JELA_LOCAL_FIX_CHANGE)
        if locked_shensu_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(LOCKED_SHENSU_SCORE_CHANGE)
        if pandemonium_breath_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(PANDEMONIUM_BREATH_AI_CHANGE)
        if opossum_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(OPOSSUM_RULE_CHANGE)
        if blazing_sun_immediate_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(BLAZING_SUN_IMMEDIATE_CHANGE)
        if sea_emperor_shortlist_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(SEA_EMPEROR_APPROVED_AI_CHANGE)
        if blazing_sun_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(BLAZING_SUN_APPROVED_AI_CHANGE)
        if beetle_reviewed_prior_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(BEETLE_APPROVED_AI_CHANGE)
        if orca_reviewed_disjoint_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(ORCA_CRAFT_CHANGE)
        if ashigaru_reviewed_disjoint_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(ASHIGARU_GATHER_CHANGE)
        if nizo_reviewed_disjoint_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(NIZO_JUSTICE_CHANGE)
        if firegate_reviewed_disjoint_receipts().get(hero, {}).get(receipt_sha256) == label:
            additive_changes.add(FIREGATE_RULE_CHANGE)
        if (hero == 'excel_r177' and label in ZIYAN_UNCHANGED_AFTER_WORKBOOK
                and yaichi_receipts['prior']['excel_r177'].get(receipt_sha256) == label):
            additive_changes.add(ZIYAN_WORKBOOK_DUEL_CLOCK_CHANGE)
        if yaichi_receipts['prior'].get(hero, {}).get(receipt_sha256) == label:
            additive_changes.update({YAICHI_SKILL_CHANGE, YAICHI_REVERT_TELEPORT_PRIORITY,
                                     YAICHI_WOOD_PREFIX_TABLE_CHANGE, IRO_EYE_AND_PIERCE_CHANGE})
        elif hero == 'excel_r180':
            if iro_reviewed_yaichi_receipts().get(receipt_sha256) == label:
                additive_changes.add(IRO_EYE_AND_PIERCE_CHANGE)
            local_v0_v1 = any(yaichi_receipts[version].get(receipt_sha256) == label
                              for version in ('local_v0', 'local_v1'))
            local_v2 = yaichi_receipts['local_v2'].get(receipt_sha256) == label
            if local_v0_v1:
                additive_changes.update({YAICHI_SKILL_CHANGE, YAICHI_REVERT_TELEPORT_PRIORITY})
            elif local_v2:
                additive_changes.add(YAICHI_REVERT_TELEPORT_PRIORITY)
            if (((local_v0_v1 or local_v2) and not label.startswith('yaichi-bow-'))
                    or YAICHI_RESUMED_INDEPENDENT_RECEIPTS.get(receipt_sha256) == label):
                additive_changes.add(YAICHI_WOOD_PREFIX_TABLE_CHANGE)
        disjoint = reviewed['disjoint'].get(hero, {}).get(receipt_sha256) == label
        if disjoint:
            additive_changes.update({ZIYAN_MOUNT_CHANGE, ZIYAN_ARC_CHANGE, ZIYAN_SCOPED_ARC_CHANGE})
        elif hero == 'excel_r177':
            if reviewed['local']['V1'].get(receipt_sha256) == label:
                additive_changes.update({ZIYAN_ARC_CHANGE, ZIYAN_SCOPED_ARC_CHANGE})
            elif reviewed['local']['V2'].get(receipt_sha256) == label:
                additive_changes.add(ZIYAN_SCOPED_ARC_CHANGE)
        zanci_prior = disjoint or (hero == 'excel_r177' and zanci_receipts['prior_r177'].get(receipt_sha256) == label)
        if zanci_prior:
            additive_changes.update({ZANCI_AMBUSH_CHANGE, ZANCI_ATTACK_CHANGE})
        elif hero == 'excel_r178' and zanci_receipts['local_v1'].get(receipt_sha256) == label:
            additive_changes.add(ZANCI_ATTACK_CHANGE)
        if zanci_prior or (hero == 'excel_r178' and spear_receipts['prior_r178'].get(receipt_sha256) == label):
            additive_changes.update({SPEAR_LEFT_RULE_CHANGE, SPEAR_LEFT_RUSH_RANK_CHANGE})
        elif hero == 'excel_r179':
            if spear_receipts['local_v0'].get(receipt_sha256) == label:
                additive_changes.update({SPEAR_LEFT_RULE_CHANGE, SPEAR_LEFT_RUSH_RANK_CHANGE})
            elif spear_receipts['local_v1'].get(receipt_sha256) == label:
                additive_changes.add(SPEAR_LEFT_RUSH_RANK_CHANGE)
    # The shared charge can also be exercised by an opponent. Only fixed
    # rule fixtures and signed boards with a disjoint cast can reuse evidence.
    test = spec.get('test', '')
    factory_reaction = (hero == 'excel_r222'
        and test == 'hero_audit_paired_choices.ReactionComparison.compare'
        and spec.get('board_sha256') == 'f298df23f32b77ac0071c9441c1ca8dab6efe271adf5b38df32639990bce82e9')
    fixed_rule = (kind == 'rule_case' and hero in {'excel_r145', 'excel_r146', 'excel_r222'}
                  and (test.startswith(NO_GREAT_GOD_FIXTURES) or factory_reaction))
    fixed_board = (kind in ('skill', 'full') and fixture_codes is not None
                   and FLAME_CHARGE_USERS.isdisjoint(fixture_codes))
    god_paths = {path for path, _, _ in GREAT_GOD_CHANGES}
    if hero not in FLAME_CHARGE_USERS and (kind in ('catalog', 'inventory') or fixed_rule or fixed_board):
        additive_changes.update(god_paths)
    separate_gold_rule = fixed_rule or (kind == 'rule_case' and (
        (hero == 'excel_r147' and test.startswith('hero_audit_great_god'))
        or (hero == 'excel_r108' and test.startswith('hero_audit_silver_'))))
    separate_gold_board = kind in ('skill', 'full') and fixture_codes is not None and 'excel_r148' not in fixture_codes
    if (hero != 'excel_r148' and (kind in ('catalog', 'inventory') or separate_gold_rule or separate_gold_board)):
        additive_changes.add(GOLD_HOLE_CHANGE)
    # The Raider's already-enabled lethal-attack check moved unchanged. The
    # new behavior is local to Soul Manipulator AI and control-victory wording.
    separate_soul_rule = separate_gold_rule or (kind == 'rule_case' and hero == 'excel_r148'
                                               and test.startswith('hero_audit_gold_'))
    separate_soul_board = (kind in ('skill', 'full') and fixture_codes is not None
                           and 'excel_r078' not in fixture_codes)
    if hero != 'excel_r078' and (kind in ('catalog', 'inventory') or separate_soul_rule or separate_soul_board):
        additive_changes.add(SOUL_CONTROL_CHANGE)
    # These directed tests and signed timing boards use the named hero as
    # the decision maker. The nearby elite soldiers are targets or bystanders.
    separate_laser_rule = separate_soul_rule or (kind == 'rule_case' and (
        (hero == 'excel_r078' and test.startswith(('hero_audit_soul_', 'hero_audit_protection.',
                                                  'test_behavior.NewBatch078SoulManipulatorBehaviorTests.')))
        or (hero == 'excel_r222' and test.startswith('hero_audit_reactions.SavedReaction.')
            and spec.get('board_sha256') == 'f298df23f32b77ac0071c9441c1ca8dab6efe271adf5b38df32639990bce82e9')))
    directed_heroes = {'excel_r078', 'excel_r145', 'excel_r146', 'excel_r147', 'excel_r148', 'excel_r222'}
    separate_laser_board = (kind in ('full', 'skill') and fixture_codes is not None and hero in directed_heroes
                            and spec.get('skill') not in {'machine_gun', 'electronic_laser', 'hell_slash'})
    if kind in ('catalog', 'inventory') or separate_laser_rule or separate_laser_board:
        additive_changes.add(LASER_LINE_CHANGE)
    separate_lava_rule = separate_laser_rule or (kind == 'rule_case' and hero == 'excel_r224' and (
        test.startswith('hero_audit_laser_') or test in {
            'test_battle.BattleSmokeTests.test_electronic_dragons_apply_alias_damage_bonus_and_nonstacking_aura',
            'test_battle.BattleSmokeTests.test_excel_roster_magic_warrior_hell_slash_hits_line',
            'test_battle.BattleSmokeTests.test_machine_gun_can_hit_stealthed_enemy_with_cell_targeting',
        }))
    separate_lava_board = (kind in ('full', 'skill') and hero in directed_heroes | {'excel_r224'}
                           and fixture_codes is not None and 'excel_r149' not in fixture_codes)
    if kind in ('catalog', 'inventory') or separate_lava_rule or separate_lava_board:
        additive_changes.add(LAVA_DETONATION_CHANGE)
    # In these directed duels any ordinary/shared pierce is received by the
    # same unmoved units. None uses R150 or either of R151's spears.
    separate_messenger_rule = separate_lava_rule or (kind == 'rule_case' and hero == 'excel_r149'
        and test.startswith(('hero_audit_lava_', 'test_r149_partial.R149ConfirmedHawkRules.')))
    separate_messenger_board = (kind in ('skill', 'full') and hero in directed_heroes | {'excel_r149', 'excel_r224'}
                                and fixture_codes is not None and {'excel_r150', 'excel_r151'}.isdisjoint(fixture_codes))
    if kind in ('catalog', 'inventory') or separate_messenger_rule or separate_messenger_board:
        additive_changes.add(MESSENGER_EFFECT_CHANGE)
    # Previously reviewed control cases use skills with supplied targets or
    # cells. The new case specifically exercises a cell-free skill preview.
    separate_query_rule = separate_messenger_rule or (kind == 'rule_case' and (
        (hero == 'excel_r150' and test.startswith(('hero_audit_mana_', 'test_behavior.NewBatch150ManaMessengerBehaviorTests.')))
        or (hero == 'excel_r078' and test.startswith('hero_audit_soul_')
            and spec.get('case_id') != 'controlled-targetless-skill-listing')))
    separate_query_board = (kind in ('skill', 'full') and fixture_codes is not None and
                            ('excel_r078' not in fixture_codes or hero == 'excel_r078'))
    if kind in ('catalog', 'inventory') or separate_query_rule or separate_query_board:
        additive_changes.add(CONTROL_QUERY_CHANGE)
    # R150's shared spear cases exercise the same two enemy recipients. R151
    # never counters, moves or targets an ally in either fixture.
    separate_l_rule = hero != 'excel_r151' and (separate_query_rule or (kind == 'rule_case' and (
        (hero in {'excel_r149', 'excel_r150'} and test.startswith(('hero_audit_lava_', 'hero_audit_mana_')))
        or (hero == 'excel_r224' and test.startswith('hero_audit_laser_')))))
    separate_l_board = (kind in ('skill', 'full') and fixture_codes is not None
                        and 'excel_r151' not in fixture_codes)
    if kind in ('catalog', 'inventory') or separate_l_rule or separate_l_board:
        additive_changes.add(L_MOBILITY_AND_TARGET_CHANGE)
    l_rule_uses_no_free_stealth = (kind == 'rule_case' and hero == 'excel_r151'
        and spec.get('case_id') in {'counter-mobility-current-turn', 'two-attacks-three-moves',
                                  'spear-allied-recipients', 'gold-blocked-by-shield',
                                  'spear-shared-enemy-guard', 'protection-fatal-threat',
                                  'protection-successive', 'block-counter-fatal-threat'})
    if (kind == 'catalog' or (kind == 'inventory' and hero != 'excel_r151')
            or separate_l_rule or separate_l_board or l_rule_uses_no_free_stealth):
        additive_changes.add(L_STEALTH_CHANGE)
    separate_suppression_rule = kind == 'rule_case' and (
        separate_l_rule or (hero == 'excel_r151' and (
            test.startswith(('hero_audit_l_', 'hero_audit_protection.'))
            or spec.get('case_id') == 'spear-shared-enemy-guard'))
        or (hero == 'excel_r078' and spec.get('case_id') == 'controlled-targetless-skill-listing')
        or (hero == 'excel_r152' and spec.get('case_id') == 'mana-recovers-to-nine'))
    separate_suppression_board = (kind in ('skill', 'full') and fixture_codes is not None
                                  and 'excel_r152' not in fixture_codes)
    if kind in ('catalog', 'inventory') or separate_suppression_rule or separate_suppression_board:
        additive_changes.add(MIND_SUPPRESSION_CHANGE)
    # The fixed R152 cases below use no magic shield or only a single actual
    # threat. On the full-choice input a clean replay also matched its prior
    # candidate-and-choice witness after the shield correction.
    separate_shield_rule = kind == 'rule_case' and (separate_suppression_rule or (
        hero == 'excel_r152' and test.startswith((
            'hero_audit_mind_suppression.', 'hero_audit_mind_mana.', 'hero_audit_mind_rules.',
            'hero_audit_mind_choices.', 'hero_audit_mind_hyper.',
            'test_behavior.NewBatch152MindDemonBehaviorTests.'))))
    separate_shield_board = kind in ('skill', 'full') and (
        (fixture_codes is not None and MAGIC_SHIELD_HOLDERS.isdisjoint(fixture_codes)) or
        (hero == 'excel_r152' and spec.get('skill') != 'magic_shield' and
         spec.get('original_input_sha256') in R152_SHIELD_INDEPENDENT_BOARDS))
    if kind in ('catalog', 'inventory') or separate_shield_rule or separate_shield_board:
        additive_changes.add(MAGIC_SHIELD_CHANGE)
    separate_wall_rule = kind == 'rule_case' and (
        separate_shield_rule or (hero == 'excel_r152' and test.startswith('hero_audit_mind_')))
    separate_wall_board = (kind in ('skill', 'full') and fixture_codes is not None
                           and {'excel_r153', 'excel_r180', 'wall_ghost_maze_wall'}.isdisjoint(fixture_codes))
    if kind in ('catalog', 'inventory') or separate_wall_rule or separate_wall_board:
        additive_changes.update({WALL_GHOST_RULE_CHANGE, WALL_GHOST_CHECKPOINT_CHANGE, WALL_GHOST_SPEED_CHANGE})
    if hero == 'excel_r153':
        # The earlier tests already contain the terrain, cost and preview fixes.
        # They construct new actors with the flag, so the fallback for old saves
        # cannot change these results. Only the profiling wrapper changed.
        if kind == 'rule_case' and test.startswith('hero_audit_wall_ghost_'):
            additive_changes.update({WALL_GHOST_CHECKPOINT_CHANGE, WALL_GHOST_SPEED_CHANGE})
        if kind == 'skill' and spec.get('skill') != 'wall_ghost_maze':
            additive_changes.update({WALL_GHOST_CHECKPOINT_CHANGE, WALL_GHOST_SPEED_CHANGE})
    # The shared shield candidate change only affects real free-use providers.
    # The signed disjoint boards and reviewed fixed duels have no such charge.
    own_wall_rule = hero == 'excel_r153' and kind == 'rule_case' and test.startswith('hero_audit_wall_ghost_')
    separate_giant_board = (kind in ('skill', 'full') and fixture_codes is not None
                            and FREE_REACTION_PROVIDERS.isdisjoint(fixture_codes))
    if kind in ('catalog', 'inventory') or separate_wall_rule or own_wall_rule or separate_giant_board:
        additive_changes.update({GIANT_SUPPORT_CHANGE, GIANT_BREATH_CHANGE})
    if hero == 'excel_r154' and kind == 'rule_case':
        if spec.get('case_id') in {'giant-own-protection', 'giant-aura-live-boundaries',
                                   'giant-harden-free-choice', 'giant-breath-frost',
                                   'giant-breath-free-choice', 'giant-roar-breath-free-choice'}:
            additive_changes.add(GIANT_SUPPORT_CHANGE)
        if spec.get('case_id') in {'giant-own-protection', 'giant-aura-live-boundaries', 'giant-harden-free-choice'}:
            additive_changes.add(GIANT_BREATH_CHANGE)
    separate_rose_rule = kind == 'rule_case' and (separate_wall_rule or own_wall_rule
        or (hero == 'excel_r154' and test.startswith('hero_audit_giant_'))
        or (hero == 'excel_r155' and test.startswith(
            ('hero_audit_rose_common.', 'hero_audit_rose_traits.', 'hero_audit_rose_opportunity.'))))
    separate_rose_board = (kind in ('skill', 'full') and fixture_codes is not None
                           and 'excel_r155' not in fixture_codes)
    if kind in ('catalog', 'inventory') or separate_rose_rule or separate_rose_board:
        additive_changes.update({ROSE_PERSISTENCE_CHANGE, ROSE_GEOMETRY_CHANGE})
    # In previously reviewed fixed duels any Hisoka move is manually chosen.
    # Its path and damage recipients are unchanged and those checks neither use
    # Hisoka's own control skills nor inspect his remaining normal-move budget.
    separate_hisoka_rule = kind == 'rule_case' and (separate_rose_rule
        or (hero == 'excel_r155' and test.startswith('hero_audit_rose_')))
    separate_hisoka_board = (kind in ('skill', 'full') and fixture_codes is not None
                             and {'excel_r156', 'hisoka_mirage'}.isdisjoint(fixture_codes))
    if kind in ('catalog', 'inventory') or separate_hisoka_rule or separate_hisoka_board:
        additive_changes.update({HISOKA_DECLARATIONS_CHANGE, HISOKA_STICKY_CHANGE, HISOKA_REACTION_CHANGE})
    if hero == 'excel_r156' and kind == 'rule_case':
        case_id = spec.get('case_id')
        if case_id != 'hisoka-reactive-move-choice':
            additive_changes.add(HISOKA_REACTION_CHANGE)
        if case_id not in {'hisoka-sticky-choice', 'hisoka-reactive-move-choice'}:
            additive_changes.add(HISOKA_STICKY_CHANGE)
        if case_id in {'hisoka-poker-choice', 'hisoka-mirage-off-turn', 'hisoka-mirage-choice'}:
            additive_changes.add(HISOKA_DECLARATIONS_CHANGE)
    # The verified duels put no Lev or Remote Pierce caster in a free-choice
    # position. Timed boards must actually identify their roster to reuse results.
    separate_lev_rule = kind == 'rule_case' and (separate_hisoka_rule or
        (hero == 'excel_r156' and test.startswith('hero_audit_hisoka_')))
    separate_lev_board = (kind in ('skill', 'full') and fixture_codes is not None
                          and 'excel_r157' not in fixture_codes)
    if kind in ('inventory', 'catalog') or separate_lev_rule or separate_lev_board:
        additive_changes.update({LEV_DANCE_EDGE_CHANGE, LEV_JUPITER_DECLARATION_CHANGE})
    if kind in ('inventory', 'catalog') or separate_lev_rule:
        additive_changes.add(REMOTE_PIERCE_DAMAGE_CHANGE)
    if kind in ('skill', 'full') and fixture_codes is not None:
        # These frozen fixtures contain only the already reviewed roster
        # and no actor with the omitted common damage skill.
        if REMOTE_PIERCE_USERS.isdisjoint(fixture_codes) and hero not in REMOTE_PIERCE_USERS:
            additive_changes.add(REMOTE_PIERCE_DAMAGE_CHANGE)
    if hero == 'excel_r157':
        lev_case = spec.get('case_id')
        if kind == 'rule_case' and lev_case not in {'lev-jupiter-entrant', 'lev-jupiter-choice'}:
            additive_changes.add(LEV_JUPITER_DECLARATION_CHANGE)
        if kind == 'rule_case' and lev_case in {'lev-swordsman-pierce', 'lev-dance-caster-destroyed'}:
            additive_changes.add(LEV_DANCE_EDGE_CHANGE)
        if kind == 'rule_case' and lev_case not in {'lev-remote-pierce', 'lev-remote-breath'}:
            additive_changes.add(REMOTE_PIERCE_DAMAGE_CHANGE)
        if kind == 'skill' and spec.get('skill') in {
                'battle_dance', 'prelude', 'jupiter', 'protection', 'chain_pull', 'chess_synergy_pierce'}:
            # Each of these cases scores just this ability on a legal saved
            # board with no Remote Pierce being declared or simulated.
            additive_changes.add(REMOTE_PIERCE_DAMAGE_CHANGE)
    # A normal Protection preview enumerates only the actual protected body.
    # The new declaration check rejects unrelated extra recipients without
    # changing any of those generated candidates or their settlement.
    separate_martial_board = (kind in ('skill', 'full') and fixture_codes is not None
                              and 'excel_r158' not in fixture_codes)
    separate_martial_rule = (kind == 'rule_case' and (separate_lev_rule
        or (hero == 'excel_r157' and test.startswith('hero_audit_lev_'))))
    if (kind in ('inventory', 'catalog') or separate_martial_board or separate_martial_rule):
        additive_changes.add(MARTIAL_SEAL_AND_PROTECTION_CHANGE)
    separate_sir_rule = (kind == 'rule_case' and (separate_martial_rule
        or (hero == 'excel_r158' and test.startswith('hero_audit_magic_warrior_'))))
    separate_spirit_axe_board = (kind in ('skill', 'full') and fixture_codes is not None
                                 and 'excel_r160' not in fixture_codes)
    separate_spirit_axe_rule = (kind == 'rule_case' and (separate_sir_rule
        or (hero == 'excel_r159' and (test.startswith('hero_audit_sir_')
            or test == 'test_r159_completion.R159Completion.test_coincidence_forces_enemy_move_on_s_turn_with_own_quota'))))
    separate_yinglong_rule = (kind == 'rule_case' and (separate_spirit_axe_rule
        or (hero == 'excel_r160' and test.startswith('hero_audit_dead_soul_'))))
    separate_dao_rule = kind == 'rule_case' and (separate_yinglong_rule
        or (hero == 'excel_r161' and test.startswith('hero_audit_yinglong_')))
    separate_dao_board = (kind in ('skill', 'full') and fixture_codes is not None
                          and {'excel_r162', 'dao_sword'}.isdisjoint(fixture_codes))
    earlier_l_cases = {'spear-allied-recipients', 'red-shield-cooldown', 'gold-dodge-healing',
                       'gold-blocked-by-shield', 'spear-shared-enemy-guard', 'haste-unused-expires',
                       'haste-to-reach-kill', 'growth-excludes-ally-summon', 'free-follow-up-attacks',
                       'team-free-pierce', 'stealth-fatal-threat', 'protection-fatal-threat',
                       'protection-successive', 'block-counter-fatal-threat',
                       'counter-mobility-current-turn', 'two-attacks-three-moves'}
    # These discrete rule cases use ordinary boards and do not remove a gold-spear recipient.
    separate_revival_rule = kind == 'rule_case' and (
        separate_dao_rule or (hero == 'excel_r151' and spec.get('case_id') in earlier_l_cases)
        or (hero == 'excel_r162' and test.startswith('hero_audit_dao_')))
    earlier_wall_cases = {'maze-paid-repeat-and-walls', 'maze-preview-keeps-ids',
                          'maze-frost-actual-payment', 'maze-wall-formal-break'}
    # Previously legal hand-picked layouts are still legal. The relaxed rule
    # does change which new layouts can be generated or chosen by full AI.
    unaffected_wall_case = (own_wall_rule and (spec.get('case_id') in earlier_wall_cases
                           or test.startswith(('hero_audit_wall_ghost_rock.', 'hero_audit_wall_ghost_terrain.',
                                               'hero_audit_wall_ghost_common.', 'hero_audit_wall_ghost_form_threat.'))))
    # These Lev cases used no Jupiter, no competing Prelude area and no
    # destruction of a dance owner. Full AI and Jupiter benchmarks changed.
    lev_unchanged_cases = {'lev-full-opportunity', 'lev-dance-edge', 'lev-dance-placement',
                           'lev-dance-recovery', 'lev-prelude-choice', 'lev-protection',
                           'lev-remote-pierce', 'lev-chain', 'lev-remote-breath',
                           'lev-remote-breath-edge', 'lev-swordsman-pierce'}
    lev_unchanged_skills = {'battle_dance', 'protection', 'remote_pierce',
                            'chain_pull', 'remote_dragon_breath', 'chess_synergy_pierce'}
    if (separate_lev_board or separate_revival_rule and hero != 'excel_r157'
            or unaffected_wall_case
            or kind == 'rule_case' and hero == 'excel_r151' and spec.get('case_id') == 'gold-revival-is-not-healing'
            or kind in ('inventory', 'catalog') and hero != 'excel_r157'
            or hero == 'excel_r157' and (kind == 'rule_case' and spec.get('case_id') in lev_unchanged_cases
                                        or kind == 'skill' and spec.get('skill') in lev_unchanged_skills)):
        additive_changes.add(LEV_DECISIONS_CHANGE)
    # Only Rewind's optional-use scoring changed. Keep the actual manually
    # chosen field case and other scenes without a scored Rewind prompt.
    r160_unchanged_rules = {
        'dead-soul-rewind-field', 'dead-soul-haste', 'dead-soul-leap',
        'dead-soul-drain', 'dead-soul-protection', 'dead-soul-machine-gun',
        'dead-soul-gun-recipients', 'dead-soul-axe-friendly-edge', 'dead-soul-axe-frozen-arc',
        'dead-soul-axe-free-choice', 'dead-soul-full-opportunity', 'dead-soul-sacrifice-reset-move',
        'dead-soul-sacrifice-free-attack', 'dead-soul-sacrifice-hold', 'dead-soul-sacrifice-blocked-route',
        'dead-soul-sacrifice-open-route', 'dead-soul-sword-three', 'dead-soul-sword-six',
    }
    if (separate_spirit_axe_board or separate_revival_rule and hero != 'excel_r160'
            or unaffected_wall_case
            or kind == 'rule_case' and hero == 'excel_r151' and spec.get('case_id') == 'gold-revival-is-not-healing'
            or kind in ('inventory', 'catalog') and hero != 'excel_r160'
            or hero == 'excel_r160' and (kind == 'rule_case' and spec.get('case_id') in r160_unchanged_rules
                                        or kind == 'skill' and spec.get('skill') != 'hungry_soul_rewind')):
        additive_changes.add(REWIND_FIELD_AI_CHANGE)
    # The reviewed directed cases either do not create a standard clone or
    # do so without a shared stat bond. Saved timing boards must prove the
    # latter through their signed input even if a different hero is tested.
    if (kind in ('inventory', 'catalog') or split_bond_unchanged
            or separate_revival_rule and hero != 'excel_r161'
            or unaffected_wall_case
            or kind == 'rule_case' and hero == 'excel_r151' and spec.get('case_id') == 'gold-revival-is-not-healing'
            or kind == 'rule_case' and hero == 'excel_r161' and test.startswith('hero_audit_yinglong_')
            and spec.get('case_id') not in {'yinglong-clone-bond', 'yinglong-clone-speed-bond',
                                            'yinglong-clone-bond-below-threshold'}):
        additive_changes.add(COMMON_SPLIT_BOND_CHANGE)
    # Only the R163 local kit changed. The three hand-picked Famal cases
    # below exercise other abilities, or register only the available skills.
    if (kind in ('inventory', 'catalog') and hero != 'excel_r163'
            or kind in ('skill', 'full') and fixture_codes is not None and 'excel_r163' not in fixture_codes
            or separate_revival_rule or unaffected_wall_case
            or kind == 'rule_case' and hero == 'excel_r151' and spec.get('case_id') == 'gold-revival-is-not-healing'
            or kind == 'rule_case' and hero == 'excel_r163' and spec.get('case_id') in {
                'famal-common-resources', 'famal-allocation-choose', 'famal-full-opportunity'}):
        additive_changes.add(FAMAL_RULES_CHANGE)
    # Add Mana's only changed branch scores a friendly unbounded recipient.
    # The reviewed Famal duels use one Famal. At the ordinary fee its self cast
    # has zero gain after payment in both versions; the unlimited ally duel is separate.
    famal_unchanged_add_mana_rules = {
        'famal-full-opportunity', 'famal-common-resources', 'famal-allocation-choose',
        'famal-owner-giant', 'famal-giant-frost', 'famal-giant-temp-flight', 'famal-giant-attack-choice',
        'famal-antler-choice', 'famal-antler-defenses-cooldown', 'famal-antler-reaction-leave',
        'famal-antler-multi', 'famal-antler-edge', 'famal-breath-choice', 'famal-haste-choice',
        'famal-knockback-choice', 'famal-large-drain-choice',
    }
    case_id = spec.get('case_id')
    skill = spec.get('skill')
    unchanged_add_mana_rule = kind == 'rule_case' and (
        separate_revival_rule or unaffected_wall_case or isolated_rule
        or hero == 'excel_r151' and case_id == 'gold-revival-is-not-healing'
        or hero == 'excel_r163' and test.startswith('hero_audit_famal_')
        and case_id in famal_unchanged_add_mana_rules)
    unchanged_add_mana_board = (kind in ('skill', 'full') and hero != 'excel_r163'
                                and fixture_codes is not None
                                and UNBOUNDED_MANA_PROVIDERS.isdisjoint(fixture_codes))
    isolated_famal_input = FAMAL_ISOLATED_ADD_MANA_BOARDS.get(skill)
    unchanged_add_mana_skill = kind == 'skill' and (
        spec.get('scenario') == 'mixed-reaction' and skill != 'add_mana'
        or hero == 'excel_r163' and isolated_famal_input is not None
        and spec.get('original_input_sha256') == isolated_famal_input)
    if (kind in ('inventory', 'catalog') or unchanged_add_mana_rule
            or unchanged_add_mana_board or unchanged_add_mana_skill):
        additive_changes.add(ADD_MANA_SCORE_CHANGE)
    # Real split choices and settlements can change allocated IDs. Only reuse
    # frozen boards with a reviewed cast, or a rule fixture with no split probe.
    split_disjoint_rule = kind == 'rule_case' and (
        test.startswith(SPLIT_PLACEMENT_RULE_FIXTURES.get(hero, ()))
        or test == 'hero_audit_same_action.SameAction.resolve'
        and hero in SPLIT_PLACEMENT_SETTLEMENT_BOARDS
        and spec.get('board_sha256') == SPLIT_PLACEMENT_SETTLEMENT_BOARDS[hero])
    # In this saved scene R053 is present only as the next basic-attack
    # threat to the R078 actor. This benchmark generates and scores Stealth.
    soul_stealth_board = (kind == 'skill' and hero == 'excel_r078' and skill == 'stealth'
                          and fixture_codes == {'elite_soldier', 'excel_r053', 'excel_r078'}
                          and spec.get('original_input_sha256') ==
                          '3cc60dd706bf9b71d47e01ac847b3d5923d5408c2e6c718a531b90abe1e516b5')
    # N has Split on this board. Standard AI only scores R146's Light Wall
    # in the saved chain window of N's already-declared basic attack.
    miracle_wall_board = (kind == 'skill' and hero == 'excel_r146' and skill == 'light_wall'
                          and spec.get('scenario') == 'mixed-reaction'
                          and fixture_codes == {'n', 'elite_soldier', 'excel_r146'}
                          and spec.get('original_input_sha256') == MIRACLE_LIGHT_WALL_INPUT)
    split_disjoint_timing = kind in ('skill', 'full') and hero != 'excel_r164' and (
        fixture_codes is not None and bool(fixture_codes) and fixture_codes <= SPLIT_PLACEMENT_DISJOINT_ROSTER
        or hero == 'excel_r163' and spec.get('units') == 30
        and spec.get('original_input_sha256') in FAMAL_REVIEWED_TIMING_INPUTS
        or soul_stealth_board or miracle_wall_board)
    if (kind == 'catalog' or kind == 'inventory' and hero != 'excel_r164'
            or split_disjoint_rule or split_disjoint_timing):
        additive_changes.add(SPLIT_PLACEMENT_ID_CHANGE)
    # The terrain guard is reached only while scoring a Movement candidate.
    # Manual bindings and genuine reaction windows never score that active skill.
    mirror_score_disjoint_rule = kind == 'rule_case' and (
        split_disjoint_rule or separate_revival_rule or unaffected_wall_case
        or hero == 'excel_r164' and (test.startswith('hero_audit_black_god_')
            or test == 'test_behavior.NewBatch164BlackGodBehaviorTests.test_each_clone_may_drain_and_move_independently')
        or hero == 'excel_r165' and case_id in MIRROR_MOVEMENT_SCORE_DISJOINT_RULES
        and test.startswith(('hero_audit_mirror_', 'test_behavior.NewBatch165MirrorMageBehaviorTests.')))
    board_input = spec.get('original_input_sha256')
    mirror_score_disjoint_timing = (kind in ('skill', 'full') and hero != 'excel_r165' and (
        bool(fixture_codes) and 'excel_r165' not in fixture_codes
        or hero == 'excel_r163' and board_input in FAMAL_REVIEWED_TIMING_INPUTS
        or hero == 'excel_r164' and board_input in BLACK_GOD_MIRROR_DISJOINT_INPUTS))
    isolated_mirror_skill = (kind == 'skill' and hero == 'excel_r165' and (
        spec.get('scenario') == 'mixed-reaction' and skill in {'light_wall', 'mirror_reaction'}
        or skill in MIRROR_DISJOINT_SKILL_INPUTS and board_input == MIRROR_DISJOINT_SKILL_INPUTS[skill]))
    if (kind in ('inventory', 'catalog') or mirror_score_disjoint_rule
            or mirror_score_disjoint_timing or isolated_mirror_skill):
        additive_changes.add(MIRROR_MOVEMENT_SCORE_CHANGE)
    # A manual mirror can still resolve identically. Standard mirror reactions
    # on damaging skills can score differently even when the action stays legal.
    mirror_reaction_disjoint_rule = (mirror_score_disjoint_rule
        and (hero != 'excel_r165' or case_id != 'mirror-reaction-choice')
        or kind == 'rule_case' and hero == 'excel_r165' and case_id in {
            'mirror-movement-choice', 'mirror-movement-useful-target'}
        and test.startswith(('hero_audit_mirror_common.', 'hero_audit_mirror_edges.')))
    mirror_reaction_disjoint_skill = (kind == 'skill' and hero == 'excel_r165'
        and skill in MIRROR_REACTION_SCORE_DISJOINT_INPUTS
        and board_input == MIRROR_REACTION_SCORE_DISJOINT_INPUTS[skill])
    if (kind in ('inventory', 'catalog') or mirror_reaction_disjoint_rule
            or mirror_score_disjoint_timing or mirror_reaction_disjoint_skill):
        additive_changes.add(MIRROR_REACTION_SCORE_CHANGE)
    # The extracted follow-up has the same formal payload. Only probes of a
    # selected Mirror Reaction now see the wrapper when opening its child window.
    mirror_followup_disjoint_rule = (kind == 'rule_case' and hero == 'excel_r165'
        and MIRROR_FOLLOWUP_DISJOINT_RULES.get(case_id) == test)
    # This signed whole-turn input begins on Silver's own active turn with
    # elite soldiers as the only other units and no pending reaction window.
    mirror_followup_disjoint_full = (kind == 'full' and hero == 'excel_r165'
        and spec.get('scenario') == 'mixed-contact'
        and board_input == MIRROR_DISJOINT_SKILL_INPUTS['remote_dragon_breath'])
    if (MIRROR_REACTION_SCORE_CHANGE in additive_changes or mirror_followup_disjoint_rule
            or mirror_followup_disjoint_full):
        additive_changes.add(MIRROR_FOLLOWUP_SCORE_CHANGE)
    # The reviewed fixtures have no R166 or installed Electric Wind. Legacy
    # fixed inputs without a roster receipt are matched to exact signed boards.
    wind_disjoint_rule = (mirror_reaction_disjoint_rule or mirror_followup_disjoint_rule
        or kind == 'rule_case' and hero == 'excel_r165' and (
            case_id == 'mirror-reaction-choice'
            and test == 'hero_audit_mirror_reactions.MirrorReactionAudit.standard_prefers_mirror_to_break_lethal_incoming'
            or test.startswith('hero_audit_mirror_scores.MirrorScoreAudit.')
            and spec.get('saved_evidence') in MIRROR_ELECTRIC_WIND_DISJOINT_REPLAYS))
    wind_disjoint_timing = (kind in ('skill', 'full') and hero != 'excel_r166'
        and skill not in {'electric_wind', 'auto_electric_wind'} and (
            bool(fixture_codes) and 'excel_r166' not in fixture_codes
            or hero == 'excel_r163' and board_input in FAMAL_REVIEWED_TIMING_INPUTS
            or hero == 'excel_r164' and board_input in BLACK_GOD_MIRROR_DISJOINT_INPUTS
            or hero == 'excel_r165' and board_input in MIRROR_ELECTRIC_WIND_DISJOINT_INPUTS))
    if (kind in ('inventory', 'catalog') or hero != 'excel_r166' and wind_disjoint_rule
            or wind_disjoint_timing):
        additive_changes.add(ELECTRIC_WIND_DECLARATION_CHANGE)
    # The room projection only serializes outgoing data. The registry and
    # pressure workers go directly through Battle and the AI entry points.
    room_view_disjoint_rule = (kind == 'rule_case' and test not in ROOM_VIEW_AUDIT_TESTS
        and (wind_disjoint_rule or hero == 'excel_r166' and test.startswith((
            'hero_audit_electric_active.', 'hero_audit_electric_auto.', 'hero_audit_electric_breath_limits.',
            'hero_audit_electric_boundaries.', 'hero_audit_electric_common.', 'hero_audit_electric_effect_limits.',
            'hero_audit_electric_position.', 'hero_audit_electric_recipients.',
            'hero_audit_electric_edge_targets.ElectricEdgeTargets.clipped_rectangle_hits_hidden_but_ignores_banished'))))
    if kind in ('catalog', 'inventory', 'skill', 'full', 'profile') or room_view_disjoint_rule:
        additive_changes.add(ROOM_CHAIN_VIEW_CHANGE)
    arrow_disjoint_rule = kind == 'rule_case' and hero != 'excel_r167' and (
        room_view_disjoint_rule or hero == 'excel_r166' and test in ROOM_VIEW_AUDIT_TESTS)
    # The real incoming basic attack offers only common Evasion in this case.
    # Its fixture has no rope anchor, Arrow Rain field or Binding Shot status.
    arrow_evasion_rule = (kind == 'rule_case' and hero == 'excel_r167' and skill == 'evasion'
        and case_id == 'arrow-evasion-fatal'
        and test == 'hero_audit_arrow_evasion.ArrowEvasionAudit.standard_evades_a_lethal_shot_at_the_board_edge')
    arrow_disjoint_timing = (kind in ('skill', 'full', 'profile') and hero != 'excel_r167'
        and skill not in {'arrow_rain', 'rope_anchor', 'rope_return', 'binding_shot'} and (
            bool(fixture_codes) and 'excel_r167' not in fixture_codes
            or hero == 'excel_r163' and board_input in FAMAL_REVIEWED_TIMING_INPUTS
            or hero == 'excel_r164' and board_input in BLACK_GOD_MIRROR_DISJOINT_INPUTS
            or hero == 'excel_r165' and board_input in MIRROR_ELECTRIC_WIND_DISJOINT_INPUTS
            or hero == 'excel_r166' and board_input in ELECTRIC_ARROW_DISJOINT_INPUTS))
    if kind in ('inventory', 'catalog') or arrow_disjoint_rule or arrow_evasion_rule or arrow_disjoint_timing:
        additive_changes.add(ARROW_KING_RULE_CHANGE)
    # An ordinary visible Binding Shot and the reviewed rain checks do not
    # depend on the hidden preview or on recurring rain against magic immunity.
    reviewed_arrow_rule = (kind == 'rule_case' and hero == 'excel_r167'
        and ARROW_KING_DEFENSE_DISJOINT_RULES.get(case_id) == test)
    reviewed_arrow_timing = (hero == 'excel_r167' and board_input is not None
        and ARROW_KING_DEFENSE_DISJOINT_TIMINGS.get((kind, skill)) == board_input)
    if ARROW_KING_RULE_CHANGE in additive_changes or reviewed_arrow_rule or reviewed_arrow_timing:
        additive_changes.add(ARROW_KING_DEFENSE_CHANGE)
    # Moon Spirit's changes are local to his three custom components. The
    # older frozen-board fallbacks above were also checked for those components.
    moon_disjoint_rule = (kind == 'rule_case' and hero != 'excel_r168' and (
        arrow_disjoint_rule or arrow_evasion_rule or reviewed_arrow_rule
        or hero == 'excel_r167' and MOON_DISJOINT_ARROW_RULES.get(case_id) == test))
    moon_disjoint_timing = (kind in ('skill', 'full', 'profile') and hero != 'excel_r168'
        and skill not in {'moon_arcana', 'silver_moon_wings'} and (
            bool(fixture_codes) and 'excel_r168' not in fixture_codes
            or fixture_codes is None and (arrow_disjoint_timing or reviewed_arrow_timing)))
    if (kind == 'catalog' or kind == 'inventory' and hero != 'excel_r168'
            or moon_disjoint_rule or moon_disjoint_timing):
        additive_changes.add(MOON_SPIRIT_RULE_CHANGE)
    # Independent native R169 cases use ordinary shield/dice or ice with no
    # late entrants. The same receipts keep their own input and test hashes.
    independent_sacred_magus_rule = (kind == 'rule_case' and hero == 'excel_r169'
        and (spec.get('scenario'), spec.get('units'), spec.get('seed')) == ('mixed-contact', 30, 17)
        and SACRED_MAGUS_INDEPENDENT_RULES.get(case_id) == test)
    sacred_magus_disjoint_rule = (kind == 'rule_case' and hero not in SACRED_MAGUS_CHANGED_USERS and (
        moon_disjoint_rule
        or hero == 'excel_r168' and SACRED_MAGUS_DISJOINT_MOON_RULES.get(case_id) == test))
    sacred_magus_disjoint_timing = (kind in ('skill', 'full', 'profile')
        and hero not in SACRED_MAGUS_CHANGED_USERS
        and skill not in {'magic_beast', 'sacred_blink', 'ice_wall_summon', 'dimension_burst',
                          'astrasa_divine_blast', 'astrasa_mage_wall'}
        and (bool(fixture_codes) and SACRED_MAGUS_CHANGED_USERS.isdisjoint(fixture_codes)
             or fixture_codes is None and moon_disjoint_timing
             or hero == 'excel_r168' and board_input is not None
             and SACRED_MAGUS_DISJOINT_MOON_INPUTS.get((kind, skill)) == board_input))
    if (kind == 'catalog' or kind == 'inventory'
            or independent_sacred_magus_rule or sacred_magus_disjoint_rule or sacred_magus_disjoint_timing):
        additive_changes.update({SACRED_MAGUS_RULE_CHANGE, SACRED_MAGUS_RIDER_CHANGE})
    if hero == 'excel_r169' and spec.get('units') == 30 and spec.get('seed') == 17 and (
            kind == 'rule_case' and spec.get('scenario') == 'mixed-contact'
            and SACRED_MAGUS_RIDER_DISJOINT_RULES.get(case_id) == test
            or board_input is not None and SACRED_MAGUS_RIDER_DISJOINT_INPUTS.get((kind, skill)) == board_input):
        additive_changes.add(SACRED_MAGUS_RIDER_CHANGE)
    # These earlier audit receipts and their retained boards contain no
    # Tree Moss components. The earlier bridge still validates their other changes.
    independent_magus_mount_rule = (hero == 'excel_r169' and kind == 'rule_case'
        and (spec.get('scenario'), spec.get('units'), spec.get('seed')) == ('mixed-contact', 30, 17)
        and case_id == 'magus-beast-traits'
        and test == 'hero_audit_sacred_magus_beast_traits.SacredMagusBeastTraits.only_real_named_heroes_ride_and_a_real_hit_transfers_partial_mana')
    if (hero in TREE_MOSS_DISJOINT_HEROES and skill not in {'world_tree', 'tree_vine'}
            and (fixture_codes is None or {'excel_r170', 'world_tree_summon'}.isdisjoint(fixture_codes))
            and (SACRED_MAGUS_RIDER_CHANGE in additive_changes or independent_magus_mount_rule)):
        additive_changes.update({TREE_MOSS_RULE_CHANGE, TREE_MOSS_HARDEN_PRIORITY_CHANGE})
    if (hero == 'excel_r170' and kind == 'rule_case'
            and (spec.get('scenario'), spec.get('units'), spec.get('seed')) == ('mixed-contact', 30, 17)
            and TREE_MOSS_HARDEN_DISJOINT_RULES.get(case_id) == test):
        additive_changes.add(TREE_MOSS_HARDEN_PRIORITY_CHANGE)
    # R171 is absent from the earlier reviewed rule fixtures and from these
    # signed timing boards. Older snapshots without roster metadata have a
    # reviewed input digest. A conflicting roster always takes precedence.
    earlier_oppressed_disjoint_rule = (
        kind in ('inventory', 'rule_case') and TREE_MOSS_RULE_CHANGE in additive_changes)
    standard_rule = (kind == 'rule_case'
        and (spec.get('scenario'), spec.get('units'), spec.get('seed')) == ('mixed-contact', 30, 17))
    moss_oppressed_disjoint_rule = (hero == 'excel_r170' and standard_rule
        and OPPRESSED_DISJOINT_TREE_MOSS_RULES.get(case_id) == test)
    reviewed_oppressed_inputs = {
        'excel_r163': FAMAL_REVIEWED_TIMING_INPUTS,
        'excel_r164': BLACK_GOD_MIRROR_DISJOINT_INPUTS,
        'excel_r165': MIRROR_ELECTRIC_WIND_DISJOINT_INPUTS,
        'excel_r166': ELECTRIC_ARROW_DISJOINT_INPUTS,
        'excel_r167': ARROW_KING_DEFENSE_DISJOINT_TIMINGS.values(),
        'excel_r168': SACRED_MAGUS_DISJOINT_MOON_INPUTS.values(),
        'excel_r169': SACRED_MAGUS_RIDER_DISJOINT_INPUTS.values(),
        'excel_r170': OPPRESSED_DISJOINT_TREE_MOSS_INPUTS,
    }
    earlier_oppressed_disjoint_timing = (kind in ('skill', 'full', 'profile')
        and (hero == 'excel_r170' or TREE_MOSS_RULE_CHANGE in additive_changes)
        and (bool(fixture_codes) and 'excel_r171' not in fixture_codes
            or fixture_codes is None and board_input in reviewed_oppressed_inputs.get(hero, ())))
    if (earlier_oppressed_disjoint_rule or moss_oppressed_disjoint_rule or earlier_oppressed_disjoint_timing):
        additive_changes.update({OPPRESSED_SHOP_EQUIPMENT_CHANGE, OPPRESSED_ATTACK_ORIGIN_CHANGE,
                                 OPPRESSED_RULE_CHANGE})
    if hero == 'excel_r171':
        if (standard_rule and OPPRESSED_SHOP_DISJOINT_RULES.get(case_id) == test
                or spec.get('scenario') == 'mixed-contact' and spec.get('units') == 30
                and spec.get('seed') == 17 and board_input is not None
                and OPPRESSED_SHOP_DISJOINT_INPUTS.get((kind, skill)) == board_input):
            additive_changes.add(OPPRESSED_SHOP_EQUIPMENT_CHANGE)
        if standard_rule and OPPRESSED_ORIGIN_DISJOINT_RULES.get(case_id) == test:
            additive_changes.add(OPPRESSED_ATTACK_ORIGIN_CHANGE)
        if standard_rule and (case_id, test) == OPPRESSED_LIVING_EQUIPMENT_CASE:
            additive_changes.update({OPPRESSED_ATTACK_ORIGIN_CHANGE, OPPRESSED_RULE_CHANGE})
    # The formerly recognized weather names agree with the same three skill
    # objects. The new charge and vortex paths require R173, and the shared
    # sunny effect uses the same power correction for other weather users.
    earlier_blazing_rule = (kind == 'rule_case' and (
        earlier_oppressed_disjoint_rule or moss_oppressed_disjoint_rule
        or (hero == 'excel_r171' and standard_rule and test.startswith('hero_audit_oppressed_'))
        or (hero == 'excel_r172' and standard_rule and (
            test.startswith(BLAZING_BEETLE_DISJOINT_RULES)
            or BLAZING_BEETLE_LEGACY_RULES.get(case_id) == test))))
    earlier_blazing_input = (kind in ('skill', 'full', 'profile')
        and (earlier_oppressed_disjoint_timing
             or (hero == 'excel_r171' and board_input in OPPRESSED_SHOP_DISJOINT_INPUTS.values())
             or (hero == 'excel_r172' and board_input in BLAZING_BEETLE_DISJOINT_INPUTS))
        and (fixture_codes is None or 'excel_r173' not in fixture_codes))
    earlier_blazing_receipt = kind in ('inventory', 'catalog') or earlier_blazing_rule or earlier_blazing_input
    if (earlier_blazing_receipt
            or (hero == 'excel_r173' and standard_rule and (case_id, test) == BLAZING_PROTECTION_CASE)):
        additive_changes.add(BLAZING_FIRE_RULE_CHANGE)
    if (earlier_blazing_receipt
            or (hero == 'excel_r173' and standard_rule and BLAZING_TURN_END_DISJOINT_RULES.get(case_id) == test)):
        additive_changes.add(TURN_END_SHIELD_CHANGE)
    if (earlier_blazing_receipt
            or (hero == 'excel_r173' and standard_rule
                and BLAZING_PROTECTION_TAG_DISJOINT_RULES.get(case_id) == test)):
        additive_changes.add(TURN_END_PROTECTION_CHANGE)
    # No other kit constructs the changed Scorpion objects. Keep the earlier
    # directed fixtures and signed disjoint boards on their original source.
    scorpion_disjoint_rule = earlier_blazing_rule or (
        hero == 'excel_r173' and standard_rule and test.startswith('hero_audit_blazing_'))
    scorpion_disjoint_timing = (
        hero != 'excel_r174' and kind in ('skill', 'full', 'profile') and (
            bool(fixture_codes) and 'excel_r174' not in fixture_codes
            or fixture_codes is None and (earlier_blazing_input or (
                hero == 'excel_r173' and board_input in SCORPION_DISJOINT_BLAZING_INPUTS))))
    if (kind == 'catalog' or kind == 'inventory' and hero != 'excel_r174'
            or scorpion_disjoint_rule and (fixture_codes is None or 'excel_r174' not in fixture_codes)
            or scorpion_disjoint_timing
            or hero == 'excel_r174' and standard_rule and SCORPION_UNCHANGED_RULES.get(case_id) == test):
        additive_changes.add(SCORPION_RULE_CHANGE)
    # The additional validation flag changes only the body of Eye.execute.
    # Inventories still report the same components and method locations.
    scorpion_guard_disjoint = (
        hero == 'excel_r174' and (fixture_codes is None or 'excel_r028' not in fixture_codes)
        and (standard_rule and SCORPION_PIERCE_GUARD_DISJOINT_RULES.get(case_id) == test
             or (spec.get('scenario'), spec.get('units'), spec.get('seed')) == ('mixed-contact', 30, 17)
             and board_input is not None
             and SCORPION_PIERCE_GUARD_DISJOINT_INPUTS.get((kind, skill)) == board_input))
    if (kind == 'inventory' or hero != 'excel_r174' and SCORPION_RULE_CHANGE in additive_changes
            or scorpion_guard_disjoint):
        additive_changes.add(SCORPION_PIERCE_GUARD_CHANGE)
    # Earlier reviewed boards and the directed R174 cases exclude Hope.
    # When a signed roster is available it takes precedence over that proof.
    hope_disjoint_earlier = (
        hero != 'excel_r175' and (fixture_codes is None or 'excel_r175' not in fixture_codes)
        and (kind == 'inventory' or SCORPION_RULE_CHANGE in additive_changes or scorpion_guard_disjoint
             or (hero == 'excel_r174' and standard_rule and case_id == 'scorpion-eye-anti-pierce'
                 and test == 'hero_audit_scorpion_eye_defense.ScorpionEyeDefenseAudit.eye_respects_fei_wang_pierce_immunity')))
    if (hope_disjoint_earlier
            or hero == 'excel_r175' and standard_rule and HOPE_FORM_UNCHANGED_RULES.get(case_id) == test):
        additive_changes.add(HOPE_FORM_CHANGE)
    if (HOPE_FORM_CHANGE in additive_changes
            or hero == 'excel_r175' and standard_rule
            and HOPE_ULTIMATE_SCORE_UNCHANGED_RULES.get(case_id) == test):
        additive_changes.add(HOPE_ULTIMATE_SCORE_CHANGE)
    if (HOPE_ULTIMATE_SCORE_CHANGE in additive_changes
            or hero == 'excel_r175' and standard_rule
            and HOPE_FRIENDLY_CROSSING_UNCHANGED_RULES.get(case_id) == test):
        additive_changes.add(HOPE_FRIENDLY_CROSSING_CHANGE)
    sea_disjoint_hope = (
        hero == 'excel_r175' and (
            standard_rule and case_id == 'hope-path-friend'
            and test == 'hero_audit_hope_friendly.HopeFriendlyAudit.crossing_can_damage_allies_and_standard_does_not_farm_them'
            or (spec.get('scenario'), spec.get('units'), spec.get('seed')) == ('mixed-contact', 30, 17)
            and board_input is not None and SEA_EMPEROR_DISJOINT_HOPE_INPUTS.get((kind, skill)) == board_input))
    sea_disjoint_earlier = (
        hero != 'excel_r176'
        and (fixture_codes is None or {'excel_r176', 'sea_spine_fish'}.isdisjoint(fixture_codes))
        and (kind == 'inventory' or HOPE_FRIENDLY_CROSSING_CHANGE in additive_changes or sea_disjoint_hope))
    if (sea_disjoint_earlier
            or hero == 'excel_r176' and standard_rule and SEA_EMPEROR_UNCHANGED_RULES.get(case_id) == test):
        additive_changes.add(SEA_EMPEROR_RULE_CHANGE)
    # The R173 late Vortex case had only tracked Protection shields; both
    # final sweeps clear them. The R176 unused-shield case requires new evidence.
    vortex_uses_tracked_protection = (
        hero == 'excel_r173' and standard_rule and case_id == 'blazing-vortex-clock'
        and test == 'hero_audit_blazing_vortex.BlazingVortexAudit.burn_only_hits_present_nonfire_turn_owner_and_expires')
    if (kind in ('catalog', 'inventory') or vortex_uses_tracked_protection
            or hero in TURN_END_ORDINARY_SHIELD_REVIEWED_HEROES and sea_disjoint_earlier
            or hero == 'excel_r176' and standard_rule and TURN_END_ORDINARY_SHIELD_SEA_RULES.get(case_id) == test):
        additive_changes.add(TURN_END_ORDINARY_SHIELD_CHANGE)
    if (separate_wall_board or separate_revival_rule and hero != 'excel_r153'
            or unaffected_wall_case or (kind == 'inventory' and hero != 'excel_r153')
            or (hero == 'excel_r153' and kind == 'skill' and spec.get('skill') != 'wall_ghost_maze')):
        additive_changes.add(WALL_GHOST_ANSWERS_CHANGE)
    if separate_revival_rule or revival_timing_unchanged or (kind == 'inventory' and hero != 'excel_r151'):
        additive_changes.add(REVIVAL_INITIALIZATION_CHANGE)
    if kind in ('inventory', 'catalog') or separate_dao_rule or separate_dao_board:
        additive_changes.add(DAO_RULE_CHANGE)
    if (kind in ('inventory', 'catalog') or separate_yinglong_rule
            or (kind in ('skill', 'full') and fixture_codes is not None and 'excel_r161' not in fixture_codes)):
        additive_changes.update({YINGLONG_RULE_CHANGE, YINGLONG_BREATH_CHANGE, YINGLONG_CLONE_GUARD_CHANGE})
    if hero == 'excel_r161' and kind == 'rule_case':
        yinglong_case = spec.get('case_id')
        # These scripts never resolve Split: stationary choice starts with
        # zero magic, the others declare attacks, ordinary moves or Breath.
        if yinglong_case in {'yinglong-breath-stationary', 'yinglong-breath-moved',
                            'yinglong-breath-declared', 'yinglong-breath-edge',
                            'yinglong-breath-unlock', 'yinglong-breath-knockback', 'yinglong-breath-frost'}:
            additive_changes.add(YINGLONG_CLONE_GUARD_CHANGE)
        if yinglong_case in {'yinglong-twin-recipients', 'yinglong-twin-chain',
                            'yinglong-haste', 'yinglong-knockback'}:
            # Single-cell recipients in these cases never take the new
            # extra occupied-cell power. No stationary Breath lock or cold
            # fee is exercised, and no clone receives a swap.
            additive_changes.update({YINGLONG_BREATH_CHANGE, YINGLONG_CLONE_GUARD_CHANGE})
        if yinglong_case == 'yinglong-rage-threat':
            # The sole target is outside Noise and immune to ordinary Breath.
            # The chosen defensive switch and its actual incoming attack are unaffected.
            additive_changes.update({YINGLONG_RULE_CHANGE, YINGLONG_BREATH_CHANGE, YINGLONG_CLONE_GUARD_CHANGE})
    if kind in ('inventory', 'catalog') or separate_spirit_axe_board or separate_spirit_axe_rule:
        additive_changes.update({SPIRIT_AXE_RECIPIENTS_CHANGE, SACRIFICE_ROUTE_CHANGE})
    if hero == 'excel_r160':
        sacrifice_cases = {'dead-soul-sacrifice-free-attack', 'dead-soul-sacrifice-hold',
                           'dead-soul-sacrifice-reset-move'}
        # These exact cases place no target within the one-ring axe geometry,
        # or make only formal rewind and sacrifice actions.
        if kind == 'rule_case' and (spec.get('case_id') in sacrifice_cases
                or test.startswith('hero_audit_dead_soul_rewind.DeadSoulRewindAudit.')):
            additive_changes.add(SPIRIT_AXE_RECIPIENTS_CHANGE)
        if kind == 'skill' and spec.get('skill') == 'forbidden_magus_sin':
            additive_changes.add(SPIRIT_AXE_RECIPIENTS_CHANGE)
        # Dedicated skill pipelines do not score the stat reset as another
        # root action. The reactive rewind and the listed rule fixtures
        # either act manually or leave no consumed move before free choice.
        if (kind == 'skill' and spec.get('skill') != 'forbidden_magus_sin'
                or (kind == 'rule_case' and spec.get('case_id') in {
                    'dead-soul-full-opportunity', 'dead-soul-gun-recipients',
                    'dead-soul-axe-friendly-edge', 'dead-soul-axe-frozen-arc',
                    'dead-soul-sacrifice-reset-move', 'dead-soul-rewind-use',
                    'dead-soul-rewind-decline', 'dead-soul-rewind-field',
                    'dead-soul-haste', 'dead-soul-leap', 'dead-soul-protection',
                    'dead-soul-sword-six'})):
            additive_changes.add(SACRIFICE_ROUTE_CHANGE)
    if kind in ('inventory', 'catalog') or separate_sir_rule:
        additive_changes.update({SIR_DECLARATION_CHANGE, EXPERIMENT_EXPIRY_CHANGE})
    if kind in ('skill', 'full') and fixture_codes is not None:
        if 'excel_r159' not in fixture_codes:
            additive_changes.add(SIR_DECLARATION_CHANGE)
        if {'ellie', 'excel_r002'}.isdisjoint(fixture_codes):
            additive_changes.add(EXPERIMENT_EXPIRY_CHANGE)
    if hero == 'excel_r159' and kind == 'rule_case':
        sir_case = spec.get('case_id')
        if sir_case in {'sir-full-opportunity', 'sir-guidance-limits', 'sir-guidance-hidden',
                        'sir-coincidence-chain', 'sir-story-named', 'sir-story-basics',
                        'sir-substitute-lethal', 'sir-experiment-expiry'}:
            additive_changes.add(SIR_DECLARATION_CHANGE)
        if sir_case in {'sir-full-opportunity', 'sir-guidance-limits', 'sir-guidance-hidden',
                        'sir-coincidence-chain', 'sir-story-named', 'sir-story-basics',
                        'sir-substitute-lethal'}:
            additive_changes.add(EXPERIMENT_EXPIRY_CHANGE)
    localized_fixes = [(AVALANCHE_DECLARATION[0], 'excel_r071'), (DRILL_FIVE_STEPS[0], 'excel_r043'),
                       (WHIRLWIND_DAMAGE_ENTRY[0], 'excel_r121'), (SILVER_ROCK_DECLARATION[0], 'excel_r108'),
                       (CAT_TAUNT_DECLARATION[0], 'excel_r142'), (THOR_LINE_DECLARATION[0], 'excel_r143'),
                       (EVIL_DOCTOR_RECIPIENTS[0], 'excel_r144'), (MIRACLE_RECIPIENTS[0], 'excel_r146')]
    localized_fixes.extend((path, hero_code) for path, _, _, hero_code in AREA_RECIPIENT_FIXES
                           if path != AVALANCHE_DECLARATION[0])
    raider_paths = {path for path, _, _ in RAIDER_CHANGES}
    localized_fixes.extend((path, 'excel_r145') for path, _, _ in RAIDER_CHANGES)
    for path, changed_hero in localized_fixes:
        separate_board = kind in ('skill', 'full') and fixture_codes is not None and changed_hero not in fixture_codes
        separate_rule = isolated_rule or (
            path in (WHIRLWIND_DAMAGE_ENTRY[0], SILVER_ROCK_DECLARATION[0], CAT_TAUNT_DECLARATION[0],
                     THOR_LINE_DECLARATION[0], EVIL_DOCTOR_RECIPIENTS[0]) and kind == 'rule_case' and
            (spec.get('test', '').startswith(DISJOINT_DECLARATION_FIXTURES) or
             (spec.get('test', '').startswith('hero_audit_opportunities.DirectedBattle.') and
              spec.get('case_id') in DISJOINT_DUEL_CASES)))
        disjoint_fixtures = ()
        if path == EVIL_DOCTOR_RECIPIENTS[0]:
            disjoint_fixtures = NO_EVIL_DOCTOR_FIXTURES
        elif path in raider_paths:
            disjoint_fixtures = NO_RAIDER_FIXTURES + DISJOINT_DECLARATION_FIXTURES
        elif path == MIRACLE_RECIPIENTS[0]:
            disjoint_fixtures = NO_MIRACLE_FIXTURES + DISJOINT_DECLARATION_FIXTURES
        if disjoint_fixtures and kind == 'rule_case':
            test = spec.get('test', '')
            # A saved response is disjoint only for the audited R222 board.
            factory_reaction = (hero == 'excel_r222' and test.startswith('hero_audit_reactions.SavedReaction.')
                and spec.get('board_sha256') == 'f298df23f32b77ac0071c9441c1ca8dab6efe271adf5b38df32639990bce82e9')
            separate_rule = separate_rule or test.startswith(disjoint_fixtures) or factory_reaction
        if hero != changed_hero and (kind in ('catalog', 'inventory') or separate_board or separate_rule):
            additive_changes.add(path)
        if (path == THOR_LINE_DECLARATION[0] and hero == changed_hero and kind == 'rule_case'
                and spec.get('test') == 'hero_audit_protection.Protection.successive'):
            # Thor only reacts with Protection against the fixture's ordinary
            # enemy attacks. His outgoing line skills are never exercised here.
            additive_changes.add(path)
    indexed = context.get('historical_index')
    filtered = context.get('historical_filtered')
    if indexed is not None and (target_version is not None or filtered is not None):
        by_version = indexed()
        conditional = [(target_version, paths) for paths in by_version.get(target_version, ())]
        nov30_paths = by_version.get(NOV30_CONTEXT, ()) if target_version in (None, NOV29_CONTEXT) else ()
    else:
        conditional = context.get('conditional_versions', ())
        if callable(conditional):
            conditional = conditional()
        nov30_paths = [paths for version, paths in conditional if version == NOV30_CONTEXT]
        if target_version is not None:
            conditional = [(version, paths) for version, paths in conditional if version == target_version]
    same_nov30 = (target_version in (None, NOV29_CONTEXT) and
                  (context['validity'] == NOV30_CONTEXT or
                   any(set(paths) <= additive_changes for paths in nov30_paths)))
    if same_nov30:
        if (kind == 'catalog' or (kind == 'inventory' and hero not in NOV30_CHANGED_HEROES)
                or (kind == 'rule_case' and not spec.get('ai_choice')
                    and spec.get('case_id') in NOV30_UNAFFECTED_RULE_CASES.get(hero, set()))):
            # These battles use unchanged ordinary participants and contain no
            # ordinary clone moves, BP effects or changed AI scoring decisions.
            versions.append(NOV29_CONTEXT)
    rejected = ({path for path, _ in localized_fixes} | god_paths |
                {GOLD_HOLE_CHANGE, SOUL_CONTROL_CHANGE, LASER_LINE_CHANGE, LAVA_DETONATION_CHANGE,
                 MESSENGER_EFFECT_CHANGE, CONTROL_QUERY_CHANGE, MAGIC_SHIELD_CHANGE,
                 WALL_GHOST_RULE_CHANGE, WALL_GHOST_CHECKPOINT_CHANGE, WALL_GHOST_SPEED_CHANGE,
                 GIANT_SUPPORT_CHANGE, GIANT_BREATH_CHANGE,
                 ROSE_PERSISTENCE_CHANGE, ROSE_GEOMETRY_CHANGE,
                 HISOKA_DECLARATIONS_CHANGE, HISOKA_STICKY_CHANGE, HISOKA_REACTION_CHANGE,
                 LEV_DANCE_EDGE_CHANGE, LEV_JUPITER_DECLARATION_CHANGE,
                 REMOTE_PIERCE_DAMAGE_CHANGE, MARTIAL_SEAL_AND_PROTECTION_CHANGE,
                 SIR_DECLARATION_CHANGE, EXPERIMENT_EXPIRY_CHANGE,
                 SPIRIT_AXE_RECIPIENTS_CHANGE, SACRIFICE_ROUTE_CHANGE,
                 YINGLONG_RULE_CHANGE, YINGLONG_BREATH_CHANGE, YINGLONG_CLONE_GUARD_CHANGE,
                 DAO_RULE_CHANGE, REVIVAL_INITIALIZATION_CHANGE, REVIVAL_TEXT_CHANGE,
                 WALL_GHOST_ANSWERS_CHANGE, LEV_DECISIONS_CHANGE, REWIND_FIELD_AI_CHANGE,
                 COMMON_SPLIT_BOND_CHANGE, FAMAL_RULES_CHANGE, ADD_MANA_SCORE_CHANGE,
                 SPLIT_PLACEMENT_ID_CHANGE, MIRROR_MOVEMENT_SCORE_CHANGE,
                 MIRROR_REACTION_SCORE_CHANGE, MIRROR_FOLLOWUP_SCORE_CHANGE,
                 ELECTRIC_WIND_DECLARATION_CHANGE, ROOM_CHAIN_VIEW_CHANGE,
                 ARROW_KING_RULE_CHANGE, ARROW_KING_DEFENSE_CHANGE,
                 MOON_SPIRIT_RULE_CHANGE, SACRED_MAGUS_RULE_CHANGE, SACRED_MAGUS_RIDER_CHANGE,
                 TREE_MOSS_RULE_CHANGE, TREE_MOSS_HARDEN_PRIORITY_CHANGE,
                 OPPRESSED_SHOP_EQUIPMENT_CHANGE, OPPRESSED_ATTACK_ORIGIN_CHANGE,
                 OPPRESSED_RULE_CHANGE, BLAZING_FIRE_RULE_CHANGE, TURN_END_SHIELD_CHANGE,
                 TURN_END_PROTECTION_CHANGE, SCORPION_RULE_CHANGE, SCORPION_PIERCE_GUARD_CHANGE,
                 HOPE_FORM_CHANGE, HOPE_ULTIMATE_SCORE_CHANGE, HOPE_FRIENDLY_CROSSING_CHANGE,
                 SEA_EMPEROR_RULE_CHANGE, TURN_END_ORDINARY_SHIELD_CHANGE,
                 ZIYAN_MOUNT_CHANGE, ZIYAN_ARC_CHANGE, ZIYAN_SCOPED_ARC_CHANGE,
                 ZANCI_AMBUSH_CHANGE, ZANCI_ATTACK_CHANGE,
                 SPEAR_LEFT_RULE_CHANGE, SPEAR_LEFT_RUSH_RANK_CHANGE,
                 YAICHI_SKILL_CHANGE, YAICHI_REVERT_TELEPORT_PRIORITY,
                 YAICHI_WOOD_PREFIX_TABLE_CHANGE, IRO_EYE_AND_PIERCE_CHANGE, FIREGATE_RULE_CHANGE,
                 NIZO_JUSTICE_CHANGE, ASHIGARU_GATHER_CHANGE, ORCA_CRAFT_CHANGE,
                 DAO_SWORD_AREA_ANSWER_CHANGE, GALE_LINES_ANSWER_CHANGE, ALEXANDER_POSITION_ANSWER_CHANGE, SEKTORU_POSITION_ANSWER_CHANGE, ANDREW_POSITION_ANSWER_CHANGE, ALLIED_MAGIC_DISPLACEMENT_ANSWER_CHANGE, WHITE_HORN_ATTACK_LOCK_ANSWER_CHANGE, RACIAL_WEATHER_WINDOW_ANSWER_CHANGE, OPOSSUM_HANDOFF_ANSWER_CHANGE, SPARTACUS_NATIVE_FIX_CHANGE, GLADIATOR_EYE_BIND_SWAP_CHANGE,
                 ALEXANDER_SWAP_RESCUE_CHANGE,
                 ALEXANDER_NATIVE_FIX_CHANGE,
                 SEKTORU_SINGLE_FORMATION_FIX_CHANGE,
                 SEKTORU_FORMATION_FIX_CHANGE,
                 SEKTORU_SOUL_COOPERATION_FIX_CHANGE,
                 ANDREW_ROTATION_COHORT_FIX_CHANGE,
                 ANDREW_ROAR_SCORE_FIX_CHANGE,
                 ANDREW_ROTATION_FIX_CHANGE, ANDREW_COOPERATION_FIX_CHANGE,
                 GLADIATOR_DECLARATION_FIX_CHANGE, WHITE_HORN_LOCAL_FIX_CHANGE,
                 STRAW_LOCAL_FIX_CHANGE, JELA_LOCAL_FIX_CHANGE,
                 LOCKED_SHENSU_SCORE_CHANGE, PANDEMONIUM_BREATH_AI_CHANGE, OPOSSUM_RULE_CHANGE,
                 BLAZING_SUN_IMMEDIATE_CHANGE, SEA_EMPEROR_APPROVED_AI_CHANGE,
                 BLAZING_SUN_APPROVED_AI_CHANGE, BEETLE_APPROVED_AI_CHANGE,
                 ZIYAN_WORKBOOK_DUEL_CLOCK_CHANGE}) - additive_changes
    if kind not in ('catalog', 'inventory', 'rule_case'):
        # Exact geometry equivalence preserves rules. Previous timings stay
        # visible as baseline samples.
        rejected.add(NEARBY_RECTANGLE[0])
    if (spec.get('scenario') == 'mixed-reaction' or (kind == 'rule_case' and not test.startswith(
            ('test_battle.', 'test_behavior.', 'test_r114_', 'test_hero_audit_star.', 'test_ai_stress_repairs.',
             'hero_audit_opportunities.')))):
        rejected.add(REAL_WINDOW[0])

    fixed_duel = spec.get('case_id') in FIXED_DUELS.get(hero, set())
    rejected_pair = frozenset()
    if kind not in ('inventory', 'catalog'):
        # Only these mounted heroes' initial footprints changed.
        fixed_board = (fixed_duel or spec.get('case_id') in
                       ('finish-control', 'finish-free', 'common-leap', 'common-pierce', 'common-harden',
                        'haste', 'incoming-control') or test.startswith(('hero_audit_turn_traits.Recovery.',
                            'test_ai_stress_repairs.PressureFixtureRepairTests.test_entry_reserves_',
                            'test_battle.LiTests.', 'test_battle.SoulWraithTests.')))
        mounted = {HORSE_ENTRY[0]: 'excel_r200', AARON_ENTRY[0]: 'excel_r318'}
        timed_roster = kind in ('skill', 'full') and fixture_codes is not None
        for path, owner in mounted.items():
            if not ((fixed_board and hero != owner) or (timed_roster and owner not in fixture_codes)):
                rejected.add(path)
        if rejected.isdisjoint(mounted) and not ((fixed_board and hero not in mounted.values())
                or (timed_roster and set(mounted.values()).isdisjoint(fixture_codes))):
            rejected_pair = frozenset(mounted)
    if not (kind in ('catalog', 'inventory') or (fixed_duel and spec.get('case_id') != 'pull-landing') or
            test == 'hero_audit_turn_traits.Recovery.turn' or test in (
                'test_battle.LiTests.test_red_heat_is_start_phase_toggle_with_turn_end_hp_loss',
                'test_battle.LiTests.test_stillness_ends_red_heat_prevents_actions_and_heals_on_own_turn_start')):
        rejected.add(DASH_PAYMENT[0])

    if filtered is not None and target_version is None:
        versions.extend(filtered(frozenset(rejected), rejected_pair))
    else:
        versions.extend(version for version, changed in conditional if rejected.isdisjoint(changed)
                        and (not rejected_pair or not rejected_pair.issubset(changed)))
    return versions if target_version is None else [version for version in versions if version == target_version]
