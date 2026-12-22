import { state } from "../core/state.js";
import { traitLines } from "./trait-text.js";
import { confirmDialog } from "../core/dialog.js";

function el(parent, tag, cls, text) {
  const node = document.createElement(tag);
  node.className = cls;
  if (text != null) node.textContent = text;
  parent.append(node);
  return node;
}

function button(parent, cls, text, click) {
  const node = el(parent, "button", cls, text);
  node.type = "button";
  node.addEventListener("click", click);
  return node;
}

const teams = {red:"红方", blue:"蓝方"};

function stats(hero) {
  const h = hero.stats || {};
  return "攻 " + h.attack + "　守 " + h.defense + "　速 " + h.speed + "　范 " + h.attack_range + "　魔 " + h.mana;
}

export function renderPracticeSetup(host, {onStart, onBack, heroCode}) {
  host.replaceChildren();
  if (!state.heroes?.length) {
    el(host, "p", "", "正在加载武将…");
    return;
  }
  const heroes = new Map(state.heroes.map(h => [h.code, h]));
  const red = heroes.get(heroCode) || heroes.get("excel_r188") || state.heroes[0];
  const blue = heroes.get("excel_r158") || state.heroes.at(-1);
  const rosters = {red: [red], blue: [blue]};
  let side = heroCode ? "blue" : "red";
  let slot = 0;
  const root = el(host, "section", "practice-setup");
  const toolbar = el(root, "div", "practice-bar");
  const intro = el(toolbar, "div", "practice-intro");
  el(intro, "strong", "", "自由练习");
  el(intro, "span", "", "自选双方阵容，随时摆放、回满或重试。不计入战绩。");
  const controls = el(toolbar, "div", "practice-options");
  const size = el(controls, "select", "");
  size.setAttribute("aria-label", "棋盘大小");
  for (const n of [6, 8, 10, 12, 16, 20, 24, 30]) size.add(new window.Option(n + " × " + n, n));
  size.value = "10";
  const ai = el(controls, "select", "");
  ai.setAttribute("aria-label", "陪练方式");
  ai.add(new window.Option("手动控制双方", "manual"));
  ai.add(new window.Option("蓝方 AI 陪练", "ai"));
  const launch = button(controls, "primary", "开始练习", async () => {
    if (state.quickStartBusy || launch.disabled) return;
    launch.disabled = true;
    try {
      await onStart({red:rosters.red.map(h => h.code), blue:rosters.blue.map(h => h.code),
        ai:ai.value === "ai", size:Number(size.value)});
    } finally { launch.disabled = false; }
  });

  const sides = el(root, "div", "practice-sides");
  const filters = el(root, "div", "practice-filter");
  const label = el(filters, "strong", "");
  const search = el(filters, "input", "");
  search.type = "search";
  search.placeholder = "搜索武将、技能或特性";
  search.setAttribute("aria-label", search.placeholder);
  const role = el(filters, "select", "");
  role.setAttribute("aria-label", "武将职业");
  role.add(new window.Option("全部职业", ""));
  for (const name of new Set(state.heroes.map(h => h.role).filter(Boolean))) role.add(new window.Option(name, name));
  const count = el(filters, "small", "");
  const list = el(root, "div", "practice-library");
  button(root, "ghost practice-back", "返回基础训练", onBack);

  function focusSlot(team, index) {
    side = team;
    slot = index;
    showRosters();
  }
  function showRosters() {
    sides.replaceChildren();
    for (const [team, name] of Object.entries(teams)) {
      const roster = rosters[team];
      const panel = el(sides, "div", "practice-side " + team + (team === side ? " editing" : ""));
      el(panel, "strong", "", name + " · " + roster.length + " 将");
      const slots = el(panel, "div", "practice-slots");
      roster.forEach((hero, i) => {
        const group = el(slots, "div", "practice-slot");
        const pick = button(group, "ghost", hero.name, () => focusSlot(team, i));
        pick.setAttribute("aria-pressed", String(team === side && i === slot));
        pick.title = "更换" + name + "武将　" + stats(hero);
        if (roster.length > 1) {
          const remove = button(group, "ghost practice-remove", "×", () => {
            roster.splice(i, 1);
            focusSlot(team, Math.min(i, roster.length - 1));
          });
          remove.setAttribute("aria-label", "移除" + name + hero.name);
        }
      });
      if (roster.length < 20) {
        const add = button(slots, "ghost practice-add", "＋ 加将", () => focusSlot(team, roster.length));
        add.setAttribute("aria-pressed", String(team === side && slot === roster.length));
      }
    }
    label.textContent = (slot === rosters[side].length ? "添加" : "更换") + teams[side] + "武将";
    const current = rosters[side][slot]?.code;
    for (const pick of list.children) {
      if (pick.dataset.hero) pick.setAttribute("aria-pressed", String(pick.dataset.hero === current));
    }
  }

  const normalize = text => text.toLowerCase().replace(/[。·\s.]/g,"");
  const index = state.heroes.map(h => [h, normalize([h.name, h.raw_skill_text, h.raw_trait_text].join(""))]);
  function showHeroes() {
    const q = normalize(search.value);
    const items = document.createDocumentFragment();
    for (const [hero, text] of index) {
      if ((role.value && role.value !== hero.role) || !text.includes(q)) continue;
      const pick = button(items, "practice-hero", "", () => {
        rosters[side][slot] = hero;
        showRosters();
      });
      pick.dataset.hero = hero.code;
      pick.setAttribute("aria-pressed", String(hero === rosters[side][slot]));
      el(pick, "strong", "", hero.name);
      el(pick, "small", "", stats(hero));
      pick.title = [hero.role, hero.raw_skill_text, ...traitLines(hero).map(line => line.join("　"))].filter(Boolean).join("\n");
    }
    count.textContent = items.childElementCount + " 名";
    if (!items.childElementCount) el(items, "p", "", "没有匹配的武将，试试其他关键词或职业。");
    list.replaceChildren(items);
    list.scrollTop = 0;
  }
  search.oninput = role.onchange = showHeroes;
  showRosters();
  showHeroes();
}

// Edit on the actual board, using the projected cell geometry even after camera pan or zoom.
// Capturing input only while this mode is open keeps ordinary movement and skill drag intact.
function enablePlacement(guide, send, stop, hint) {
  const stage = document.getElementById("board-stage");
  const board = document.getElementById("board");
  const ctl = new AbortController();
  const options = {capture:true, signal:ctl.signal};
  // Fit every destination while dragging. The normal camera stays intact beneath this override.
  function fit() {
    const top = guide.offsetHeight + 12;
    const scale = Math.min(1, (stage.clientWidth - 16) / board.offsetWidth,
      (stage.clientHeight - top - 16) / board.offsetHeight);
    stage.style.setProperty("--practice-inset", top / 2 + "px");
    stage.style.setProperty("--practice-scale", String(Math.max(.05, scale)));
  }
  const observer = new ResizeObserver(fit);
  for (const el of [stage, board, guide]) observer.observe(el);
  fit();
  let selected;
  let pointer;
  const marks = new Set();
  function clear() {
    for (const cell of marks) cell.classList.remove("practice-destination");
    marks.clear();
  }
  function project(event) {
    const width = state.battle.board.width;
    const cells = board.children;
    const first = cells[0]?.getBoundingClientRect();
    if (!first?.width || !cells[width]) return null;
    const stepX = cells[1].getBoundingClientRect().left - first.left;
    const stepY = cells[width].getBoundingClientRect().top - first.top;
    const x = Math.round((event.clientX - first.left - first.width/2) / stepX);
    const y = Math.round((event.clientY - first.top - first.height/2) / stepY);
    return x >= 0 && y >= 0 && x < width && y < state.battle.board.height ? {x, y} : null;
  }
  function mark(position) {
    clear();
    if (!position || !selected) return;
    const width = state.battle.board.width;
    for (const off of selected.unit.footprint?.offsets || [{x:0,y:0}]) {
      const x = position.x - selected.dx + off.x;
      const y = position.y - selected.dy + off.y;
      const cell = x >= 0 && x < width && board.children[y * width + x];
      if (cell) {
        marks.add(cell);
        cell.classList.add("practice-destination");
      }
    }
  }
  function intercept(event) {
    if (state.screen !== "battle" || !state.room?.practice || guide.hidden) {
      stop();
      return false;
    }
    event.stopImmediatePropagation();
    if (event.cancelable) event.preventDefault();
    return true;
  }
  function press(event) {
    if (!intercept(event) || !event.isPrimary || event.button !== 0 || guide.dataset.busy) return;
    const position = project(event);
    if (!position) return;
    const id = event.target.closest("[data-unit-id]")?.dataset.unitId;
    const units = state.battle.units.filter(u => u.alive && !u.banished && u.position);
    const unit = units.find(u => u.id === id)
      || units.find(u => u.occupied_cells?.some(p => p.x === position.x && p.y === position.y));
    if (unit) {
      selected = {unit, dx:position.x - unit.position.x, dy:position.y - unit.position.y};
      hint.textContent = unit.name + " · 拖动或点选落点";
    }
    if (!selected) return;
    pointer = event.pointerId;
    stage.setPointerCapture(pointer);
    mark(position);
  }
  function release(event) {
    if (!intercept(event) || event.pointerId !== pointer) return;
    pointer = null;
    const position = project(event);
    if (!position || !selected) return clear();
    const {unit, dx, dy} = selected;
    const x = position.x - dx;
    const y = position.y - dy;
    if (unit.position.x === x && unit.position.y === y) return;
    selected = null;
    clear();
    hint.textContent = "拖动棋子，或先点棋子再点落点";
    void send({command:"place", unit_id:unit.id, x, y});
  }
  stage.classList.add("practice-arranging");
  stage.addEventListener("pointerdown", press, options);
  stage.addEventListener("pointermove", event => {
    if (intercept(event) && pointer === event.pointerId) mark(project(event));
  }, options);
  stage.addEventListener("pointerup", release, options);
  stage.addEventListener("pointercancel", () => { pointer = selected = null; clear(); }, options);
  for (const type of ["click", "contextmenu", "pointerover", "pointerenter"]) {
    stage.addEventListener(type, intercept, options);
  }
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") { intercept(event); stop(); }
    else if (!guide.contains(event.target) && event.key !== "Tab" && !event.ctrlKey && !event.metaKey) intercept(event);
  }, options);
  return () => {
    ctl.abort();
    observer.disconnect();
    stage.classList.remove("practice-arranging");
    stage.style.removeProperty("--practice-inset");
    stage.style.removeProperty("--practice-scale");
    clear();
  };
}

const guides = new WeakMap();
export function clearPracticeGuide(host) {
  if (!host) return;
  guides.get(host)?.close();
  guides.delete(host);
  host.hidden = true;
  host.replaceChildren();
}

function createGuide(host) {
  const controls = {roomId:state.room.room_id};
  let releasePlacement;
  const menu = button(host, "practice-toggle", "", () => {
    tools.hidden = !tools.hidden;
    update();
  });
  const tools = el(host, "div", "practice-tools");
  tools.hidden = true;
  const note = el(tools, "p", "practice-instructions");
  const commands = el(tools, "div", "practice-actions");
  const bar = el(host, "div", "practice-placement");
  bar.hidden = true;
  const hint = el(bar, "span", "");
  button(bar, "primary", "完成摆放", stopPlacement);
  const feedback = el(host, "div", "practice-feedback");
  feedback.setAttribute("role", "status");
  let timer;
  const messages = {ai:"已切换操控方式", save:"已记下局面", replay:"已还原局面", reset:"已重置棋局",
    recharge:"双方行动次数和冷却已重置", refill:"双方存活单位已回满血魔"};

  function stopPlacement() {
    releasePlacement?.();
    releasePlacement = null;
    bar.hidden = true;
    menu.hidden = false;
  }
  const listeners = new AbortController();
  document.addEventListener("pointerdown", event => {
    if (state.room?.practice && !tools.hidden && !host.contains(event.target) &&
        !event.target.closest('[role="dialog"],[role="alertdialog"]')) {
      tools.hidden = true;
      update();
    }
  }, {signal:listeners.signal});
  controls.close = () => { listeners.abort(); stopPlacement(); clearTimeout(timer); };
  async function send(action) {
    if (host.dataset.busy || state.battleSubmitting || !state.room?.practice) return;
    host.dataset.busy = "true";
    const guard = state.room.input_version;
    update();
    try {
      const ok = await controls.onCommand({...action, input_version:guard});
      feedback.textContent = ok ? (messages[action.command] || "") : state.roomError || "操作未完成，请重试。";
      clearTimeout(timer);
      timer = setTimeout(() => { feedback.textContent = ""; }, ok ? 1800 : 3200);
    } finally {
      delete host.dataset.busy;
      if (guides.get(host) === controls && state.room?.practice) update();
    }
  }

  async function run(command) {
    if (command === "exit") return controls.onBack();
    if (command === "place") {
      tools.hidden = menu.hidden = true;
      bar.hidden = false;
      hint.textContent = "拖动棋子，或先点棋子再点落点";
      releasePlacement = enablePlacement(host, send, stopPlacement, hint);
      return;
    }
    if (command === "reset" || (command === "save" && state.room.practice.has_bookmark)) {
      const reset = command === "reset";
      if (!await confirmDialog({title:reset ? "重置棋局？" : "覆盖之前记下的局面？",
        body:reset ? "回到开局阵容，已记下的局面会保留。" : "本场只能记下一个局面。",
        confirmLabel:reset ? "重置棋局" : "覆盖"})) return;
    }
    await send(command === "ai" ? {command,ai:!state.room.practice.ai} : {command});
  }
  const actions = {};
  for (const [key, text] of Object.entries({place:"摆放棋子", ai:"蓝方 AI", refill:"回满血魔",
    recharge:"重置次数", save:"记下局面", replay:"还原局面", reset:"重置棋局", exit:"退出练习"})) {
    const control = button(commands, "ghost", text, () => run(key));
    control.dataset.practiceCommand = key;
    actions[key] = control;
  }
  actions.recharge.title = "重置双方移动、普攻、技能使用次数与冷却";
  actions.save.title = "仅本次练习有效，退出后清除";
  let reacting = false;
  function update() {
    const {ai, editable, has_bookmark} = state.room.practice;
    const team = state.room.active_seat_id === 2 ? "蓝方" : "红方";
    const prompt = Boolean(state.battle?.pending_chain || state.battle?.pending_damage_choice || state.battle?.pending_respawn);
    if (prompt && !reacting) {
      tools.hidden = true;
      feedback.textContent = "";
    }
    reacting = prompt;
    if (!editable) stopPlacement();
    menu.textContent = "练习工具 · " + team + (team === "蓝方" && ai ? " AI" : "手动") + (tools.hidden ? " ▾" : " ▴");
    menu.setAttribute("aria-expanded", String(!tools.hidden));
    note.textContent = !editable ? "响应或 AI 行动结束后可编辑棋盘。" :
      ai ? "蓝方自动行动和响应，可随时接管。" : "轮到谁行动或响应，就由你操控谁。";
    actions.ai.textContent = ai ? "蓝方 AI · 开" : "蓝方 AI · 关";
    actions.ai.setAttribute("aria-pressed", String(ai));
    for (const [key, control] of Object.entries(actions)) {
      control.disabled = Boolean(host.dataset.busy || state.battleSubmitting ||
        (!editable && ["place", "recharge", "refill", "save"].includes(key)) ||
        (!has_bookmark && key === "replay"));
    }
  }
  controls.update = update;
  return controls;
}

export function renderPracticeGuide(host, options) {
  if (!host) return;
  if (!state.room?.practice || !state.battle) return clearPracticeGuide(host);
  let guide = guides.get(host);
  if (guide?.roomId !== state.room.room_id || !host.firstChild) {
    clearPracticeGuide(host);
    guide = createGuide(host);
    guides.set(host, guide);
  }
  Object.assign(guide, options);
  host.hidden = false;
  guide.update();
}
