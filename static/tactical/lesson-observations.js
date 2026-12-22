import { state } from '../core/state.js';
import { readProgress, updateProgress } from '../platform/academy-progress.js';
import { panelDamage } from './attack-preview.js';

// Use the visible unit, including the actual outcome of an optional response.
// Some lesson steps repeat without changing step_id, e.g. the three hits on
// the snow giant. Room refreshes must not restart the hand or spend an action.
const find = selector => document.querySelector(selector);
const breathCode = "remote_dragon_breath";

// Share concepts across lessons and retries, independently of first-time
// tips in ordinary matches. Only an explicit acknowledgement consumes one.
const seenKey = topic => "lesson:" + topic;
export function acknowledgeLessonCue(topic) {
  if (!topic) return;
  const key = seenKey(topic);
  updateProgress(({seen}) => {
    if (!seen.includes(key)) seen.push(key);
  });
}

function pieceOf(unit) {
  return unit && [...document.querySelectorAll("#board-stage .board-piece")].find(n => n.dataset.unitId === unit.id);
}

function resourceCues(actor, action, progress, mana, count) {
  const skill = actor?.skills?.find(s => s.code === breathCode);
  if (!skill) return [];
  const used = skill.uses_this_turn;
  const left = skill.max_uses_per_turn - used;
  const previous = progress.resources;
  const cues = [];
  if (!previous || previous.mana !== actor.mana || previous.used !== used || previous.attacks !== actor.attacks_used) {
    progress.resources = {mana:actor.mana, used, attacks:actor.attacks_used,
      before:previous?.used < used ? previous.mana : null};
  }
  if (progress.resources.before != null || left === 0) {
    const before = progress.resources.before;
    const label = before != null ? `魔力　${before} → ${actor.mana}` : `魔力　${actor.mana}`;
    const message = left ? `蓝点少了 ${before-actor.mana} 个。龙息还剩 ${left} 次。`
      : "龙息剩 0 次，按钮收起。还能普攻。";
    cues.push({topic:left ? "mana-spent" : "breath-exhausted", node:mana, title:label, text:message});
  }
  if (action === breathCode && count) {
    cues.push({topic:"breath-remaining", node:count, title:`龙息　剩 ${left} / ${skill.max_uses_per_turn} 次`,
      text:`每次花 ${skill.mana_cost} 魔。这里显示本回合还能用几次。`});
  }
  return cues;
}

export function lessonCues(lesson, info, targets, actor, progress) {
  const id = lesson.step_id;
  const btn = targets[0];
  const code = btn?.dataset.actionCode;
  const count = btn?.querySelector(".action-allowance");
  const source = pieceOf(actor);
  const mana = source?.querySelector(".mana-pips");
  const end = {};
  const cues = [];
  const read = info?.read;
  const current = state.selectedActionCode;
  const forecast = find("#attack-preview:not([hidden])");
  const inBook = read?.closest("#selected-card");
  const hover = read?.closest("#hover-card");
  const resources = id === "combo" ? resourceCues(actor,code,progress,mana,count) : [];
  if (inBook) {
    if (id === "combo") {
      cues.push({topic:"breath-limit", node:read.querySelector(".unit-details-meta") || read,
        title:"每回合的上限",text:"每次花 2 魔，每回合最多 2 次。收起后看按钮上的剩余次数。"});
    } else if (read.dataset.traitNumber) {
      // Keep the trait number and its source in the same spotlight.
      cues.push({node:read});
    } else cues.push({node:read.querySelector(".unit-details-copy") || read});
  } else if (id === "select_unit" && source) {
    const ring = source.querySelector(".piece-ring");
    cues.push({topic:"health-ring", node:ring, title:`血环　${actor.hp} / ${actor.max_hp}`, text:"整圈是满血，受伤时会缩短。"});
    cues.push({topic:"mana-pips", node:mana, title:`魔力　${actor.mana} / ${actor.max_mana}`, text:"每个蓝点是 1 魔，耗魔后减少。"});
  } else if (id === "end_turn") {
    const enemy = state.battle.units.find(u => u.player_id === 2);
    const ring = pieceOf(enemy)?.querySelector(".piece-ring");
    const power = actor?.stats?.attack;
    if (power > 0 && state.battle.damage_rule === "summary") {
      const compare = [-1,0,1].map(gap => ({
        label:`攻 ${power}　守 ${power + gap}`, current:power + gap === enemy?.stats?.defense,
        amount:panelDamage(power,power+gap,"summary"),
      }));
      cues.push({topic:"damage-scale", node:ring, title:`魔战士　剩 ${enemy?.hp} 血`, compare,
        text:"从攻守相等起，守每高 1，基础伤害再减半。"});
    }
  } else if (current === "attack" && forecast) {
    const amount = forecast.querySelector(".attack-preview__values b");
    return [{node:amount, keep:[forecast]}];
  } else if (hover) {
    const remaining = hover.querySelector(".choice-remaining");
    if (remaining) cues.push({node:remaining});
    cues.push({node:read});
    return cues;
  } else if (code) {
    cues.push(...resources);
    if (id === "finish" && actor) {
      cues.push({topic:actor.hp === 1 ? "wall-block" : "wall-pass", node:mana, title:`洁拉　${actor.mana} / ${actor.max_mana} 魔`,
        text:actor.hp === 1 ? "光墙花了 1 魔，挡住了这次普攻。" : "没有用光墙，保留了魔力，血环少了一半。"});
    }
    if (count && !cues.some(c => c.node === count)) {
      const title = code === "attack" ? "本回合的普攻次数" : code === "move" ? "本回合的移动次数" : "剩余次数";
      const text = code === "attack" ? "普攻和技能分开计次。" : code === "move" ? "一次移动可以走多格。" : "";
      const topic = code === "attack" ? "attack-count" : code === "move" ? "move-count" : "skill-count";
      cues.push({topic,node:count,title,text});
    }
  } else if (btn?.matches(".cr-pick")) {
    const cost=btn.querySelector(".cr-cost");
    if (id==="reaction") {
      cues.push({node:cost,topic:"chain-speed",title:"连锁速度 2",text:"速度决定能否接招。这次光墙能接在普攻后，后加入的先结算。每选 1 人花 1 魔。"});
    } else cues.push({node:cost});
  } else if (read) {
    cues.push({node:read});
  } else if ((id === "basic_attack" || id === "combo") && current === "attack") {
    end.topic = id === "combo" ? "damage-lower" : "damage-equal";
    end.title = id === "combo" ? "攻 3 ＜ 守 4" : "攻 3 ＝ 守 3";
    end.text = id === "combo" ? "守高 1，扣血从 0.5 减到 0.25。" : "相隔 3 格，普攻命中会扣半血。";
  }
  if (info?.turn && id !== "select_unit") cues.unshift({node:info.turn});
  const seen = (end.topic || cues.some(c => c.topic)) && readProgress().seen;
  const acknowledged = c => c.topic && seen.includes(seenKey(c.topic));
  // The final cue can have a caption too. Keep its actual click target.
  return [...cues.filter(c => c.node && !acknowledged(c)), acknowledged(end) ? {} : end];
}
