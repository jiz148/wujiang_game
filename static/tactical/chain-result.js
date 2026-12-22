// A reaction can be paid for several polls before it resolves. Remember
// public balances at the first observed prompt, never options or payloads.
import { $ } from '../core/dom.js';
import { describeCombatAction } from './combat-cues.js';

let opening = null;

function promptKey(battle) {
  const src = battle?.pending_chain?.queued_action;
  if (!src) return "";
  return JSON.stringify([battle.turn_number, src.actor_id, src.display_name, src.action_type,
    src.payload?.declaration_id, src.payload?.segment_index, src.target_unit_ids]);
}

function balances(battle) {
  return new Map((battle?.units || []).map(u => [u.id, {hp:u.hp, mana:u.mana}]));
}

function difference(label, start, end) {
  if (!Number.isFinite(start) || !Number.isFinite(end) || start === end) return "";
  const amount = Math.round(Math.abs(end - start) * 10000) / 10000;
  return label + (start > end ? " −" : " +") + (amount || "<0.0001");
}

// Only use the server's resolved attack and HP loss. The target's current
// defense may already have changed, and healing can hide damage in a net delta.
function hitDetails(hit) {
  const basis = Number.isFinite(hit.attack) && Number.isFinite(hit.defense)
    ? "攻 " + hit.attack + " 对守 " + hit.defense : "直接伤害";
  const adjusted = hit.base !== hit.actual ? " → " + hit.base : "";
  return basis + adjusted + (hit.blocked ? " · 完全格挡" : "") + " → 实伤 " + hit.actual;
}

const shieldDetails = {
  shield: "消耗 1 层盾，挡下本次效果",
  shield_break: "贯穿并打碎 1 层盾，继续结算",
  shield_half_break: "半破魔打碎 1 层盾，按攻结算时攻 −1",
};

// Never infer success from a declaration. For example a shield can absorb
// the hit before an already paid shield bash gets a chance to block it.
function defenseReceipts(previous, battle, events, group, targets, units, isolated) {
  const end = group.at(-1);
  const defenses = new Map();
  const reasons = new Map();
  for (const event of events.slice(events.indexOf(end) + 1)) {
    if (!["defense","damage","heal"].includes(event.action_type)) break;
    if (event.action_type !== "defense" || event.actor_id !== end.actor_id || event.display_name !== end.display_name) continue;
    for (const id of event.target_unit_ids || []) {
      if (!units.has(id)) continue;
      defenses.set(id, describeCombatAction(event, battle).action);
      const reason = shieldDetails[event.defense_reason];
      if (reason) reasons.set(id, [...(reasons.get(id) || []), reason]);
    }
  }
  // Some traits emit only a public log receipt. Require a fresh line and
  // a unique name; a namesake in this fight must not get the credit.
  const prior = previous?.logs || [];
  const logs = battle.logs || [];
  if (isolated && prior.length && logs[prior.length-1] === prior.at(-1)) {
    const recent = logs.slice(prior.length);
    for (const id of targets) {
      const name = units.get(id).name;
      if (defenses.has(id) || [...units.values()].filter(u => u.name === name).length !== 1) continue;
      if (group.some(e => e.actor_id === id && e.action_code === "shield_bash")
          && recent.includes(name + " 的盾击挡下下一次伤害。")) defenses.set(id, "盾击抵挡");
      else if (recent.some(line => line.startsWith(name + " 的【") && line.endsWith("】判定：完全格挡。"))) {
        defenses.set(id, "完全格挡");
      }
    }
  }
  return {defenses, reasons};
}

export function chainResult(previous, battle, events, groups, viewer) {
  const source = previous?.pending_chain?.queued_action;
  const oldKey = promptKey(previous);
  const key = promptKey(battle);
  const baseline = oldKey && oldKey === opening?.key ? opening.values : null;
  if (!key) opening = null;
  else if (opening?.key !== key) opening = {key, values:balances(oldKey === key ? previous : battle)};
  if (!events.length || (key && key === oldKey)) return null;
  const matches = e => source?.actor_id && e.actor_id === source.actor_id
    && e.action_type === source.action_type && e.display_name === source.display_name;
  // If everyone passed, the source can be the only event in the feed.
  let end = events.findLast(e => groups.has(e) && !e.action_type.startsWith("reaction_"));
  if (!end && !groups.size && source) {
    end = events.find(matches);
    if (end) groups.set(end, [end]);
  }
  if (!end) return null;
  const group = groups.get(end);
  // A single response update may also include later unrelated actions.
  // Only show observed net changes if that interval was isolated.
  const isolated = previous && previous.turn_number === battle.turn_number && !key &&
    events.every(e => groups.get(e) === group || ["defense","damage","heal"].includes(e.action_type));
  const before = isolated ? (matches(end) && baseline || balances(previous)) : null;
  const units = new Map([...(battle.destroyed_units || []), ...(battle.units || [])].map(u => [u.id,u]));
  const recipients = matches(end) ? source.reaction_target_unit_ids ?? end.target_unit_ids : end.target_unit_ids;
  const targets = [...new Set((recipients || []).filter(id => units.get(id)?.name))];
  const steps = group.filter(e => units.has(e.actor_id)).map(e => describeCombatAction(e, battle, viewer));
  if (!steps.length) return null;
  const {defenses, reasons} = defenseReceipts(previous, battle, events, group, targets, units, isolated);
  const hits = (end.metadata?.hits || []).filter(hit => end.target_unit_ids?.includes(hit.target_id)
    && units.has(hit.target_id) && Number.isFinite(hit.actual));
  const rows = [];
  for (const id of new Set([...targets, ...defenses.keys(), ...hits.map(hit => hit.target_id), ...(before?.keys() || [])])) {
    const unit = units.get(id);
    if (!unit?.name) continue;
    const prior = before?.get(id);
    const hp = difference("血", prior?.hp, unit.hp);
    const mana = difference("魔", prior?.mana, unit.mana);
    const sameHp = targets.includes(id) && Number.isFinite(unit.hp) && unit.hp === prior?.hp;
    const marks = [defenses.get(id), sameHp ? "血量未变" : hp, mana].filter(Boolean);
    const details = [...(reasons.get(id) || []), ...hits.filter(hit => hit.target_id === id).map(hitDetails)];
    if (!marks.length && !details.length) continue;
    const {actor} = describeCombatAction({actor_id:id, kind:"skill"}, battle, viewer);
    rows.push({id, actor, text:marks.join(" · "), details});
  }
  let title = end.display_name || "连锁结束";
  if (targets.length === 1 && rows[0]?.id === targets[0]) {
    const damage = hits.filter(hit => hit.target_id === targets[0]);
    const first = rows[0].text.split(" · ")[0];
    const total = damage.length ? "实伤 " + Math.round(damage.reduce((n, hit) => n + hit.actual, 0) * 10000) / 10000 : "";
    title = [rows[0].actor, total ? defenses.get(targets[0]) : first, total].filter(Boolean).join(" · ");
  } else if (targets.length > 1) {
    const defense = defenses.get(targets[0]);
    title += " · " + targets.length + (defense && targets.every(id => defenses.get(id) === defense) ? " 人" + defense : " 名目标");
  }
  return {end, title, steps, rows};
}

function element(tag, text) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  return item;
}

export function resultDetails(result, inLog = false) {
  const details = element("details");
  details.className = "chain-result";
  const summary = element("summary");
  summary.append(element("b", inLog ? "上次连锁" : "结算"), element("em", result.title));
  const body = element("div");
  const list = element("ol");
  for (const step of result.steps) {
    const row = element("li");
    row.append(element("b", step.action), element("small", step.actor));
    list.append(row);
  }
  body.append(list);
  if (result.rows.length) {
    body.append(element("h4", "结算结果"));
    for (const change of result.rows) {
      const row = element("p");
      row.append(element("b", change.actor), element("small", change.text));
      body.append(row);
      for (const text of change.details || []) {
        const receipt = element("small", text);
        receipt.className = "chain-hit";
        body.append(receipt);
      }
    }
  }
  details.append(summary, body);
  details.onkeydown = event => {
    if (["Enter"," "].includes(event.key)) event.stopPropagation();
    if (event.key === "Escape" && details.open) {
      event.stopPropagation();
      details.open = false;
    }
  };
  // Do not start a camera drag when scrolling an expanded result.
  details.onpointerdown = details.onwheel = event => event.stopPropagation();
  return details;
}

export function resetChainResult() {
  opening = null;
  for (const history of [$("chain-last-result"), $("postgame-chain")]) {
    if (!history) continue;
    history.hidden = true;
    history.replaceChildren();
  }
}

export function recordChainResult(previous, battle, events, groups, viewer) {
  const result = chainResult(previous, battle, events, groups, viewer);
  if (result) {
    const history = $("chain-last-result");
    if (history) {
      history.replaceChildren(resultDetails(result, true));
      history.hidden = false;
    }
    // A lethal hit opens the result screen immediately, covering the feed.
    const final = battle.winner && $("postgame-chain");
    if (final) {
      final.replaceChildren(resultDetails(result));
      final.hidden = false;
    }
  }
  return result;
}
