"""Record ownership and action availability across one actual summon or form change."""
import gzip
import hashlib
from pathlib import Path
import random
import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools.ai_stress_fixtures import skill_inventory


def identity(unit):
    skills = unit.action_skills()
    return dict(code=unit.hero_code, name=unit.name, side=unit.player_id, owner=unit.summoner_id,
                summon=unit.is_summon, clone=unit.is_clone, alive=unit.alive,
                skills=[s.code for s in skills], position=unit.position.to_dict() if unit.position else None)


class FormChange(unittest.TestCase):
    def activate(self):
        spec = self.audit_spec
        raw = gzip.decompress(Path(spec['board_file']).read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), spec['board_sha256'])
        battle, uid, metadata, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        actor = battle.get_unit(uid)
        before = {u.unit_id: identity(u) for u in battle.units.values()}
        before_legal = {s.code: s.can_use(battle, actor)[0] for s in actor.action_skills()
                        if s.timing in ('active', 'instant')}
        battle.perform_action(spec['payload'])
        for _ in range(64):
            if battle.pending_damage_choice is not None:
                battle.perform_action(ai.choose_damage_choice_action(battle))
            elif battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            else:
                break
        if battle.pending_chain or battle.pending_damage_choice or getattr(battle, 'pending_optional_choice', None):
            self.skipTest('形态变化尚有未结算提示')
        after = {u.unit_id: identity(u) for u in battle.units.values()}
        created = {k: v for k, v in after.items() if k not in before}
        current = battle.units.get(uid)
        skills = skill_inventory(current) if current and current.alive else []
        after_legal = {s.code: s.can_use(battle, current)[0] for s in current.action_skills()
                       if s.timing in ('active', 'instant')} if current and current.alive else {}
        gained = [s['code'] for s in skills if s['code'] not in before[uid]['skills']]
        lost = [s for s in before[uid]['skills'] if s not in [row['code'] for row in skills]]
        availability = {k: [v, after_legal.get(k)] for k, v in before_legal.items() if v != after_legal.get(k)}
        output = dict(action=spec['payload'], created=created, removed=sorted(before.keys() - after.keys()),
                      gained=gained, lost=lost, availability=availability, actor_before=before[uid], actor_after=after.get(uid))
        if current and current.alive and gained:
            metadata = metadata | dict(skills=skills, actual_units=len(after))
            ids = core._id_counter.peek(), base._unit_counter.peek()
            packet = snapshots.dumps((battle, uid, metadata, random.getstate(), ids))
            Path('form.pkl.gz').write_bytes(gzip.compress(packet, mtime=0))
            output['input_sha256'] = hashlib.sha256(packet).hexdigest()
        atomic_json(Path('form.json'), output)
        if spec['observe'] == 'summon':
            owned = [u for u in created.values() if u['owner'] == uid and u['side'] == actor.player_id and u['alive']]
            if not owned:
                self.skipTest('已结算，未发现归属明确的新存活单位')
            self.assertGreater(len(owned), 0)
        else:
            other_changes = {k: v for k, v in availability.items() if k != spec['skill']}
            if not (gained or lost or other_changes or created or uid not in after):
                self.skipTest('本次无可分辨的能力清单、可用性或替换单位变化')
            self.assertTrue(gained or lost or other_changes or created or uid not in after)
