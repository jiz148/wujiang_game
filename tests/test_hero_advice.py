"""Read the real roster, its reviewed player-facing rules and the browser cards."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from check_hero_advice import REVIEW, differences, read_entries
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import hero_lookup


class HeroAdviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roster = hero_lookup()
        cls.entries = read_entries()
        cls.reviewed = json.loads(REVIEW.read_text(encoding="utf-8"))

    def test_every_playable_hero_has_both_perspectives_and_current_rules(self):
        self.assertFalse(differences(self.roster, self.entries, self.reviewed))
        for code in self.roster:
            self.assertEqual(create_hero(code, 1).hero_code, code)

    def test_rule_changes_and_missing_heroes_are_reported_by_code(self):
        for key in ("raw_trait_text", "raw_skill_text", "stats", "skill_costs", "weather_effect_text"):
            with self.subTest(key=key):
                changed = dict(self.roster, ellie={**self.roster["ellie"], key:"changed"})
                errors = differences(changed, self.entries, self.reviewed)
                self.assertEqual(len(errors), 1)
                self.assertIn("ellie 艾莉", errors[0])
        missing = self.entries.copy()
        del missing["n"]
        self.assertIn("缺少武将提示　n", differences(self.roster, missing, self.reviewed))

    @unittest.skipUnless(shutil.which("node"), "Node.js is required")
    def test_published_catalog_manual_seats_and_preferences(self):
        script = """
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { state } from "./static/core/state.js";
import { heroAdvice } from "./static/tactical/advice/catalog.js";
import { manualActor, heroSpeech } from "./static/tactical/hero-advice.js";
import { saveAdvicePreference, advicePreference } from "./static/tactical/advice/preference.js";
import { readProgress, updateProgress } from "./static/platform/academy-progress.js";
const source = JSON.parse(readFileSync(0, "utf8"));
for (const [code, lines] of Object.entries(source)) {
  const unit = Object.freeze({hero_code: code});
  const play = heroAdvice(unit, false, unit, 1);
  const counter = heroAdvice(unit, true, null, 1);
  assert.deepEqual(play.tips, lines.slice(0, 3), code);
  assert.deepEqual(counter.tips, lines.slice(3), code);
  assert.equal(play.index, 0);
  assert.equal(counter.index, 0);
  assert.equal(heroAdvice(unit, false, unit, 2).index, 1);
}
const hero = {id:"self", player_id:2, owner_seat_id:4, hero_code:"fire_funeral",
              name:"火葬者",position:{x:2,y:1},attacks_used:0,attacks_per_turn:1};
const other = {id:"enemy", player_id:1, owner_seat_id:1,name:"艾莉", hero_code:"ellie", traits:[{name:"技能后免伤"}]};
const ally = {...hero,id:"friend",name:"洁拉",hero_code:"excel_r188",owner_seat_id:3};
const summon = {...hero,id:"bird",name:"报信乌鸦",is_summon:true,performed_active_skill:true};
const team = [other,ally,summon,hero];
const speech = heroSpeech(hero,other,team,1);
assert.equal(speech.speaker, hero);
assert.equal(speech.subject, other);
assert.match(speech.tips[0],/让我先普攻/);
assert.equal(heroSpeech(ally,other,team,1).speaker,ally);
assert.equal(heroSpeech(hero,ally,team,1).speaker,ally);
assert.equal(heroSpeech(summon,other,team,1).speaker,hero);
assert.match(heroSpeech(summon,other,team,1).tips[0],/报信乌鸦已用过/);
assert.equal(heroSpeech(summon,other,[other,ally,summon],1),null);
for (const code of Object.keys(source)) {
  const foe = {...other, hero_code:code, traits:[]};
  const line = heroSpeech(hero,foe,team,1);
  assert.equal(line.speaker.id,hero.id);
  assert.deepEqual(line.tips,source[code].slice(3));
}
assert.match(heroAdvice(other, true, hero).tips[0], /先普攻/);
const ward = heroAdvice(other, true, {...hero,performed_active_skill:true}).tips[0];
assert.match(ward, /已用过.*伤不到她/);
assert.doesNotMatch(ward, /技能后免伤/);
assert.equal(heroAdvice({hero_code:"excel_r045",mana_points:2},false).index, 1);
assert.equal(heroAdvice({hero_code:"excel_r045",hp:1,max_hp:1},true).index, 1);
assert.match(heroAdvice({hero_code:"excel_r120",mana:1.5},true).tips[0], /还剩1.5魔/);
assert.equal(heroAdvice({hero_code:"excel_r120"},true).tips[0], source.excel_r120[3]);
for (const hidden of [{...hero,is_clone:true},{...hero,banished:true},{hero_code:"unknown"},null]) {
  assert.equal(heroAdvice(hidden, true, hero), null);
}
const seat = {player_id:4, team_id:2, controller_type:"human"};
const room = {viewer_player_id:4,viewer_team_id:2,active_seat_id:4,mode:"bp",seats:[seat]};
const battle = {active_turn_unit_id:"self", input_player:2, units:[hero,other]};
Object.assign(state, {screen:"battle",room,battle});
for (const mode of ["classic","random","bp"]) {
  state.room = {...room,mode};
  assert.equal(manualActor(),hero);
}
for (const patch of [{mode:"autochess"},{tutorial:{}},{practice:{}},{viewer_ai_takeover:true},
    {active_seat_id:3},{viewer_player_id:null},{seats:[{...seat,is_ai:true}]},
    {seats:[{...seat,is_ai_controlled:true}]}]) {
  state.room={...room,...patch};
  assert.equal(manualActor(),null);
}
state.room=room;
for (const p of [{pending_chain:{}},{pending_respawn:{}},{pending_damage_choice:{}},
    {is_army_turn:true},{input_player:1},{winner:2},{units:[{...hero,owner_seat_id:3}]}]) {
  state.battle={...battle,...p};
  assert.equal(manualActor(),null);
}
state.battle=battle;
state.replayMode=true;
assert.equal(manualActor(),null);
state.authUser={user_id:51};
assert.equal(advicePreference(),"auto");
saveAdvicePreference("inspect");
updateProgress(data=>{data.hints=false});
assert.equal(advicePreference(),"inspect");
state.authUser={user_id:52};
assert.equal(advicePreference(),"auto");
saveAdvicePreference("off");
assert.equal(readProgress().hints,true);
state.authUser={user_id:51};
assert.equal(advicePreference(),"inspect");
"""
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                                input=json.dumps(self.entries, ensure_ascii=False),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
