"""应龙正式开启暴怒后的普攻与魔法技能伤害对照。"""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_yinglong_special import YinglongSpecialAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YinglongRageBoundaryAudit(YinglongSpecialAudit):
    def rage_blocks_basic_attack_but_takes_ordinary_spell_damage(self):
        dragon = create_hero('excel_r161', 1)
        fighter = create_hero('excel_r158', 2)
        battle = self.make_board([(dragon, 4, 5), (fighter, 5, 5)], (dragon, fighter))
        dragon.max_health = dragon.current_hp = 2
        dragon.current_mana = 0
        fighter.base_stats.attack = 4
        fighter.current_mana = 1.5
        pierce = fighter.get_skill('pierce')
        self.assertEqual((dragon.stat('attack'), dragon.stat('defense')), (3, 3))
        self.assertFalse(dragon.physical_immunity)
        self.assertFalse(dragon.magic_immunity)
        self.assertEqual((pierce.code, pierce.timing), ('pierce', 'active'))
        self.save_board(battle, dragon, '应龙与穿刺魔战士相邻，比较同局未开与已开暴怒的伤害')

        basic = dict(type='attack', unit_id=fighter.unit_id, target_unit_id=dragon.unit_id)
        self.advance(battle, fighter)
        self.play(battle, basic)
        control = dict(action=basic, hp=dragon.current_hp, physical_immunity=dragon.physical_immunity)
        self.assertEqual((dragon.alive, dragon.current_hp), (True, 1))

        raging_board = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        raging = raging_board.get_unit(dragon.unit_id)
        attacking = raging_board.get_unit(fighter.unit_id)
        toggle = self.skill(raging, self.rage)
        self.play(raging_board, toggle)
        self.assertEqual((raging.stat('attack'), raging.stat('defense'), raging.physical_immunity,
                          raging.magic_immunity, raging.get_skill(self.rage).uses_this_turn), (4, 2, True, False, 1))
        self.advance(raging_board, attacking)
        self.play(raging_board, basic)
        blocked = dict(action=basic, hp=raging.current_hp, physical_immunity=raging.physical_immunity)
        self.assertEqual((raging.alive, raging.current_hp, raging.physical_immunity), (True, 2, True))

        spell = self.skill(attacking, 'pierce', cells=[dict(x=4, y=5), dict(x=3, y=5)])
        queued = raging_board.build_queued_action(spell)
        self.assertEqual((queued.action_type, queued.target_unit_ids), ('skill', [raging.unit_id]))
        self.assertFalse(queued.payload.get('ignore_magic_immunity', False))
        self.assertEqual(attacking.current_mana, 1.5)
        self.play(raging_board, spell)
        actual = dict(action=spell, target=queued.target_unit_ids, hp=raging.current_hp,
                      physical_immunity=raging.physical_immunity, magic_immunity=raging.magic_immunity,
                      caster_mana=attacking.current_mana, uses=attacking.get_skill('pierce').uses_this_turn)
        atomic_json(Path('outcome.json'), dict(toggle=toggle, no_rage_basic=control,
                    raging_basic=blocked, raging_spell=actual))
        self.assertEqual((raging.alive, raging.current_hp, raging.physical_immunity, raging.magic_immunity),
                         (True, 1, True, False))
        self.assertEqual((attacking.current_mana, attacking.get_skill('pierce').uses_this_turn), (0, 1))
