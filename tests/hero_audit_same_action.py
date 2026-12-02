"""Compare formal settlement, battle RNG, global RNG and identifier allocation on one retained input."""
import gzip
import hashlib
import random
import unittest
from pathlib import Path

from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots


class SameAction(unittest.TestCase):
    def resolve(self):
        spec = self.audit_spec
        raw = gzip.decompress(Path(spec['board_file']).read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), spec['board_sha256'])
        battle, actor_id, _, rng, ids = snapshots.loads(raw)
        self.assertEqual(spec['payload'].get('unit_id', actor_id), actor_id)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        battle.perform_action(spec['payload'])
        for _ in range(96):
            if battle.pending_damage_choice is not None:
                battle.perform_action(ai.choose_damage_choice_action(battle))
            elif battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            elif battle.current_respawn_prompt() or getattr(battle, 'pending_optional_choice', None):
                self.skipTest('需专门处理必选提示')
            else:
                break
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        after = (battle, random.getstate(), core._id_counter.peek(), base._unit_counter.peek())
        encoded_after = snapshots.dumps(after)
        Path('after.pkl.gz').write_bytes(gzip.compress(encoded_after, mtime=0))
        if spec.get('reference_file'):
            reference = snapshots.loads(gzip.decompress(Path(spec['reference_file']).read_bytes()))
            # Both receipts must use the same representation. Newly summoned
            # bodies can have a different __dict__ key order after decoding.
            current = snapshots.loads(encoded_after)
            self.assertEqual(snapshots.state_differences(reference[0], current[0]), [])
            self.assertEqual(reference[1:], current[1:])
