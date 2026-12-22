"""Run the browser's event advice against successive player-visible snapshots."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def duel(first, second):
    battle = Battle(width=10, height=10)
    actor = create_hero(first, 1)
    target = create_hero(second, 2)
    actor.owner_seat_id, target.owner_seat_id = 3, 4
    battle.add_unit(actor, Position(3, 3))
    battle.add_unit(target, Position(4, 3))
    battle.configure_turn_order([actor.unit_id, target.unit_id])
    battle.start_battle()
    return battle, actor, target


def snapshot(battle, team=1):
    view = battle_state_for_viewer(battle, team, team + 2)
    # The browser gets an independent copy, even for rolling log arrays.
    return json.loads(json.dumps(view))


def resolve(battle):
    while battle.pending_chain:
        battle.perform_action({"type": "chain_skip"})


@unittest.skipUnless(shutil.which("node"), "Node.js required for tactical advice")
class AdviceEventTests(unittest.TestCase):
    def check(self, data, body):
        script = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { eventAdvice } from './static/tactical/advice/events.js';
const data = JSON.parse(readFileSync(0,'utf8'));
const initial = JSON.stringify(data);
const advice = (before, after, team=1) => eventAdvice(before, after, team, team+2);
""" + body + """
assert.equal(JSON.stringify(data), initial, 'advice must not change a snapshot');
"""
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                                input=json.dumps(data), capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_full_evasion_needs_a_new_receipt_even_if_both_counters_are_zero(self):
        battle, blind, dark = duel("excel_r120", "dark_human")
        for n in range(120):
            battle.log(f"旧记录 {n}")
        opening = snapshot(battle)
        battle.perform_action({"type": "attack", "unit_id": blind.unit_id})
        prompt = snapshot(battle)
        battle.perform_action({"type": "chain_react", "unit_id": dark.unit_id,
                               "action_code": "evasion", "x": 5, "y": 3})
        resolve(battle)
        resolved = snapshot(battle)
        battle.log("下一条无关记录")
        self.check([opening, prompt, resolved, snapshot(battle)], """
const [opening, prompt, resolved, later] = data;
const [blind, dark] = resolved.units;
assert.equal(advice(null, resolved), null);
assert.equal(advice(opening, prompt), null);
const reset = advice(opening, resolved);
assert.match(reset.text, /回避.*攻击次数已重置/);
assert.equal(reset.tone, 'attack');
assert.equal(reset.speakerId, blind.id);
assert.deepEqual(reset.cells, [blind.position]);
const warning = advice(prompt, resolved, 2);
assert.equal(warning.tone, 'danger');
assert.equal(warning.speakerId, dark.id);
assert.match(warning.text, /盲人剑士/);
assert.equal(advice(resolved, later), null);
assert.equal(advice(prompt, {...resolved,logs:prompt.logs}), null);
assert.equal(advice(prompt, {...resolved,logs:[resolved.logs.at(-1)]}), null);
assert.equal(advice(prompt, {...resolved,units:[blind,dark,{...blind,id:'other'}]}), null);
assert.equal(advice({...prompt,units:[...prompt.units,{...blind,id:'other'}]}, resolved), null);
for (const change of [{statuses:[{name:'隐身'}]}, {occupied_cells:[]}, {destroyed:true}]) {
  assert.equal(advice(prompt, {...resolved,units:[{...blind,...change},dark]}, 2), null);
}
const revealed = {...blind,statuses:[{name:'隐身'}],stealth_revealed:true};
assert.equal(advice(prompt, {...resolved,units:[revealed,dark]}, 2).speakerId, dark.id);
""")

    def test_point_threshold_during_chain_then_no_repeat_on_hit_or_additional_points(self):
        battle, actor, rock = duel("dark_human", "excel_r045")
        before = snapshot(battle, 2)
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id, "target_unit_id": rock.unit_id})
        self.assertIsNotNone(battle.pending_chain)
        prompt = snapshot(battle, 2)
        resolve(battle)
        after = snapshot(battle, 2)
        rock.gain_mana_points(2)
        self.check([before, prompt, after, snapshot(battle, 2)], """
const [before, prompt, after, more] = data;
const [enemy, rock] = prompt.units;
const tip = advice(before, prompt, 2);
assert.equal(tip.speakerId, rock.id);
assert.match(tip.text, /巨大化.*2点/);
assert.deepEqual(tip.cells, [rock.position]);
assert.equal(advice(prompt, after, 2), null);
assert.equal(advice(after, more, 2), null);
assert.equal(advice({...before,units:[enemy]}, prompt, 2), null);
assert.equal(eventAdvice(before, prompt, 2, 3), null);
assert.equal(eventAdvice(before, prompt, null, null), null);
assert.equal(advice(before, {...prompt,winner:1}, 2), null);
for (const change of [{alive:false},{is_summon:true},{is_clone:true},{banished:true},{position:null}]) {
  assert.equal(advice(before, {...prompt,units:[enemy,{...rock,...change}]}, 2), null);
}
""")

    def test_successful_copies_have_different_mana_rules_and_mark_the_new_body_only(self):
        for code, skill, hint in [("excel_r294", "mipa_clone", "共魔"),
                                  ("excel_r083", "dragon_rider_split", "各用各的魔"),
                                  ("excel_r230", "seahorse_copy", "共用魔")]:
            with self.subTest(code=code):
                battle, actor, _ = duel(code, "dark_human")
                before = snapshot(battle)
                cells = [{"x": 3, "y": 4}]
                if code == "excel_r230":
                    cells.append({"x": 2, "y": 3})
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill, "cells": cells})
                resolve(battle)
                self.check([before, snapshot(battle), cells, hint], """
const [before, after, cells, hint] = data;
const [hero, enemy, copy] = after.units;
const tip = advice(before, after);
assert.equal(tip.speakerId, hero.id);
assert.match(tip.text, /复制成功/);
assert.ok(tip.text.includes(hint), tip.text);
assert.deepEqual(tip.cells, cells);
assert.equal(advice(after, after), null);
assert.equal(advice(before, {...after, units:[hero,enemy]}), null);
assert.equal(advice(before, {...after, units:[hero,enemy,{...copy,is_clone:true}]}), null);
assert.equal(advice(before, {...after, logs:[...before.logs,'复制落点被占用。']}), null);
""")

    def test_heaven_eye_waits_for_choice_and_weapon_copy_uses_visible_status(self):
        for code, enemy, skill, expected in [
            ("excel_r209", "excel_r338", "kotaro_heaven_eye", "目标的特性4"),
            ("excel_r029", "dark_human", "weapon_copy", "和普攻特性"),
        ]:
            with self.subTest(code=code):
                battle, actor, target = duel(code, enemy)
                before = snapshot(battle)
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill, "target_unit_id": target.unit_id})
                if battle.pending_damage_choice:
                    prompt = snapshot(battle)
                    self.check([before, prompt], "assert.equal(advice(...data), null);")
                    battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                                           "target_unit_id": "1"})
                    before = prompt
                resolve(battle)
                self.check([before, snapshot(battle), expected], """
const [before, after, expected] = data;
const [actor, enemy] = after.units;
const tip = advice(before, after);
assert.ok(tip.text.includes(expected), tip.text);
assert.doesNotMatch(tip.text, /邪神再生|攻击 3 次/);
const legacy = {...actor.statuses.at(-1), trait_number:undefined, trait_label:undefined};
const legacyTip = advice(before, {...after,units:[{...actor,statuses:[legacy]},enemy]});
assert.doesNotMatch(legacyTip.text, /邪神再生|攻击 3 次|undefined/);
assert.equal(tip.speakerId, actor.id);
assert.deepEqual(tip.cells, [actor.position]);
assert.equal(advice(before, after, 2).speakerId, enemy.id);
assert.equal(advice(after, after), null);
assert.equal(advice(before, {...after,units:[{...actor,statuses:[]},enemy]}), null);
""")

    def test_skill_transfer_requires_a_success_log_and_the_skill_on_the_new_holder(self):
        for code, enemy, skill, learned, hint in [
            ("excel_r086", "excel_r031", "prophetic_dream", "shensu", "归还"),
            ("excel_r041", "excel_r249", "curse_iron", "ancient_repair", "破魔"),
        ]:
            with self.subTest(code=code):
                battle, actor, target = duel(code, enemy)
                original = target.get_skill(learned)
                payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": skill,
                           "target_unit_id": target.unit_id}
                if skill == "prophetic_dream":
                    battle.successful_active_skill_history.append((target.unit_id, learned))
                    payload["option_code"] = actor.get_skill(skill).option_code(original)
                else:
                    battle.prepay_skill_resources(original, target, {})
                before = snapshot(battle)
                battle.perform_action(payload)
                resolve(battle)
                self.check([before, snapshot(battle), original.name, hint], """
const [before, after, name, hint] = data;
const tip = advice(before, after);
assert.equal(tip.speakerId, after.units[0].id);
assert.ok(tip.text.includes(name) && tip.text.includes(hint), tip.text);
assert.equal(advice(before, {...after,logs:before.logs}), null);
assert.equal(advice(before, {...after,units:before.units}), null);
assert.equal(advice(after, after), null);
""")

    def test_damage_and_mind_read_teach_the_same_attack_for_different_reasons(self):
        for code, reason in [("excel_r103", "受伤"), ("excel_r085", "读心术")]:
            with self.subTest(code=code):
                battle, thor, learner = duel("excel_r143", code)
                battle.perform_action({"type": "skill", "unit_id": thor.unit_id,
                                       "skill_code": "thor_heavy_hammer", "cells": [{"x": 4, "y": 3}]})
                before = snapshot(battle)
                if code == "excel_r085":
                    battle.perform_action({"type": "chain_react", "unit_id": learner.unit_id,
                                           "action_code": "mind_read", "target_unit_id": learner.unit_id})
                    for unit in (thor, learner):
                        battle.perform_action({"type": "damage_choice", "unit_id": unit.unit_id,
                                               "target_unit_id": "0"})
                resolve(battle)
                self.check([before, snapshot(battle), reason], """
const [before, after, reason] = data;
const tip = advice(before, after);
assert.ok(tip.text.includes(reason) && tip.text.includes('重锤'), tip.text);
assert.equal(tip.speakerId, after.units[0].id);
assert.equal(tip.tone, 'danger');
assert.deepEqual(tip.cells, after.units[1].occupied_cells);
""")

    def test_ward_and_physical_immunity_require_actual_resolution(self):
        for target_code, cause in [("ellie", "免伤特性"), ("soul_wraith", "物免")]:
            with self.subTest(code=target_code):
                battle, source, target = duel("dark_human", target_code)
                source.performed_active_skill = True
                before = snapshot(battle)
                battle.perform_action({"type": "attack", "unit_id": source.unit_id,
                                       "target_unit_id": target.unit_id})
                resolve(battle)
                self.check([before, snapshot(battle), cause], """
const [before, after, cause] = data;
const [source, target] = after.units;
const tip = advice(before, after);
assert.ok(tip.text.includes(cause), tip.text);
assert.equal(tip.tone, 'danger');
assert.equal(tip.speakerId, source.id);
assert.deepEqual(tip.cells, [target.position]);
assert.equal(advice(before, after, 2).speakerId, target.id);
assert.equal(advice(before, {...after, logs:before.logs}), null);
assert.equal(advice(before, {...after, units:[source]}), null);
assert.equal(advice(after, after), null);
""")

    def test_ultimate_cooldown_is_not_automatic_permission_to_cast(self):
        for hero, code, weather in [("excel_r188", "vitality_blast", "天空圣域"),
                                    ("excel_r230", "seahorse_copy", "大海")]:
            with self.subTest(hero=hero):
                battle, actor, _ = duel(hero, "dark_human")
                actor.get_skill(code).cooldown_remaining = 1
                before = snapshot(battle)
                battle.end_turn()
                self.check([before, snapshot(battle), weather], """
const [before, after, weather] = data;
const [actor, enemy] = after.units;
const tip = advice(before, after);
assert.equal(tip.speakerId, actor.id);
assert.match(tip.text, /大招.*冷却结束/);
assert.ok(tip.text.includes(weather), tip.text);
assert.equal(advice(after, after), null);
const skills = actor.skills.map(s => ({...s,is_ultimate:false}));
assert.equal(advice(before, {...after,units:[{...actor,skills},enemy]}), null);
const replaced = actor.skills.map(s => ({...s,id:'replaced'}));
assert.equal(advice(before, {...after,units:[{...actor,skills:replaced},enemy]}), null);
assert.equal(advice({...before,units:[enemy]}, after), null);
""")
