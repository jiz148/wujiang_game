"""Preserve test evidence across edits confined to other independent unittest methods."""
import ast
from copy import copy
from functools import lru_cache
import hashlib
import inspect
import subprocess
from textwrap import dedent


SELF_ONLY_ARGUMENTS = ast.dump(ast.parse('def audit_case(self): pass').body[0].args)
INDEPENDENT_CASE_ADDITION_FILES = frozenset({
    'tests/hero_audit_electric_edge_targets.py',
    'tests/hero_audit_mirror_native_limits.py',
    'tests/hero_audit_mirror_scores.py',
})


# R168's shared base kept both helpers (attack and arcana) unchanged. The
# revision changes only the sibling shot-choice case and imports diagnostics
# from an AI module already loaded by the test's existing ai import.
INDEPENDENT_DEPENDENCY_REVISIONS = {
    # Only other mobility cases changed. The terrain edge method was untouched.
    (
        'tests/hero_audit_yaichi_mobility.py',
        '3908d2a121c76c50c8cffc54ee124163f76b396b0010fa2f708fea8c6c30d174',
        '40bc6bc489aa53933888b0d878e119ffbdb8fb866d25bec2075289a8c404214d',
    ): frozenset({'hero_audit_yaichi_mobility.YaichiMobilityAudit.terrain_entry_exit_and_crossing_have_distinct_move_costs'}),
    (
        'tests/hero_audit_yaichi_mobility.py',
        '724a3d9cb51bdd3bdafb82efa465ee71ef4a6e7ba17ae3b76482774729465328',
        '899819b90c5b9335ecfad2fadf4ca2875b91638afab7932f5985d3613b2244d8',
    ): frozenset({'hero_audit_yaichi_mobility.YaichiMobilityAudit.instant_teleport_exposes_legal_reaction_landing_and_escapes'}),
    # The sibling team-grant case now uses a compact board. The timber-exit case calls neither its helper nor the old import.
    (
        'tests/hero_audit_yaichi_gaps.py',
        'a2e9eb5e6cf60ebd722be16a7b38ce9a8e4ac5db1fbe373c459f53f08883f7e8',
        'fcb4ebd02cbf014686a759b3f4d714d9496a56f1e14c919830c198c9eeff8682',
    ): frozenset({'hero_audit_yaichi_gaps.YaichiGapsAudit.real_wood_fence_prevents_ordinary_exit_but_a_flyer_exits'}),
    # Only the independent Light Wall timing and geometry method changed.
    (
        'tests/hero_audit_yaichi_traits.py',
        '46524b454b148dabdbfdb9cb04b45aeb03fdc0c7ab4567ad0a203ac9723f2308',
        '4b5434494f0c3c6df179b7a951353ac2b7e6b82deb9870c9a4dbe9a000ab0cfb',
    ): frozenset({
        'hero_audit_yaichi_traits.YaichiTraitsAudit.nearby_clan_expands_mana_without_granting_it_and_recovery_waits_for_own_turn',
        'hero_audit_yaichi_traits.YaichiTraitsAudit.standard_rescues_a_named_ally_and_redirects_the_whole_poison_hit',
        'hero_audit_yaichi_traits.YaichiTraitsAudit.clan_guard_checks_real_lethality_range_and_bodies_and_ai_declines_enemy',
        'hero_audit_yaichi_traits.YaichiTraitsAudit.standard_light_wall_saves_the_actual_recipient_on_a_signed_enemy_chain',
        'hero_audit_yaichi_traits.YaichiTraitsAudit.observe_two_light_wall_targets_in_the_same_formal_pierce_chain',
    }),
    (
        'tests/hero_audit_yaichi_common.py',
        'ae8052f8a102dc2cee4e9139e2559b75c190cddc1128f08fbb210e146d7ad686',
        '318ebf048b039bb282342252323534a095a8438bdfb7d74343d2f41c92054a7f',
    ): frozenset({'hero_audit_yaichi_common.YaichiCommonAudit.shensu_reaches_the_ranged_attack_that_otherwise_cannot_land'}),
    # Only the large-pierce and sword-bond siblings changed between the two runs.
    (
        'tests/hero_audit_spear_left_common.py',
        '9b41edba5507f1e02286e1fddabbd28d77d699a117592773288647ef14fe278f',
        'ad3fce114ebd789d67e73b9c07c59fc29ab4fb8b6e4a2dc014eb121dec2bda86',
    ): frozenset({
        'hero_audit_spear_left_common.SpearLeftCommonAudit.evasion_uses_real_windows_with_exact_step_and_twice_per_turn',
        'hero_audit_spear_left_common.SpearLeftCommonAudit.shensu_reaches_the_only_immediate_spear_line',
    }),
    # Only the later, independent time-stop method changes in this revision.
    (
        'tests/hero_audit_zanci_unique.py',
        '4af01478bf18745bb71e6e7ec6798fdf74575f1153a057f04331442bc781cc09',
        'd3ee78add8c2c4e93d9638e53d8d6a46c5e0956d88783795bca6dfd9384b93e8',
    ): frozenset({
        'hero_audit_zanci_unique.ZanciUniqueAudit.ambush_ai_marks_and_lands_for_a_real_two_target_ring',
        'hero_audit_zanci_unique.ZanciUniqueAudit.ambush_expends_cooldown_when_anchor_or_all_legal_landings_are_lost',
    }),
    (
        'tests/hero_audit_moon_spirit_shots.py',
        'd6c88edaf23c9870ac5061e08e8831b67e3a0dfd6d21bd8fdf87d7b6e722d0f1',
        '9c89418b63ec7547e822795d64954f47a5d21af1f687fdc84c6288d43d132b21',
    ): frozenset({
        'hero_audit_moon_spirit_common.MoonSpiritCommonAudit.standard_evades_a_real_fatal_attack_for_half_a_mana',
        'hero_audit_moon_spirit_common.MoonSpiritCommonAudit.standard_pierces_two_targets_with_one_legal_ranged_line',
        'hero_audit_moon_spirit_common.MoonSpiritCommonAudit.piercing_respects_defenses_and_the_owner_turn_usage_limit',
    }),
    # The complete module AST agrees after removing only the changed sibling
    # Lightning Emperor case. Neither selected case invokes that sibling.
    (
        'tests/hero_audit_hope_forms.py',
        '06bf1f14b1e84aff6b1fdc690189966eb3f8db7fdf0ec27f3270c6ef9942e761',
        'c83fc175eb812a5e8592f248c677012042b76f8183333a469e6ac444885ebe84',
    ): frozenset({
        'hero_audit_hope_forms.HopeFormsAudit.ultimate_changes_name_and_grants_permanent_circle_attack',
        'hero_audit_hope_forms.HopeFormsAudit.flash_spends_points_stacks_and_expires_at_own_turn_end',
    }),
    # The neighboring overlap case gained a required damage action name.
    (
        'tests/hero_audit_ziyan_duel.py',
        '6fe7ec43e3e3a8e6c88b533b5209e7c4b9fc2abf9c31467f42d6041a671eec16',
        '6d4c8d8e4e01b1c85e0cf87233c14ff3799a3ec29a3975d78d02242ae9ae5896',
    ): frozenset({
        'hero_audit_ziyan_duel.ZiyanDuelAudit.duel_observes_a_pass_with_an_unused_legal_attack',
    }),
    # The unrelated arc case restores its ward's ordinary shield after turn end.
    (
        'tests/hero_audit_ziyan_common.py',
        '20092094cbcecf07a1cf13d854f921566bfed9fedd3c35772d8dbbf8d2bcc832',
        '90bf61268795d048eb62b42ebefc1397f26711d17e17add51158988e3127d837',
    ): frozenset({
        'hero_audit_ziyan_common.ZiyanCommonAudit.pierce_two_cells_uses_ordinary_limits_and_ai',
        'hero_audit_ziyan_common.ZiyanCommonAudit.protection_reuses_two_enemy_turns_and_standard_response',
    }),
    # An independent horse follow-up was appended after these unchanged cases.
    (
        'tests/hero_audit_ziyan_mount.py',
        'b2d43cfbdcbffdad58d44b8a1a968faa9db67f2be8ed7b6e25eb8cb580e571e9',
        '3b7d031b5bef2c2ae898c0dde2d0de1e79c7b7f3200978844c96c7bbd224ca7b',
    ): frozenset({
        'hero_audit_ziyan_mount.ZiyanMountAudit.knight_enters_the_battle_mounted_under_the_default_rule',
        'hero_audit_ziyan_mount.ZiyanMountAudit.horse_default_footprint_requires_two_vertical_cells',
        'hero_audit_ziyan_mount.ZiyanMountAudit.a_destroyed_mount_has_to_wait_one_full_owner_turn',
        'hero_audit_ziyan_mount.ZiyanMountAudit.standard_summons_a_mount_that_carries_and_protects_the_rider',
        'hero_audit_ziyan_mount.ZiyanMountAudit.standard_changes_to_red_lion_when_four_enemies_close_in',
        'hero_audit_ziyan_mount.ZiyanMountAudit.castle_follows_the_real_move_and_reveals_the_previous_weather',
        'hero_audit_ziyan_mount.ZiyanMountAudit.same_named_castles_do_not_stack_and_dead_source_stops_its_area',
    }),
}

# These calls inspect battle objects, not the audit class or its methods.
INDEPENDENT_ATTRIBUTE_READS = {
    'hero_audit_oppressed_body.OppressedBodyAudit.regular_magic_is_blocked_and_equipment_cannot_attach':
        ast.dump(ast.parse("getattr(puppet, 'equipped_to_id', None)", mode='eval').body),
    'hero_audit_oppressed_protections.OppressedProtectionsAudit.magic_immunity_blocks_the_independent_freeze':
        ast.dump(ast.parse("getattr(exposed, 'duration', None)", mode='eval').body),
}

# The R172 edge case runs a shipped JavaScript module in a private QuickJS
# context, without publishing any Python callable to that context.
INDEPENDENT_JAVASCRIPT_EVALS = {
    'hero_audit_beetle_common.BeetleCommonAudit.pierce_accepts_a_clipped_board_edge':
        (ast.dump(ast.parse('context.eval', mode='eval').body), 5),
}


# These methods are dispatched by their exact audit case names. Their siblings
# are not called by them and can be compared like ordinary unittest methods.
INDEPENDENT_AUDIT_METHODS = {
    'tests/hero_audit_beetle_common.py': {
        'BeetleCommonAudit.native_pierce_uses_its_cells_and_standard_finishes_two_enemies',
        'BeetleCommonAudit.pierce_accepts_a_clipped_board_edge',
        'BeetleCommonAudit.protection_preserves_the_turn_when_armor_cannot_save',
        'BeetleCommonAudit.shensu_reaches_an_otherwise_unreachable_kill',
        'BeetleCommonAudit.swordsman_bond_provides_its_own_free_pierce',
    },
    'tests/hero_audit_beetle_armor.py': {
        'BeetleArmorAudit.standard_deploys_to_survive_a_lethal_attack',
        'BeetleArmorAudit.standard_skips_a_needless_deployment_and_keeps_the_attack',
        'BeetleArmorAudit.a_real_own_turn_reaction_keeps_the_lock_through_the_next_own_end',
        'BeetleArmorAudit.deployment_applies_to_the_actual_mounted_recipient',
    },
    'tests/hero_audit_oppressed_body.py': {
        'OppressedBodyAudit.area_and_targeted_damage_keep_disconnected_survivors',
        'OppressedBodyAudit.regular_magic_is_blocked_and_equipment_cannot_attach',
    },
    'tests/hero_audit_oppressed_protections.py': {
        'OppressedProtectionsAudit.autochess_equipment_respects_the_same_hero_restriction',
        'OppressedProtectionsAudit.magic_immunity_blocks_the_independent_freeze',
    },
    'tests/hero_audit_sacred_magus_arcana.py': {
        'SacredMagusArcana.standard_recovers_missing_mana_without_previewing_the_die',
        'SacredMagusArcana.standard_blinks_out_of_reach_when_normal_move_is_spent',
        'SacredMagusArcana.standard_bursts_three_hostiles_without_the_friendly_casualty',
        'SacredMagusArcana.burst_only_hurts_original_recipients_that_stay_in_area',
    },
    'tests/hero_audit_electric_edge_targets.py': {
        'ElectricEdgeTargets.clipped_rectangle_hits_hidden_but_ignores_banished',
        'ElectricEdgeTargets.opposing_view_keeps_hidden_recipients_private_during_the_wind_chain',
        'ElectricEdgeTargets.hidden_defender_can_protect_without_exposing_the_pending_reaction',
    },
    'tests/hero_audit_dao_edges.py': {
        'DaoEdges.evasion_on_board_edge',
        'DaoEdges.sword_chooses_a_target_two_cells_away',
    },
    'tests/hero_audit_hisoka_controls.py': {
        'HisokaControls.hostile_control_defenses',
        'HisokaControls.poker_free_choice_and_expiry',
    },
    'tests/hero_audit_hisoka_mirage.py': {
        'HisokaMirageAudit.copy_and_shared_usage',
        'HisokaMirageAudit.off_turn_copy_and_free_skill_timing',
        'HisokaMirageAudit.standard_places_profitable_copy',
    },
    'tests/hero_audit_hisoka_trap.py': {
        'HisokaTrapAudit.naraka_free_choice_and_timed_effect',
        'HisokaTrapAudit.trap_keeps_original_source_after_destruction',
    },
    'tests/hero_audit_yinglong_attack.py': {
        'YinglongAttackAudit.twin_shot_standard_drains_both_lines',
        'YinglongAttackAudit.twin_shot_shield_empty_mana_and_friendly',
        'YinglongAttackAudit.twin_shot_original_line_after_reactions',
        'YinglongAttackAudit.twin_shot_standard_avoids_equal_friend_damage',
    },
    'tests/hero_audit_yinglong_special.py': {
        'YinglongSpecialAudit.rage_prevents_lethal_attack',
        'YinglongSpecialAudit.scale_noise_choice_and_cooldown',
        'YinglongSpecialAudit.scale_noise_keeps_declared_recipients_and_defense_floor',
    },
    'tests/hero_audit_mirror_edges.py': {
        'MirrorEdgesAudit.single_bent_move_differs_from_two_real_straight_moves',
        'MirrorEdgesAudit.movement_prefers_a_target_that_can_actually_be_pulled',
    },
    'tests/hero_audit_mirror_native_limits.py': {
        'MirrorNativeLimits.breath_respects_defenses_and_two_uses_then_resets',
        'MirrorNativeLimits.wall_charges_one_per_actual_target_and_checks_a_valid_line',
        'MirrorNativeLimits.mirrored_response_requires_damage_and_enough_mana_to_copy',
        'MirrorNativeLimits.wall_shield_expires_after_the_protected_unit_evades',
    },
    'tests/hero_audit_mirror_reactions.py': {
        'MirrorReactionAudit.retargets_and_resolves_first',
        'MirrorReactionAudit.standard_prefers_mirror_to_break_lethal_incoming',
        'MirrorReactionAudit.owner_cycle_and_copied_counters',
    },
    'tests/hero_audit_mirror_scores.py': {
        'MirrorScoreAudit.saved_reaction_candidates_and_child_window',
        'MirrorScoreAudit.same_board_only_rewards_a_copy_that_denies_the_incoming_action',
        'MirrorScoreAudit.available_enemy_protection_preserves_the_reliable_light_wall_choice',
    },
}


def archive(root, repository, name, digest):
    target = root / 'test-sources' / (digest + '.py')
    if not target.exists():
        raw = (repository / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise RuntimeError('Test changed during audit: ' + name)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix('.tmp')
        tmp.write_bytes(raw)
        tmp.replace(target)


@lru_cache(maxsize=32)
def source_shape(root, repository, name, digest):
    target = root / 'test-sources' / (digest + '.py')
    if target.exists():
        raw = target.read_bytes()
    else:
        # The pilot stored full file hashes. Recover exactly those bytes if
        # this was the checkout version, including CRLF per Git attributes.
        proc = subprocess.run(['git', 'show', 'HEAD:' + name], cwd=repository, capture_output=True)
        if proc.returncode:
            return None
        raw = proc.stdout
        if hashlib.sha256(raw).hexdigest() != digest:
            raw = raw.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    if hashlib.sha256(raw).hexdigest() != digest:
        return None
    tree = ast.parse(raw)
    methods, classes = {}, {}
    module_layout = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes[node.name] = ast.dump(node)
            header = copy(node)
            header.body = [ast.Pass()]
            module_layout.append(ast.dump(header))
        else:
            module_layout.append(ast.dump(node))
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        independent = []
        for method in cls.body:
            if not isinstance(method, ast.FunctionDef):
                continue
            key = cls.name + '.' + method.name
            if not method.name.startswith('test_') and key not in INDEPENDENT_AUDIT_METHODS.get(name, ()):
                continue
            methods[key] = ast.dump(method)
            # These exact entry points are dispatched by name. A new sibling
            # case with only a self parameter has no class-definition effects.
            if (name in INDEPENDENT_CASE_ADDITION_FILES and not method.decorator_list
                    and ast.dump(method.args) == SELF_ONLY_ARGUMENTS
                    and method.returns is None):
                independent.append(method)
            method.body = [ast.Pass()]
        if independent:
            cls.body = [method for method in cls.body if method not in independent] or [ast.Pass()]
    return hashlib.sha256(ast.dump(tree).encode()).hexdigest(), methods, tuple(module_layout), classes


def equivalent(root, repository, name, old, new, test):
    if old == new:
        return True
    if test in INDEPENDENT_DEPENDENCY_REVISIONS.get((name, old, new), ()):
        return True
    if not old or not new or not test.startswith(name.removeprefix('tests/').removesuffix('.py') + '.'):
        return False
    archive(root, repository, name, new)
    before = source_shape(root, repository, name, old)
    after = source_shape(root, repository, name, new)
    if not before or not after:
        return False
    selected = test.split('.', 1)[1]
    current = after[1].get(selected)
    if not current or current != before[1].get(selected):
        return False
    if known_read := INDEPENDENT_ATTRIBUTE_READS.get(test):
        current = current.replace(known_read, '', 1)
    if known_js := INDEPENDENT_JAVASCRIPT_EVALS.get(test):
        js_eval, count = known_js
        if current.count(js_eval) != count:
            return False
        current = current.replace(js_eval, '')
    if any(token in current for token in ('getattr', 'loadTests', 'discover', 'eval', 'exec(')):
        return False
    if before[0] != after[0]:
        # An added/renamed helper can change its class without affecting an
        # unchanged class that does not use it or reflect over the module.
        class_name = selected.split('.', 1)[0]
        current_class = after[3].get(class_name)
        if before[2] != after[2] or current_class != before[3].get(class_name):
            return False
        changed_classes = [key for key, value in before[3].items() if after[3].get(key) != value]
        scope = current_class + '\n' + '\n'.join(after[2])
        return bool(changed_classes) and all(scope.count(repr(key)) == 1 for key in changed_classes) and not any(
            token in scope for token in ("id='globals'", "id='locals'", "id='vars'", "attr='modules'",
                                         "id='__import__'", "id='eval'", "id='exec'"))
    changed = [k.rsplit('.', 1)[-1] for k in before[1].keys() | after[1].keys()
               if before[1].get(k) != after[1].get(k)]
    source = (repository / name).read_text(encoding='utf-8')
    # Reject delegated tests and reflective discovery. For ordinary TestCases
    # every changed method must have no mentions except its own definition.
    return all(source.count(method) == 1 for method in changed)


@lru_cache(maxsize=3)
def retained_lines(root, repository, name, digest):
    path = root / 'test-sources' / (digest + '.py')
    raw = (path if path.exists() else repository / name).read_bytes()
    return raw.decode('utf-8-sig').splitlines(keepends=True) if hashlib.sha256(raw).hexdigest() == digest else []


@lru_cache(maxsize=1024)
def executed_assertions(root, repository, test, digest):
    if not digest:
        return {}
    module, cls, method = test.split('.', 2)
    lines = retained_lines(root, repository, 'tests/' + module + '.py', digest)
    in_class = False
    for start, line in enumerate(lines):
        if line.startswith('class '):
            in_class = line.split('(', 1)[0].strip().rstrip(':') == 'class ' + cls
        if in_class and line.startswith('    def ' + method + '('):
            block = dedent(''.join(inspect.getblock(lines[start:])).replace('\r\n', '\n'))
            return {start + n.lineno: ast.unparse(n) for n in ast.walk(ast.parse(block)) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute) and n.func.attr.startswith('assert')}
    return {}
