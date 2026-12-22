// Small, read-only companion to the turn strip and the existing unit inspector.
import { state } from '../core/state.js';
import { bundleFor, canInteract, isAiTakeover, isChainMode, isDamageChoiceMode, isRespawnMode, unitById, viewerHasTurn, viewerSeat, viewerTeamId } from '../core/net.js';
import { advicePreference } from './advice/preference.js';
import { heroAdvice } from './advice/catalog.js';
import { recommendedTip } from './advice/priority.js';
import { matchupAdvice } from './advice/matchup.js';
import { teamworkAdvice } from './advice/teamwork.js';
import { eventAdvice } from './advice/events.js';
import { bindHighlight } from './advice/highlights.js';
import { syncAdviceRecap, rememberAdvice } from './advice/recap.js';
import { finishBubble, stopBubble, typeBubble } from './bubble-text.js';

function manualSeat() {
  const {room, battle} = state;
  if (!room || !battle || !["classic", "random", "bp"].includes(room.mode)
      || room.tutorial || room.practice || ["tutorial","practice"].includes(room.experience_kind)
      || state.historicalMatchId || state.replayMode || battle.winner || isAiTakeover()
      || battle.is_army_turn || battle.army?.is_army_turn) return null;
  const seat = viewerSeat();
  if (!seat || seat.is_ai || seat.is_ai_controlled || seat.controller_type === "ai") return null;
  return seat;
}

export function manualActor() {
  const seat = manualSeat();
  if (!seat || isChainMode() || isDamageChoiceMode() || isRespawnMode()
      || !viewerHasTurn() || !canInteract()) return null;
  const battle = state.battle;
  const actor = unitById(battle.control_handoff_unit_id || battle.active_turn_unit_id);
  if (!actor || actor.player_id !== viewerTeamId()
      || (actor.owner_seat_id != null && actor.owner_seat_id !== seat.player_id)) return null;
  return actor;
}

// Keep the subject of the advice distinct from the speaker. Inspecting a
// rival changes inspectedUnitId and must never hand them the speaking role.
export function heroSpeech(actor, subject, units, round) {
  if (!actor || !subject) return null;
  const enemy = subject.player_id !== actor.player_id;
  const isHero = u => !u.is_summon && !u.is_clone && !u.is_army_soldier &&
    u.alive !== false && !u.banished && u.name && u.hero_code;
  let speaker = enemy ? actor : subject;
  if (enemy && !isHero(actor)) {
    // The public view need not identify a summon’s owner. Only a visible
    // hero of this seat may speak in its place, never a different player.
    speaker = units.find(u => actor.owner_seat_id != null && u.owner_seat_id === actor.owner_seat_id
      && u.player_id === actor.player_id && u.position && isHero(u));
  }
  if (!speaker || !isHero(speaker)) return null;
  const advice = heroAdvice(subject, enemy, actor, round, speaker);
  return advice && {...advice, speaker, subject};
}

function visibleSubject(actor, subject) {
  return subject?.position && !subject.destroyed && !subject.banished && subject.alive !== false
    && (subject.player_id === actor.player_id || (subject.occupied_cells?.length !== 0
      && (subject.stealth_revealed || !subject.statuses?.some(s => s.name === "隐身" || s === "隐身"))));
}

// A read-only speaker is not permission to act. During another player's
// turn prefer our responder, then the unit under attack, then our own hero.
function companion(seat, battle) {
  const team = viewerTeamId();
  const chain = battle.pending_chain;
  const queued = chain?.queued_action;
  const owns = u => u?.player_id === team && (u.owner_seat_id == null || u.owner_seat_id === seat.player_id)
    && visibleSubject(u, u) && !u.is_summon && !u.is_clone && !u.is_army_soldier && u.hero_code;
  const ids = [chain?.current_unit_id, ...(queued?.reaction_target_unit_ids ?? queued?.target_unit_ids ?? []),
    state.selectedUnitId, battle.control_handoff_unit_id, battle.active_turn_unit_id];
  return ids.filter(Boolean).map(unitById).find(owns) || battle.units.find(owns);
}

// This is a shortcut to the normal inspector, never a recommended attack.
// Don't compute a path to every opponent just to choose the nearest portrait.
function nearbyRival(actor, battle) {
  if (!actor?.position) return null;
  let nearest;
  let distance = Infinity;
  for (const u of battle.units) {
    if (u.player_id === actor.player_id || u.player_id == null || u.is_summon || !visibleSubject(actor, u)) continue;
    const gap = Math.max(Math.abs(u.position.x-actor.position.x), Math.abs(u.position.y-actor.position.y));
    if (gap >= distance || !heroSpeech(actor, u, battle.units, battle.round_number)) continue;
    nearest = u;
    distance = gap;
  }
  return nearest;
}

// One snapshot may render repeatedly during pointer movement. Compute routes
// once per inspected pair and discard them when the server sends another view.
let cached;
export function currentReading(actor, subject, battle, actions) {
  if (!visibleSubject(actor, subject)) return null;
  if (cached?.battle === battle && cached.actor === actor && cached.subject === subject
      && cached.actions === actions) return cached.reading;
  const speech = subject.occupied_cells?.length === 0 ? null
    : heroSpeech(actor, subject, battle.units, battle.round_number);
  const enemy = subject.player_id !== actor.player_id;
  if (!speech && enemy) return null;
  const {speaker, tips} = speech ?? {speaker:actor, tips:[]};
  const entries = tips.map((text, slot) => ({text, slot, speaker}));
  const choice = recommendedTip(actor, subject, battle, actions, speech);
  let first = choice.teamwork ? speech.index : choice.slot;
  if (choice.text && !choice.teamwork) entries[first] = {...entries[first], ...choice};
  let cue = enemy ? matchupAdvice(actor, subject, battle, actions)
    : teamworkAdvice(actor, subject, battle, actions);
  if (choice.teamwork && (!cue || choice.priority > cue.priority)) cue = choice;
  if (cue) {
    const entry = {...cue, speaker:enemy ? speaker : actor, teamwork:!enemy};
    if (enemy && subject.hero_code === "ellie" && cue.ward) {
      // The live warning covers the same attack-order rule as Ellie's first line.
      entries[0] = entry;
      first = 0;
    } else if (enemy && cue.tone === "danger" && cue.text.length <= 16) {
      // A short range check should not bump the hero-specific advice off page one.
      entries[first] = {...entry, ...entries[first], text:cue.text + entries[first].text};
    } else {
      entries.unshift(entry);
      const inspectingAlly = !enemy && subject.id !== actor.id && choice.priority < 90;
      first = inspectingAlly || cue.priority >= choice.priority ? 0 : first + 1;
    }
  }
  const reading = entries.length ? {subject, enemy, entries, first} : null;
  cached = {actor, subject, battle, actions, reading};
  return reading;
}

// Collect only on server transitions. A response prompt takes precedence, as
// do player choices. Keep at most one fresh result, never a backlog of dialogue.
let pending;
let beforeResponse;
export function syncAdviceEvent(previous) {
  const seat = manualSeat();
  if (!seat || !previous || advicePreference() !== "auto") {
    pending = null;
    beforeResponse = null;
    return;
  }
  // A player can spend minutes on a response. Compare with the final
  // positions and resources, then start the display timeout after resolution.
  if (isChainMode() || isDamageChoiceMode() || isRespawnMode()) {
    beforeResponse ??= previous;
    pending = null;
    return;
  }
  const event = eventAdvice(beforeResponse || previous, state.battle, viewerTeamId(), seat.player_id);
  beforeResponse = null;
  if (event) pending = {...event, expires:Date.now() + 9000};
}

let page;
let context;
let hoverKey;
let countdown;
let pointerInside = false;
let frame;
let speech;
let highlight;
let placedZoom;

function stopTimer() {
  if (!countdown) return;
  clearTimeout(countdown.timer);
  countdown.progress?.cancel();
  countdown = null;
}

function startTimer(finish, duration, track) {
  stopTimer();
  const progress = track && !globalThis.WujiangBattleFeedback?.reducedMotion?.()
    ? track.animate([{transform:"scaleX(0)"}, {transform:"scaleX(1)"}], {duration, fill:"forwards"}) : null;
  progress?.pause();
  countdown = {finish, remaining:duration, progress};
  syncAdviceTimer();
}

function pauseTimer() {
  if (!countdown?.expires) return;
  clearTimeout(countdown.timer);
  countdown.progress?.pause();
  countdown.remaining = Math.max(1400, countdown.expires - Date.now());
  countdown.expires = null;
}

// Unit details and the advice highlight can overlap while the pointer moves
// between them. Resume only after both readers have released the dialogue.
export function syncAdviceTimer() {
  if (!countdown || !speech?.isConnected) return;
  if (document.hidden || pointerInside || speech.matches(":has(:focus-visible)")
      || speech.children[0].dataset.caption || document.getElementById("hover-card")?.classList.contains("tactical-peek")
      || document.getElementById("attack-preview")?.hidden === false) {
    return pauseTimer();
  }
  if (countdown.expires) return;
  countdown.expires = Date.now() + countdown.remaining;
  countdown.progress?.play();
  countdown.timer = setTimeout(countdown.finish, countdown.remaining);
}

function dismiss() {
  page = null;
  stopTimer();
  pointerInside = false;
  highlight?.hide();
  cancelAnimationFrame(frame);
  const box = document.getElementById("turn-advice");
  if (box) box.hidden = true;
  if (speech) {
    stopBubble(speech.children[0].children[2]);
    speech.remove();
  }
}

// Mark at most two key phrases, starting with a skill. The text stays
// untouched for priority, range highlighting and live advice comparisons.
function spokenText(entry, subject) {
  const {text, speaker} = entry;
  const names = [subject, speaker].flatMap(unit => unit.skills || [])
    .map(item => item.name).filter(name => name?.length > 1 && text.includes(name))
    .sort((a,b) => b.length - a.length);
  const ranges = [];
  if (names.length) ranges.push([text.indexOf(names[0]),names[0]]);
  for (const amount of text.matchAll(/\d+(?:\.\d+)?(?:魔力点|魔|次|轮|回合|层|格|血|点伤害)|[一二两三四五六七八九十]点[攻守血魔]/g)) {
    if (ranges.every(([pos, word]) => amount.index >= pos + word.length || amount.index + amount[0].length <= pos)) {
      ranges.push([amount.index,amount[0]]);
    }
    if (ranges.length === 2) break;
  }
  return ranges.sort(([a],[b]) => b-a).reduce((s,[pos,word]) =>
    s.slice(0,pos) + "**" + word + "**" + s.slice(pos + word.length), text);
}

function makeSpeech() {
  const row = document.createElement("div");
  row.className = "hero-advice";
  const voice = document.createElement("div");
  voice.className = "advice-voice";
  voice.setAttribute("role", "status");
  voice.setAttribute("aria-atomic", "true");
  voice.setAttribute("aria-description", "点击或按回车显示全文，悬停、长按或聚焦可查看棋盘位置");
  highlight = bindHighlight(voice, () => page, pauseTimer, syncAdviceTimer);
  voice.append(document.createElement("b"), document.createElement("small"), document.createElement("span"));
  voice.addEventListener("click", () => finishBubble(voice.children[2]));
  voice.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      finishBubble(voice.children[2]);
    }
  });
  const next = document.createElement("button");
  next.type = "button";
  next.className = "ghost";
  const track = document.createElement("i");
  track.className = "advice-progress";
  track.setAttribute("aria-hidden", "true");
  const back = document.createElement("button");
  back.type = "button";
  back.className = "ghost advice-back";
  back.textContent = "‹";
  back.title = "上一条提示 · 在「记录」回看最近提示";
  back.setAttribute("aria-label", "上一条提示");
  const counter = document.createElement("button");
  counter.type = "button";
  counter.className = "ghost advice-rival";
  counter.textContent = "看对阵 ›";
  row.append(voice, next, track, back, counter);
  // Also pause on the page button and during a touch, before a long press
  // has had time to reveal the matching squares.
  row.addEventListener("pointerenter", () => { pointerInside = true; pauseTimer(); });
  const leave = () => { pointerInside = false; syncAdviceTimer(); };
  row.addEventListener("pointerleave", leave);
  row.addEventListener("pointercancel", leave);
  row.addEventListener("focusin", syncAdviceTimer);
  row.addEventListener("focusout", syncAdviceTimer);
  document.addEventListener("visibilitychange", syncAdviceTimer);
  return row;
}

// Point at the friendly speaker even while the player is inspecting an enemy.
function pointToSpeaker(box, rect) {
  delete speech.dataset.tail;
  const id = page.entries[page.index].speaker.id;
  const piece = [...box.parentElement.querySelectorAll(".board-piece")].find(p => p.dataset.unitId === String(id));
  const r = piece?.getBoundingClientRect();
  if (!r?.width || !r.height) return;
  const dx = (r.left+r.right-rect.left-rect.right)/2;
  const dy = (r.top+r.bottom-rect.top-rect.bottom)/2;
  const vertical = Math.abs(dy) >= Math.abs(dx);
  const length = vertical ? rect.width : rect.height;
  const relative = vertical ? dx : dy;
  speech.style.setProperty("--tail-position", Math.min(length-28,Math.max(28,length/2+relative)) + "px");
  speech.dataset.tail = vertical ? (dy > 0 ? "bottom" : "top") : (dx > 0 ? "right" : "left");
}

function rememberPage() {
  const [speaker, target] = speech.children[0].children;
  rememberAdvice(page.key, state.battle.round_number || 1, speaker.textContent + target.textContent, page.entries[page.index].text);
}

// Keep the current corner while it fits. Hover cards and the action menu
// can move independently of the room snapshot.
function place(box, inspecting) {
  if (!speech?.isConnected || !page) return;
  placedZoom = state.boardZoom;
  const stage = box.parentElement;
  const rect = stage.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const canvas = stage.closest(".battle-canvas");
  const obstacles = Array.from(canvas.querySelectorAll(
    ".board-piece, #action-wheel button, #board-alert:not(.hidden), #selection-tools:not([hidden]), #battle-right-rail.is-open, #chain-playback:not([hidden])"
    + ", .unit-mark-group, .battle-loss, .battle-action-cue, .combat-transition, .mount-health-badge, .peek-order span, #surrender-battle, #bp-focus, .field-inspector"
    + ", #hover-card:not(.is-empty), #attack-preview:not([hidden]), .chain-badge, #board .is-target, #board .is-selected"
  ), el => el.getBoundingClientRect()).filter(r => r.width && r.height && r.right > rect.left && r.left < rect.right
    && r.bottom > rect.top && r.top < rect.bottom);
  const choices = state.selectedActionCode ? Array.from(stage.querySelectorAll(
    "#board .is-preview, #board .is-move-stop, #board .is-secondary"), el => el.getBoundingClientRect()) : [];
  const prior = box.hidden ? null : box.getBoundingClientRect();
  if (speech.parentElement !== box) box.append(speech);
  box.hidden = false;
  let spot;
  for (const layout of ["normal","compact","passive","narrow"]) {
    const compact = layout !== "normal";
    const passive = layout === "passive" || layout === "narrow";
    if (passive && inspecting && !state.rightRailCollapsed && state.battleDockTab === "info") {
      const head = document.querySelector("#selected-card .unit-details-head");
      if (head?.offsetWidth) {
        box.hidden = true;
        head.after(speech);
        return rememberPage();
      }
    }
    box.classList.toggle("is-passive", passive);
    box.classList.toggle("is-narrow", layout === "narrow");
    box.classList.toggle("is-compact", compact);
    const {width, height} = box.getBoundingClientRect();
    const inset = compact ? 6 : 12;
    const gap = compact ? 4 : 12;
    const left = rect.left + inset;
    const right = rect.right - width - inset;
    const top = rect.top + inset;
    const bottom = rect.bottom - height - inset;
    const free = ([x,y]) => x >= left && x <= right && y >= top && y <= bottom
      && (passive || choices.every(r => r.right <= x || r.left >= x+width || r.bottom <= y || r.top >= y+height))
      && obstacles.every(r => r.right <= x-gap || r.left >= x+width+gap
        || r.bottom <= y-gap || r.top >= y+height+gap);
    const spots = [[left,top], [right,top], [right,bottom], [left,bottom]];
    if (prior) spots.unshift([prior.left,prior.top]);
    spot = spots.find(free);
    for (const r of obstacles) {
      if (spot) break;
      spot = [[left,r.bottom+gap],[right,r.bottom+gap],[left,r.top-height-gap],[right,r.top-height-gap],
        [r.right+gap,top],[r.right+gap,bottom],[r.left-width-gap,top],[r.left-width-gap,bottom]].find(free);
    }
    if (spot) break;
  }
  if (!spot) {
    box.classList.toggle("is-narrow", false);
    const {width, height} = box.getBoundingClientRect();
    const area = ([x,y]) => obstacles.reduce((sum,r) => sum
      + Math.max(0,Math.min(x+width,r.right)-Math.max(x,r.left))
      * Math.max(0,Math.min(y+height,r.bottom)-Math.max(y,r.top)), 0);
    const corners = [rect.left+6, rect.right-width-6].flatMap(x =>
      [[x,rect.top+6], [x,Math.max(rect.top,rect.bottom-height-6)]]);
    spot = corners.sort((a,b) => area(a)-area(b))[0];
  }
  box.style.left = (spot[0]-rect.left) + "px";
  box.style.top = (spot[1]-rect.top) + "px";
  const bounds = box.getBoundingClientRect();
  speech.toggleAttribute("data-high-caption", bounds.bottom > rect.bottom-42);
  pointToSpeaker(box, bounds);
  rememberPage();
}

function watchStage(box) {
  const stage = box.parentElement;
  const onMove = () => {
    if (!speech?.isConnected) return;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (speech.parentElement !== box) box.append(speech);
      place(box, speech.classList.contains("is-reading"));
    });
  };
  // Wheel events over a piece may scroll its skill text without moving the camera.
  stage.addEventListener("wheel", () => {
    if (placedZoom !== state.boardZoom) onMove();
  }, {passive:true});
  stage.addEventListener("pointerup", event => {
    if (stage.classList.contains("is-dragging") && !box.contains(event.target)) onMove();
  }, {capture:true});
  window.addEventListener("resize", onMove);
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(onMove).observe(stage);
}

function display(box, key, reading, inspecting, inspectRelated) {
  if (!speech) {
    speech = makeSpeech();
    watchStage(box);
  }
  const {entries, first, subject, enemy} = reading;
  const focus = entries[first].text;
  const same = page?.key === key && page.focus === focus && page.entries.length === entries.length;
  page = {...reading, key, focus, index:same ? page.index : first};
  const [voice, next, track, back, counter] = speech.children;
  const [speaker, target, line] = voice.children;
  const paint = () => {
    const entry = page.entries[page.index];
    const byline = entry.speaker.name + "说";
    const label = page.enemy ? " · 对阵 " + page.subject.name
      : entry.teamwork && entry.speaker.id !== page.subject.id ? " · 配合 " + page.subject.name : "";
    if (speaker.textContent !== byline) speaker.textContent = byline;
    if (target.textContent !== label) target.textContent = label;
    voice.toggleAttribute("data-writing",true);
    typeBubble(line, spokenText(entry,page.subject), {onDone:() => {
      voice.removeAttribute("data-writing");
      schedule();
    }});
    voice.toggleAttribute("data-landing", entry.tone === "move" && !!entry.cells?.length);
    next.textContent = (page.index + 1) + "/" + page.entries.length + " ›";
    next.title = (page.enemy ? "下一条应对建议" : "下一条用法") + " · 悬停暂停轮播";
    next.setAttribute("aria-label", next.title + "，当前第" + (page.index + 1) + "条，共" + page.entries.length + "条");
  };
  // Polling can replace board cells without changing the current sentence.
  const hideNext = !inspecting || entries.length < 2;
  const rival = inspectRelated && !inspecting && !reading.event && nearbyRival(subject, state.battle);
  if (same && speech.isConnected && speech.classList.contains("is-reading") === inspecting && next.hidden === hideNext
      && counter.dataset.rival === (rival?.id || "") && line.textContent === entries[page.index].text) {
    highlight.refresh();
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => place(box, inspecting));
    return;
  }
  stopTimer();
  highlight.hide();
  cancelAnimationFrame(frame);
  speech.dataset.subjectId = subject.id;
  speech.classList.toggle("is-reading", inspecting);
  speech.classList.toggle("is-counter", !!enemy);
  speech.classList.toggle("is-result", !!reading.event);
  back.hidden = next.hidden = hideNext;
  counter.dataset.rival = rival?.id || "";
  counter.hidden = !rival;
  if (rival) {
    counter.title = "查看如何应对" + rival.name + "，也可直接点其他敌将";
    counter.setAttribute("aria-label", "看对阵提示 · " + rival.name);
    counter.onclick = () => {
      const actor = manualActor();
      const other = unitById(rival.id);
      if (actor?.id === subject.id && !state.selectedActionCode && other?.player_id !== actor.player_id
          && visibleSubject(actor, other)) inspectRelated(other.id);
    };
  } else counter.onclick = null;
  // Leave the opening line up. A result briefly replaces it, then yields to
  // the current situation without waiting for another input or room update.
  const schedule = () => {
    if (reading.event) startTimer(() => {
      pending = null;
      refreshAdvice();
    }, 6500);
    else if (!next.hidden && speech.isConnected) {
      startTimer(() => advance(1), Math.min(11000, Math.max(6500, line.textContent.length * 200)), track);
    }
  };
  function advance(direction) {
    if (!speech.isConnected || state.screen !== "battle") return dismiss();
    stopTimer();
    highlight.hide();
    const height = speech.offsetHeight;
    page.index = (page.index + direction + page.entries.length) % page.entries.length;
    paint();
    if (speech.parentElement === box) {
      if (speech.offsetHeight !== height) return place(box, true);
      pointToSpeaker(box,box.getBoundingClientRect());
    }
    rememberPage();
  }
  voice.setAttribute("aria-live", hideNext ? "polite" : "off");
  next.onclick = () => advance(1);
  back.onclick = () => advance(-1);
  if (speech.parentElement !== box) box.append(speech);
  paint();
  frame = requestAnimationFrame(() => place(box, inspecting));
}

// Hover can change without a room render. Re-evaluate once per change of
// subject/card, never on every pixel traversed inside a square.
export function syncAdviceHover() {
  if (!context || context.battle !== state.battle || state.screen !== "battle") return;
  const card = document.getElementById("hover-card");
  const attack = document.getElementById("attack-preview");
  const target = !attack?.hidden && attack?.dataset?.targetId;
  const key = [state.hoveredUnitId, state.hoveredActionCode, target,
    card?.classList.contains("is-empty"), card?.dataset.viewKey].join("|");
  if (key === hoverKey) return;
  hoverKey = key;
  syncAdviceTimer();
  refreshAdvice();
}

function refreshAdvice() {
  if (context?.battle === state.battle) renderHeroAdvice(context.unit, context.inspectRelated);
}

export function renderHeroAdvice(unit, inspectRelated) {
  const box = document.getElementById("turn-advice");
  if (!box) return;
  const preference = advicePreference();
  const seat = manualSeat();
  const {room, battle} = state;
  const session = room && preference !== "off" && !state.historicalMatchId && !state.replayMode
    ? JSON.stringify([room.room_id, room.match_id, room.viewer_player_id, room.viewer_team_id]) : null;
  syncAdviceRecap(session);
  const inspecting = !state.rightRailCollapsed && state.battleDockTab === "info" && !!unit;
  if (!seat || preference !== "auto" || pending?.expires <= Date.now()) pending = null;
  if (!seat || preference === "off" || (preference === "inspect" && !inspecting)
      || state.screen !== "battle" || state.connectionLostAt) {
    context = null;
    return dismiss();
  }
  context = {unit, inspectRelated, battle};
  const active = manualActor();
  const actor = active || companion(seat, battle);
  if (!actor) return dismiss();
  const turn = JSON.stringify([session, battle.turn_number, actor.id]);
  const chain = battle.pending_chain;
  const choosing = Boolean(state.selectedActionCode || chain || isDamageChoiceMode() || isRespawnMode());
  if (pending && !inspecting && !choosing) {
    const speaker = unitById(pending.speakerId);
    if (speaker?.player_id === viewerTeamId() && visibleSubject(actor, speaker)) {
      return display(box, turn + "/event", {
        subject:speaker, first:0, event:true, entries:[{...pending, speaker, caption:"事件位置"}],
      }, false);
    }
    pending = null;
  }

  // During responses use only public matchup lines. The normal-turn action
  // bundle can give misleading advice about attacks or movement at this point.
  const actions = active && bundleFor(active.id)?.actions;
  const chosen = state.selectedActionCode;
  // A skill option needs the matchup, not a recommendation to use a
  // different attack. Keep full live predictions when aiming an attack.
  const relevant = !chosen || actions?.actions?.some(a => a.code === chosen && a.kind === "attack");
  const read = subject => subject && currentReading(actor, subject, battle, relevant ? actions : null);
  const preview = document.getElementById("attack-preview");
  const hovered = !preview?.hidden && preview?.dataset?.targetId || state.hoveredUnitId;
  const payload = state.selectedActionCode && state.stagedPayload;
  const candidates = [hovered, payload?.targetUnitId, payload?.targetUnitIds?.at(-1),
    chain?.queued_action?.actor_id, chain?.current_unit_id, battle.active_turn_unit_id];
  let advice = inspecting && read(unit);
  for (const id of candidates) {
    if (advice) break;
    const target = id && unitById(id);
    if (target && target.player_id != null && target.player_id !== actor.player_id) advice = read(target);
  }
  if (!advice && active && !choosing) advice = read(actor);
  if (!advice) advice = read(nearbyRival(actor, battle)) || read(actor) || read(companion(seat, battle));
  if (!advice) return dismiss();
  const shortcut = active && !choosing && !inspecting && advice.subject === active ? inspectRelated : null;
  display(box, turn + "/" + advice.subject.id, advice, inspecting || advice.enemy, shortcut);
}
