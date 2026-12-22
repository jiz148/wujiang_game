"""Inspect real standard reaction candidates on the saved mirror-choice board."""

import gzip
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MirrorScoreAudit(GreatGodChoices):
    def saved_board(self):
        root = Path(__file__).resolve().parents[1]
        directory = root / 'reports/hero-rule-audit/current' / self.audit_spec['saved_evidence']
        board_file = directory / 'opportunity.pkl.gz'
        packet = json.loads((directory / 'audit.json').read_text(encoding='utf-8'))
        bundle = board_file.read_bytes()
        self.assertEqual(hashlib.sha256(bundle).hexdigest(), packet['artifacts'][board_file.name])
        return CatChoiceAudit.restore(gzip.decompress(bundle))

    def saved_reaction_candidates_and_child_window(self):
        battle = self.saved_board()
        original = battle.pending_chain.queued_action
        mage = battle.get_unit(battle.pending_chain.current_unit_id())
        options = battle.reaction_snapshot_for(mage)['actions']
        with ai.ai_enemy_view(battle, mage.player_id):
            profile = ai.difficulty_profile('standard')
            wrapper = mage.get_skill('mirror_reaction')
            found = []
            for option in options:
                for candidate in ai.build_reaction_candidates(battle, mage, original, option, profile):
                    entry = dict(score=candidate.score, action=candidate.payload)
                    if candidate.payload.get('action_code') == 'mirror_reaction':
                        source, copied, declared = wrapper.declared_copy(battle, mage, original, candidate.payload)
                        with wrapper.copying(mage, copied, for_declaration=True):
                            child = battle.create_reaction_window(declared)
                        entry['mirror_targets'] = declared.target_unit_ids
                        entry['source'] = source.unit_id
                        entry['child_options'] = {key: [opt.action_code for opt in values]
                                                  for key, values in child.options_by_unit.items()} if child else {}
                    found.append(entry)
        atomic_json(Path('outcome.json'), dict(candidates=sorted(found, key=lambda x: -x['score'])))
        self.assertTrue(found)

    def same_board_only_rewards_a_copy_that_denies_the_incoming_action(self):
        def choose(battle):
            mage = battle.get_unit(battle.pending_chain.current_unit_id())
            return ai.choose_chain_reaction(battle, mage, battle.reaction_snapshot_for(mage)['actions'], 'standard')

        baseline = self.saved_board()
        mirror = baseline.get_unit(baseline.pending_chain.current_unit_id()).get_skill('mirror_reaction')
        with patch.object(type(mirror), '_copy_interrupts_source', return_value=0.0):
            before = choose(baseline)
        current = self.saved_board()
        after = choose(current)
        atomic_json(Path('outcome.json'), dict(without_interruption_credit=before, standard_choice=after))
        self.assertEqual(before['action_code'], 'light_wall')
        self.assertEqual(after['action_code'], 'mirror_reaction')

    def enemy_speed_two_protection_cannot_answer_mirror(self):
        from dataclasses import replace

        counter = self.saved_board()
        mage_id = counter.pending_chain.current_unit_id()
        caster_id = counter.pending_chain.queued_action.actor_id
        mage = counter.get_unit(mage_id)
        caster = counter.get_unit(caster_id)
        mirror = dict(type='chain_react', unit_id=mage_id, action_code='mirror_reaction',
                      copied_payload={'cells': [dict(x=x, y=5) for x in range(6, 16)]})
        wrapper = mage.get_skill('mirror_reaction')
        _, _, declared = wrapper.declared_copy(counter, mage, counter.pending_chain.queued_action, mirror)
        protection = caster.get_skill('protection')
        self.assertEqual((declared.speed, protection.reaction_chain_speed), (2, 2))
        self.assertIn(caster_id, declared.target_unit_ids)
        self.assertTrue(protection.can_react_to(counter, caster, replace(declared, speed=1))[0])
        self.assertFalse(protection.can_react_to(counter, caster, declared)[0])
        counter.perform_action(mirror)
        while counter.pending_chain and counter.pending_chain.queued_action.actor_id == caster_id:
            counter.perform_action({'type': 'chain_skip'})
        self.assertIsNone(counter.pending_chain)
        self.settle(counter)
        self.assertNotIn(caster_id, counter.units)
        self.assertIn(mage_id, counter.units)
        self.assertEqual((mage.current_hp, mage.current_mana), (0.25, 1))

        battle = self.saved_board()
        mage = battle.get_unit(battle.pending_chain.current_unit_id())
        options = battle.reaction_snapshot_for(mage)['actions']
        chosen = ai.choose_chain_reaction(battle, mage, options, 'standard')
        self.assertEqual(chosen.get('action_code'), 'mirror_reaction')
        battle.perform_action(chosen)
        self.settle(battle)
        self.assertNotIn(caster_id, battle.units)
        self.assertIn(mage_id, battle.units)
        self.assertEqual((mage.current_hp, mage.current_mana), (0.25, 1))
        atomic_json(Path('outcome.json'), dict(choice=chosen, mage_hp=mage.current_hp, mage_mana=mage.current_mana,
                    manual_mirror=mirror, copy_speed=declared.speed, protection_speed=protection.reaction_chain_speed,
                    caster_destroyed_after_manual=caster_id not in counter.units,
                    caster_destroyed_after_ai=caster_id not in battle.units,
                    mage_destroyed_after_manual=mage_id not in counter.units))
