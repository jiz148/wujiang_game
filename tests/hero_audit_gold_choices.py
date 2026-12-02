"""Compare manually demonstrated opportunities with full standard AI."""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class GoldHornChoices(GoldHornAudit):
    compare = GreatGodChoices.compare

    def orb_board(self, mana, low_health):
        gold = create_hero('excel_r148', 1)
        opponents = [create_hero('excel_r031', 2) for _ in range(2)]
        battle = self.make_board([(gold, 4, 5), (opponents[0], 7, 5), (opponents[1], 7, 6)], (gold, *opponents))
        gold.current_mana = mana
        for enemy in opponents:
            enemy.max_health = 12
            enemy.current_hp = 0.25 if low_health else 12
        battle.perform_action(dict(type='move', unit_id=gold.unit_id, x=5, y=5))
        self.settle(battle)
        return battle, gold, opponents

    def orb_selection(self, battle, gold, skill, opponents):
        cells = next(cells for cells in skill.patterns(battle, gold)
                     if all(target.position in cells for target in opponents))
        return dict(type='skill', unit_id=gold.unit_id, skill_code=skill.code,
                    cells=[cell.to_dict() for cell in cells])

    def orb_finishes_two(self, mana):
        battle, gold, opponents = self.orb_board(mana, low_health=True)
        free = gold.get_skill('hell_orb_free')
        self.assertEqual(free.can_use(battle, gold)[0], mana == 0)
        orb = gold.get_skill('hell_orb') if mana else free
        control = self.orb_selection(battle, gold, orb, opponents)

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            actor = board.get_unit(gold.unit_id)
            self.assertEqual(actor.current_mana, 0)
            self.assertEqual(actor.get_skill(orb.code).uses_this_turn, 1)
            for victim in opponents:
                self.assertNotIn(victim.unit_id, board.units)
            return dict(mana=actor.current_mana, destroyed=[victim.unit_id for victim in opponents])

        self.compare(battle, gold, f'金角仅{mana}魔并已经移动，两名残血敌方武将同在一个远程2×2', control, play)

    def paid_orb_finishes_two(self):
        self.orb_finishes_two(2)

    def free_orb_finishes_two(self):
        self.orb_finishes_two(0)

    def free_orb_is_additional(self):
        battle, gold, opponents = self.orb_board(4, low_health=False)
        paid, free = (gold.get_skill(code) for code in ('hell_orb', 'hell_orb_free'))
        paid_cast = self.orb_selection(battle, gold, paid, opponents)
        free_cast = self.orb_selection(battle, gold, free, opponents)
        with self.assertRaises(core.ActionError):
            battle.perform_action(free_cast)
        for remaining in (2, 0):
            battle.perform_action(paid_cast)
            self.settle(battle)
            self.assertEqual(gold.current_mana, remaining)
        self.assertEqual((paid.uses_this_turn, free.uses_this_turn), (2, 0))
        battle.perform_action(free_cast)
        self.settle(battle)
        self.assertEqual((paid.uses_this_turn, free.uses_this_turn, gold.current_mana), (2, 1, 0))
        with self.assertRaises(core.ActionError):
            battle.perform_action(free_cast)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, gold)
        self.assertTrue(free.can_use(battle, gold, free_cast)[0])

    def hole_when_enemies_are_grouped(self):
        battle, gold, killer, covered, _ = self.revived_board()
        for enemy in (killer, covered):
            enemy.base_stats.defense = 20
        control = dict(type='skill', unit_id=gold.unit_id, skill_code='hell_gold_hole')

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            actor = board.get_unit(gold.unit_id)
            targets = [board.get_unit(enemy.unit_id) for enemy in (killer, covered)]
            self.assertTrue(actor.has_status('地狱黑洞'))
            self.assertTrue(all(target.cannot_move for target in targets))
            return dict(denied=[target.unit_id for target in targets], defense=actor.stat('defense'))

        self.compare(battle, gold, '真实复活后零魔，黑洞可同时限制两名高守敌将', control, play)

    def speed_reaches_a_finish(self):
        gold = create_hero('excel_r148', 1)
        target = create_hero('excel_r031', 2)
        battle = self.make_board([(gold, 5, 5), (target, 11, 5)], (gold, target))
        gold.current_mana = 1
        target.current_hp = 0.25
        distance = gold.normal_move_distance()
        target.base_stats.defense = 1
        self.assertLess(distance + gold.targeting_range(), 6)
        control = dict(type='skill', unit_id=gold.unit_id, skill_code='shensu')

        def play(board, action):
            actor = board.get_unit(gold.unit_id)
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((actor.current_mana, actor.position), (0, core.Position(5, 5)))
            self.assertEqual(actor.normal_move_distance(), distance + 3)
            board.perform_action(dict(type='move', unit_id=gold.unit_id, x=10, y=5))
            self.settle(board)
            self.assertFalse(actor.has_status('神速'))
            board.perform_action(dict(type='attack', unit_id=gold.unit_id, target_unit_id=target.unit_id))
            self.settle(board)
            self.assertNotIn(target.unit_id, board.units)
            return dict(destroyed=target.unit_id, landing=actor.position.to_dict())

        self.compare(battle, gold, '金角仅1魔且普通移动后刚够不到残血目标，神速可接普攻击破', control, play)

    def harden_survives_and_expires(self):
        gold = create_hero('excel_r148', 1)
        threat = create_hero('excel_r102', 2)
        battle = self.make_board([(gold, 4, 5), (threat, 6, 5)], (gold, threat))
        gold.current_mana = 1
        gold.current_hp = 0.5
        threat.max_health = threat.current_hp = 16
        threat.base_stats.attack = 4
        battle.perform_action(dict(type='move', unit_id=gold.unit_id, x=5, y=5))
        self.settle(battle)
        battle.perform_action(dict(type='attack', unit_id=gold.unit_id, target_unit_id=threat.unit_id))
        self.settle(battle)
        control = dict(type='skill', unit_id=gold.unit_id, skill_code='harden')

        def play(board, action):
            actor = board.get_unit(gold.unit_id)
            base_defense = actor.stat('defense')
            board.perform_action(action)
            self.settle(board)
            self.assertEqual((actor.stat('defense'), actor.current_mana), (base_defense + 1, 0))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, board.get_unit(threat.unit_id))
            board.perform_action(dict(type='attack', unit_id=threat.unit_id, target_unit_id=gold.unit_id))
            self.settle(board)
            self.assertGreater(actor.current_hp, 0)
            self.advance(board, actor)
            self.assertEqual(actor.stat('defense'), base_defense + 1)
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.advance(board, actor)
            self.assertEqual(actor.stat('defense'), base_defense)
            self.assertFalse(actor.has_status('变硬'))
            return dict(health=actor.current_hp, defense=actor.stat('defense'))

        self.compare(battle, gold, '已经移动和攻击，余半血一魔。变硬可扛住下一敌将普攻', control, play)

    def pressure_saves_life(self, mana):
        battle, gold, killer, _, _ = self.death_board()
        gold.current_mana = mana
        battle.perform_action(dict(type='attack', unit_id=killer.unit_id, target_unit_id=gold.unit_id))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), gold.unit_id)
        code = 'hell_pressure' if mana else 'hell_pressure_free'
        other = 'hell_pressure_free' if mana else 'hell_pressure'
        options = battle.reaction_snapshot_for(gold)['actions']
        self.assertIn(code, {action['action_code'] for action in options})
        self.assertNotIn(other, {action['action_code'] for action in options})
        self.save_board(battle, gold, f'敌方致命普攻的正式窗口，金角{mana}魔，可用{code}')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skip = CatChoiceAudit.restore(raw)
        self.settle(skip)
        self.assertNotIn(gold.unit_id, skip.units)
        control = dict(type='chain_react', unit_id=gold.unit_id, action_code=code)

        def play(board, action):
            board.perform_action(action)
            self.settle(board)
            actor = board.get_unit(gold.unit_id)
            self.assertEqual((actor.current_hp, actor.current_mana), (0.25, 0))
            self.assertEqual(board.get_unit(killer.unit_id).position, core.Position(4, 6))
            return dict(hp=actor.current_hp, mana=actor.current_mana, shields=actor.total_shields())

        manual = play(battle, control)
        restored = CatChoiceAudit.restore(raw)
        actor = restored.get_unit(gold.unit_id)
        chosen = ai.choose_chain_reaction(restored, actor, restored.reaction_snapshot_for(actor)['actions'], 'standard')
        record = dict(skipped_alive=False, manual=control, manual_result=manual, standard_choice=chosen)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(chosen.get('action_code'), code)
        result = play(restored, chosen)
        self.assertEqual(result, manual)
        atomic_json(Path('outcome.json'), record | dict(standard_result=result))

    def paid_pressure_saves_life(self):
        self.pressure_saves_life(1)

    def free_pressure_saves_life(self):
        self.pressure_saves_life(0)
