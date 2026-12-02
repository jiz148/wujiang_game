"""R164 ordinary combat view after real clone placement."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer
from wujiang.tools.ai_stress import atomic_json


class BlackGodViewAudit(GreatGodChoices):
    def cloned_bodies_match_the_source_in_enemy_display(self):
        actor = create_hero('excel_r164', 1)
        enemy = create_hero('bard', 2)
        battle = core.Battle(width=12, height=10)
        battle.add_unit(actor, core.Position(4, 5))
        battle.add_unit(enemy, core.Position(9, 5))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        skill = actor.get_skill('black_god_split')
        cells = [cell.to_dict() for cell in skill.legal_destinations(battle, actor)[:6]]
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=skill.code, cells=cells))
        self.settle(battle)
        clones = [unit for unit in battle.player_units(actor.player_id)
                  if getattr(unit, 'black_god_source_id', None) == actor.unit_id]
        self.assertEqual(len(clones), 6)
        actor.current_mana = 1.5
        self.assertNotEqual(clones[0].current_mana, actor.current_mana)

        owner_view = {unit['id']: unit for unit in battle_state_for_viewer(battle, actor.player_id)['units']}
        enemy_view = {unit['id']: unit for unit in battle_state_for_viewer(battle, enemy.player_id)['units']}
        visible = ('name', 'hero_code', 'hp', 'mana', 'stats', 'skills', 'traits', 'cannot_attack', 'is_clone')
        source = enemy_view[actor.unit_id]
        self.assertFalse(owner_view[actor.unit_id]['is_clone'])
        for clone in clones:
            private = owner_view[clone.unit_id]
            self.assertEqual((private['name'], private['is_clone']), (f'{actor.name}（分身）', True))
            self.assertEqual(private['mana'], clone.current_mana)
            display = enemy_view[clone.unit_id]
            self.assertEqual({key: display[key] for key in visible}, {key: source[key] for key in visible})
            self.assertEqual(display['position'], clone.position.to_dict())
        atomic_json(Path('outcome.json'), dict(display_fields=visible, enemy_mana=source['mana'],
                    actual_clone_mana=clones[0].current_mana, clone_count=len(clones)))
