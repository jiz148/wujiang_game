"""R164 clone stat inheritance and a shared synergy granted on placement."""

from pathlib import Path
from types import SimpleNamespace

from hero_audit_black_god_refund import BlackGodRefundAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import SynergyField, synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyStatus
from wujiang.tools.ai_stress import atomic_json


class BlackGodBondAudit(BlackGodRefundAudit):
    def shared_archer_range_is_added_once_before_clone_drains_at_five(self):
        actor = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        archers = [create_hero(code, 1) for code in ('excel_r107', 'excel_r141', 'elite_soldier')]
        battle = self.make_board([(actor, 4, 5), (enemy, 11, 5),
                                  *((unit, 2 * index + 2, 9) for index, unit in enumerate(archers))],
                                 (actor, enemy))
        formation = [actor, *archers]
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in formation}
        counts = synergy_counts([SimpleNamespace(code=unit.hero_code) for unit in formation], catalog)
        archery = next(entry for entry in counts if entry['category'] == 'role' and entry['name'] == '弓箭')
        self.assertEqual((archery['count'], archery['tier'], actor.targeting_range()), (3, 1, 4))
        field = SynergyField({actor.player_id: [archery]})
        battle.add_field_effect(field)
        field.apply_initial(battle)
        self.assertEqual(actor.targeting_range(), 5)

        clones = self.summon(battle, actor, [(6, 5), (5, 4), (5, 6), (3, 4), (3, 6), (4, 7)])
        self.assertEqual(len(clones), 6)
        for clone in clones.values():
            self.assertEqual((clone.base_stats.attack_range, clone.targeting_range()), (4, 5))
            grants = [status for status in clone.statuses if isinstance(status, SynergyStatus)
                      and (status.sponsor_side, status.category, status.key) == (actor.player_id, 'role', '弓箭')]
            self.assertEqual(len(grants), 1)
        self.advance(battle, actor)
        front = clones[6, 5]
        before, enemy_before = front.current_mana, enemy.current_mana
        self.assertEqual(battle.distance_between_units(front, enemy), 5)
        battle.perform_action(dict(type='skill', unit_id=front.unit_id, skill_code='drain_mana',
                                   target_unit_id=enemy.unit_id))
        self.settle(battle)
        self.assertEqual((front.current_mana, enemy.current_mana), (before + 1, enemy_before - 1))
        atomic_json(Path('outcome.json'), dict(source_range=actor.targeting_range(), base_range=4,
                    effective_ranges=[clone.targeting_range() for clone in clones.values()], distance=5,
                    target_mana_before=enemy_before, target_mana_after=enemy.current_mana))
