"""R190 native Miracle and Horn Drill on directed signed audit boards."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class WhiteHornLateEntrant(core.Trait):
    def __init__(self, evader, entrant, destination, skill_code):
        super().__init__('实回避期间后进旧选区的对照')
        self.evader_id, self.entrant_id = evader.unit_id, entrant.unit_id
        self.destination, self.skill_code = destination, skill_code

    def on_unit_moved(self, battle, context):
        reaction = battle.resolving_action
        if (context.unit.unit_id == self.evader_id and 'evasion' in context.tags and reaction is not None
                and reaction.payload.get('source_payload', {}).get('skill_code') == self.skill_code):
            entrant = battle.get_unit(self.entrant_id)
            battle.move_unit(entrant, self.destination, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, exact_distance=1)


class WhiteHornMiracleDrillAudit(MirrorCommonAudit):
    miracle = 'white_miracle'
    drill = 'fatal_horn_drill'

    def east_miracle(self, actor):
        return self.skill(actor, self.miracle, cells=[dict(x=x,y=y) for x in range(6,10) for y in range(4,8)])

    def drill_at(self, actor, dx, dy):
        return self.skill(actor, self.drill, direction=dict(dx=dx,dy=dy))

    def standard_only(self, board, actor, skill_code):
        actor.current_mana, actor.cannot_move = 0, True
        actor.attacks_used = actor.attack_actions_per_turn()
        for code in ('silver_gale','black_gale'):
            actor.get_skill(code).uses_this_battle = 1
        paired = self.drill if skill_code == self.miracle else self.miracle
        actor.get_skill(paired).uses_this_turn = 1
        self.assertEqual(len(board.all_units()), 30)

    def frozen_area_after_evasion(self, code):
        actor, evader, original, entrant = (create_hero(c,side) for c,side in (
            ('excel_r190',1),('excel_r164',2),('bard',2),('bard',2)))
        entering = core.Position(8, 7 if code == self.miracle else 5)
        board = self.make_board([(actor,4,4),(evader,6,4),(original,7,5),(entrant,8,entering.y+1)],
                                (actor,evader,original,entrant))
        evader.traits.append(WhiteHornLateEntrant(evader, entrant, entering, code).bind(evader))
        actor.base_stats.attack, actor.current_hp, actor.current_mana = 5, 0.25, 0
        evader.current_mana, original.current_mana, entrant.current_mana = 0.5, 0, 0
        original.base_stats.defense = 4
        entrant.base_stats.defense = 4
        for unit in (evader, original, entrant):
            unit.max_health = unit.current_hp = 4
        original.shields = entrant.shields = 1
        cast = self.east_miracle(actor) if code == self.miracle else self.drill_at(actor,1,0)
        board.perform_action(cast)
        chain = board.pending_chain
        self.assertEqual(chain.current_unit_id(), evader.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids, [evader.unit_id, original.unit_id])
        self.assertTrue(chain.queued_action.payload['ignore_shield'])
        self.assertIn('evasion', {item['action_code'] for item in board.reaction_snapshot_for(evader)['actions']})
        evade = dict(type='chain_react',unit_id=evader.unit_id,action_code='evasion',x=6,y=3)
        self.play(board,evade)
        outcome = dict(cast=cast, reaction=evade, late_cell=entrant.position.to_dict(),
                       hp=[evader.current_hp, original.current_hp, entrant.current_hp],
                       shields=[original.total_shields(), entrant.total_shields()],
                       attack=actor.stat('attack'), defense=actor.stat('defense'), owner_hp=actor.current_hp)
        atomic_json(Path('outcome.json'),outcome)
        self.assertEqual((evader.position, evader.current_mana, entrant.position),
                         (core.Position(6,3), 0, entering))
        self.assertEqual(outcome['hp'], [4, 2 if code == self.miracle else 3, 4])
        self.assertEqual(outcome['shields'], [0, 1])
        self.assertEqual((outcome['attack'], outcome['defense'], outcome['owner_hp']),
                         (6 if code == self.miracle else 2, 5, 0.5))

    def miracle_keeps_the_original_recipients_after_real_evasion(self):
        self.frozen_area_after_evasion(self.miracle)

    def drill_keeps_the_original_recipients_after_real_evasion(self):
        self.frozen_area_after_evasion(self.drill)

    def standard_miracle_grows_twice_even_when_the_only_dual_hit_area_contains_an_ally(self):
        actor, first, second, friend = (create_hero(code,side) for code,side in (
            ('excel_r190',1),('bard',2),('bard',2),('bard',1)))
        board = self.make_board([(actor,4,4),(first,6,4),(second,9,7),(friend,7,6)],
                                (actor,first,second,friend))
        self.standard_only(board,actor,self.miracle)
        actor.current_hp = 0.25
        first.current_hp, first.current_mana, first.shields = 1, 0, 1
        second.current_hp, second.current_mana = 0.75, 0
        friend.max_health = friend.current_hp = 4
        action = self.east_miracle(actor)
        self.assertIn(friend.position, board.get_unit(actor.unit_id).get_skill(self.miracle).chosen_cells(board,actor,action))
        self.save_board(board,actor,'30单位。双敌唯一共同4×4有4血同伴；白色的奇迹只打敌人，满4血同伴应从估值排除。')
        outcomes = {}
        for mode in ('manual','standard'):
            world = self.restore()
            source, a, b, ally = (world.get_unit(unit.unit_id) for unit in (actor,first,second,friend))
            use = action if mode == 'manual' else ai.choose_turn_bundle_action(world,world.current_turn_bundle_units(),'standard')[0]
            outcomes[mode] = dict(choice=use)
            atomic_json(Path('outcome.json'),outcomes)
            self.assertEqual((use or {}).get('skill_code'),self.miracle)
            targets = world.build_queued_action(use).target_unit_ids
            self.play(world,use)
            result = dict(targets=targets, hp=[a.current_hp,b.current_hp,ally.current_hp],
                          shield=a.total_shields(), actor_hp=source.current_hp, attack=source.stat('attack'),
                          defense=source.stat('defense'), mana=source.current_mana)
            outcomes[mode].update(result=result)
            atomic_json(Path('outcome.json'),outcomes)
            self.assertCountEqual(targets,[a.unit_id,b.unit_id])
            self.assertEqual((result['hp'],result['shield']),([0.5,0.375,4],0))
            self.assertEqual((result['actor_hp'],result['attack'],result['defense'],result['mana']),(0.75,3,6,0))
            with self.assertRaises(core.ActionError):
                world.perform_action(action)
            self.advance(world,source)
            self.assertEqual(source.get_skill(self.miracle).uses_this_turn,0)
            self.assertTrue(source.get_skill(self.miracle).can_use(world,source,action)[0])

    def standard_drill_spends_attack_once_after_two_east_defeats_and_can_reach_the_floor(self):
        actor, first, second, outside, west, ally = (create_hero(code,side) for code,side in (
            ('excel_r190',1),('bard',2),('bard',2),('elite_soldier',2),('bard',2),('bard',1)))
        board = self.make_board([(actor,4,4),(first,8,4),(second,7,5),(outside,9,4),(west,1,4),(ally,2,5)],
                                (actor,first,second,outside,west))
        self.standard_only(board,actor,self.drill)
        actor.base_stats.attack, actor.current_hp = 5, 0.25
        first.shields = 1
        for target in (first,second,outside):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.75,0,4
        west.max_health = west.current_hp = 4
        ally.max_health = ally.current_hp = 4
        east = self.drill_at(actor,1,0)
        cross = self.drill_at(actor,-1,0)
        self.assertCountEqual(board.build_queued_action(cross).target_unit_ids,[west.unit_id,ally.unit_id])
        self.assertCountEqual(board.build_queued_action(east).target_cells,
                              [core.Position(x,y) for x in (6,7,8) for y in (4,5)])
        self.save_board(board,actor,'30单位，东面深3格可破盾击破两人，第4格敌人保留；西面另有敌友。')
        outcomes = {}
        for mode in ('manual','standard'):
            world = self.restore()
            source, witness, friend = (world.get_unit(unit.unit_id) for unit in (actor,outside,ally))
            use = east if mode == 'manual' else ai.choose_turn_bundle_action(world,world.current_turn_bundle_units(),'standard')[0]
            outcomes[mode] = dict(choice=use)
            atomic_json(Path('outcome.json'),outcomes)
            self.assertEqual((use or {}).get('skill_code'),self.drill)
            targets = world.build_queued_action(use).target_unit_ids
            self.play(world,use)
            result = dict(targets=targets, destroyed=[unit.unit_id not in world.units for unit in (first,second)],
                          attack=source.stat('attack'), remaining=witness.current_hp, friendly=friend.current_hp,
                          actor_hp=source.current_hp, defense=source.stat('defense'), mana=source.current_mana)
            outcomes[mode].update(result=result)
            atomic_json(Path('outcome.json'),outcomes)
            self.assertCountEqual(targets,[first.unit_id,second.unit_id])
            self.assertEqual((result['destroyed'],result['attack'],result['remaining'],result['friendly']),
                             ([True,True],2,0.75,4))
            self.assertEqual((result['actor_hp'],result['defense'],result['mana']),(0.75,6,0))
            with self.assertRaises(core.ActionError):
                world.perform_action(cross)
            self.advance(world,source)
            self.assertEqual(source.get_skill(self.drill).uses_this_turn,0)
            self.play(world,east)
            self.assertEqual((source.stat('attack'),source.current_mana,witness.current_hp),(1,0,0.75))

    def standard_preserves_its_attack_when_drill_can_only_deal_a_small_nonlethal_hit(self):
        actor, enemy = create_hero('excel_r190',1),create_hero('bard',2)
        board = self.make_board([(actor,4,4),(enemy,8,4)],(actor,enemy))
        self.standard_only(board,actor,self.drill)
        actor.base_stats.attack = 5
        enemy.max_health, enemy.current_hp, enemy.base_stats.defense, enemy.current_mana = 4,4,8,0
        east = self.drill_at(actor,1,0)
        self.save_board(board,actor,'30单位，只有必杀角钻略伤高守敌，若施放永久掉3攻。手动伤害和标准保留对照。')
        self.play(board,east)
        self.assertEqual((actor.stat('attack'),enemy.current_hp,actor.current_mana),(2,3.9375,0))
        world = self.restore()
        owner = world.get_unit(actor.unit_id)
        choice = ai.choose_turn_bundle_action(world,world.current_turn_bundle_units(),'standard')[0]
        atomic_json(Path('outcome.json'),dict(hand=east, hand_attack=actor.stat('attack'),
                    hand_enemy_hp=enemy.current_hp, standard_choice=choice))
        self.assertIn((choice or {}).get('type'),(None,'end_turn','pass_unit'))
        self.assertEqual((owner.stat('attack'),world.get_unit(enemy.unit_id).current_hp,
                          owner.get_skill(self.drill).uses_this_turn),(5,4,0))
