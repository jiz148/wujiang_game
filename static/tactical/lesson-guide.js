import { state } from '../core/state.js';
import { courses, lessonRoomKey, markCompleted, readProgress, updateProgress } from '../platform/academy-progress.js';
import { clearPracticeGuide, renderPracticeGuide } from './practice-ui.js';
import { renderLessonCoach } from './lesson-coach.js';
import { readLessonTurn } from './lesson-dialogue.js';

import { typeBubble, finishBubble } from './bubble-text.js';
import { lessonExample, openExample } from './lesson-workshop.js';

let independent = false;

function append(host, tag, label, cls = "") {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = label;
  host.appendChild(el);
  return el;
}
function action(host, text, fn, cls = "ghost") {
  const b = append(host, "button", text, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}

function speech(host, text) {
  const line = append(host,"div","","lesson-speech lesson-tutor");
  line.setAttribute("role","button");
  line.tabIndex = 0;
  line.setAttribute("aria-description","点一下显示全文");
  append(line,"b","教官","lesson-byline");
  const words = append(line,"span","","coach-words");
  typeBubble(words,text,{interval:25});
  line.onclick=()=>finishBubble(words);
  line.onkeydown=e=>{
    if (e.key==="Enter" || e.key===" ") {
      e.preventDefault();
      finishBubble(words);
    }
  };
  return line;
}

function viewExample(turn) {
  const id=turn.lesson.lesson_id;
  openExample(lessonExample(turn), () => {
    updateProgress(data=>{
      const tag="lesson:example:"+id;
      if (!data.seen.includes(tag)) data.seen.push(tag);
    });
  });
}

function exampleButton(row, turn) {
  const id=turn.lesson.lesson_id;
  const name=id==="final_round"?"判胜规则":id==="weather"?"天气":"演示";
  if (courses.findIndex(c=>c[0]===id)<6) return;
  action(row,name,()=>viewExample(turn),"ghost lesson-example");
}

function showStep(host, turn, controls) {
  const {exit,retry}=controls;
  const {lesson} = turn;
  const {step, step_index, step_count} = lesson;
  const head = append(host,"div","","lesson-step");
  const graduate=lesson.lesson_id==="graduate";
  append(head,"strong",(graduate?(independent?"独立练习 ":"引导 "):"")+(step_index+1)+" / "+step_count);
  append(head,"span",step.title);
  const coach = append(host,"div","","lesson-coach");
  coach.setAttribute("aria-live","polite");
  const tutor = speech(coach,independent && !step.instruction.includes("点重试")
    ? "这次由你判断。可随时开启提示，不会重置棋局。" : turn.coach);
  append(append(tutor,"div","","lesson-look"),"span","");
  const report = append(coach,"div","","lesson-report");
  const changedScene = lesson.step_id==="investigate" && turn.outcome.includes("上衫");
  append(report,"b",turn.outcome?(changedScene?"上一题":"上一步"):"本关","lesson-byline");
  const receipt=append(report,"span","");
  typeBubble(receipt,turn.outcome || lesson.title,{instant:true});
  if (lesson.lesson_id==="counters") resourceColors(receipt);
  const click = append(append(coach,"div","","lesson-click"),"span","");
  if (independent) click.textContent=step.instruction.includes("点重试") ? "点重试回到本题开头。" : "自行选择行动和目标";
  const damage = ["basic_attack","end_turn","combo","finish"].includes(step.id) && state.battle?.damage_rule === "summary";
  const explanation = damage ? "基础伤害先看攻。攻不大于 0 时不扣血。攻大于 0 时，高于守扣 1 血，相等扣 0.5 血。守高 1 扣 0.25，高 2 扣 0.125，每多 1 再减半。护盾、特性和连锁可能改变结果。" : "";
  const instructions = append(host,"p","");
  instructions.hidden = true;
  const buttons = append(host,"div","","lesson-buttons");
  const tip = action(buttons,"说明", () => {
    const open = instructions.hidden;
    tip.setAttribute("aria-expanded",String(open));
    if (open) instructions.textContent = [...new Set([tutor.querySelector(".lesson-look span").textContent,
      explanation,step.instruction,step.hint].filter(Boolean))].join(" ");
    instructions.hidden = !open;
    coach.hidden = open;
    instructions.scrollTop = 0;
    tip.textContent = open ? "指引" : "说明";
  });
  tip.setAttribute("aria-expanded","false");
  if (graduate) {
    const toggle=action(buttons,independent?"开提示":"关提示",()=>{
      independent=!independent;
      host.dataset.key="";
      renderTraining(controls);
    });
    toggle.setAttribute("aria-pressed",String(!independent));
  }
  exampleButton(buttons,turn);
  if (lesson.can_retry_checkpoint) action(buttons,"重试",retry,"ghost lesson-retry");
  action(buttons,"退出",exit);
}

function resourceColors(line) {
  const [mana,points]=line.querySelectorAll("strong");
  mana?.classList.add("lesson-credit-mana");
  points?.classList.add("lesson-credit-points");
}

function showResult(host, turn, {start, exit, command, retry}) {
  const lesson = turn?.lesson;
  const card = append(host, "div", "", "lesson-result-card");
  const won = !!lesson?.completed_at;
  const index = lesson ? courses.findIndex(row => row[0] === lesson.lesson_id) : -1;
  const next = index >= 0 && courses[index+1];
  if (won) {
    markCompleted(lesson.lesson_id);
    try {
      if (localStorage.getItem(lessonRoomKey()) === state.room.room_id) localStorage.removeItem(lessonRoomKey());
    } catch {}
    const seconds = Math.max(1, Math.round(lesson.completed_at - lesson.started_at));
    append(card,"h2", lesson.title);
    append(card,"small","用时 "+Math.floor(seconds/60)+" 分 "+seconds%60+" 秒");
    let summary = lesson.step.instruction;
    if (lesson.lesson_id === "actions") {
      const actor = state.battle.units.find(u => u.player_id === 1);
      const skill = actor?.skills?.find(s => s.code === "remote_dragon_breath");
      if (skill) summary = `每击扣 0.25 血。洁拉剩 ${actor.mana} 魔，龙息用了 ${skill.uses_this_turn} / ${skill.max_uses_per_turn} 次，普攻另算，用了 ${actor.attacks_used} 次。`;
    }
    const recap = append(card,"div","","lesson-recap");
    recap.setAttribute("aria-live","polite");
    const line=speech(recap,turn.outcome || summary);
    if (lesson.lesson_id==="counters") resourceColors(line);
    if (turn.outcome && summary !== turn.outcome) {
      const notes = append(card,"p",summary,"lesson-notes");
      notes.hidden = true;
      const link = action(card,"本课要点",() => {
        notes.hidden = !notes.hidden;
        recap.hidden = !notes.hidden;
        link.textContent = notes.hidden ? "本课要点" : "看结果";
      },"ghost lesson-review");
    }
  } else {
    append(card,"h2", lesson ? "再试一次" : "练习对局结束");
    append(card,"p", lesson ? lesson.step.instruction : state.battle.win_reason || "可以重置棋局，换个思路再来。");
  }
  const row=append(card,"div","","lesson-buttons");
  if (lesson) {
    if (won && next && next[0]!=="bp") {
      const advance = action(row, "下一关",()=>start(next[0]),"primary lesson-next");
      append(advance, "span", next[1]);
      advance.title = "下一关 · " + next[1];
    }
    if (won && lesson.can_retry_checkpoint) {
      if (lesson.offer_area_retry) action(row,"补练龙息",retry);
      else if (lesson.lesson_id === "aim") action(row,"再练龙息",retry);
    }
    if (!won && lesson.can_retry_checkpoint) action(row,"回到上一步",retry,"primary");
    if (lesson.lesson_id==="graduate" && won) {
      action(row,"无提示重练",()=>{ independent=true; start(lesson.lesson_id); });
    }
    action(row,"重练本关",()=>{independent=false; start(lesson.lesson_id);});
    if (won) exampleButton(row,turn);
    action(row,"返回教学",exit);
    const review = card.querySelector(".lesson-review");
    if (review) row.appendChild(review);
  } else {
    if (state.room.practice?.has_bookmark) action(row,"还原局面",()=>command({command:"replay"}));
    action(row,"重置棋局",()=>command({command:"reset"}),"primary");
    action(row,"重选武将",exit);
  }
  append(card,"p","","lesson-error").setAttribute("role","alert");
}

export function renderTraining(controls) {
  const host = document.getElementById("lesson-guide");
  if (!host) return;
  const practice = document.getElementById("practice-guide");
  const result = document.getElementById("lesson-results");
  const battle = state.screen === "battle" && state.battle;
  const training = battle && state.room?.practice;
  const lesson = battle && state.room?.tutorial?.lesson_id && state.room.tutorial;
  if (lesson?.lesson_id!=="graduate") independent=false;
  const ended = !!(lesson?.completed_at || ((training || lesson) && battle.winner != null));
  if (training && !ended) renderPracticeGuide(practice, {onCommand:controls.command,onBack:controls.exit});
  else if (practice && !practice.hidden) clearPracticeGuide(practice);
  const step = lesson && !ended && lesson.step;
  const turn = readLessonTurn(lesson ? state.room : null,battle);
  const key = [state.room?.room_id,turn?.key,lesson?.step?.instruction,ended].join("/");
  host.classList.toggle("hidden", !step);
  result.classList.toggle("hidden", !ended);
  result.classList.toggle("lesson-cleared", !!lesson?.completed_at);
  if (host.dataset.key !== key) {
    document.querySelector("dialog.lesson-lab[open]")?.close();
    host.dataset.key = key;
    host.replaceChildren();
    result.replaceChildren();
    if (ended) showResult(result, turn, controls);
    else if (step) showStep(host, turn, controls);
    // Show the missing viewpoint and the two turns after drilling once.
    // These are read-only illustrations, never extra battle actions.
    if (turn?.outcome && (lesson.step_id==="reveal" || (lesson.completed_at && lesson.lesson_id==="immunity"))) {
      const progress=readProgress();
      if (progress.hints && !progress.seen.includes("lesson:example:"+lesson.lesson_id)) viewExample(turn);
    }
  }
  if (ended) result.querySelector(".lesson-error").textContent = state.roomError || "";
  if (lesson || ended) {
    for (const b of document.querySelectorAll("#lesson-guide button,#lesson-results button")) {
      b.disabled = !!(state.quickStartBusy || state.battleSubmitting || state.practiceBusy);
    }
  }
  renderLessonCoach(step && !independent ? lesson : null);
}


