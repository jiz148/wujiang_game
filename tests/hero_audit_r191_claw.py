"""R191 formal Claw declarations, original victims and jointly legal placement."""
from pathlib import Path
from random import Random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.gladiator_core import gladiator_swap_destinations
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ClawEvasionWitness(core.Trait):
    def __init__(self, evader, *, entrant=None, destination=None, seal=()):
        super().__init__('力爪连锁中的合法位置变化对照')
        self.evader_id = evader.unit_id
        self.entrant_id = entrant.unit_id if entrant is not None else None
        self.destination = destination
        self.seal = seal

    def on_unit_moved(self, battle, context):
        reaction = battle.resolving_action
        if (context.unit.unit_id != self.evader_id or 'evasion' not in context.tags or reaction is None
                or reaction.payload.get('source_payload', {}).get('skill_code') != 'gladiator_claw'):
            return
        if self.entrant_id is not None:
            entrant = battle.get_unit(self.entrant_id)
            battle.move_unit(entrant, self.destination, via_skill=True, forced=True,
                             triggered_by_reaction=True, straight_only=True, exact_distance=1)
        if self.seal:
            battle.blocked_cells.update((cell.x,cell.y) for cell in self.seal)


class R191ClawAudit(MirrorCommonAudit):
    claw = 'gladiator_claw'

    def rule_board(self, pieces, order):
        battle = core.Battle(width=12,height=10)
        battle.chess_rng = Random(self.audit_spec['seed'])
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        for unit,x,y in pieces:
            battle.add_unit(unit,core.Position(x,y))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        return battle

    def cast(self, owner, ally, cells):
        return self.skill(owner,self.claw,choice_code=f'swap:{ally.unit_id}',
                          cells=[core.Position(x,y).to_dict() for x,y in cells])

    @staticmethod
    def evade(unit,x,y):
        return dict(type='chain_react',unit_id=unit.unit_id,action_code='evasion',x=x,y=y)

    def two_cells_pierce_both_recipients_before_a_jointly_legal_large_ally_fallback(self):
        owner,big,first,second,outside = (create_hero(code,side) for code,side in (
            ('excel_r191',1),('excel_r190',1),('bard',2),('bard',2),('bard',2)))
        board = self.rule_board([(owner,2,4),(big,7,4),(first,3,4),(second,4,4),(outside,5,4)],
                                (owner,first,second,outside,big))
        owner.current_mana = 0
        for victim in (first,second,outside):
            victim.max_health,victim.current_hp,victim.base_stats.defense,victim.current_mana = 2,2,3,0
        first.shields = 1
        actor_old, ally_old = owner.position,big.position
        live = self.cast(owner,big,[(3,4),(4,4)])
        self.assertEqual((big.footprint_width,big.footprint_height),(2,2))
        self.assertFalse(board.can_place_unit(big,actor_old,ignore=big,mover=big))
        for invalid in ([(3,4)], [(3,4),(4,5)], [(3,4),(4,4),(5,4)]):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.cast(owner,big,invalid))
        self.assertEqual((owner.current_mana,owner.get_skill(self.claw).uses_this_turn),(0,0))
        queued = board.build_queued_action(live)
        self.assertTrue(queued.payload['ignore_shield'])
        self.assertEqual(queued.target_cells,[core.Position(3,4),core.Position(4,4)])
        self.assertCountEqual(queued.target_unit_ids,[first.unit_id,second.unit_id])
        self.play(board,live)
        observed = dict(action=live,hp=[unit.current_hp for unit in (first,second,outside)],
                        shield=first.total_shields(), actor=owner.position.to_dict(), ally=big.position.to_dict())
        atomic_json(Path('outcome.json'),observed)
        self.assertEqual((observed['hp'],observed['shield']),([1,1,2],0))
        self.assertEqual((owner.position,big.position),(ally_old,core.Position(1,3)))
        self.assertTrue(board.can_place_unit(big,big.position,ignore=big,mover=big))
        self.assertFalse(set(board.unit_cells(owner)) & set(board.unit_cells(big)))
        self.assertEqual((owner.current_mana,owner.stat('attack'),owner.get_skill(self.claw).uses_this_turn),(0,4,1))
        fresh = self.cast(owner,big,[(8,4),(9,4)])
        with self.assertRaises(core.ActionError):
            board.perform_action(fresh)
        self.advance(board,owner)
        self.assertEqual(owner.get_skill(self.claw).uses_this_turn,0)
        self.assertTrue(owner.get_skill(self.claw).can_use(board,owner,fresh)[0])

    def clipped_claw_spends_once_but_never_swaps_on_magic_immunity_or_shield_break_only(self):
        results = {}
        for guard in ('magic','dodge'):
            owner,ally,enemy = (create_hero(code,side) for code,side in (
                ('excel_r191',1),('bard',1),('bard',2)))
            board = self.rule_board([(owner,10,4),(ally,6,8),(enemy,11,4)],(owner,enemy,ally))
            enemy.max_health = enemy.current_hp = 2
            owner.current_mana,enemy.current_mana,enemy.shields = 0,0,1
            enemy.magic_immunity = guard == 'magic'
            enemy.dodge_charges = int(guard == 'dodge')
            live = self.cast(owner,ally,[(11,4)])
            queued = board.build_queued_action(live)
            self.assertEqual(queued.target_cells,[core.Position(11,4)])
            self.assertTrue(queued.payload['ignore_shield'])
            self.play(board,live)
            results[guard] = dict(action=live,hp=enemy.current_hp,shield=enemy.total_shields(),
                                  dodges=enemy.dodge_charges, actor=owner.position.to_dict(),ally=ally.position.to_dict())
            atomic_json(Path('outcome.json'),results)
            self.assertEqual((enemy.current_hp,enemy.total_shields(),enemy.dodge_charges),(2,int(guard=='magic'),0))
            self.assertEqual((owner.position,ally.position),(core.Position(10,4),core.Position(6,8)))
            self.assertEqual((owner.current_mana,owner.get_skill(self.claw).uses_this_turn),(0,1))
            self.assertTrue(any('未造成实际伤害，没有交换位置' in line for line in board.logs))

    def original_evader_leaves_and_late_entrant_cannot_supply_the_claw_hit_or_swap(self):
        owner,ally,evader,entrant = (create_hero(code,side) for code,side in (
            ('excel_r191',1),('bard',1),('excel_r164',2),('bard',2)))
        board = self.rule_board([(owner,4,5),(ally,3,8),(evader,5,5),(entrant,6,6)],(owner,evader,entrant,ally))
        moved = core.Position(6,5)
        evader.traits.append(ClawEvasionWitness(evader,entrant=entrant,destination=moved).bind(evader))
        owner.current_mana,evader.current_mana,entrant.shields = 0,0.5,1
        evader.max_health = evader.current_hp = entrant.max_health = entrant.current_hp = 2
        action = self.cast(owner,ally,[(5,5),(6,5)])
        board.perform_action(action)
        chain = board.pending_chain
        self.assertEqual(chain.current_unit_id(),evader.unit_id)
        self.assertEqual(chain.queued_action.target_unit_ids,[evader.unit_id])
        self.assertIn('evasion',{entry['action_code'] for entry in board.reaction_snapshot_for(evader)['actions']})
        response = self.evade(evader,5,4)
        self.play(board,response)
        observed = dict(action=action,reaction=response,evader=evader.position.to_dict(),late=entrant.position.to_dict(),
                        hp=[evader.current_hp,entrant.current_hp],late_shield=entrant.total_shields(),
                        owner=owner.position.to_dict(),support=ally.position.to_dict())
        atomic_json(Path('outcome.json'),observed)
        self.assertEqual((evader.position,evader.current_mana,entrant.position),(core.Position(5,4),0,moved))
        self.assertEqual((observed['hp'],observed['late_shield']),([2,2],1))
        self.assertEqual((owner.position,ally.position),(core.Position(4,5),core.Position(3,8)))
        self.assertEqual((owner.current_mana,owner.get_skill(self.claw).uses_this_turn),(0,1))

    def legal_swap_loses_its_last_joint_landing_during_a_real_chain_without_undoing_damage(self):
        owner,large,evader,hit = (create_hero(code,side) for code,side in (
            ('excel_r191',1),('excel_r190',1),('excel_r164',2),('bard',2)))
        board = self.rule_board([(owner,4,5),(large,9,7),(evader,5,5),(hit,6,5)],(owner,evader,hit,large))
        owner.current_mana,evader.current_mana,hit.current_mana = 0,0.5,0
        evader.max_health = evader.current_hp = hit.max_health = hit.current_hp = 2
        hit.base_stats.defense,hit.shields = 3,1
        exit_cell = core.Position(5,4)
        vacated = evader.position
        live = self.cast(owner,large,[(5,5),(6,5)])
        extra_row = (core.Position(9,9),core.Position(10,9))
        doors = (exit_cell,*extra_row)
        allowed = {*doors,*[cell for unit in (owner,large,evader,hit) for cell in board.unit_cells(unit)]}
        board.blocked_cells.update((x,y) for x in range(board.width) for y in range(board.height)
                                   if core.Position(x,y) not in allowed or core.Position(x,y) in doors)
        self.assertIsNone(gladiator_swap_destinations(board,owner,large))
        with self.assertRaises(core.ActionError):
            board.perform_action(live)
        self.assertEqual((owner.current_mana,owner.get_skill(self.claw).uses_this_turn),(0,0))
        board.blocked_cells.difference_update((cell.x,cell.y) for cell in doors)
        self.assertEqual(gladiator_swap_destinations(board,owner,large),(large.position,core.Position(9,8)))
        evader.traits.append(ClawEvasionWitness(evader,seal=(vacated,*extra_row)).bind(evader))
        board.perform_action(live)
        chain = board.pending_chain
        self.assertEqual(chain.current_unit_id(),evader.unit_id)
        self.assertCountEqual(chain.queued_action.target_unit_ids,[evader.unit_id,hit.unit_id])
        response = self.evade(evader,exit_cell.x,exit_cell.y)
        self.play(board,response)
        outcome = dict(action=live,reaction=response,sealed=vacated.to_dict(),hp=[evader.current_hp,hit.current_hp],
                       shield=hit.total_shields(),owner=owner.position.to_dict(),support=large.position.to_dict())
        atomic_json(Path('outcome.json'),outcome)
        self.assertEqual((evader.position,evader.current_mana),(exit_cell,0))
        self.assertTrue({(cell.x,cell.y) for cell in (vacated,*extra_row)} <= board.blocked_cells)
        self.assertIsNone(gladiator_swap_destinations(board,owner,large))
        self.assertEqual((owner.position,large.position),(core.Position(4,5),core.Position(9,7)))
        self.assertEqual((outcome['hp'],outcome['shield']),([2,1],0))
        self.assertEqual((owner.current_mana,owner.get_skill(self.claw).uses_this_turn),(0,1))
        self.assertTrue(any('交换没有合法落点' in line for line in board.logs))
