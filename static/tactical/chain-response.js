import { responseTip, placeTrainingTip } from './training-hints.js';
// Human controls only. The active seat's reaction bundle is authoritative.
// Never offer choices from another seat's options_by_unit.
import { $ } from "../core/dom.js";
import { state } from "../core/state.js";
import { canInteract, isDamageChoiceMode, isGameOver, isReplayMode, isRespawnMode,
  selectedUnit, unitById, viewerHasTurn, backstepFollowUpTargetIds, stagedBackstepRetreatCell, stagedBackstepTargetId } from "../core/net.js";
import { displayActions, selectedAction, trimNumber } from "./vfx.js";
import { actionNeedsTarget, actionTitle, canCompleteTargetSelection, multiUnitSelection,
  stagedMultiTargetIds, unitIsSelectableTarget } from "./targeting.js";
import { chainKey, expectedOrder, hideChainPlayback } from "./chain-order.js";
import { chainSourceStats, chainTargets, renderChainTargets, responseTargets, shieldChoice,
  shieldSelfPick, shieldTraitNote } from './chain-targets.js';
import { selectionOutcome } from './outcome-preview.js';
import { bindResponseAim } from './action-aim.js';

export function visibleChain() {
  if (state.screen !== "battle" || isGameOver() || isRespawnMode() || isDamageChoiceMode() || isReplayMode()) return null;
  return state.battle?.pending_chain || null;
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
}

function visibleNames(ids) {
  return (ids || []).map(id => unitById(id)?.name).filter(Boolean);
}

function shortNames(ids) {
  const list = visibleNames(ids);
  return list.length > 1 ? list[0] + "等" + list.length + "名" : list[0];
}

function compactEffect(description, speed, price) {
  // Only trim leading metadata that is printed separately on this card.
  const normalize = text => text.replace(/\s/g, "").replace(/^费/, "");
  const metadata = [speed, price].filter(Boolean).map(normalize);
  let effect = description.replace(/^被动技能[：:]\s*/, "");
  while (effect) {
    const prefix = effect.match(/^([^，；]+)[，；]\s*/);
    if (!prefix || !metadata.includes(normalize(prefix[1]))) break;
    effect = effect.slice(prefix[0].length);
  }
  return effect || description;
}

function details(label, text) {
  const section = el("details", "cr-details");
  section.append(el("summary", "", label), el("p", "", text));
  return section;
}

export function friendlyFire(action, actor) {
  // Secondary targets are not necessarily hostile (e.g. a protective aura).
  if (action?.code !== "counter" || !actor?.position || actor.banished || actor.alive === false) return [];
  return (action.preview?.secondary_target_unit_ids || []).map(unitById)
    .filter(unit => unit?.position && !unit.banished && unit.alive !== false
      && unit.id !== actor.id && unit.player_id === actor.player_id);
}

function baseDamageRange(hits) {
  const damage = hits.map(hit => hit.damage);
  const low = Math.min(...damage);
  const high = Math.max(...damage);
  return "预计基础伤害 " + (low === high ? low : low + "–" + high);
}

export function responseWarning(action, ids = []) {
  const preview = action?.preview;
  if (action?.code === "evasion" && preview?.resets_attack) return "完全躲开后，对方本回合普攻次数重置";
  if (!preview?.shield_break) return "";
  const recipients = ids.length ? ids : preview.target_unit_ids || [];
  const hits = recipients.map(id => preview.shield_break[id]).filter(Boolean);
  if (!hits.length) return "";
  const full = hits.every(hit => hit.pierce === "full");
  const half = hits.every(hit => hit.pierce === "half");
  const reason = full ? "破魔贯穿 1 层盾" : half ? "半破魔碎盾，攻 −1" : "存在破盾风险";
  if (hits.length !== recipients.length) return hits.length + " 名目标有破盾风险";
  if (!hits.every(hit => Number.isFinite(hit.damage))) {
    return (full ? "破魔" : half ? "半破魔" : "技能") + "可能击碎护盾，仍可能受伤";
  }
  const {power, defense, damage} = hits[0];
  if (hits.every(hit => hit.power === power && hit.defense === defense && hit.damage === damage)) {
    return reason + " · 攻 " + power + " 对守 " + defense + "，预计基础伤害 " + damage;
  }
  return reason + " · " + baseDamageRange(hits);
}

export function evasionHint(preview, target) {
  if (!preview?.outside_cells) return "选择回避落点，能否躲开取决于实际结算";
  const outside = preview.outside_cells;
  if (!target) {
    if (!outside.length) return "所有落点仍在原攻击范围内，无法脱离";
    return outside.length === preview.cells.length ? "✓ 所有落点均可脱离原攻击范围"
      : "✓ 脱离原攻击范围 · ! 仍在范围内";
  }
  if (!outside.some(cell => cell.x === target.x && cell.y === target.y)) return "! 仍在原攻击范围内，可能受击";
  return preview.resets_attack ? "✓ 脱离原范围，对方普攻次数将重置" : "✓ 脱离原攻击范围";
}

function optionCard(action, actor, entry, source, pick) {
  const card = el("div", "cr-option");
  const button = el("button", "cr-pick");
  button.type = "button";
  button.dataset.reaction = action.code;
  bindResponseAim(button);
  button.dataset.source = source?.unit_id || "";
  const head = el("span", "cr-pick-title");
  head.append(el("strong", "", entry.name + (source ? " · " + source.name + "来源" : "")));
  const speed = action.chain_speed ? "连锁速度 " + action.chain_speed : entry.timing;
  const price = entry.cost || (action.code === "counter" ? "不耗魔" : "");
  const meta = el("small", "cr-cost", [speed,price].filter(Boolean).join(" · "));
  const shield = shieldChoice(action, actor);
  const effect = shield?.effect || compactEffect(action.description || entry.original || "", speed, price);
  button.append(head, meta);
  if (shield) button.append(el("b", "cr-protects", shield.label));
  const warning = responseWarning(action) || (shield && shieldTraitNote(visibleChain()?.queued_action));
  if (warning) button.append(el("b", "cr-warn", "⚠ " + warning));
  button.append(el("span", "cr-effect", effect));
  const friends = friendlyFire(action, actor);
  if (friends.length) button.append(el("b", "cr-warn", "⚠ 可能误伤 " + friends.map(u => u.name).join("、")));
  button.onclick = () => {
    if (!canInteract() || !visibleChain() || actor.id !== selectedUnit()?.id) return;
    const live = displayActions().find(a => a.code === action.code);
    if (!live) return;
    const self = source ? "" : shieldSelfPick(live, selectedUnit(), visibleChain());
    pick(live, button.dataset.source, self);
  };
  card.append(button);
  const extra = [entry.resources, entry.original && entry.original !== effect ? entry.original : ""]
    .filter(Boolean).join("　");
  if (action.preview?.shield_break && action.preview.target_unit_ids?.length > 1) {
    const estimates = action.preview.target_unit_ids.flatMap(id => {
      const unit = unitById(id);
      const text = responseWarning(action, [id]);
      return unit && text ? [unit.name + " · " + text] : [];
    });
    if (estimates.length) card.append(details("各目标破盾预估", estimates.join("\n")));
  }
  if (extra && extra !== entry.cost) card.append(details("技能详情", extra));
  return card;
}

function renderChainTurn(panel, chain, text) {
  const turn = panel.querySelector(".cr-turn");
  const stats = chainSourceStats(chain.queued_action);
  // Refresh the amounts without resetting scroll, focus or the chosen reaction.
  const key = JSON.stringify([text, stats]);
  if (turn.dataset.key === key) return;
  turn.dataset.key = key;
  const info = stats ? el("small", "cr-origin", "发起方") : el("span", "", "连锁");
  if (stats) info.append(el("b", "cr-attack", "攻 " + stats.attack), el("b", "cr-mana", "魔 " + stats.mana));
  turn.replaceChildren(el("strong", "", text), info);
}

function threat(panel, chain, prompt, targets) {
  const action = chain.queued_action || {};
  const actor = unitById(action.actor_id);
  const target = targets.length > 1 ? targets.length + " 名目标" : targets[0]?.name;
  const labels = panel.querySelector(".cr-threat");
  const title = action.display_name || "行动";
  labels.replaceChildren(el("b", "", actor?.name || "未知来源"), el("span", "", title));
  if (target) labels.append(el("i", "", "→"), el("b", "", target));
  const source = panel.querySelector(".cr-source");
  source.replaceChildren();
  const full = [prompt(chain), targets.length > 1 ? "目标　" + targets.map(u => u.name).join("、") : ""]
    .filter(Boolean).join("\n");
  if (full) {
    if (action.action_type === "attack" || targets.length > 1 || full.length > 78) source.append(details("原行动详情", full));
    else source.textContent = full;
  }
}

function renderOrder(panel, chain, selected) {
  const node = panel.querySelector(".cr-order");
  const rows = expectedOrder(chain, selected && actionTitle(selected));
  const later = visibleNames((chain.pending_reactor_ids || []).filter(id => id !== chain.current_unit_id)).join("、");
  const key = JSON.stringify([rows, later]);
  if (node.dataset.key === key) return;
  node.dataset.key = key;
  const summary = panel.querySelector(".cr-sequence");
  summary.textContent = "预计　" + rows.map(row => row.name).join(" → ");
  summary.setAttribute("aria-expanded", "false");
  summary.onclick = () => {
    const open = summary.getAttribute("aria-expanded") !== "true";
    summary.setAttribute("aria-expanded", String(open));
    const scroll = panel.querySelector(".cr-scroll");
    if (open) summary.dataset.returnScroll = String(scroll.scrollTop);
    scroll.scrollTop = open ? 0 : Number(summary.dataset.returnScroll || 0);
  };
  const heading = el("div", "cr-order-head", "预计结算顺序");
  const steps = el("ol", "cr-steps");
  for (const step of rows) {
    const item = el("li", step.label === "预选" ? "is-proposed" : "");
    item.append(el("span", "", step.label), el("b", "", step.name), el("small", "", unitById(step.actor)?.name));
    steps.append(item);
  }
  node.replaceChildren(heading, steps);
  if (later) node.append(el("p", "cr-later", "待响应　" + later));
}

export function responseHint(action, ready) {
  if (!action) return "选择技能预览效果，确认后才会施放";
  const quote = ready && selectionOutcome(action, selectedUnit());
  const withCost = text => [quote?.cost, text].filter(Boolean).join(" · ");
  if (action.code === "evasion") return withCost(evasionHint(action.preview, state.stagedPayload?.chainTarget));
  if (action.code === "backstep_shot") {
    if (!stagedBackstepRetreatCell(action)) return "请选择直线 2 格的撤步落点";
    if (!backstepFollowUpTargetIds(action).some(id => unitIsSelectableTarget(unitById(id)))) {
      return withCost("此处无法反击，再点落点可重选");
    }
    const target = unitById(stagedBackstepTargetId(action));
    return withCost(target ? "撤步后反击 " + target.name + "，再点目标可取消反击" : "已选落点，可点攻击者追加反击");
  }
  const multi = multiUnitSelection(action);
  const ids = stagedMultiTargetIds(action);
  if (multi && ids.some(id => !action.preview.target_unit_ids?.includes(id))) {
    return "可选目标已变化，请撤销后重新选择";
  }
  if (action.code==="light_wall" && state.room?.tutorial?.lesson_id) {
    const max=action.preview.target_unit_ids.length;
    if (!ids.length) return "点选受击者 · 每人 1 魔，临时盾 1 层";
    const names=ids.map(id=>unitById(id)?.name.split("。").at(-1)).join("、");
    const wall=unitById(state.battle.pending_chain?.current_unit_id)?.skills?.find(s=>s.code==="light_wall");
    if (wall) return `已选 ${ids.length}/${max} ${names} · 共 ${wall.mana_cost*ids.length} 魔 · 每人临时盾 1 层`;
  }
  if (multi && !ids.length && !multi.prompt && multi.max_targets > 1) {
    return "点选或拖选目标 · 最多 " + multi.max_targets + " 名";
  }
  if (multi && ids.length && !ready && ids.length < (multi.min_targets || 1)) {
    return "已选 " + ids.length + " 名，还需选择 " + (multi.min_targets - ids.length) + " 名";
  }
  const shield = shieldChoice(action, selectedUnit());
  const chosen = shield?.self && ids.length ? "已选自己"
    : shield?.unit && (shield.fixed || ids.length) ? shield.label
    : shortNames(ids) || unitById(state.stagedPayload?.chainTarget?.target_unit_id)?.name;
  if (ready) {
    if (friendlyFire(action, selectedUnit()).length) return "反击范围内有友军，请确认";
    const hits = (shield?.fixed ? [shield.unit.id] : ids).map(id => action.preview?.shield_break?.[id]).filter(Boolean);
    if (hits.length) {
      const count = ids.length > 1 ? "已选 " + ids.length + " 名" : chosen;
      const risk = (ids.length > 1 ? hits.length + " 名有" : "") + "破盾风险";
      const estimate = hits.every(hit => Number.isFinite(hit.damage)) ? baseDamageRange(hits) : "";
      return [count, quote?.cost, risk, estimate].filter(Boolean).join(" · ");
    }
    if (quote) {
      const label = ids.length > 1 && quote.effect ? "" : chosen;
      return [label, quote.cost, quote.effect].filter(Boolean).join(" · ");
    }
  }
  if (chosen) return "已选 " + chosen + (ready ? "" : "，请继续选择");
  if (!ready && actionNeedsTarget(action)) return action.preview?.selection?.prompt || "请在棋盘上选择高亮目标或格子";
  return friendlyFire(action, selectedUnit()).length ? "反击范围内有友军，请确认" : "已选 " + actionTitle(action) + "，可改选其他响应";
}

export function responseWait(seat, pending, actorId) {
  const action = actorId && pending?.actor_is_ai && pending.actor_id === actorId ? pending.action_type : "";
  if (action === "chain_skip") return "AI 将跳过响应";
  if (action === "chain_react") return "AI 已选响应";
  if (seat?.is_ai || seat?.ai_takeover || seat?.is_ai_controlled || seat?.controller_type === "ai") {
    return "AI 正在响应";
  }
  const name = seat?.name || (seat?.player_id ? "席位 " + seat.player_id : "");
  return "等待" + (name ? " " + name + " " : "") + "响应";
}

export function renderChainResponse({canCommand, describe, pick, prompt, detailOptions, inspect}) {
  const panel = $("chain-response");
  if (!panel) return;
  const chain = visibleChain();
  if (!chain) {
    panel.hidden = true;
    delete panel.dataset.window;
    return;
  }
  hideChainPlayback();
  const actor = unitById(chain.current_unit_id);
  const mine = Boolean(actor && canCommand(actor) && viewerHasTurn() && selectedUnit()?.id === actor.id);
  const choices = mine ? displayActions().filter(a => a.kind !== "chain_skip") : [];
  const active = mine && canInteract();
  const selected = mine ? selectedAction() : null;
  const ready = active && canCompleteTargetSelection();
  const presenter = actor?.name || "响应方";
  const seat = state.room?.seats?.find(s => s.player_id === (state.room.active_seat_id ?? actor?.owner_seat_id));
  const seatName = seat?.name || (seat?.player_id ? "席位 " + seat.player_id : "");
  const waiting = !mine && responseWait(seat, state.room?.simulation?.pending_action, actor?.id);
  const targets = chainTargets(chain.queued_action);
  const windowKey = chainKey(state.battle);
  const key = JSON.stringify([windowKey,mine,presenter,seatName,waiting,actor?.mana,targets.map(u => [u.id,u.name]),
    choices.map(a => [a.code,a.action_name,a.description,a.chain_speed,a.effect_source_options,a.preview?.secondary_target_unit_ids,
      a.preview?.target_unit_ids,a.preview?.selection?.max_targets,a.preview?.resets_attack,a.preview?.shield_break])]);
  panel.hidden = false;
  panel.classList.toggle("is-waiting", !mine);
  const options = panel.querySelector(".cr-options");
  renderChainTurn(panel, chain, mine ? "轮到你响应" : waiting);
  const single = state.stagedPayload?.chainTarget?.target_unit_id;
  const shield = shieldChoice(selected, actor);
  const picked = responseTargets(selected, actor, shield?.fixed ? [shield.unit.id]
    : single ? [single] : stagedMultiTargetIds(selected));
  renderChainTargets(panel, targets, !panel.dataset.window || panel.dataset.turn !== windowKey, detailOptions, picked);
  panel.dataset.turn = windowKey;
  if (panel.dataset.window !== key) {
    panel.dataset.window = key;
    threat(panel, chain, prompt, targets);
    const owner = panel.querySelector(".cr-actor");
    owner.hidden = mine && targets.length === 1 && targets[0].id === actor.id;
    const status = mine && actor.mana != null ? "魔力 " + trimNumber(actor.mana)
      : seat?.ai_takeover ? "AI 托管" : seat?.is_ai ? seatName : "正在选择";
    owner.replaceChildren(el("b", "", "响应 · " + presenter), el("span", "", status));
    options.replaceChildren();
    for (const action of choices) {
      const entry = describe(action, actor);
      for (const source of [null, ...(action.effect_source_options || [])]) {
        const card = optionCard(action, actor, entry, source, pick);
        inspect?.(card.querySelector(".cr-pick"), action.code);
        options.append(card);
      }
    }
    panel.querySelector(".cr-scroll").scrollTop = 0;
  }
  for (const button of options.querySelectorAll("button")) {
    const chosen = button.dataset.reaction === (selected?._copyWrapperCode || selected?.code)
      && button.dataset.source === (state.effectSourceChoiceId || "");
    button.setAttribute("aria-pressed", String(chosen));
    button.disabled = !active;
  }
  const scroll = panel.querySelector(".cr-scroll");
  placeTrainingTip(scroll, mine && responseTip(choices, unitById(chain.queued_action?.actor_id), targets),options);
  renderOrder(panel, chain, selected);
  panel.querySelector("footer").hidden = !mine;
  const confirm = $("chain-confirm");
  confirm.disabled = !ready;
  const retreat = selected?.code === "backstep_shot" && stagedBackstepRetreatCell(selected);
  confirm.textContent = retreat ? (stagedBackstepTargetId(selected) ? "撤步并反击" : "只撤步")
    : selected ? "确认" + actionTitle(selected) : "确认响应";
  confirm.onclick = () => {
    if (active && canCompleteTargetSelection() && selectedAction()?.code === selected?.code) $("complete-targeting").click();
  };
  const hint = panel.querySelector(".cr-hint");
  const text = state.battleSubmitting ? "正在提交…" : responseHint(selected,ready);
  if (hint.textContent !== text) hint.textContent = text;
}
