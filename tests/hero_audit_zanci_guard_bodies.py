"""R178's real lethal guard applies to both named summons and opposing clones."""

from pathlib import Path

from hero_audit_zanci_traits import ZanciTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.corpse_knight import CorpseSoldier
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ZanciGuardBodiesAudit(ZanciTraitsAudit):
    def chooses_to_take_the_blow_for_a_named_summon_and_enemy_clone(self):
        record = {}
        for clone_case in (False, True):
            actor = create_hero('excel_r178', 1)
            attacker = create_hero('excel_r283', 1 if clone_case else 2)
            original = create_hero('bard', 2)
            original.name = '敌侧紫炎'
            pieces = [(actor, 5, 5), (attacker, 11, 5), (original, 14, 4)]
            board = self.make_board(pieces, (attacker, actor, original))
            distant = next(unit for unit in board.all_units() if unit.position == core.Position(1, 12))
            board.remove_unit(distant)
            if clone_case:
                body = StandardCloneSummon(2, original)
                summoner = original
            else:
                body = CorpseSoldier(1, actor.unit_id)
                body.name = '六武冢召唤物'
                summoner = actor
            board.summon_unit(body, core.Position(10, 5), summoner=summoner)
            self.assertEqual((len(board.all_units()), body.is_summon, body.is_clone, body.player_id, body.summoner_id),
                             (30, True, clone_case, summoner.player_id, summoner.unit_id))
            self.assertIn('紫炎' if clone_case else '六武冢', body.name)
            actor.max_health = actor.current_hp = 2
            attacker.current_mana, attacker.base_stats.attack = 0, 3
            body.current_hp = 1 if clone_case else 0.25
            initial_hp = body.current_hp
            strike = self.attack(attacker, body)
            board.perform_action(strike)
            for _ in range(16):
                if board.pending_chain is None or board.pending_damage_choice is not None:
                    break
                board.perform_action(dict(type='chain_skip'))
            prompt = board.pending_damage_choice
            key = 'opposing_clone' if clone_case else 'allied_summon'
            record[key] = dict(action=strike, target=body.unit_id, summoner=summoner.unit_id, prompt=prompt)
            atomic_json(Path('outcome.json'), record)
            self.assertIsNotNone(prompt)
            context = prompt['choice_context']
            self.assertEqual((prompt['kind'], prompt['unit_id'], context['target_unit_id'], context['clone_destruction']),
                             ('optional_unit_selection', actor.unit_id, body.unit_id, clone_case))
            self.assertIn('protect', prompt['options'])
            choice = self.choice(actor, 'protect')
            self.play(board, choice)
            self.assertIn(body.unit_id, board.units)
            self.assertEqual(body.current_hp, initial_hp)
            self.assertFalse(body.has_status('剧毒计数点'))
            if clone_case:
                self.assertIn(actor, board.destroyed_units)
                self.assertEqual(actor.current_hp, 0)
                self.assertTrue(original.alive)
            else:
                self.assertEqual(actor.current_hp, 1)
                self.assertTrue(actor.has_status('剧毒计数点'))
            record[key].update(choice=choice, target_hp=body.current_hp, guard_hp=actor.current_hp,
                               target_survives=body.alive, guard_survives=actor.alive)
            atomic_json(Path('outcome.json'), record)
