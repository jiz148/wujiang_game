"""R190's own Protection and Harden under actual, different hostile turns."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_strawman_haste_harden import StrawmanHasteHardenAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class WhiteHornDefenseAudit(StrawmanHasteHardenAudit):
    def use_native_skills_and_reach_the_defense_cell(self, board, actor):
        area = self.skill(actor, 'white_miracle', cells=[dict(x=x,y=y) for x in range(4) for y in range(4)])
        self.play(board, area)
        for code in ('fatal_horn_drill','silver_gale','black_gale'):
            self.play(board, self.skill(actor, code, direction=dict(dx=-1,dy=0)))
        usages = [(actor.get_skill(code).uses_this_turn, actor.get_skill(code).uses_this_battle)
                  for code in ('white_miracle','fatal_horn_drill','silver_gale','black_gale')]
        self.assertEqual(usages, [(1,1)] * 4)
        self.assertTrue(all(not actor.get_skill(code).can_use(board,actor)[0]
                            for code in ('white_miracle','fatal_horn_drill','silver_gale','black_gale')))
        self.play(board, self.walk(actor, core.Position(5,5)))
        self.assertEqual((actor.position, actor.normal_move_actions_used, actor.stat('attack'), actor.stat('defense')),
                         (core.Position(5,5),1,1,4))

    def standard_protection_shields_only_the_dragon_and_reopens_in_the_next_enemy_slot(self):
        actor, ally, first, second = (create_hero(code,side) for code,side in (
            ('excel_r190',1),('elite_soldier',1),('excel_r102',2),('bard',2)))
        board = self.make_board([(actor,2,2),(ally,5,4),(first,5,3),(second,7,5)],
                                (actor,first,second,ally))
        actor.current_hp, actor.current_mana = 0.25,2
        ally.max_health = ally.current_hp = 4
        ally.current_mana, second.current_mana = 0,0
        first.current_mana, first.base_stats.attack, second.base_stats.attack = 1.5,9,9
        self.use_native_skills_and_reach_the_defense_cell(board,actor)
        self.advance(board,first)
        hit = self.skill(first,'pierce',cells=[dict(x=5,y=y) for y in (4,5)])
        protect = dict(type='chain_react',unit_id=actor.unit_id,action_code='protection')
        board.perform_action(hit)
        chain = board.pending_chain
        self.assertEqual(chain.current_unit_id(),actor.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids,[actor.unit_id,ally.unit_id])
        self.assertFalse(chain.queued_action.payload['ignore_shield'])
        self.assertEqual(actor.get_skill('protection').chain_speed,2)
        with self.assertRaises(core.ActionError):
            board.perform_action(protect | {'target_unit_ids':[ally.unit_id]})
        self.assertEqual((actor.current_mana,len(board.all_units())),(2,30))
        self.save_board(board,actor,'30单位，普通穿刺同时致命命中白角龙和邻友。真实保护只能给本体。')
        dry = self.restore()
        self.settle(dry)
        self.assertNotIn(actor.unit_id,dry.units)

        def resolve(world, selected):
            owner, friend, next_enemy = (world.get_unit(unit.unit_id) for unit in (actor,ally,second))
            skill = owner.get_skill('protection')
            self.assertEqual(selected['action_code'],'protection')
            queued = world.pending_chain.queued_action
            self.play(world,selected)
            self.assertEqual((owner.current_hp,owner.current_mana,owner.total_shields(),
                              friend.current_hp,friend.total_shields(),skill.uses_this_turn),
                             (0.25,1,1,3,0,1))
            self.assertFalse(skill.can_react_to(world,owner,queued)[0])
            self.advance(world,next_enemy)
            self.assertEqual(owner.total_shields(),0)
            world.perform_action(self.attack(next_enemy,owner))
            self.assertIn('protection',{item['action_code'] for item in world.reaction_snapshot_for(owner)['actions']})
            self.play(world,protect)
            self.assertEqual((owner.current_hp,owner.current_mana,owner.total_shields(),skill.uses_this_battle),
                             (0.25,0,1,2))
            self.advance(world,owner)
            self.assertEqual((owner.total_shields(),owner.current_hp),(0,0.25))
            return dict(owner_hp=owner.current_hp, friend_hp=friend.current_hp,
                        mana=owner.current_mana, times=skill.uses_this_battle, expired=owner.total_shields()==0)

        hand = resolve(board,protect)
        standard = self.restore()
        standard_owner = standard.get_unit(actor.unit_id)
        options = standard.reaction_snapshot_for(standard_owner)['actions']
        wall,cpu = perf_counter(),process_time()
        choice = ai.choose_chain_reaction(standard,standard_owner,options,'standard')
        sample = [(perf_counter()-wall)*1000,(process_time()-cpu)*1000]
        atomic_json(Path('outcome.json'),dict(source=hit,manual=hand,standard_choice=choice,decline_lethal=True))
        self.assertIsNotNone(choice)
        observed = resolve(standard,choice)
        self.assertEqual(observed,hand)
        atomic_json(Path('outcome.json'),dict(source=hit,manual=hand,standard_choice=choice,
                    standard=observed,decline_lethal=True))
        atomic_json(Path('trigger.json'),dict(requested_units=30,actual_units=30,seed=self.audit_spec['seed'],
                    candidates=len(options),choice=choice,samples_wall_cpu_ms=[sample],
                    verified_components=['protection'],selection='标准在真实致命穿刺中只保护白角龙本人'))

    def standard_harden_beats_one_protection_across_three_actual_hostile_slots(self):
        actor = create_hero('excel_r190',1)
        enemies = [create_hero('bard',2) for _ in range(3)]
        board = self.make_board([(actor,2,2),(enemies[0],5,0),(enemies[1],10,5),(enemies[2],5,10)],
                                (actor,*enemies))
        actor.current_hp,actor.current_mana = 0.5,1
        for unit in enemies:
            unit.current_mana,unit.base_stats.attack,unit.base_stats.attack_range = 0,3,5
        self.use_native_skills_and_reach_the_defense_cell(board,actor)
        self.assertEqual((actor.current_hp,actor.current_mana,len(board.all_units())),(0.5,1,30))
        harden = self.skill(actor,'harden')
        protect = dict(type='chain_react',unit_id=actor.unit_id,action_code='protection')

        def incoming(world, owner, index, *, respond=False):
            unit = world.get_unit(enemies[index].unit_id)
            self.advance(world,unit)
            world.perform_action(self.attack(unit,owner))
            if respond:
                options = world.reaction_snapshot_for(owner)['actions']
                self.assertIn('protection',{item['action_code'] for item in options})
                self.play(world,protect)
                self.assertEqual(owner.total_shields(),1)
            else:
                self.settle(world)
            return owner.current_hp

        def use_only_protection(world):
            owner = world.get_unit(actor.unit_id)
            hp = [incoming(world,owner,index,respond=index==0) for index in range(3)]
            self.assertEqual((hp,owner.current_mana,owner.get_skill('protection').uses_this_battle),
                             ([0.5,0.25,0],0,1))
            self.assertNotIn(actor.unit_id,world.units)
            return dict(hp=hp, actor_defeated=True)

        def use_harden(world, selected, *, automatic):
            owner = world.get_unit(actor.unit_id)
            self.assertEqual(selected.get('skill_code'),'harden')
            self.play(world,selected)
            status = owner.get_status('变硬')
            self.assertEqual((owner.current_mana,owner.stat('defense'),status.duration),(0,5,2))
            hp = [incoming(world,owner,index) for index in range(3)]
            self.assertEqual(hp,[0.375,0.25,0.125])
            self.advance(world,owner)
            self.assertEqual((owner.stat('defense'),status.duration),(5,1))
            owner.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(harden)
            self.assertEqual(owner.current_mana,1)
            self.advance(world,owner)
            self.assertEqual((owner.stat('defense'),owner.has_status('变硬')),(4,False))
            self.play(world,harden)
            self.assertEqual((owner.stat('defense'),owner.current_mana),(5,0))
            return dict(hp=hp, survived_third=True, recast=True)

        self.compare_buff(board,actor,'30单位，0.5血和1魔。一次保护只能挡首轮。变硬对三名敌人的实来袭持续生效。',
                          harden,use_harden,use_only_protection)
