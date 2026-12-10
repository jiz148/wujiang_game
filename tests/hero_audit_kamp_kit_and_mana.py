"""R207 public registration and actual 30-unit natural-mana handoff."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_kamp_choices import KampChoices
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class KampKitAndMana(KampChoices):
    def native_registered_kamp_class_attributes_skills_and_traits(self):
        kamp = create_hero('excel_r207', 1)
        self.assertEqual((kamp.level, kamp.role, kamp.attribute, kamp.race), (8, '法师', '雷', '兽人'))
        stats = ('attack', 'defense', 'speed', 'attack_range', 'mana')
        self.assertEqual(tuple(kamp.stat(name) for name in stats), (4, 3, 4, 4, 5))
        self.assertEqual(set(kamp.skill_map()), {
            'light_wall', 'chain_pull', 'evasion', 'fly_leap', 'pierce',
            'kamp_lightning_blast', 'kamp_thunder_seal', 'kamp_chain_lightning',
        })
        self.assertEqual({type(trait).__name__ for trait in kamp.traits}, {
            'NaturalManaRecoveryTrait', 'KampMeleeDouble', 'KampAftershock',
        })

    def natural_mana_changes_only_on_the_actual_own_turn_and_respects_the_current_cap(self):
        kamp, first, second = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(kamp, 4, 5), (first, 7, 5), (second, 11, 7)], (first, second, kamp))
        slots = len(board.all_units())
        kamp.current_mana = 2
        end = {'type': 'end_turn'}
        self.play(board, end)
        self.assertIs(board.current_turn_unit(), second)
        self.assertEqual(kamp.current_mana, 2)
        wall, cpu = perf_counter(), process_time()
        self.play(board, end)
        elapsed = [(perf_counter()-wall)*1000, (process_time()-cpu)*1000]
        self.assertIs(board.current_turn_unit(), kamp)
        self.assertEqual(kamp.current_mana, 3)
        self.advance(board, first)
        limit = kamp.max_mana()
        kamp.current_mana = limit-0.25
        self.play(board, end)
        self.assertIs(board.current_turn_unit(), second)
        self.assertEqual(kamp.current_mana, limit-0.25)
        self.play(board, end)
        self.assertIs(board.current_turn_unit(), kamp)
        self.assertEqual(kamp.current_mana, limit)
        self.evidence(units=slots, full_increment=1, capped_increment=0.25, other_turn_increment=0)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=slots, seed=self.audit_spec['seed'],
            choice=end, samples_wall_cpu_ms=[elapsed], verified_components=['NaturalManaRecoveryTrait'],
            selection='真实交接到坎普本人轮，当前魔由2增至3；另一本人轮从差0.25补至上限',
        ))
