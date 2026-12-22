// Order belongs to the scheduled actor. A reaction temporarily changes who
// provides input, never which turn is in progress.
import { $ } from "../core/dom.js";
import { state } from "../core/state.js";
import { battleTeamLabel } from "./teams.js";
import { scrollTacticalPeek } from './tactical-peek.js';

export function visibleTurns(battle = state.battle, room = state.room) {
  if (!battle || battle.winner) return [];
  const units = new Map((battle.units || []).map(unit => [unit.id, unit]));
  const seats = new Map((room?.seats || []).map(seat => [Number(seat.player_id), seat]));
  const army = battle.is_army_turn || battle.army?.is_army_turn;
  // Old replays have no projected order. Only use IDs that resolve in this view.
  const slots = battle.turn_preview ?? [
    army ? {kind:"army", team_id:battle.army?.army_turn_player_id ?? battle.active_player}
      : {unit_id:battle.control_handoff_unit_id || battle.active_turn_unit_id},
    ...(units.has(battle.next_turn_unit_id) ? [{unit_id:battle.next_turn_unit_id}] : []),
  ];
  return slots.map(slot => {
    const extra = Boolean(slot.extra);
    const base = {unitId:null, seatId:null, teamId:null, player:"", mine:false, extra};
    if (slot.kind === "army") return {...base, kind:"army", teamId:slot.team_id, name:"军队"};
    const unit = units.get(slot.unit_id);
    const ambiguous = !battle.turn_preview && unit && battle.units.some(other => other.id !== unit.id
      && other.player_id === unit.player_id && other.owner_seat_id === unit.owner_seat_id && other.name === unit.name);
    if (slot.kind === "unknown" || !unit || ambiguous) return {...base, kind:"unknown", name:"未公开"};
    const seatId = Number(slot.seat_id ?? unit.owner_seat_id) || null;
    const seat = seats.get(seatId);
    const mine = seatId !== null && seatId === Number(room?.viewer_player_id);
    const control = seat?.is_ai ? "AI" : seat?.ai_takeover || seat?.is_ai_controlled
      || seat?.controller_type === "ai" || (mine && room.viewer_ai_takeover) ? "托管" : "";
    return {kind:"hero", unitId:unit.id, teamId:unit.player_id, seatId, name:unit.name, extra,
      player:seat?.name || (seatId ? "席位 " + seatId : ""), mine, control};
  });
}

function turnNode(tag, cls, text = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}

function turnItem(entry, index, full) {
  const rank = !index ? "当前" : index === 1 ? "下一位" : "+" + index;
  const btn = turnNode("button", "turn-item");
  btn.type = "button";
  btn.disabled = !entry.unitId;
  if (entry.unitId) btn.dataset.unitId = entry.unitId;
  if (!index) btn.setAttribute("aria-current", "step");
  const team = entry.teamId ? battleTeamLabel(entry.teamId) : "";
  const name = turnNode("b", "turn-name", entry.name);
  const who = turnNode("small", "turn-owner");
  if (team) who.append(turnNode("span", "turn-team team-" + entry.teamId, team));
  if (entry.player) who.append(turnNode("span", "turn-player", entry.player));
  if (entry.mine) who.append(turnNode("i", "turn-self", "你"));
  if (entry.control) who.append(turnNode("i", "turn-control", entry.control));
  const id = turnNode("span", "turn-identity");
  id.append(name, who);
  btn.append(turnNode("span", "turn-rank", rank), id);
  if (entry.extra) btn.append(turnNode("i", "turn-extra", "额外"));
  const text = [index > 1 ? "后续第 " + index + " 位" : rank, entry.extra && "额外回合", entry.name,
    team, entry.player, entry.mine && "你", entry.control, entry.unitId && "查看详情"].filter(Boolean).join(" · ");
  btn.setAttribute("aria-label", text);
  if (full && entry.seatId) btn.append(turnNode("small", "turn-seat", entry.seatId + " 号"));
  return btn;
}

let lastOrder = "";
let lastTurn = "";
let pointing = "";
let marked = "";
export function turnHoverId() { return pointing; }

export function markTurnUnit(id) {
  if (marked === id) return;
  marked = id;
  for (const item of $("turn-bar")?.querySelectorAll?.("[data-unit-id]") || []) {
    item.classList.toggle("is-view", item.dataset.unitId === id);
  }
}

function expandOrder(open) {
  $("turn-order").hidden = !open;
  $("turn-expand").setAttribute("aria-expanded", String(open));
  if (open) {
    $("turn-order").scrollTop = 0;
    $("turn-list").scrollTop = 0;
  }
}

export function bindTurnBar(hover, inspect) {
  bindRoundRuleTooltip();
  const bar = $("turn-bar");
  if (!bar) return;
  const point = id => {
    if (pointing === id) return;
    pointing = id;
    hover();
  };
  const itemAt = node => node?.closest?.(".turn-item[data-unit-id]");
  bar.addEventListener("wheel", event => {
    if (pointing && itemAt(event.target)?.closest("#turn-track")) scrollTacticalPeek(event);
  }, {passive:false});
  bar.addEventListener("pointerover", event => {
    if (event.pointerType !== "touch") point(itemAt(event.target)?.dataset.unitId || "");
  });
  bar.addEventListener("pointerleave", () => point(""));
  bar.addEventListener("focusin", event => {
    if (event.target.matches(":focus-visible")) point(itemAt(event.target)?.dataset.unitId || "");
  });
  bar.addEventListener("focusout", () => point(""));
  $("turn-expand").addEventListener("click", () => expandOrder($("turn-order").hidden));
  bar.addEventListener("click", event => {
    const item = itemAt(event.target);
    if (!item) return;
    const fromList = $("turn-order").contains(item);
    expandOrder(false);
    if (fromList) {
      point("");
      $("turn-expand").focus({preventScroll:true});
    }
    inspect(item.dataset.unitId);
  });
  document.addEventListener("pointerdown", event => {
    if (!$("turn-order").hidden && !bar.contains(event.target)) expandOrder(false);
  }, true);
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || $("turn-order").hidden) return;
    // Closing the order must not cancel a partially selected path or skill.
    event.preventDefault();
    event.stopPropagation();
    expandOrder(false);
    point("");
    $("turn-expand").focus({preventScroll:true});
  }, true);
}

function waitState(room, battle, now) {
  if (state.connectionLostAt) return {label:"重连中", busy:true};
  if (state.battleSubmitting) return {label:state.battleSubmission || "提交中", busy:true};
  if (state.replayMode || room?.simulation?.paused) return {};
  const action = room?.simulation?.pending_action;
  if (action?.actor_is_ai) {
    // Keep the action name visible while its destination or area is lit.
    const paths = action.path?.length;
    const label = paths > 1 && action.action_type === "move"
      ? "移动 " + Math.min(paths, action.visible_count || 0) + "/" + paths
      : {move:"AI 移动", attack:"AI 普攻", skill:"AI 施技", end_turn:"AI 收尾", chain_react:"AI 响应",
      chain_skip:"AI 跳过"}[action.action_type] || "AI 行动";
    const detail = [action.actor_name, action.display_name, action.phase === "confirm" && "等待结算"].filter(Boolean);
    return {label, busy:true, detail:detail.join(" · ")};
  }
  const seat = room?.seats?.find(s => room.active_seat_id != null && s.player_id === room.active_seat_id);
  const prompt = battle.pending_chain || battle.pending_damage_choice || battle.pending_respawn;
  if (seat?.is_ai || seat?.ai_takeover || seat?.is_ai_controlled || seat?.controller_type === "ai"
      || (!seat && !prompt && now.control)) {
    return {label:prompt ? "AI 响应" : "AI 思考", busy:true};
  }
  if (seat && room.viewer_player_id != null && seat.player_id !== room.viewer_player_id) {
    if (battle.pending_chain && !battle.pending_damage_choice) return {label:"等玩家响应"};
    if (prompt) return {label:"等玩家选择"};
    if (room.viewer_team_id == null || seat.team_id == null) return {label:"等待玩家"};
    return {label:seat.team_id === room.viewer_team_id ? "等待队友" : "等待对手"};
  }
  return {};
}

export function battleWaitPhase(room, battle, now) {
  return waitState(room, battle, now).label || "";
}

function roundVerdict(chessVerdict) {
  const counted = "召唤物和分身也计入，放逐中的单位不计。";
  return chessVerdict ? chessVerdict + "\n" + counted
    : "场上存活单位最多的一方获胜。" + counted + "并列第一时，在并列队伍中随机判胜。";
}

function bindRoundRuleTooltip() {
  const tip = $("round-rule-tooltip");
  if (!tip) return;
  const clock = node => node?.closest?.("[data-round-limit]");
  let anchor, point;
  function hide() {
    if (!anchor) return;
    anchor.removeAttribute("aria-describedby");
    observer?.disconnect();
    window.removeEventListener("resize", hide);
    anchor = point = null;
    tip.hidden = true;
  }
  function show(target, pointer) {
    if (!target) return hide();
    if (target !== anchor) {
      hide();
      anchor = target;
      anchor.setAttribute("aria-describedby", tip.id);
      observer?.observe(anchor);
      window.addEventListener("resize", hide);
    }
    point = pointer;
    const {roundLimit, chessVerdict} = anchor.dataset;
    tip.textContent = `第 ${roundLimit} 轮结束时如何判胜\n${roundVerdict(chessVerdict)}\n剩余轮数含本轮。`;
    tip.hidden = false;
    const rect = (anchor.closest(".turn-round") || anchor).getBoundingClientRect();
    const x = (rect.left + rect.right - tip.offsetWidth) / 2;
    const y = rect.bottom + 8 + tip.offsetHeight <= window.innerHeight - 10
      ? rect.bottom + 8 : rect.top - 8 - tip.offsetHeight;
    tip.style.left = Math.max(10, Math.min(x, window.innerWidth - tip.offsetWidth - 10)) + "px";
    tip.style.top = Math.max(10, y) + "px";
  }
  // Chess replaces the counter when a new battle snapshot arrives. Reattach
  // to the label under the pointer without waiting for another mouse move.
  const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => {
    if (!anchor) return;
    if (anchor.isConnected && anchor.getClientRects().length) show(anchor, point);
    else if (point) show(clock(document.elementFromPoint(point.x, point.y)), point);
    else hide();
  });
  document.addEventListener("pointerover", event => {
    if (event.pointerType === "touch") return;
    const target = clock(event.target);
    // A hybrid device can report the parked mouse right after a tap.
    if (point?.pointerType === "touch" && !target) return;
    show(target, event);
  });
  document.addEventListener("pointerleave", event => {
    if (event.pointerType !== "touch") hide();
  });
  document.addEventListener("pointerdown", event => {
    const target = clock(event.target);
    if (event.pointerType === "touch") show(target === anchor ? null : target, event);
    else if (!target) hide();
  }, true);
  document.addEventListener("focusin", event => {
    if (event.target.matches(":focus-visible")) show(clock(event.target));
  });
  document.addEventListener("focusout", event => { if (!point && event.target === anchor) hide(); });
  document.addEventListener("keydown", event => { if (event.key === "Escape") hide(); });
  window.addEventListener("blur", hide);
}

// A hero action, a response and a full rotation are different clocks. Old
// snapshots and custom encounters can still cap individual hero turns.
export function battleRoundProgress(battle) {
  const limit = Number(battle?.round_limit || 0);
  if (limit <= 0) return null;
  const current = Math.min(limit, Math.max(1, Number(battle.round_number || 1)));
  const remaining = battle.winner ? 0 : Number(battle.rounds_remaining ?? (limit - current + 1));
  const label = `第 ${current}/${limit} 轮`;
  const countdown = remaining === 1 ? "最后一轮" : `剩 ${remaining} 轮`;
  const rule = `剩余轮数含本轮。第 ${limit} 轮结束时，${roundVerdict()}`;
  return {label, remaining, countdown, rule, limit};
}

export function renderTurnBar() {
  const bar = $("turn-bar");
  if (!bar) return;
  const battle = state.battle;
  // Finishing an exercise can leave a live turn in the final board snapshot.
  const lesson = state.room?.tutorial;
  const review = !!(battle && state.screen === "battle" && !state.replayMode && lesson?.lesson_id && lesson.completed_at);
  const entries = state.screen === "battle" && !review ? visibleTurns() : [];
  bar.hidden = !review && !entries.length;
  bar.classList.toggle("is-lesson-review", review);
  bar.setAttribute("aria-label", review ? "教学结果" : "回合顺序");
  if (!entries.length) {
    if (lastOrder) {
      expandOrder(false);
      $("turn-track").replaceChildren();
      $("turn-list").replaceChildren();
      lastOrder = lastTurn = pointing = "";
    }
    if (review) {
      const number = $("turn-number");
      number.textContent = "✓ 本关完成";
      number.tabIndex = -1;
      delete number.dataset.roundLimit;
      $("turn-remaining").hidden = true;
      const phase = $("turn-phase");
      phase.classList.toggle("is-pending", false);
      phase.classList.toggle("is-mine", false);
      phase.title = "";
      const message = "棋盘仅供查看，点武将看详情";
      if (phase.textContent !== message) phase.textContent = message;
    }
    return;
  }
  const now = entries[0];
  const number = battle.turn_number || Number(battle.completed_turns || 0) + 1;
  const progress = battleRoundProgress(battle);
  const turnLimit = Number(battle.turn_timeout_limit || 0);
  const legacy = "第 " + number + (turnLimit > 0 ? " / " + turnLimit : "") + " 回合";
  $("turn-number").textContent = progress?.label || legacy;
  $("turn-limit").textContent = progress ? `${progress.label} · ${progress.countdown}` : legacy;
  const remaining = $("turn-remaining");
  const rule = $("turn-round-rule");
  remaining.hidden = rule.hidden = !progress;
  remaining.textContent = progress?.countdown || "";
  rule.textContent = progress?.rule || "";
  for (const el of [$("turn-number"), remaining, $("turn-limit")]) {
    if (progress) el.dataset.roundLimit = String(progress.limit);
    else delete el.dataset.roundLimit;
  }
  $("turn-number").tabIndex = progress ? 0 : -1;
  remaining.classList.toggle("is-late", Boolean(progress && progress.remaining <= 3));
  remaining.classList.toggle("is-last", progress?.remaining === 1);
  const phase = $("turn-phase");
  const prompt = state.replayMode ? "回放中" : battle.pending_respawn ? "重返战场"
    : battle.pending_damage_choice ? "选择中" : battle.pending_chain ? "连锁中" : "";
  const mine = now.mine && !now.control && !prompt;
  const waiting = waitState(state.room, battle, now);
  const caption = waiting.label || prompt || (now.extra ? "额外回合" : mine ? "你的回合" : "行动中");
  phase.title = waiting.detail || "";
  if (phase.textContent !== caption) phase.textContent = caption;
  phase.classList.toggle("is-mine", mine && !waiting.label);
  phase.classList.toggle("is-pending", Boolean(waiting.busy));
  const turn = JSON.stringify([state.room?.match_id, number, now.unitId, now.teamId, now.extra]);
  const order = JSON.stringify(entries);
  if (lastOrder === order && lastTurn === turn) return;
  const track = $("turn-track");
  const list = $("turn-list");
  const changed = lastTurn && lastTurn !== turn;
  lastTurn = turn;
  lastOrder = order;
  marked = pointing = "";
  if (changed) expandOrder(false);
  // Keep recurring turns in the complete list. In the strip spend that
  // space on distinct upcoming actors, unless a repeat is an extra turn.
  const repeat = entries.findIndex((entry, i) => i > 1 && now.unitId && !now.extra
    && !entry.extra && entry.unitId === now.unitId);
  const compact = entries.slice(0, repeat < 0 ? 5 : Math.min(repeat, 5));
  track.replaceChildren(...compact.map((entry, i) => turnItem(entry, i, false)));
  list.replaceChildren(...entries.map((entry, i) => turnItem(entry, i, true)));
  if (changed && !globalThis.WujiangBattleFeedback?.reducedMotion?.()
      && !globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
    track.animate?.([{opacity:.68, transform:"translateX(9px)"}, {opacity:1, transform:"none"}], {duration:175, easing:"ease-out"});
  }
}
