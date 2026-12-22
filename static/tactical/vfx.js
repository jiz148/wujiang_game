// Battle visual effects and animation scheduling.
import { $ } from '../core/dom.js';
import { isBoardChoice } from './board-choices.js';
import { promptHeading } from './compass.js';
import { resolutionGroups, highlightResolution, hideChainPlayback } from './chain-order.js';
import { recordChainResult, resetChainResult } from './chain-result.js';
import { promptAllocation } from './stat-allocation.js';
import { bundleFor, isChainMode, isDamageChoiceMode, isGameOver, isRespawnMode, normalizedCell, unitById, unitOccupiedCells, viewerTeamId } from '../core/net.js';
import { state, ui } from '../core/state.js';
import { clearCombatCues, combatLosses, showCombatAction, showCombatLosses, showUnitTransitions } from './combat-cues.js';
import { withStatusChanges } from './status-changes.js';
import { attackWindup, battleHealth, bindBattleHealth, combatDuration } from './combat-impact.js';
import { actionMotion, attackLead, healingMotions, motionNode, placeMotion } from './spatial-effects.js';

export function trimNumber(value) {
  const rounded = Math.round(Number(value || 0) * 100) / 100;
  return Number.isInteger(rounded) ? String(rounded) : String(rounded).replace(/0+$/, "").replace(/\.$/, "");
}

export function hpRatio(unit) {
  if (!unit || !unit.max_hp) return 0;
  return Math.max(0, Math.min(1, Number(unit.hp || 0) / Number(unit.max_hp)));
}

function manaValue(unit) {
  return Math.max(0, Number(unit?.mana || 0));
}

export function manaDisplayClass(unit) {
  return manaValue(unit) > 5 ? "mana-pips is-compact" : "mana-pips";
}

export function manaPipsMarkup(unit) {
  const mana = manaValue(unit);
  if (mana > 5) {
    return `<span class="mana-pip is-filled"></span><span class="mana-count">${trimNumber(mana)}</span>`;
  }
  const fullPips = Math.floor(mana);
  const hasHalfPip = Math.abs(mana - fullPips - 0.5) < 0.001;
  const pips = [];
  for (let index = 0; index < fullPips; index += 1) {
    pips.push(`<span class="mana-pip is-filled"></span>`);
  }
  if (hasHalfPip) {
    pips.push(`<span class="mana-pip is-half"></span>`);
  }
  if (!pips.length) {
    return `<span class="mana-zero">0</span>`;
  }
  return pips.join("");
}

export function statusEffectLabel(status) {
  const effect = String(status.description || "").trim().replace(/[。；]+$/, "");
  const remaining = status.remaining_enemy_ends != null
    ? `剩余${status.remaining_enemy_ends}个敌方回合末`
    : status.duration ? `剩余${status.duration}轮` : "";
  const details = [effect, remaining].filter(Boolean).join("；");
  return `${status.name}${details ? `（${details}）` : ""}`;
}

export function unitStatusSummary(unit) {
  const entries = [];
  if (!unit) return entries;
  if (unit.banished) {
    entries.push(`消失${unit.banish_turns_remaining > 0 ? `(${unit.banish_turns_remaining})` : ""}`);
  }
  if (unit.total_shields) {
    entries.push(`护盾 ${unit.total_shields}`);
  }
  if (unit.dodge_charges) {
    entries.push(`回避 ${unit.dodge_charges}`);
  }
  unit.statuses.forEach((status) => entries.push(statusEffectLabel(status)));
  return entries;
}

export function fieldEffects() {
  return state.battle?.field_effects || [];
}

export function fieldEffectDuration(effect) {
  if (effect?.duration == null) return "持续中";
  return `${trimNumber(effect.duration / 2)}轮`;
}

export function displayActions() {
  if (isGameOver()) return [];
  if (isDamageChoiceMode()) {
    const prompt = state.battle.pending_damage_choice;
    if (prompt.kind === "probability_reroll") {
      const outcome = prompt.choice_context?.outcome ?? "?";
      const odds = (prompt.choice_context?.distribution || [])
        .map((item) => `${item.outcome} ${Math.round(Number(item.probability || 0) * 100)}%`).join("、");
      return [
        { code: "probability_reroll", name: "绝境无赖：重新判定", kind: "damage_choice",
          target_unit_id: "reroll", timing: "reaction", available: true,
          description: `当前结果 ${outcome} 作废，按原概率独立重取一次。${odds}`,
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
        { code: "probability_decline", name: "接受当前结果", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: `保留当前结果 ${outcome}，不消耗重判次数。`,
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (prompt.kind === "gentleman_guard") {
      return [
        { code: "gentleman_guard_protect", name: "消耗一次绅士免伤", kind: "damage_choice",
          target_unit_id: "protect", timing: "reaction", available: true,
          description: "取消这次伤害；真身和全部分身共用每敌方武将回合的两次额度。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
        { code: "gentleman_guard_decline", name: "保留免伤次数", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "承受这次伤害，保留额度应对后续打击。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (["hell_dragon_first", "hell_dragon_second", "hell_dragon_effect"].includes(prompt.kind)) {
      const stage = prompt.kind === "hell_dragon_first" ? "第一名" : prompt.kind === "hell_dragon_second" ? "第二名" : "死亡效果";
      const actions = (prompt.options || []).map((unitId) => ({
        code: `${prompt.kind}_${unitId}`, name: `选${unitById(unitId)?.name || "地狱单位"}作${stage}`,
        kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
        description: prompt.kind === "hell_dragon_effect" ? "只有所选这名献祭者可发动本次技能死亡后的特殊效果。" : "目标将作为技能效果被破坏；两名都真正死亡才能让古龙取得待复活权。",
        preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
      }));
      if (prompt.kind !== "hell_dragon_effect") actions.push({
        code: `${prompt.kind}_decline`, name: "放弃古龙献祭", kind: "damage_choice",
        target_unit_id: "decline", timing: "reaction", available: true,
        description: "不完成双人献祭，古龙本次不会取得待复活权。",
        preview: { cells: [], target_unit_ids: [], requires_target: false },
      });
      return actions;
    }
    if (prompt.kind === "hell_sacrifice") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `hell_sacrifice_${unitId}`, name: `技能破坏${unitById(unitId)?.name || "地狱友军"}`,
          kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
          description: "尝试以技能破坏这名地狱友军；护盾、魔免、回避等正常生效，成功后可触发其技能死亡能力。",
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        { code: "hell_sacrifice_decline", name: "不牺牲友军", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "放弃赤候这次可选牺牲。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (prompt.kind === "hell_death_strike") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `hell_death_strike_${unitId}`, name: `两次反击${unitById(unitId)?.name || "周围单位"}`,
          kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
          description: "刺客技能死亡时选择一名死前周围的单位；两段伤害分别开放防御与连锁。",
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        { code: "hell_death_strike_decline", name: "放弃死亡反击", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "放弃刺客这次两段死亡反击。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (prompt.kind === "hell_rescue") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `hell_rescue_${unitId}`,
          name: `救回${(state.battle?.destroyed_units || []).find((unit) => unit.id === unitId)?.name || "地狱友军"}`,
          kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
          description: "猎人技能死亡时把这名已破坏的地狱友军以0魔召唤到猎人原格；本人仍会延迟回场。",
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        { code: "hell_rescue_decline", name: "放弃死亡救援", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "不救回友军；猎人的延迟回场仍然生效。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (isBoardChoice(prompt) || promptAllocation(prompt)) return [];
    if (prompt.kind === "required_direction" || prompt.kind === "required_option_selection") {
      const direct = prompt.kind === "required_direction";
      const labels = prompt.choice_context?.option_labels || {};
      const previews = prompt.choice_context?.preview_cells_by_option || {};
      return (prompt.options || []).map((option, index) => {
        const heading = promptHeading(prompt, option);
        return {
          code: `${direct ? "required_direction" : "required_option"}_${index}`,
          name: heading ? heading.name : labels[option] || option, heading,
          kind: "damage_choice", target_unit_id: option, timing: "reaction", available: true,
          description: prompt.action_name || (direct ? "选择一个方向。" : "选择一项效果。"),
          preview: { cells: previews[option] || [], target_unit_ids: [], requires_target: false },
        };
      });
    }
    if (prompt.kind === "optional_heal_target") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `optional_heal_${unitId}`, name: `治疗${unitById(unitId)?.name || "友军"}`,
          kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
          description: `受到伤害后，可使这名己方单位回复${Number(prompt.damage || 0)}生命。`,
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        { code: "optional_heal_decline", name: "放弃治疗", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "放弃这次受伤后的治疗选择。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (prompt.kind === "optional_unit_selection" || prompt.kind === "required_unit_selection") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `optional_unit_${unitId}`,
          name: prompt.choice_context?.option_labels?.[unitId] || `选择${unitById(unitId)?.name || "己方武将"}`,
          kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
          description: prompt.action_name || "选择一名合法单位。",
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        ...(prompt.kind === "optional_unit_selection" ? [{ code: "optional_unit_done", name: "完成选择", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "结束本次可选的多名单位选择。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } }] : []),
      ];
    }
    if (prompt.kind === "guardian_legacy") {
      return (prompt.options || []).map((unitId) => ({
        code: `guardian_legacy_${unitId}`,
        name: `传承给${unitById(unitId)?.name || "守护灵"}`,
        kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
        description: "黄信破坏后，这名己方守护灵永久获得攻、守、速各+1。",
        preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
      }));
    }
    if (prompt.kind === "optional_swap") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `optional_swap_${unitId}`, name: `与${unitById(unitId)?.name || "友军"}交换`,
          kind: "damage_choice", target_unit_id: unitId, timing: "reaction", available: true,
          description: "斯巴达克斯真正受技能影响后，可选择友军换位。",
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        { code: "optional_swap_decline", name: "保持位置", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "放弃这次技能影响后的换位。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (prompt.kind === "attack_swap") {
      return (prompt.options || []).map((unitId) => ({
        code: `attack_swap_${unitId}`, name: `与${unitById(unitId)?.name || "友军"}交换`, kind: "damage_choice",
        target_unit_id: unitId, timing: "reaction", available: true,
        description: "亚历山大普攻已完成；选择一名友军交换位置。",
        preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
      }));
    }
    if (prompt.kind === "rotation") {
      return [
        ...(prompt.options || []).map((unitId) => ({
          code: `damage_rotation_${unitId}`, name: `与${unitById(unitId)?.name || "友军"}轮转`, kind: "damage_choice",
          target_unit_id: unitId, timing: "reaction", available: true,
          description: "安德鲁已实际损血；选择这名友军交换位置。",
          preview: { cells: [], target_unit_ids: [unitId], requires_target: false },
        })),
        { code: "damage_rotation_decline", name: "保持位置", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "放弃这次战斗轮转。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    if (prompt.kind === "optional_skill_use") {
      return [
        ...(prompt.options || []).map((option) => ({
          code: `optional_skill_${option}`, name: `使用${prompt.action_name || "随时技能"}`,
          kind: "damage_choice", target_unit_id: option, timing: "reaction", available: true,
          description: "在当前回合结束窗口发动技能。",
          preview: { cells: [], target_unit_ids: [], requires_target: false },
        })),
        { code: "optional_skill_decline", name: "暂不使用", kind: "damage_choice",
          target_unit_id: "decline", timing: "reaction", available: true,
          description: "保留这次技能使用权。",
          preview: { cells: [], target_unit_ids: [], requires_target: false } },
      ];
    }
    const labels = { attack: "攻", defense: "守", speed: "速", attack_range: "范" };
    return [
      ...(prompt.stats || []).map((stat) => ({
        code: `damage_choice_${stat}`, name: `降低${labels[stat]}并抵消`, kind: "damage_choice",
        stat_name: stat, timing: "reaction", available: true,
        description: `永久降低${labels[stat]}1点，抵消这次生命伤害。`,
        preview: { cells: [], target_unit_ids: [], requires_target: false },
      })),
      { code: "damage_choice_decline", name: "承受伤害", kind: "damage_choice",
        stat_name: "decline", timing: "reaction", available: true,
        description: "保留属性，承受这次伤害。",
        preview: { cells: [], target_unit_ids: [], requires_target: false } },
    ];
  }
  if (isRespawnMode()) return [];
  const dragonActions = (isChainMode() ? [] : (state.battle?.hell_dragon_returns || []))
    .filter((entry) => entry.can_control && entry.options?.length)
    .flatMap((entry) => entry.options.map((cell) => ({
      code: `hell_dragon_return_${entry.unit_id}_${cell.x}_${cell.y}`,
      name: `古龙复活至（${cell.x + 1},${cell.y + 1}）`, kind: "hell_dragon_return",
      unit_id: entry.unit_id, x: cell.x, y: cell.y, timing: "instant", available: true,
      description: "在一名献祭者死亡前的原格让古龙满血满魔复活；也可继续等待。",
      preview: { cells: [cell], target_unit_ids: [], requires_target: false },
    })));
  const bundle = bundleFor(state.selectedUnitId);
  if (!bundle) return dragonActions;
  if (isChainMode()) {
    const reactions = (bundle.reactions?.actions || []).map((action) => ({
      ...action,
      code: action.action_code,
      kind: action.action_type === "skill" ? "skill" : "reaction_action",
      preview: action.preview || { cells: [], target_unit_ids: [] },
      available: true,
    }));
    reactions.push({
      code: "chain_skip",
      name: "本次不响应",
      action_name: "本次不响应",
      kind: "chain_skip",
      timing: "reaction",
      chain_speed: 0,
      description: "只跳过当前单位的这次响应，其他单位仍可按规则响应。",
      preview: { cells: [], target_unit_ids: [], secondary_cells: [], requires_target: false },
      available: true,
    });
    return filterTutorialActions(reactions);
  }
  const visible = filterTutorialActions((bundle.actions.actions || []).filter((action) => {
    if (!action.available) return false;
    if (action.kind === "move" || action.kind === "attack") return true;
    return action.timing === "active" || action.timing === "instant";
  }));
  return [...dragonActions, ...mergeAttackVariants(visible)];
}

function mergeAttackVariants(actions) {
  const primaryAttack = actions.find((action) => action.kind === "attack" && !action.is_attack_variant)
    || actions.find((action) => action.kind === "attack");
  if (!primaryAttack) return actions;
  const attackVariants = actions.filter((action) => (
    action.kind === "attack"
    && action.is_attack_variant
    && action !== primaryAttack
  ));
  if (!attackVariants.length) return actions;
  return actions
    .filter((action) => !attackVariants.includes(action))
    .map((action) => (action === primaryAttack ? { ...action, attackVariants } : action));
}

export function tutorialState() {
  return state.room?.experience_kind === "tutorial" ? state.room?.tutorial || null : null;
}

function filterTutorialActions(actions) {
  const tutorial = tutorialState();
  if (!tutorial) return actions;
  const stepId = tutorial.step_id;
  if (tutorial.lesson_id) {
    const allowed = tutorial.step?.allowed || [];
    if (allowed.includes("all")) return actions;
    // Reaction bundles also contain passive skills such as Light Wall.
    if (isChainMode()) return actions.filter(a => allowed.includes(a.kind === "chain_skip" ? "chain_skip" : "chain_react"));
    return actions.filter(a => allowed.includes(a.code) || allowed.includes(a.kind));
  }
  let filtered = actions;
  if (stepId === "select_unit" || stepId === "end_turn") filtered = [];
  else if (stepId === "move") filtered = actions.filter((action) => action.code === "move");
  else if (stepId === "basic_attack") filtered = actions.filter((action) => action.kind === "attack");
  else if (stepId === "active_skill") {
    filtered = actions.filter((action) => action.code === "pierce").map((action) => ({
      ...action,
      preview: {
        ...(action.preview || {}),
        cells: [{x: 5, y: 4}, {x: 6, y: 4}],
        selection: {mode: "pattern_cells", patterns: [[{x: 5, y: 4}, {x: 6, y: 4}]], ordered: false},
      },
    }));
  }
  else if (stepId === "chain_response") filtered = actions.filter((action) => action.kind === "chain_skip" || action.timing === "reaction");
  if (stepId !== "move") return filtered;
  return filtered.map((action) => ({
    ...action,
    preview: {
      ...(action.preview || {}),
      cells: [{x: 4, y: 4}],
    },
  }));
}

export function actionByCode(code) {
  return displayActions().find((action) => action.code === code) || null;
}

export function selectedAction() {
  if (!state.selectedActionCode) return null;
  if (state.mimicChoice?.actorId === state.selectedUnitId && state.selectedActionCode === state.mimicChoice.code) {
    const wrapper = actionByCode(state.mimicChoice.wrapperCode || "mimic_skill");
    const source = wrapper?.preview?.selection?.targets?.find((entry) => entry.unit_id === state.mimicChoice.sourceId);
    const skill = source?.skills?.find((entry) => entry.code === state.mimicChoice.code);
    if (!wrapper?.available || !skill?.action?.available) return null;
    const verb = wrapper.code === "agency_borrowed_skill" ? "代行" : wrapper.code === "divine_grace" ? "恩惠" : wrapper.code === "mirror_reaction" ? "镜反" : wrapper.code === "xiaoyue_release" ? "放出" : "模仿";
    return { ...skill.action, name: `${verb}·${skill.name}`, _mimicSourceId: source.unit_id, _copyWrapperCode: wrapper.code };
  }
  const live = actionByCode(state.selectedActionCode);
  if (live) {
    state.selectedActionSnapshot = live;
    return live;
  }
  if (!isChainMode() && state.selectedActionSnapshot?.code === state.selectedActionCode) {
    return state.selectedActionSnapshot;
  }
  return null;
}

export function wrapCopiedActionPayload(payload, action) {
  if (!action?._mimicSourceId) return payload;
  const code = payload.type === "chain_react" ? payload.action_code : payload.skill_code;
  if (!["skill", "chain_react"].includes(payload.type) || code !== action.code) return payload;
  if (action._copyWrapperCode === "agency_borrowed_skill") {
    return payload.type === "chain_react"
      ? { type: "chain_react", unit_id: payload.unit_id, action_code: "agency_borrowed_skill", contract_payload: { ...payload, skill_code: action.code } }
      : { type: "skill", unit_id: payload.unit_id, skill_code: "agency_borrowed_skill", contract_payload: { ...payload } };
  }
  if (action._copyWrapperCode === "mirror_reaction") {
    return { type: "chain_react", unit_id: payload.unit_id, action_code: "mirror_reaction",
      copied_payload: { ...payload, skill_code: action.code } };
  }
  return { type: "skill", unit_id: payload.unit_id, skill_code: action._copyWrapperCode || "mimic_skill",
    target_unit_id: action._mimicSourceId, mimic_skill_code: action.code, copied_payload: { ...payload } };
}

export function hoveredAction() {
  return selectedAction() || actionByCode(state.hoveredActionCode);
}

export function positionKey(pos) {
  return `${pos.x},${pos.y}`;
}

export function positionsToSet(cells = []) {
  return new Set(cells.map((cell) => `${cell.x},${cell.y}`));
}

export function targetIdsToSet(targets = []) {
  return new Set(targets);
}

export function visualEvents() {
  return state.battle?.visual_events || [];
}

export function maxVisualEventId(events = visualEvents()) {
  return events.reduce((maxId, event) => Math.max(maxId, Number(event?.id || 0)), 0);
}

function battleVfxLayer() {
  return $("battle-vfx");
}

export function actionWheelLayer() {
  const stage = $("board-stage");
  if (!stage) return null;
  let layer = $("action-wheel");
  if (!layer) {
    layer = document.createElement("div");
    layer.id = "action-wheel";
    layer.className = "action-wheel";
  }
  if (layer.parentNode !== stage && typeof stage.appendChild === "function") {
    stage.appendChild(layer);
  }
  return layer;
}

function clearBattleVfxCleanupTimer() {
  if (!ui.battleVfxCleanupHandle || typeof window.clearTimeout !== "function") return;
  window.clearTimeout(ui.battleVfxCleanupHandle);
  ui.battleVfxCleanupHandle = 0;
}

function removeBattleVfxEntry(entry) {
  (entry?.nodes || []).forEach(({ node }) => node?.remove?.());
}

function clearArmyVfxTimers() {
  (ui.armyVfxTimers || []).forEach((handle) => {
    if (handle && typeof window.clearTimeout === "function") window.clearTimeout(handle);
  });
  ui.armyVfxTimers = [];
}

export function clearBattleVfx() {
  hideChainPlayback();
  clearCombatCues("battle-readouts");
  battleHealth.reset();
  nextCueAt = 0;
  beforeMarch = null;
  clearBattleVfxCleanupTimer();
  clearArmyVfxTimers();
  state.activeBattleVfx.forEach(removeBattleVfxEntry);
  state.activeBattleVfx = [];
  state.pendingArmyVfx = [];
  const layer = battleVfxLayer();
  if (layer) layer.innerHTML = "";
}

function armyStrikeWaveOf(event) {
  const wave = String(event?.metadata?.army_strike_wave || "");
  if (wave === "ranged" || wave === "cannon") return wave;
  return "melee";
}

function armyMarchWillAnimate() {
  const army = state.battle?.army;
  const marchId = String(army?.march_id || "");
  const traces = Array.isArray(army?.move_traces)
    ? army.move_traces.filter((item) => Array.isArray(item?.path) && item.path.length > 1)
    : [];
  if (!marchId || !traces.length) return false;
  if (globalThis.WujiangBattleFeedback?.reducedMotion()) return false;
  const maxTick = traces.reduce((max, item) => Math.max(max, item.path.length), 1) - 1;
  if (state.armyMarch?.id === marchId && Number(state.armyMarch.tick || 0) >= maxTick) return false;
  return true;
}

function playVisualEventNow(event, motion, flight) {
  const entry = createBattleVfxEntry(event, motion, flight);
  if (entry) state.activeBattleVfx.push(entry);
}

function playMotionsNow(motions, duration) {
  const layer = battleVfxLayer();
  if (!layer || document.visibilityState === 'hidden' || globalThis.WujiangBattleFeedback?.reducedMotion()) return;
  const expiresAt = Date.now() + duration;
  for (const motion of motions) {
    const node = motionNode(motion, duration, 0, 'arcane');
    layer.append(node);
    state.activeBattleVfx.push({motion, nodes:[{node}], expiresAt});
  }
  renderBattleVfx();
}

let nextCueAt = 0;
let beforeMarch = null;

function scheduleBattleEffect(callback, delay) {
  if (!delay || typeof window.setTimeout !== "function") return callback();
  const timer = window.setTimeout(() => {
    ui.armyVfxTimers = ui.armyVfxTimers.filter(handle => handle !== timer);
    callback();
  }, delay);
  ui.armyVfxTimers.push(timer);
}

export function playArmyStrikeWaves(events, { staggerMs = 580, previousBattle = null } = {}) {
  const pending = Array.isArray(events) ? events.filter(Boolean) : [];
  if (pending.length) hideChainPlayback();
  const resolutions = resolutionGroups(pending);
  const chainResult = recordChainResult(previousBattle, state.battle, pending, resolutions, viewerTeamId());
  const beats = [];
  const reduced = globalThis.WujiangBattleFeedback?.reducedMotion();
  const now = Date.now();
  // 多人同时结算按波次错开。限制积压，避免快速对战已经换回合还在播旧提示。
  const spacing = reduced ? 0 : Math.min(combatDuration(staggerMs), 2000 / Math.max(1, pending.length - 1));
  let start = reduced ? 0 : Math.max(0, Math.min(combatDuration(500), nextCueAt - now));
  // A chain is already in settlement order. An army wave must not reorder it.
  const ordered = resolutions.size ? pending : ["melee", "ranged", "cannon"]
    .flatMap(wave => pending.filter(item => armyStrikeWaveOf(item) === wave));
  for (const event of ordered) {
    const style = battleVfxStyle(event);
    const motion = !reduced && actionMotion(event, state.battle);
    const flight = Math.min(attackLead(motion, combatDuration(410)), battleVfxDuration(event) * .6);
    const contact = start + (reduced ? 0 : combatDuration(410));
    const travel = reduced ? 0 : style === "shell" ? .58 : style === "bolt" ? .48 : 0;
    beats.push({event, delay:contact + Math.round(travel * battleVfxDuration(event))});
    scheduleBattleEffect(() => {
      highlightResolution(resolutions.get(event), event, state.battle, chainResult);
      if (resolutions.has(event) && !reduced) {
        const target = unitById(event.actor_id)?.position || event.source_cell;
        if (target) playMotionsNow([{kind:'chain', target}], Math.min(combatDuration(550), spacing));
      }
      showCombatAction("battle-readouts", event, state.battle, 1950, false, viewerTeamId());
    }, start);
    scheduleBattleEffect(() => {
      if (!state.replayMode && state.screen === "battle") globalThis.WujiangBattleFeedback?.action?.(event);
      if (flight) attackWindup($("board-stage"), event, motion, flight);
      playVisualEventNow(event, motion, flight);
      renderBattleVfx();
    }, contact - flight);
    start += spacing;
  }
  if (pending.length) nextCueAt = now + start;
  if (previousBattle) {
    if (!reduced) {
      for (const [delay, gains] of healingMotions(previousBattle, state.battle, beats)) {
        scheduleBattleEffect(() => playMotionsNow(gains, combatDuration(725)), delay);
      }
    }
    const losses = combatLosses(previousBattle, state.battle);
    const cues = battleHealth.update(previousBattle, state.battle, losses, beats, {silent:state.replayMode});
    const readouts = state.replayMode ? cues : withStatusChanges(cues, previousBattle, state.battle, beats[0]?.delay);
    showCombatLosses("battle-readouts", readouts, 1800);
    showUnitTransitions("battle-readouts", previousBattle, state.battle, beats);
  }
}

export function flushPendingArmyVfx() {
  const pending = state.pendingArmyVfx || [];
  if (!pending.length && !beforeMarch) return;
  state.pendingArmyVfx = [];
  playArmyStrikeWaves(pending, {previousBattle:beforeMarch});
  bindBattleHealth();
  beforeMarch = null;
}

function battleVfxStyle(event) {
  return String(event?.metadata?.vfx_style || "");
}

function battleVfxDuration(event) {
  if (globalThis.WujiangBattleFeedback?.reducedMotion()) return 160;
  return combatDuration(baseVfxDuration(event));
}

function baseVfxDuration(event) {
  const custom = Number(event?.metadata?.duration_ms || 0);
  if (custom > 0) return custom;
  if (!event) return 700;
  if (event.kind === "attack") return 620;
  if (event.kind === "move") return 480;
  if (event.kind === "defense") return 760;
  if (event.action_type === "skill_effect") return 840;
  return 900;
}

function battleVfxTheme(event) {
  if (!event) return "arcane";
  const style = battleVfxStyle(event);
  if (style === "shell") return "cannon";
  if (style === "bolt") return "bolt";
  if (event.kind === "attack") return event.action_code === "counter" ? "storm" : "attack";
  if (event.kind === "move") return "wind";
  if (event.kind === "defense") {
    if (event.defense_reason === "magic_immunity") return "void";
    if (event.defense_reason === "dodge") return "wind";
    if (event.defense_reason === "shield_break" || event.defense_reason === "shield_half_break") return "shatter";
    return "barrier";
  }
  const code = `${event.action_code || ""} ${event.display_name || ""}`.toLowerCase();
  if (/(fire|burn|blaze|funeral|missile|judgment|doom)/.test(code)) return "fire";
  if (/(holy|light|sun|judg)/.test(code)) return "holy";
  if (/(dark|shadow|stealth|doomlight|curse|undead)/.test(code)) return "shadow";
  if (/(rock|earth|stone|sand|dust)/.test(code)) return "earth";
  if (/(wind|storm|kick|machine|gun|pierce|shock|thunder|lightning)/.test(code)) return "storm";
  if (/(heal|chant|mana|plasma|laser|ion|quantum|jade|motor)/.test(code)) return "arcane";
  if (/(wall|shield|protect|guard|block)/.test(code)) return "barrier";
  if (/(banish|apocalypse|doom)/.test(code)) return "void";
  return "arcane";
}

function boardCellNodes() {
  return Array.from($("board")?.children || []).filter((node) => node?.dataset?.x != null && node?.dataset?.y != null);
}

function boardCellNodeAt(x, y) {
  const cell = $("board")?.children?.[Number(y) * state.battle?.board?.width + Number(x)];
  if (cell && Number(cell.dataset?.x) === Number(x) && Number(cell.dataset?.y) === Number(y)) return cell;
  return boardCellNodes().find((cell) => Number(cell.dataset.x) === Number(x) && Number(cell.dataset.y) === Number(y)) || null;
}

function nodeCenterRelativeToStage(node) {
  if (!node || typeof node.getBoundingClientRect !== "function") return null;
  const rect = node.getBoundingClientRect();
  const stageRect = $("board-stage")?.getBoundingClientRect?.();
  if (!rect || !stageRect) return null;
  return {
    x: rect.left - stageRect.left + rect.width / 2,
    y: rect.top - stageRect.top + rect.height / 2,
  };
}

function nodeRectRelativeToStage(node) {
  if (!node || typeof node.getBoundingClientRect !== "function") return null;
  const rect = node.getBoundingClientRect();
  const stageRect = $("board-stage")?.getBoundingClientRect?.();
  if (!rect || !stageRect) return null;
  const left = rect.left - stageRect.left;
  const top = rect.top - stageRect.top;
  return {
    left,
    top,
    width: rect.width,
    height: rect.height,
    right: left + rect.width,
    bottom: top + rect.height,
  };
}

function cellCenterPoint(cell) {
  const normalized = normalizedCell(cell);
  if (!normalized) return null;
  return nodeCenterRelativeToStage(boardCellNodeAt(normalized.x, normalized.y));
}

function unitCenterPoint(unit) {
  const cells = unitOccupiedCells(unit);
  if (!cells.length) return null;
  const points = cells.map((cell) => cellCenterPoint(cell)).filter(Boolean);
  if (!points.length) return null;
  const sum = points.reduce((acc, point) => ({ x: acc.x + point.x, y: acc.y + point.y }), { x: 0, y: 0 });
  return { x: sum.x / points.length, y: sum.y / points.length };
}

export function unitBoundsRelativeToStage(unit) {
  const cells = unitOccupiedCells(unit);
  if (!cells.length) return null;
  const rects = cells.map((cell) => nodeRectRelativeToStage(boardCellNodeAt(cell.x, cell.y))).filter(Boolean);
  if (!rects.length) return null;
  return {
    left: Math.min(...rects.map((rect) => rect.left)),
    top: Math.min(...rects.map((rect) => rect.top)),
    right: Math.max(...rects.map((rect) => rect.right)),
    bottom: Math.max(...rects.map((rect) => rect.bottom)),
    width: Math.max(...rects.map((rect) => rect.right)) - Math.min(...rects.map((rect) => rect.left)),
    height: Math.max(...rects.map((rect) => rect.bottom)) - Math.min(...rects.map((rect) => rect.top)),
  };
}

function battleVfxSourcePoint(event) {
  const sourceCell = normalizedCell(event?.source_cell);
  if (sourceCell) return cellCenterPoint(sourceCell);
  return unitCenterPoint(unitById(event?.actor_id || ""));
}

function battleVfxTargetRefs(event) {
  const cells = Array.isArray(event?.target_cells) ? event.target_cells.map(normalizedCell).filter(Boolean) : [];
  if (cells.length) {
    return cells.map((cell, index) => ({ kind: "cell", key: `cell:${positionKey(cell)}:${index}`, cell }));
  }
  const targetUnitIds = Array.isArray(event?.target_unit_ids) ? event.target_unit_ids : [];
  return targetUnitIds.map((unitId) => ({ kind: "unit", key: `unit:${unitId}`, unitId: String(unitId) }));
}

function battleVfxPointForRef(ref) {
  if (!ref) return null;
  if (ref.kind === "cell") return cellCenterPoint(ref.cell);
  return unitCenterPoint(unitById(ref.unitId || ""));
}

function attachBattleVfxNode(node, layer, entry, type, ref = null) {
  node.dataset.vfxEventId = String(entry.event.id || 0);
  node.dataset.vfxType = type;
  layer.append(node);
  entry.nodes.push({ node, type, ref });
}

function createBattleVfxEntry(event, motion, flight) {
  const layer = battleVfxLayer();
  if (!layer || !event) return null;
  const duration = battleVfxDuration(event);
  const linger = battleVfxStyle(event) === "shell" || battleVfxStyle(event) === "bolt" ? combatDuration(180) : 0;
  const entry = {
    event,
    expiresAt: Date.now() + duration + linger,
    nodes: [],
  };
  const theme = battleVfxTheme(event);
  if (motion && !globalThis.WujiangBattleFeedback?.reducedMotion()) {
    entry.motion = motion;
    const node = motionNode(motion, duration - flight, flight, theme);
    attachBattleVfxNode(node, layer, entry, motion.kind);
    return entry;
  }
  const refs = battleVfxTargetRefs(event);
  const sourcePoint = battleVfxSourcePoint(event);
  const style = battleVfxStyle(event);
  const reduced = Boolean(globalThis.WujiangBattleFeedback?.reducedMotion());

  if (style === "shell") {
    const impactCell = normalizedCell(event?.metadata?.impact_cell);
    const impactRef = impactCell
      ? { kind: "cell", key: `impact:${positionKey(impactCell)}`, cell: impactCell }
      : (refs[0] || null);
    if (sourcePoint && !reduced) {
      const muzzle = document.createElement("div");
      muzzle.className = `battle-vfx-muzzle theme-${theme}`;
      muzzle.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(muzzle, layer, entry, "muzzle");
      const shell = document.createElement("div");
      shell.className = `battle-vfx-shell theme-${theme}`;
      shell.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(shell, layer, entry, "shell", impactRef);
    }
    if (impactRef) {
      const explosion = document.createElement("div");
      explosion.className = `battle-vfx-explosion theme-${theme}`;
      explosion.style.setProperty("--vfx-duration", `${duration}ms`);
      explosion.style.setProperty("--vfx-delay", reduced ? "0ms" : `${Math.round(duration * 0.58)}ms`);
      attachBattleVfxNode(explosion, layer, entry, "explosion", impactRef);
    }
    refs.forEach((ref) => {
      if (impactRef && ref.key === impactRef.key) return;
      if (impactCell && ref.kind === "cell" && ref.cell?.x === impactCell.x && ref.cell?.y === impactCell.y) return;
      const splash = document.createElement("div");
      splash.className = `battle-vfx-splash theme-${theme}`;
      splash.style.setProperty("--vfx-duration", `${duration}ms`);
      splash.style.setProperty("--vfx-delay", reduced ? "0ms" : `${Math.round(duration * 0.66)}ms`);
      attachBattleVfxNode(splash, layer, entry, "splash", ref);
    });
    return entry;
  }

  if (style === "bolt") {
    const impactCell = normalizedCell(event?.metadata?.impact_cell);
    const impactRef = impactCell
      ? { kind: "cell", key: `impact:${positionKey(impactCell)}`, cell: impactCell }
      : (refs[0] || null);
    if (sourcePoint && !reduced) {
      const muzzle = document.createElement("div");
      muzzle.className = `battle-vfx-muzzle is-bolt theme-${theme}`;
      muzzle.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(muzzle, layer, entry, "muzzle");
      const bolt = document.createElement("div");
      bolt.className = `battle-vfx-bolt theme-${theme}`;
      bolt.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(bolt, layer, entry, "bolt", impactRef);
    }
    if (impactRef) {
      const mark = document.createElement("div");
      mark.className = `battle-vfx-bolt-mark theme-${theme}`;
      mark.style.setProperty("--vfx-duration", `${duration}ms`);
      mark.style.setProperty("--vfx-delay", reduced ? "0ms" : `${Math.round(duration * 0.48)}ms`);
      attachBattleVfxNode(mark, layer, entry, "bolt-mark", impactRef);
    }
    return entry;
  }

  if (event.kind === "move") {
    const landing = refs[0];
    if (landing) {
      const burst = document.createElement("div");
      burst.className = `battle-vfx-burst theme-${theme}`;
      burst.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(burst, layer, entry, "burst", landing);
    }
  } else if (event.kind === "attack") {
    refs.forEach((ref) => {
      const projectile = document.createElement("div");
      projectile.className = `battle-vfx-projectile theme-${theme}`;
      projectile.style.setProperty("--vfx-duration", `${duration}ms`);
      projectile.style.setProperty("--flight", reduced || style ? "0ms" : combatDuration(140) + "ms");
      attachBattleVfxNode(projectile, layer, entry, "projectile", ref);
      const impact = document.createElement("div");
      impact.className = `battle-vfx-impact theme-${theme}`;
      impact.style.setProperty("--vfx-duration", `${duration}ms`);
      impact.style.setProperty("--flight", reduced || style ? "0ms" : combatDuration(140) + "ms");
      attachBattleVfxNode(impact, layer, entry, "impact", ref);
    });
  } else if (event.kind === "skill") {
    if (sourcePoint) {
      const source = document.createElement("div");
      source.className = `battle-vfx-source theme-${theme}`;
      source.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(source, layer, entry, "source");
    }
    const burstRefs = refs.length ? refs : [{ kind: "source", key: "source" }];
    burstRefs.forEach((ref) => {
      const burst = document.createElement("div");
      burst.className = `battle-vfx-burst theme-${theme}`;
      burst.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(burst, layer, entry, "burst", ref.kind === "source" ? null : ref);
    });
  } else if (event.kind === "defense") {
    refs.forEach((ref) => {
      const shield = document.createElement("div");
      shield.className = `battle-vfx-shield theme-${theme}`;
      shield.style.setProperty("--vfx-duration", `${duration}ms`);
      attachBattleVfxNode(shield, layer, entry, "shield", ref);
    });
  }
  return entry;
}

function positionBattleVfxEntry(entry) {
  const sourcePoint = battleVfxSourcePoint(entry.event);
  entry.nodes.forEach(({ node, type, ref }) => {
    let point = ref ? battleVfxPointForRef(ref) : sourcePoint;
    if (!point && type === "projectile") {
      node.classList.add("hidden");
      return;
    }
    if (type === "muzzle") {
      if (!sourcePoint) {
        node.classList.add("hidden");
        return;
      }
      node.classList.remove("hidden");
      node.style.left = `${sourcePoint.x}px`;
      node.style.top = `${sourcePoint.y}px`;
      return;
    }
    if (type === "shell" || type === "bolt") {
      const targetPoint = battleVfxPointForRef(ref);
      if (!sourcePoint || !targetPoint) {
        node.classList.add("hidden");
        return;
      }
      node.classList.remove("hidden");
      node.style.left = `${sourcePoint.x}px`;
      node.style.top = `${sourcePoint.y}px`;
      node.style.setProperty("--vfx-dx", `${targetPoint.x - sourcePoint.x}px`);
      node.style.setProperty("--vfx-dy", `${targetPoint.y - sourcePoint.y}px`);
      const angle = Math.atan2(targetPoint.y - sourcePoint.y, targetPoint.x - sourcePoint.x) * (180 / Math.PI);
      if (type === "bolt") node.style.setProperty("--vfx-angle", `${angle}deg`);
      return;
    }
    if (type === "bolt-mark") {
      const cell = ref?.cell;
      const rect = cell ? nodeRectRelativeToStage(boardCellNodeAt(cell.x, cell.y)) : null;
      if (!rect) {
        node.classList.add("hidden");
        return;
      }
      node.classList.remove("hidden");
      node.style.left = `${rect.left}px`;
      node.style.top = `${rect.top}px`;
      node.style.width = `${rect.width}px`;
      node.style.height = `${rect.height}px`;
      return;
    }
    if (type === "projectile") {
      const targetPoint = battleVfxPointForRef(ref);
      if (!sourcePoint || !targetPoint) {
        node.classList.add("hidden");
        return;
      }
      const dx = targetPoint.x - sourcePoint.x;
      const dy = targetPoint.y - sourcePoint.y;
      const length = Math.max(18, Math.sqrt((dx ** 2) + (dy ** 2)));
      const angle = Math.atan2(dy, dx) * (180 / Math.PI);
      node.classList.remove("hidden");
      node.style.left = `${sourcePoint.x}px`;
      node.style.top = `${sourcePoint.y}px`;
      node.style.width = `${length}px`;
      node.style.transform = `translateY(-50%) rotate(${angle}deg)`;
      return;
    }
    if (!point) {
      node.classList.add("hidden");
      return;
    }
    node.classList.remove("hidden");
    node.style.left = `${point.x}px`;
    node.style.top = `${point.y}px`;
  });
}

export function renderBattleVfx() {
  const layer = battleVfxLayer();
  if (!layer) return;
  const now = Date.now();
  const alive = [];
  let host;
  const points = new Map();
  const pointAt = cell => {
    const key = positionKey(cell);
    if (points.has(key)) return points.get(key);
    const rect = boardCellNodeAt(cell.x, cell.y)?.getBoundingClientRect();
    if (!rect?.width) return null;
    host ||= layer.getBoundingClientRect();
    const point = {x:rect.left - host.left + rect.width / 2, y:rect.top - host.top + rect.height / 2,
      size:Math.min(rect.width, rect.height)};
    points.set(key, point);
    return point;
  };
  // Read simultaneous positions before changing styles on any of the marks.
  for (const {motion} of state.activeBattleVfx) if (motion?.target) pointAt(motion.target);
  state.activeBattleVfx.forEach((entry) => {
    if (entry.expiresAt <= now) {
      removeBattleVfxEntry(entry);
      return;
    }
    alive.push(entry);
    if (entry.motion) placeMotion(entry.nodes[0].node, entry.motion, pointAt);
    else positionBattleVfxEntry(entry);
  });
  state.activeBattleVfx = alive;
  layer.classList.toggle("is-empty", !alive.length);
  clearBattleVfxCleanupTimer();
  if (!alive.length || typeof window.setTimeout !== "function") return;
  const delay = Math.max(32, Math.min(...alive.map((entry) => Math.max(0, entry.expiresAt - now))) + 20);
  ui.battleVfxCleanupHandle = window.setTimeout(() => {
    ui.battleVfxCleanupHandle = 0;
    renderBattleVfx();
  }, delay);
}

export function syncBattleVfxState({ hadBattle = false, boardChanged = false, previousBattle = null } = {}) {
  if (!hadBattle || boardChanged || !state.battle || state.screen !== "battle") resetChainResult();
  if (!state.battle) {
    clearBattleVfx();
    state.lastSeenVisualEventId = 0;
    return;
  }
  const events = visualEvents();
  const newestEventId = maxVisualEventId(events);
  if (!hadBattle || boardChanged || state.screen !== "battle" || document.visibilityState === "hidden") {
    clearBattleVfx();
    state.lastSeenVisualEventId = newestEventId;
    return;
  }
  const unseen = events.filter((event) => Number(event?.id || 0) > state.lastSeenVisualEventId);
  state.lastSeenVisualEventId = Math.max(state.lastSeenVisualEventId, newestEventId);
  if (armyMarchWillAnimate()) {
    state.pendingArmyVfx = [...(state.pendingArmyVfx || []), ...unseen];
    beforeMarch ||= previousBattle;
    return;
  }
  playArmyStrikeWaves(unseen, {previousBattle});
}
