import { state } from '../core/state.js';
import { selectedUnit } from '../core/net.js';
import { basicCoach, coverageHint } from './lesson-prompts.js';
import { advancedCoach } from './lesson-advanced.js';
import { chainCoach } from './lesson-chain.js';
import { acknowledgeLessonCue, lessonCues } from './lesson-observations.js';
import { showLessonSpotlight } from './lesson-spotlight.js';
import { layoutLessonDialogue } from './lesson-dialogue.js';
import { clearLessonMarks, lessonPreview, markLessonBoard, usefulDirection } from './lesson-live.js';

const find = selector => document.querySelector(selector);
const shown = el => el?.getClientRects().length && !el.disabled;
const available = selector => [...document.querySelectorAll(selector)].filter(shown);
const square = p => p && find(`#board .cell[data-x="${p.x}"][data-y="${p.y}"]`);
const target = (look, click, ...targets) => ({look, click, targets});
const touch = () => globalThis.matchMedia?.("(any-hover: none) and (pointer: coarse)")?.matches;

const sections = {skills:"技能", traits:"特性", effects:"状态"};
const reading = {
  combo: ["skills", "洁拉", 2, 3, "远程龙息", "在「远程龙息」下找费用和次数。每次 2 魔，每回合最多 2 次。"],
  yield: ["effects", "魔战士", 4, 4, "变硬", "在「变硬」下面找来源和剩余时间，再看守增加了多少。"],
  first_strike: ["traits", "盲人剑士", 4, 4, 6, "敌人完全躲开普攻时，剑士的普攻次数会重置。"],
  investigate: ["traits", "艾莉", 6, 4, 1, "谁用过主动技能，本回合就伤不到艾莉。"],
  detect: ["traits", "式", 4, 4, 1, "「反隐」让己方能看见隐身的敌人，还能直接选中他们。"],
  many_cells: ["traits", "山岗护卫", 5, 4, 4, "「最高受到2格伤害」表示龙息框住四格也只算两格。"],
  destroy: ["traits", "银角", 5, 4, 1, "找一找，银角被技能击破后，何时回场？还剩多少魔？"],
};

// This is a reading aid, never an extra condition for advancing the lesson.
function dossier(id, actor, progress) {
  const row = reading[id];
  if (!row || progress.finished || state.selectedActionCode) return null;
  if (id === "combo" && (actor?.attacks_used || actor?.mana < 4) ||
      id === "investigate" && actor?.moved_this_turn) return null;
  const [section, name, x, y, keyword, hint] = row;
  const entryLabel = section === "traits" ? "特性" + keyword : keyword;
  const card = find('#battle-right-rail.is-open [data-battle-page="info"]:not(.hidden) #selected-card');
  const subject = state.battle.units.find(u => u.position?.x === x && u.position?.y === y);
  if (!subject || card?.dataset.unitId !== subject.id) {
    if (progress.opened) {
      progress.finished = true;
      return null;
    }
    const label = subject?.id === actor?.id ? "金框里的" + name : "右边的蓝方" + name;
    // Lead to the actual piece on a multi-cell unit, not an empty-looking corner.
    const piece = [...document.querySelectorAll("#board-stage .board-piece")].find(node => node.dataset.unitId === subject?.id);
    return target("找到" + label + "，先打开武将资料。", "点棋盘上的" + name + "。", piece || square({x,y}));
  }
  progress.opened = true;
  const pane = card.querySelector(`[data-section="${section}"]`);
  const tab = sections[section];
  if (pane?.contains(document.activeElement)) progress.reading = true;
  if (!progress.reading) {
    const button = [...card.querySelectorAll(".unit-details-nav button")].find(b => b.textContent === tab);
    return target("看详情栏，血和魔下方有一排标签。", "点「" + tab + "」，找到「" + entryLabel + "」。", button);
  }
  if (section === "skills" && card.dataset.skillFilter && card.dataset.skillFilter !== "all") {
    return target("筛选可能会隐藏部分技能。", "点「全部」，找到远程龙息。", pane?.querySelector('[data-filter="all"]'));
  }
  const close = available("#close-unit-details")[0] || find("#toggle-right-rail");
  const focus = section === "traits"
    ? pane.querySelector(`article[data-trait-number="${keyword}"]`)
    : [...pane.querySelectorAll("article")].find(el => el.textContent.replace(/\s/g, "").includes(keyword));
  if (focus && !progress.located) {
    const top = card.getBoundingClientRect().top + card.querySelector(".unit-details-nav").offsetHeight;
    const line = focus.getBoundingClientRect();
    if (line.top < top || line.bottom > card.getBoundingClientRect().bottom) card.scrollTop += line.top - top;
    progress.located = true;
  }
  const exit = close.id === "toggle-right-rail" ? "右栏底部的「›」" : "「收起详情」";
  return {...target(hint, "读完点" + exit + "，回到棋盘。", close), read:focus || pane};
}

function chooseActor(id, tip) {
  if (id === "sword") {
    if (selectedUnit()?.is_summon) return null;
    return target("看两名武将之间的圣剑，这次要指挥剑。", "点中间的圣剑。", square({x:4,y:4}));
  }
  const names = {ride:"僵尸马", dismount:"恶灵骑士", split:"本体"};
  if (!names[id]) return null;
  const chips = available(".unit-chip");
  const chip = id === "split" ? chips[0] : chips.find(btn => btn.querySelector(".chip-main")?.textContent.startsWith(names[id]));
  if (chip?.dataset.unitId === state.selectedUnitId) return null;
  if (!chip) return null;
  return target(tip.look, id === "split" ? "点上方最左边的龙骑。" : "点上方的「" + names[id] + "」。", chip);
}

function chooseAction(id, tip, buttons) {
  const trait = id === "trait";
  const hovered = buttons.find(b => b.dataset.actionCode === state.hoveredActionCode);
  const btn = (trait && hovered) || buttons.find(b => b.dataset.actionCode === tip.code) || buttons[0];
  if (!btn) return null;
  const name = btn.querySelector(".action-btn__name").textContent;
  const label = "「" + name + "」";
  const read = btn === hovered && find("#hover-card:not(.is-empty) .action-desc, #hover-card:not(.is-empty) .choice-info");
  const hold = touch();
  if (read) {
    const look = trait ? "读特性效果。从本回合算起，到小十郎第二次回合结束时失效。" : tip.look;
    return {...target(look, (hold ? "松手后轻点" : "读完点") + label + "。", btn), read};
  }
  const simple = ["move", "attack"].includes(btn.dataset.actionCode);
  if (simple) return target(tip.look, "点武将旁的" + label + "。", btn);
  if (tip.repeat)
    return target(tip.look, "再点「报信乌鸦」，选择新的空格。", btn);
  const inspect = hold ? "长按" : "鼠标悬停";
  if (trait) return target("对照编号下的特性原文。", inspect + "可看详情，点选就能借到。", ...buttons);
  return target(tip.look, inspect + label + "看说明，再点选。", btn);
}

function aimAction(id, tip) {
  const draft = state.stagedPayload || {};
  const cells = draft.cells || [];
  const confirm = available(".large-move-confirm, #complete-targeting")[0];
  const drag = ["pierce","area","test_magic","many_cells","combo","finish"].includes(id) && tip.cells.length === 2;
  if (id === "spend" && draft.choiceCode !== "east") {
    const east = find('#board-alert [data-pattern-choice="east"]');
    if (shown(east)) return target("看方向选项，魔战士在红衣右侧，也就是东边。", "点「东」。", east);
  }
  const wrongArea = cells.length && coverageHint(id, cells);
  const goal = tip.cells[0];
  const last = draft.path?.at(-1);
  const wrongMove = state.selectedActionCode === "move" && goal && last &&
    (last.x !== goal.x || last.y !== goal.y) && ["move","approach","position","controlled_move","snow_move","investigate"].includes(id);
  if (confirm && (wrongArea || wrongMove)) {
    const arrow = wrongArea && usefulDirection(id, available("#selection-tools .range-pad button"));
    if (arrow) return {...target(wrongArea, "点方向箭头 " + arrow.textContent + " 调整选区，不用重选。", arrow), correction:true};
    const undo = available("#selection-undo, #cancel-targeting")[0];
    if (undo) return {...target(wrongArea || "路线终点和目标格不一致，先别确认。", "点「" + undo.textContent.trim() + "」，重新选格。", undo), correction:true};
  }
  if (confirm) {
    const check = id === "area" ? "核对选区，两名蓝棋都在框内，红棋在框外。" :
      drag ? "沿亮起的边框检查命中范围。" :
      state.selectedActionCode === "move" ? "顺着箭头看终点，确认前还能调整路线。" : "核对棋盘上亮起的目标和消耗。";
    const prefix = state.selectedActionCode==="move" ? "路线仅为预览，" : "";
    return target(check, prefix + "点「" + confirm.textContent.trim() + "」。", confirm);
  }
  const marks = id === "destroy" ? [cells.length ? tip.cells[1] : goal] : tip.cells;
  const aim = id === "spend" ? "点红衣右边第一格。" : tip.aim;
  const look = drag && id !== "combo" ? "看棋盘上的 ① 和 ②，从 ① 拖到 ② 后松开。" :
    state.selectedActionCode === "move" ? "看高亮格。点终点就能自动规划路线。" : tip.look;
  return {...target(look, aim, ...marks.map(square)), drag};
}

function guidance(lesson, progress) {
  const {step,step_id:id} = lesson;
  if (step.instruction.includes("点重试")) {
    return {...target(step.instruction.split("点重试")[0], "点「重试」，回到这一步的起点。", find("#lesson-guide .lesson-retry")), correction:true};
  }
  if (step.allowed.includes("chain_react")) return chainCoach(lesson);
  const actor = selectedUnit();
  const code = state.selectedActionCode;
  const tip = basicCoach(lesson, actor, code) || advancedCoach(lesson);
  if (!tip) return null;
  if (id === "select_unit") return target(tip.look, tip.aim, square(step.cell));
  const readingStep = dossier(id, actor, progress);
  if (readingStep) return readingStep;
  if (tip.code === "end_turn") return target(tip.look, "点上方「结束回合」。", find("#end-turn"));
  const buttons = available("#action-wheel .action-btn");
  if (!code || buttons.length) {
    return chooseActor(id, tip) || chooseAction(id, tip, buttons);
  }
  if (id === "investigate" && !["attack","move"].includes(code)) {
    return {...target("艾莉会免去主动技能后的伤害。", "点「取消选择」，改用移动和普攻。", find("#cancel-targeting")), correction:true};
  }
  return aimAction(id,tip);
}

let current = null;
let pending = 0;
let marks = new Map();

function highlight(next) {
  for (const el of marks.keys()) {
    if (!next.has(el)) delete el.dataset.lessonFocus;
  }
  for (const [el, kind] of next) {
    if (marks.get(el) === kind) continue;
    el.dataset.lessonFocus = kind;
    const scroll = el.closest(".cr-scroll");
    if (scroll && el.matches(".cr-pick")) {
      const box = el.getBoundingClientRect();
      const port = scroll.getBoundingClientRect();
      if (box.bottom > port.bottom || box.top < port.top) scroll.scrollTop += box.top - port.top;
    }
  }
  marks = next;
}

function updateCoach() {
  const lesson = state.room?.tutorial;
  const host = find("#lesson-guide .lesson-coach");
  if (!host || !lesson?.step || lesson.completed_at) return;
  const info = guidance(lesson, current);
  const actor = selectedUnit() || state.battle.units.find(u => u.id === state.battle.active_turn_unit_id);
  const preview = document.body && !info?.correction && lessonPreview(lesson.step_id,actor,state.selectedActionCode,state.stagedPayload);
  const look = preview || info?.look || lesson.step.instruction;
  const click = info?.click || lesson.step.hint || "按上方说明操作。";
  for (const [key, value] of [["look",look],["click",click]]) {
    const line = host.querySelector(".lesson-" + key + " span");
    if (line.textContent === value) continue;
    line.textContent = value;
    if (key==="look" && preview && ["charge","spend"].includes(lesson.step_id)) {
      const [mana,rest] = value.split("　");
      const end = rest.indexOf("。");
      const chunks = [mana,rest.slice(0,end)].map((text,i) => {
        const item=document.createElement("strong");
        item.className=i ? "lesson-credit-points" : "lesson-credit-mana";
        item.textContent=text;
        return item;
      });
      line.replaceChildren(chunks[0],"　",chunks[1],rest.slice(end));
    }
  }
  const next = new Map();
  const readTarget = info?.read || (!state.selectedActionCode && turnCue(lesson.step_id));
  if (readTarget) next.set(readTarget, "read");
  info?.targets?.forEach((el, i) => {
    if (shown(el)) next.set(el, info.drag ? (i ? "to" : "from") : "click");
  });
  highlight(next);
  // Reading is optional. Only a real battle action advances the lesson.
  if (!document.body) return;
  markLessonBoard(lesson.step_id,state.battle);
  host.classList.toggle("is-previewing",!!preview);
  host.classList.toggle("is-correcting",!!info?.correction);
  // Keep the drill-down for reading, aiming and reactions. On the ordinary
  // action menu, the spoken recap and pointer already explain the move.
  host.classList.toggle("has-extra-hint",!!(info?.read || state.selectedActionCode ||
    info?.correction || lesson.step.allowed.includes("chain_react") || lesson.step_id === "end_turn"));
  layoutLessonDialogue(host);
  const targets = (info?.targets || []).filter(shown);
  if (!targets.length || host.hidden || state.battleSubmitting || state.practiceBusy || state.screen !== "battle") {
    showLessonSpotlight(null);
    return;
  }
  const cues = lessonCues(lesson, {...info, turn:!info.read && readTarget}, targets, actor, current);
  const key = [current.key, state.selectedActionCode, state.hoveredActionCode,
    click, look, cues.map(c => c.title || c.node?.className || "").join("|")].join("/");
  // Keep the decision and its immediate cost readable together.
  const context = [...document.querySelectorAll(
    ".lesson-map-tag, #selection-note, #selection-outcome, .cr-hint, .large-move-info, .move-lesson-ref, .move-outline, .move-origin, #board .is-move-new, #board [data-lesson-edge=body]"
  )];
  if (state.stagedPayload?.cells?.length) context.push(...state.stagedPayload.cells.map(square));
  showLessonSpotlight({key, guide:host, targets, context, drag:info.drag, cues, onRead:confirmObservation});
}

function confirmObservation(topic) {
  acknowledgeLessonCue(topic);
  scheduleLessonCoach();
}

function turnCue(id) {
  switch (id) {
    case "select_unit":
    case "controlled_move":
      return find('#turn-track [aria-current="step"]');
    case "wait":
    case "jump_end":
    case "yield_control":
      return find("#turn-track .turn-item:nth-of-type(2)");
    case "outnumber":
      return find("#turn-number");
  }
}

// Hover cards, targeting overlays and detail tabs can update between room
// snapshots. Coalesce those events, and listen only during a live lesson.
export function scheduleLessonCoach() {
  if (!current || pending) return;
  pending = requestAnimationFrame(() => {
    pending = 0;
    if (current) updateCoach();
  });
}

export function renderLessonCoach(lesson) {
  if (!lesson) {
    if (!current) return;
    current = null;
    document.removeEventListener("click", scheduleLessonCoach, true);
    document.removeEventListener("focusin", scheduleLessonCoach, true);
    highlight(new Map());
    clearLessonMarks();
    showLessonSpotlight(null);
    return;
  }
  if (!current) {
    document.addEventListener("click", scheduleLessonCoach, true);
    document.addEventListener("focusin", scheduleLessonCoach, true);
  }
  const key = [state.room.room_id,lesson.lesson_id,lesson.step_id,lesson.retry_count].join("/");
  if (current?.key !== key) current = {key};
  updateCoach();
}
