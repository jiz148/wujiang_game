"""R201 uses Chain and Knockback in real standard-AI opportunities."""

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai


class AncientOrcCommon(BigStoneChoices):
    def board(self, pieces, order, *, reserved=0, background_side=1):
        board = super().board(pieces, order, reserved=reserved, background_side=background_side)
        board.fast_ai_simulation = False
        return board

    def chain_pulls_a_real_target_at_five_and_opens_the_finisher(self):
        orc, enemy = create_hero('excel_r201', 1), create_hero('bard', 2)
        board = self.board([(orc, 4, 4), (enemy, 9, 4)], (orc, enemy), background_side=2)
        self.play(board, self.skill(orc, 'ancient_orc_growth'))
        orc.current_mana, orc.cannot_normal_move = .5, True
        enemy.current_mana, enemy.current_hp, enemy.base_stats.defense = 0, .25, 1
        chain = 'chain_pull'
        line = [Position(x, 4).to_dict() for x in range(5, 10)]
        hand = self.skill(orc, chain, cells=line)
        self.assertEqual(board.distance_between_units(orc, enemy), 5)
        with self.assertRaises(ActionError):
            board.perform_action(self.attack(orc, enemy))
        self.save_board(board, orc, '对面恰在五格端点且残血，锁链可真正拉到普攻范内')

        foil = self.restore()
        shielded = foil.get_unit(enemy.unit_id)
        shielded.shields = 1
        self.play(foil, hand)
        self.assertEqual((shielded.position, shielded.total_shields(), shielded.current_hp),
                         (Position(9, 4), 0, .25))

        def run(world, action):
            actor, target = world.get_unit(orc.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', actor.unit_id, chain))
            self.assertCountEqual(action['cells'], line)
            self.play(world, action)
            self.assertEqual((target.position, target.current_hp, actor.current_mana,
                              actor.get_skill(chain).uses_this_turn), (Position(5, 4), .25, 0, 1))
            self.play(world, self.attack(actor, target))
            self.assertNotIn(target.unit_id, world.units)
            return dict(pulled_to=target.last_position.to_dict(), target_defeated=True, mana=actor.current_mana)

        expected = run(board, hand)
        trial = self.restore()
        standard = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')[0]
        self.outcome(manual=hand, manual_result=expected, standard=standard, shielded_x=shielded.position.x)
        actual = run(trial, standard)
        self.assertEqual(actual, expected)
        self.outcome(manual=hand, manual_result=expected, standard=standard, standard_result=actual,
                     shielded_x=shielded.position.x)

    def knockback_saves_the_orc_in_the_actual_lethal_reaction(self):
        orc, enemy = create_hero('excel_r201', 1), create_hero('bard', 2)
        board = self.board([(orc, 5, 5), (enemy, 6, 5)], (enemy, orc), background_side=2)
        orc.current_hp, orc.current_mana = .25, 1
        enemy.current_mana, enemy.base_stats.attack = 0, 10
        incoming = self.attack(enemy, orc)
        board.perform_action(incoming)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), orc.unit_id)
        self.assertEqual(orc.get_skill('knockback').chain_speed, 2)
        self.save_board(board, orc, '正式敌将普攻将击破本体，震开实际推敌且用盾挡下')
        skip = self.restore()
        self.settle(skip)
        self.assertNotIn(orc.unit_id, skip.units)

        def react(world, action):
            owner, attacker = world.get_unit(orc.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual((action.get('unit_id'), action.get('action_code')), (owner.unit_id, 'knockback'))
            self.play(world, action)
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(),
                              attacker.position), (.25, 0, 0, Position(7, 5)))
            return dict(hp=owner.current_hp, mana=owner.current_mana, attacker=attacker.position.to_dict())

        hand = dict(type='chain_react', unit_id=orc.unit_id, action_code='knockback')
        expected = react(board, hand)
        trial = self.restore()
        actor = trial.get_unit(orc.unit_id)
        standard = ai.choose_chain_reaction(trial, actor, trial.reaction_snapshot_for(actor)['actions'], 'standard')
        self.outcome(manual=hand, manual_result=expected, standard=standard, skipped='本体被击破')
        actual = react(trial, standard)
        self.assertEqual(actual, expected)
        self.outcome(manual=hand, manual_result=expected, standard=standard, standard_result=actual,
                     skipped='本体被击破')
