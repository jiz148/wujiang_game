// The decision list is in declaration order. Only public visual events tell
// us which actions were actually attempted and in what order.
import { $ } from "../core/dom.js";
import { resultDetails } from './chain-result.js';

export function chainKey(battle) {
  const chain = battle?.pending_chain;
  if (!chain) return "";
  const source = chain.queued_action;
  return JSON.stringify([battle.turn_number, source?.payload?.declaration_id, source?.actor_id,
    source?.display_name, chain.current_unit_id, chain.pending_reactor_ids, chain.chosen_reactions?.length,
    battle.pending_damage_choice?.prompt_id]);
}

export function expectedOrder(chain, current) {
  const planned = (chain.chosen_reactions || []).slice().reverse().map(item => ({
    actor: item.actor_id, name: item.display_name, label: "已选",
  }));
  if (current) planned.unshift({actor:chain.current_unit_id, name:current, label:"预选"});
  const source = chain.queued_action;
  planned.push({actor:source?.actor_id, name:source?.display_name || "原行动", label:"原行动"});
  return planned;
}

const reaction = event => ["reaction_skill", "reaction_action"].includes(event.action_type);

// One poll may contain the last response, the original action, its damage
// markers and unrelated later moves. Never fabricate a missing resolution.
export function resolutionGroups(events) {
  const groups = new Map();
  let group = null;
  for (const event of events) {
    if (reaction(event)) {
      group ||= [];
    } else if (!group || ["defense","damage","heal"].includes(event.action_type)) {
      continue;
    } else if (!["attack","skill","skill_effect","move"].includes(event.action_type)) {
      group = null;
      continue;
    }
    groups.set(event, group);
    group.push(event);
    if (!reaction(event)) group = null;
  }
  return groups;
}

let fadeTimer;
export function hideChainPlayback() {
  clearTimeout(fadeTimer);
  const node = $("chain-playback");
  if (node) {
    node.hidden = true;
    node.classList.remove("is-result");
  }
}

function showChainResult(node, result) {
  const details = resultDetails(result);
  node.classList.add("is-result");
  node.replaceChildren(details);
  node.scrollLeft = 0;
  fadeTimer = setTimeout(hideChainPlayback, 3400);
  details.ontoggle = () => {
    if (node.hidden || !node.contains(details)) return;
    clearTimeout(fadeTimer);
    if (!details.open) hideChainPlayback();
  };
  details.onfocusout = event => {
    if (details.open && !details.contains(event.relatedTarget)) details.open = false;
  };
}

export function highlightResolution(group, active, battle, result) {
  if (!group || !battle || battle.pending_chain || battle.pending_damage_choice) return;
  const node = $("chain-playback");
  if (!node) return;
  clearTimeout(fadeTimer);
  node.classList.remove("is-result");
  node.replaceChildren();
  const label = document.createElement("strong");
  label.textContent = "结算 " + (group.indexOf(active) + 1) + "/" + group.length;
  node.append(label);
  for (const event of group) {
    const item = document.createElement("span");
    const actor = battle.units?.find(unit => unit.id === event.actor_id);
    item.textContent = (actor ? actor.name + " · " : "") + (event.display_name || "行动");
    if (event === active) item.setAttribute("aria-current", "step");
    node.append(item);
  }
  node.hidden = false;
  const current = node.querySelector("[aria-current]");
  if (current) node.scrollLeft = Math.max(0, current.offsetLeft - (node.clientWidth - current.offsetWidth) / 2);
  if (result?.end === active) {
    fadeTimer = setTimeout(() => showChainResult(node, result), 1180);
  } else fadeTimer = setTimeout(hideChainPlayback, 2100);
}
