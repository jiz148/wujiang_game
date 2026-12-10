"""R222 distinguishes an actual temporary death form from the permanent repair race."""
from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class RepairPermanentRace(Factory):
    def temporary_werewolf_does_not_replace_permanent_death_race(self):
        replays = {}
        for branch, permanent in (("temporarily_changed_mecha", "机甲"), ("temporarily_changed_human", "人类")):
            battle = core.Battle(width=12, height=10)
            penitent, doctor, waiting, striker, factory = (
                create_hero(code, side) for code, side in (
                    ("excel_r380", 1), ("excel_r378", 1), ("bard", 1),
                    ("elite_soldier", 2), ("excel_r222", 2))
            )
            for unit, cell in ((penitent, (2, 3)), (doctor, (3, 3)), (waiting, (2, 6)),
                               (striker, (3, 4)), (factory, (5, 3))):
                battle.add_unit(unit, core.Position(*cell))
            battle.configure_turn_order([unit.unit_id for unit in (penitent, waiting, striker, factory, doctor)])
            # Seed the real public die, once before each controlled turn phase.
            random.seed(0)
            battle.start_battle()
            self.assertIs(battle.current_turn_unit(), penitent)
            self.assertEqual(doctor.race, "人类")
            self.assertIsNone(doctor.get_status("心月兽人形态"))
            moon = dict(type="skill", unit_id=penitent.unit_id, skill_code="moon_dark_side",
                        target_unit_id=doctor.unit_id, option_code=permanent)
            if permanent == "机甲":
                battle.perform_action(moon)
                self.settle(battle)
                self.assertEqual(penitent.get_skill("moon_dark_side").uses_this_battle, 1)
            self.assertEqual(doctor.race, permanent)

            random.seed(0)
            battle.perform_action({"type": "end_turn", "unit_id": penitent.unit_id})
            self.settle(battle)
            self.assertIs(battle.current_turn_unit(), waiting)
            self.assertIsNone(doctor.get_status("心月兽人形态"))
            random.seed(2)
            battle.perform_action({"type": "end_turn", "unit_id": waiting.unit_id})
            self.settle(battle)
            self.assertIs(battle.current_turn_unit(), striker)
            form = doctor.get_status("心月兽人形态")
            self.assertIsNotNone(form)
            self.assertEqual((doctor.race, form.previous_race), ("兽人", permanent))
            dice = [line for line in battle.logs if doctor.name in line and "点变身骰" in line]
            self.assertEqual(len(dice), 3)
            self.assertTrue(all("掷出 4 点" in line for line in dice[:2]))
            self.assertIn("掷出 1 点", dice[2])

            striker.base_stats.attack = 15
            doctor.current_hp = 0.5
            attack = dict(type="attack", unit_id=striker.unit_id, target_unit_id=doctor.unit_id)
            battle.perform_action(attack)
            self.settle(battle)
            self.assertFalse(doctor.alive)
            self.assertEqual(doctor.current_hp, 0)
            self.assertIn(doctor, battle.destroyed_units)
            self.assertEqual((doctor.race, doctor.get_status("心月兽人形态").previous_race), ("兽人", permanent))

            battle.perform_action({"type": "end_turn", "unit_id": striker.unit_id})
            self.settle(battle)
            self.assertIs(battle.current_turn_unit(), factory)
            repair = factory.get_skill("electronic_repair")
            self.assertEqual((doctor.race, doctor.get_status("心月兽人形态").previous_race), ("兽人", permanent))
            listed = doctor in repair.destroyed_candidates(battle)
            destination = core.Position(4, 3)
            declaration = dict(type="skill", unit_id=factory.unit_id, skill_code=repair.code,
                               revive_unit_id=doctor.unit_id, **destination.to_dict())
            rejection = None
            try:
                battle.perform_action(declaration)
                self.settle(battle)
            except core.ActionError as exc:
                rejection = str(exc)
            replays[branch] = dict(
                permanent=permanent, visible_race_at_death="兽人", dice=dice,
                moon=moon if permanent == "机甲" else None, actual_attack=attack,
                death_in_destroyed_list=True, listed=listed, declaration=declaration,
                rejection=rejection, alive=doctor.alive, same_unit=battle.units.get(doctor.unit_id) is doctor,
                race_after=doctor.race, form_after=doctor.get_status("心月兽人形态") is not None,
                hp_after=doctor.current_hp, max_hp=doctor.max_health,
                mana_after=doctor.current_mana, max_mana=doctor.max_mana(),
                uses=repair.uses_this_turn, winner=battle.winner,
            )

        atomic_json(Path("outcome.json"), dict(answer="SEM-R222-01", replays=replays))
        mech, human = (replays[key] for key in ("temporarily_changed_mecha", "temporarily_changed_human"))
        self.assertTrue(mech["listed"])
        self.assertIsNone(mech["rejection"])
        self.assertTrue(mech["alive"] and mech["same_unit"])
        self.assertEqual((mech["race_after"], mech["form_after"], mech["uses"]), ("机甲", False, 1))
        self.assertEqual((mech["hp_after"], mech["mana_after"]), (mech["max_hp"], mech["max_mana"]))
        self.assertFalse(human["listed"] or human["alive"] or human["same_unit"])
        self.assertIsNotNone(human["rejection"])
        self.assertEqual((human["race_after"], human["form_after"], human["uses"]), ("兽人", True, 0))
