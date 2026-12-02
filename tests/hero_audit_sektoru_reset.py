"""R193's answered ultimate reset for a real push with automatic landing."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ShockwaveLandingWitness(core.Trait):
    def __init__(self):
        super().__init__('记录实际震开方向和来源')
        self.pushes = []

    def on_unit_moved(self, battle, context):
        if context.unit is self.owner and 'knockback' in context.tags:
            source = battle.resolving_action
            self.pushes.append(dict(before=context.start.to_dict(), after=context.end.to_dict(),
                                    source=source.actor_id if source is not None else None,
                                    source_action=source.action_type if source is not None else None,
                                    tags=sorted(context.tags)))


class SektoruResetAudit(MirrorCommonAudit):
    soul = 'gladiator_soul'

    @staticmethod
    def state(owner):
        return dict(position=owner.position.to_dict(), attack=owner.stat('attack'),
                    mana_cap=owner.max_mana(), mana=owner.current_mana,
                    soul_uses=owner.get_skill('gladiator_soul').uses_this_battle)

    def finish_reactions_to_the_formation_prompt(self, board):
        for _ in range(24):
            if board.pending_chain is None or board.pending_damage_choice is not None:
                return
            board.perform_action({'type': 'chain_skip'})
        self.fail('未能正规完成剩余连锁响应。')

    def allied_shockwave_uses_its_automatic_destination_and_currently_resets_soul(self):
        owner, source, enemy, friend, rival = [create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r163', 1), ('bard', 2), ('elite_soldier', 1), ('elite_soldier', 2))]
        board = self.make_board([(owner, 4, 5), (source, 4, 4), (enemy, 7, 4), (friend, 1, 8), (rival, 12, 7)],
                                (owner, enemy))
        observer = ShockwaveLandingWitness().bind(owner)
        owner.traits.append(observer)
        source.current_hp, source.current_mana = 0.5, 1
        enemy.base_stats.attack, enemy.base_stats.attack_range, enemy.current_mana = 10, 3, 0
        soul = owner.get_skill(self.soul)
        cast = self.skill(owner, self.soul)
        first_mana = owner.current_mana
        self.assertIn(source.unit_id, board.build_queued_action(cast).target_unit_ids)
        self.play(board, cast)
        self.assertEqual((soul.uses_this_battle, owner.current_mana), (1, first_mana - soul.mana_cost))
        self.assertEqual(source.get_status('剑斗之魂').duration, 3)
        first = dict(action=cast, before_mana=first_mana, after=self.state(owner), target=source.unit_id)
        self.advance(board, enemy)
        owner.current_mana = 1
        before = self.state(owner)
        self.save_board(board, owner, '真实敌方普攻威胁同侧法玛尔，震开只声明技能，由引擎向外推塞克托鲁。')
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=source.unit_id)
        board.perform_action(incoming)
        chain = board.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual((chain.current_unit_id(), chain.queued_action.target_unit_ids),
                         (source.unit_id, [source.unit_id]))
        self.assertIn('knockback', [action['action_code'] for action in board.reaction_snapshot_for(source)['actions']])
        knockback = dict(type='chain_react', unit_id=source.unit_id, action_code='knockback')
        board.perform_action(knockback)
        self.finish_reactions_to_the_formation_prompt(board)
        offer = board.pending_damage_choice
        initial = dict(first_cast=first, incoming=incoming, reaction=knockback, before=before,
                       observed_initial=self.state(owner), opens_formation=offer is not None)
        atomic_json(Path('outcome.json'), initial)
        self.assertIsNotNone(offer)
        selections = (f'{friend.unit_id}@5,6', f'{rival.unit_id}@3,6')
        prompts = []
        for index, selection in enumerate(selections, start=1):
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['action_name']),
                             ('formation', owner.unit_id, f'剑斗布阵第{index}位'))
            self.assertIn(selection, prompt['options'])
            prompts.append(dict(name=prompt['action_name'], selected=selection))
            board.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=selection))
            self.finish_reactions_to_the_formation_prompt(board)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        after = self.state(owner)
        pushes = list(observer.pushes)
        settled = initial | dict(after=after, auto_push=pushes, formation=prompts,
                                 participants=[unit.position.to_dict() for unit in (friend, rival)],
                                 source_hp=source.current_hp)
        atomic_json(Path('outcome.json'), settled)
        self.assertEqual(pushes, [dict(before=dict(x=4, y=5), after=dict(x=4, y=6), source=source.unit_id,
                                      source_action='reaction_skill', tags=['knockback'])])
        self.assertEqual((friend.position, rival.position), (core.Position(5, 6), core.Position(3, 6)))
        self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.5, 0, 0))
        self.assertEqual(after, dict(position=dict(x=4, y=6), attack=3, mana_cap=6, mana=1, soul_uses=0))
        self.advance(board, owner)
        self.assertTrue(soul.can_use(board, owner)[0])
        for recipient in (friend, rival):
            self.assertIsNone(recipient.get_status('剑斗之魂'))
        stats_before = {r.unit_id: (r.stat('attack'), r.max_mana()) for r in (friend, rival)}
        targets = board.build_queued_action(cast).target_unit_ids
        self.assertTrue({friend.unit_id, rival.unit_id}.issubset(targets))
        repeat_mana = owner.current_mana
        self.play(board, cast)
        self.assertEqual((soul.uses_this_battle, owner.current_mana), (1, repeat_mana - soul.mana_cost))
        stats_after = {}
        for recipient in (friend, rival):
            observed = recipient.stat('attack'), recipient.max_mana(), recipient.get_status('剑斗之魂').duration
            stats_after[recipient.unit_id] = observed
            self.assertEqual(observed, tuple(value + 1 for value in stats_before[recipient.unit_id]) + (3,))
        atomic_json(Path('outcome.json'), settled | dict(recast=dict(action=cast, targets=targets,
                    owner=self.state(owner), stats_before=stats_before, stats_after=stats_after)))

    def normal_walk_and_hostile_exchange_do_not_reset_a_spent_soul(self):
        owner, enemy = create_hero('excel_r193', 1), create_hero('excel_r304', 2)
        board = self.make_board([(owner, 4, 5), (enemy, 4, 3)], (owner, enemy))
        self.play(board, self.skill(owner, self.soul))
        owner.current_mana = 1
        initial = self.state(owner)
        self.assertEqual(initial['soul_uses'], 1)
        walk = dict(type='move', unit_id=owner.unit_id, x=4, y=6)
        board.perform_action(walk)
        self.finish_reactions_to_the_formation_prompt(board)
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual(self.state(owner), initial | dict(position=dict(x=4, y=6)))
        self.advance(board, enemy)
        before_exchange = self.state(owner)
        exchange = self.skill(enemy, 'exchange', target_unit_id=owner.unit_id)
        board.perform_action(exchange)
        self.finish_reactions_to_the_formation_prompt(board)
        self.assertIsNone(board.pending_damage_choice)
        after = self.state(owner)
        atomic_json(Path('outcome.json'), dict(before_walk=initial, walk=walk, before_exchange=before_exchange,
                    hostile_action=exchange, after_exchange=after, enemy_position=enemy.position.to_dict()))
        self.assertEqual((owner.position, enemy.position), (core.Position(4, 3), core.Position(4, 6)))
        self.assertEqual(after, before_exchange | dict(position=dict(x=4, y=3)))
        self.advance(board, owner)
        before_retry = self.state(owner)
        retry = self.skill(owner, self.soul)
        with self.assertRaises(core.ActionError):
            board.perform_action(retry)
        self.assertEqual(self.state(owner), before_retry)
        atomic_json(Path('outcome.json'), dict(before_walk=initial, walk=walk, before_exchange=before_exchange,
                    hostile_action=exchange, after_exchange=after, enemy_position=enemy.position.to_dict(),
                    rejected_recast=retry, before_retry=before_retry, after_retry=self.state(owner)))
