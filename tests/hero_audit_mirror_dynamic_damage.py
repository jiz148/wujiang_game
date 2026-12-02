"""R165 sees actual conditional damage beyond a skill's ordinary text."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.skill_damage_catalog import skill_declares_damage
from wujiang.tools.ai_stress import atomic_json


class OptionalDamageAuditSkill(core.Skill):
    def __init__(self):
        super().__init__('audit_mirror_optional_damage', '标记', '选择一名敌方单位。', target_mode='enemy')

    def preview(self, battle, actor):
        targets = battle.enemy_units(actor.player_id)
        return dict(cells=[cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                    target_unit_ids=[unit.unit_id for unit in targets], requires_target=True)

    def execute(self, battle, actor, payload):
        if actor.has_status('本轮附加固定失血'):
            battle.get_unit(payload['target_unit_id']).current_hp -= 0.25


class MirrorDynamicDamageAudit(MirrorCommonAudit):
    def copy_eligibility_depends_on_actual_conditional_damage(self):
        def run(has_damage):
            silver, enemy = (create_hero(code, side) for code, side in (('excel_r165', 1), ('bard', 2)))
            battle = self.make_board([(silver, 5, 5), (enemy, 8, 5)], (enemy, silver))
            silver.max_health = silver.current_hp = 5
            native = OptionalDamageAuditSkill().bind(enemy)
            enemy.skills.append(native)
            self.assertFalse(skill_declares_damage(native))
            if has_damage:
                enemy.add_status(core.StatusEffect('本轮附加固定失血'))
            action = dict(type='skill', unit_id=enemy.unit_id, skill_code=native.code, target_unit_id=silver.unit_id)
            battle.perform_action(action)
            options = ({item.action_code for item in battle.pending_chain.options_by_unit.get(silver.unit_id, [])}
                       if battle.pending_chain is not None else set())
            self.assertEqual('mirror_reaction' in options, has_damage)
            if has_damage:
                self.play(battle, dict(type='chain_react', unit_id=silver.unit_id, action_code='mirror_reaction',
                                       copied_payload=dict(target_unit_id=enemy.unit_id)))
            else:
                self.settle(battle)
            self.assertEqual(silver.current_hp, 4.75 if has_damage else 5)
            self.assertEqual(enemy.current_hp, enemy.max_health)
            self.assertEqual(silver.get_skill('mirror_reaction').uses_this_battle, int(has_damage))
            return dict(response_options=sorted(options), hp=silver.current_hp, did_copy=has_damage)

        atomic_json(Path('outcome.json'), dict(without_modifier=run(False), with_modifier=run(True)))
