"""Common actions and the side-wide sword bond on the real R174 kit."""

import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from hero_audit_protection import Protection
from hero_audit_sword_synergy import Swords
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ScorpionCommonAudit(MirrorCommonAudit):
    @staticmethod
    def cells(*positions):
        return [dict(x=x, y=y) for x, y in positions]

    @staticmethod
    def standard(board):
        return ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')[0]

    def attack(self, actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    def pierce_kills_two_enemies_and_uses_its_own_cost_and_turn_limit(self):
        actor = create_hero('excel_r174', 1)
        first, second, shielded = [create_hero('elite_soldier', 2) for _ in range(3)]
        friend = create_hero('elite_soldier', 1)
        board = self.make_board([(actor, 5, 5), (first, 6, 6), (second, 7, 7), (shielded, 5, 7),
                                 (friend, 5, 4)], (actor, shielded))
        actor.current_mana, actor.cannot_move = 4, True
        actor.attacks_used = actor.attack_actions_per_turn()
        first.current_hp = second.current_hp = 0.25
        shielded.shields = 1
        choice = self.skill(actor, 'pierce', cells=self.cells((6, 6), (7, 7)))
        shield_cast = self.skill(actor, 'pierce', cells=self.cells((5, 6), (5, 7)))

        def resolve(world, action):
            owner, shield, witness = [world.get_unit(u.unit_id) for u in (actor, shielded, friend)]
            skill = owner.get_skill('pierce')
            entry = world.build_queued_action(action)
            self.assertCountEqual(entry.target_unit_ids, (first.unit_id, second.unit_id))
            self.assertFalse(entry.payload['ignore_shield'])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((owner.current_mana, witness.current_hp, skill.uses_this_turn), (2.5, 1, 1))
            self.play(world, shield_cast)
            self.assertEqual((owner.current_mana, shield.current_hp, shield.total_shields(), skill.uses_this_turn),
                             (1, 1, 0, 2))
            owner.current_mana = 3
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (3, 2))
            self.advance(world, owner)
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(shield_cast)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 0))
            owner.current_mana = 1.5
            self.play(world, shield_cast)
            self.assertNotIn(shielded.unit_id, world.units)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (0, 1))
            return dict(victims=list(entry.target_unit_ids), first_round_casts=2, next_round_mana=0)

        self.compare(board, actor, '斜向两格可同时穿刺两名残血真武将，另一方向只能打盾', choice, resolve)

    def pierce_accepts_board_clipping_and_keeps_staged_highlights(self):
        import quickjs

        actor = create_hero('excel_r174', 1)
        edge, inside = [create_hero('elite_soldier', 2) for _ in range(2)]
        board = self.make_board([(actor, 1, 5), (edge, 0, 5), (inside, 2, 5)], (actor, edge))
        actor.current_mana = 4
        edge.current_hp = inside.current_hp = 0.25
        action = next(entry for entry in board.action_snapshot_for(actor)['actions'] if entry['code'] == 'pierce')
        self.assertEqual(action['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static' / 'tactical' / 'targeting.js').read_bytes()
        context = quickjs.Context()
        context.eval('const state = {selectedActionCode:"pierce", stagedPayload:null};'
                     + 'const actualAction = ' + json.dumps(action) + ';'
                     + 'const hoveredAction = () => actualAction; const selectedAction = hoveredAction;'
                     + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                     + 'const positionKey = p => p.x + "," + p.y;'
                     + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        context.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                               if not line.startswith('import ')))
        highlights = []
        for points, expected, complete in ((((2, 5),), ['2,5'], False),
                                           (((2, 5), (3, 5)), ['2,5', '3,5'], True),
                                           (((0, 5),), ['0,5'], True)):
            context.eval('setStagedPatternCells(' + json.dumps(self.cells(*points)) + ');')
            shown = json.loads(context.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            ok = context.eval('patternSelectionCanComplete(actualAction)')
            self.assertCountEqual(shown, expected)
            self.assertEqual(ok, complete)
            highlights.append(dict(selected=shown, complete=ok))
        for invalid in (dict(cells=self.cells((2, 5))), dict(cells=self.cells((3, 5), (4, 5))),
                        dict(cells=self.cells((2, 5), (2, 7))), dict(target_unit_id=inside.unit_id)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, 'pierce', **invalid))
            self.assertEqual((actor.current_mana, actor.get_skill('pierce').uses_this_turn), (4, 0))
        clipped = self.skill(actor, 'pierce', cells=self.cells((0, 5)))
        self.assertEqual(board.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
        self.play(board, clipped)
        self.assertNotIn(edge.unit_id, board.units)
        self.assertEqual((inside.current_hp, actor.current_mana), (0.25, 2.5))
        atomic_json(Path('outcome.json'), dict(highlights=highlights, targeting_sha256=sha256(source).hexdigest(),
                    clipped=clipped, inside_hp=inside.current_hp))

    def leap_crosses_a_friendly_blocker_and_enables_a_real_attack(self):
        actor, ally, enemy = [create_hero(code, side) for code, side in (
            ('excel_r174', 1), ('elite_soldier', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 5, 5), (ally, 6, 5), (enemy, 9, 5)], (actor, enemy))
        board.add_field_effect(SimpleGlobalWeatherEffect('沙尘'), source=actor)
        board.blocked_cells.update((x, y) for x in range(4, 10) for y in (4, 6))
        board.blocked_cells.add((4, 5))
        actor.current_mana, enemy.current_hp, enemy.current_mana = 1, 0.25, 0
        leap = self.skill(actor, 'fly_leap', x=8, y=5)
        attack = self.attack(actor, enemy)
        for declined in (dict(type='move', unit_id=actor.unit_id, x=8, y=5),
                         self.skill(actor, 'fly_leap', x=7, y=5), attack):
            with self.assertRaises(core.ActionError):
                board.perform_action(declined)
        self.assertEqual((actor.position, actor.current_mana), (core.Position(5, 5), 1))
        self.save_board(board, actor, '友方堵住普通路径，直线飞跃能跨过同伴进入实际普攻范')

        def settle(world, action, use_ai=False):
            owner, witness = world.get_unit(actor.unit_id), world.get_unit(ally.unit_id)
            skill = owner.get_skill('fly_leap')
            self.assertEqual(action.get('skill_code'), 'fly_leap')
            self.play(world, action)
            self.assertEqual((owner.position, witness.position, owner.current_mana, skill.uses_this_turn),
                             (core.Position(8, 5), core.Position(6, 5), 0, 1))
            owner.current_mana = 1
            back = self.skill(owner, 'fly_leap', x=5, y=5)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (1, 1))
            follow = self.standard(world) if use_ai else attack
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', enemy.unit_id))
            self.play(world, follow)
            self.assertNotIn(enemy.unit_id, world.units)
            self.advance(world, owner)
            self.play(world, back)
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn),
                             (core.Position(5, 5), 0, 1))
            return dict(action=action, follow=follow, defeated=enemy.unit_id)

        manual = settle(board, leap)
        restored = self.restore()
        chosen = self.standard(restored)
        atomic_json(Path('outcome.json'), dict(manual=manual, standard_choice=chosen))
        result = settle(restored, chosen, True)
        self.assertEqual(result['defeated'], manual['defeated'])
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=result))

    def harden_prevents_a_real_defeat_and_ends_at_the_second_owner_start(self):
        actor, enemy = create_hero('excel_r174', 1), create_hero('bard', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 8, 5)], (actor, enemy))
        board.add_field_effect(SimpleGlobalWeatherEffect('沙尘'), source=actor)
        actor.current_mana, actor.current_hp, actor.cannot_move = 1, 0.5, True
        enemy.base_stats.attack, enemy.current_mana = 4, 0
        cast = self.skill(actor, 'harden')
        incoming = self.attack(enemy, actor)
        self.save_board(board, actor, '敌人的真普攻威力4，不能移动也不能挖地，守+1才能主动避免击破')
        baseline = self.restore()
        self.advance(baseline, baseline.get_unit(enemy.unit_id))
        self.play(baseline, incoming)
        self.assertNotIn(actor.unit_id, baseline.units)

        def settle(world, action):
            owner, attacker = world.get_unit(actor.unit_id), world.get_unit(enemy.unit_id)
            self.play(world, action)
            status = owner.get_status('变硬')
            self.assertEqual((owner.current_mana, owner.stat('defense'), status.duration), (0, 5, 2))
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual(owner.current_mana, 1)
            owner.current_mana = 0
            self.advance(world, attacker)
            self.play(world, incoming)
            self.assertEqual((owner.current_hp, status.duration), (0.25, 2))
            self.advance(world, owner)
            self.assertEqual((owner.stat('defense'), status.duration), (5, 1))
            owner.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.advance(world, owner)
            self.assertFalse(owner.has_status('变硬'))
            self.assertEqual(owner.stat('defense'), 4)
            self.play(world, cast)
            self.assertEqual((owner.current_mana, owner.stat('defense')), (0, 5))
            return dict(remaining_hp=owner.current_hp, expired_then_recast=True)

        self.compare(board, actor, '守4的0.5血受到威力4会阵亡，变硬守5后真实余0.25血', cast, settle)

    def standard_protection_uses_the_existing_real_two_enemy_turn_setup(self):
        Protection.successive(self)
        board = self.restore()
        owner = board.get_unit(board.pending_chain.current_unit_id())
        self.assertEqual(owner.hero_code, 'excel_r174')
        choices = board.reaction_snapshot_for(owner)['actions']
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        before = owner.current_hp, owner.current_mana
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(board, owner, choices, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(before=before, standard=selected, skip_destroyed=True))
        self.assertEqual((selected or {}).get('action_code'), 'protection')
        self.play(board, selected)
        self.assertEqual((owner.current_hp, owner.current_mana, owner.protection_shields), (before[0], before[1] - 1, 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=len(choices), choice=selected,
                    verified_components=['protection'], samples_wall_cpu_ms=[elapsed],
                    selection='30单位真实致命区域攻击中，完整标准AI保护千年蝎'))

    def standard_uses_the_team_granted_free_pierce(self):
        Swords.granted_pierce(self)
        board = self.restore()
        actor = board.current_turn_unit()
        self.assertEqual((actor.hero_code, actor.role), ('excel_r174', '狂战'))
        mana = actor.current_mana
        selected = self.standard(board)
        atomic_json(Path('outcome.json'), dict(standard=selected, mana_before=mana))
        self.assertEqual(selected.get('skill_code'), 'chess_synergy_pierce')
        queued = board.build_queued_action(selected)
        self.assertEqual(len(queued.target_unit_ids), 2)
        self.play(board, selected)
        self.assertTrue(all(u not in board.units for u in queued.target_unit_ids))
        self.assertEqual((actor.current_mana, actor.get_skill('pierce').uses_this_turn,
                          actor.get_skill('chess_synergy_pierce').uses_this_turn), (mana, 0, 1))
        self.advance(board, actor)
        self.play(board, selected)
        self.assertEqual((actor.current_mana, actor.get_skill('chess_synergy_pierce').uses_this_turn), (mana, 1))
        atomic_json(Path('outcome.json'), dict(standard=selected, victims=queued.target_unit_ids,
                    mana_after=actor.current_mana, reactivated=True))
