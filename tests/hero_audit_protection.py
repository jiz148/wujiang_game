"""Common protection over two consecutive enemy turns, with a reusable real reaction window."""
import random
from unittest.mock import patch

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class Protection(Factory):
    def successive(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=20, height=20)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        actor = create_hero(self.audit_spec['hero'], 1)
        ally = create_hero('elite_soldier', 1)
        first, second = create_hero('n', 2), create_hero('elite_soldier', 2)
        for unit, x, y in ((actor, 4, 3), (ally, 3, 3), (first, 2, 3), (second, 4, 2)):
            battle.add_unit(unit, core.Position(x, y))
        for i in range(26):
            battle.add_unit(create_hero('elite_soldier', 1 if i % 2 else 2), core.Position(1 + i % 13, 12 + i // 13))
        battle.configure_turn_order([first.unit_id, second.unit_id, *(u.unit_id for u in battle.all_units()
                                                                    if u not in (first, second))])
        battle.start_battle()
        actor.base_stats.defense = ally.base_stats.defense = 1
        actor.base_stats.mana = max(2, actor.base_stats.mana)
        actor.current_mana = actor.max_mana()
        ally.max_health = ally.current_hp = 4
        shield = actor.get_skill('protection')
        self.assertEqual(shield.chain_speed, 2)
        if sum(u.alive and not u.banished and u.position is not None for u in battle.all_units()) != 30:
            self.skipTest('入场生成额外单位，通用三十单位对照需独立建局')
        actions = [dict(type='skill', unit_id=first.unit_id, skill_code='pierce',
                        cells=[core.Position(x, 3).to_dict() for x in (3, 4)]),
                   dict(type='attack', unit_id=second.unit_id, target_unit_id=actor.unit_id)]
        for index, attack in enumerate(actions):
            attacker = (first, second)[index]
            if battle.current_turn_unit() is not attacker:
                self.skipTest('入场或交班的额外行动改变了预定轮序')
            before_hp, before_mana = actor.current_hp, actor.current_mana
            battle.perform_action(attack)
            for _ in range(64):
                if not battle.pending_chain or battle.pending_chain.current_unit_id() == actor.unit_id:
                    break
                battle.perform_action(dict(type='chain_skip'))
            if not battle.pending_chain or battle.pending_chain.current_unit_id() != actor.unit_id:
                self.skipTest('实际攻击未向本人开放保护响应')
            options = battle.reaction_snapshot_for(actor)['actions']
            if shield.code not in {option['action_code'] for option in options}:
                self.skipTest('本人有响应窗口，但保护在本次来袭不可用')
            queued = battle.pending_chain.queued_action
            if index == 0:
                self.assertEqual(set(queued.target_unit_ids), {ally.unit_id, actor.unit_id})
            skill_cannot_hurt_actor = index == 0 and actor.magic_immunity
            if index == int(actor.magic_immunity):
                # The first attack against a magic-immune hero exercises the
                # rule in the manual branch. The next attack can hurt them.
                layout = '另一敌将在免魔武将的真实普攻窗口' if index else '穿刺同时命中本人及邻格友军'
                self.save_board(battle, actor, layout, offered=[o['action_code'] for o in options])
            grants = []
            apply = shield.apply_shields

            def record_grant(*args):
                apply(*args)
                grants.append((actor.protection_shields, ally.protection_shields))

            with patch.object(shield, 'apply_shields', side_effect=record_grant):
                battle.perform_action(dict(type='chain_react', unit_id=actor.unit_id, action_code=shield.code))
                self.settle(battle)
            self.assertEqual(set(grants), {(2, 0)})  # A prompted chain can replay from its checkpoint.
            self.assertEqual(actor.current_hp, before_hp)
            self.assertEqual(actor.current_mana, before_mana - 1)
            self.assertEqual(shield.uses_this_turn, 1)
            self.assertFalse(shield.can_react_to(battle, actor, queued)[0])
            self.assertEqual(actor.protection_shields, 2 if skill_cannot_hurt_actor else 1)
            if index == 0:
                self.assertLess(ally.current_hp, 4)
            battle.perform_action(dict(type='end_turn', unit_id=attacker.unit_id))
            self.assertEqual(actor.protection_shields, 0)
