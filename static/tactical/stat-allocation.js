// Shared by mandatory turn/skill choices and by skills that still need a board target.
const stats = {
  attack: ["攻击", "攻", "#ff957c", "M4 20l5-5m-4-4 8 8M8 12l10-10h4v4L12 16m0-4 7-7"],
  defense: ["防御", "守", "#75c9ff", "M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6ZM12 6v12"],
  speed: ["速度", "速", "#72debd", "M2 8h6m-7 5h5m-3 5h4M16 2 8 14h5l-1 8 10-13h-6Z"],
  attack_range: ["范围", "范", "#ffce79", "M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v6m0 10v6M1 12h6m10 0h6M12 11v2"],
  mana: ["魔上限", "魔", "#beafff", "M12 2C9 7 5 11 5 15a7 7 0 0 0 14 0c0-4-4-8-7-13ZM9 15q0 3 3 3"],
};

export function promptAllocation(prompt) {
  return prompt?.kind === "required_option_selection" && prompt.prompt_id
    ? prompt.choice_context?.allocation || null : null;
}

export function allocationHint(spec) {
  return `分配${spec.order.map(key => stats[key][1]).join("、")}，共 ${spec.total} 点。调好后确认分配。`;
}

export function allocationBalance(spec, values) {
  return spec.total - values.reduce((sum, value) => sum + value, 0);
}

export function validAllocation(spec, values, codes) {
  return values.length === spec.order.length && values.every((value, i) => {
    const stat = spec.order[i];
    return Number.isInteger(value) && value >= spec.minimums[stat] && value <= spec.maximums[stat]
      && (i >= (spec.locked || 0) || value === spec.values[i]);
  }) && allocationBalance(spec, values) === 0
    && (spec.choice_mode !== "choice_code" || codes.includes(values.join(",")));
}

// Keep the actual controls while the same prompt is polled. Replacing them
// would lose an unfinished draft, keyboard focus and the active slider drag.
export function showAllocation(node, spec, { key, title, codes, initial, next, busy, confirm }) {
  if (!node) return;
  if (node.firstElementChild?.dataset.allocationKey === key) {
    node.firstElementChild.inert = Boolean(busy);
    return;
  }
  node.className = "board-alert stat-allocation";
  const card = document.createElement("section");
  card.dataset.allocationKey = key;
  card.inert = Boolean(busy);
  card.setAttribute("aria-label", `${title}能力分配`);
  card.innerHTML = `
    <button type="button" class="allocation-head" aria-expanded="true">
      <strong></strong><span>能力分配</span><i aria-hidden="true"></i>
    </button>
    <div class="allocation-body">
      <div class="allocation-budget">
        <span>已分配 <b></b> / ${spec.total}</span>
        <output aria-live="polite"></output>
      </div>
      <div class="allocation-rows"></div>
      <div class="allocation-actions">
        <button type="button" class="allocation-reset">重置</button>
        <button type="button" class="allocation-confirm">${next ? "下一步 · 选择落点" : "确认分配"}</button>
      </div>
    </div>`;
  card.querySelector("strong").textContent = title;
  const head = card.querySelector(".allocation-head");
  const body = card.querySelector(".allocation-body");
  head.addEventListener("click", () => {
    body.hidden = !body.hidden;
    head.setAttribute("aria-expanded", String(!body.hidden));
  });
  const budget = card.querySelector(".allocation-budget");
  const remaining = budget.querySelector("output");
  const submit = card.querySelector(".allocation-confirm");
  const values = [...(initial || spec.values)];
  const rows = spec.order.map((stat, i) => {
    const [name, , color, path] = stats[stat];
    const min = spec.minimums[stat];
    const max = spec.maximums[stat];
    const locked = i < spec.locked;
    const row = document.createElement("div");
    row.className = "allocation-row";
    row.style.setProperty("--stat-color", color);
    row.innerHTML = `
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>
      <div class="allocation-name">${name}<small>${locked ? "已确定" : `${min}–${max}`}</small></div>
      <input type="range" min="${min}" max="${max}" step="1" aria-label="${name}">
      <button type="button" aria-label="减少${name}">−</button>
      <b></b>
      <button type="button" aria-label="增加${name}">+</button>`;
    const slider = row.querySelector("input");
    const [minus, plus] = row.querySelectorAll("button");
    const value = row.querySelector("b");
    slider.disabled = locked;
    slider.addEventListener("input", () => { values[i] = slider.valueAsNumber; update(); });
    minus.addEventListener("click", () => { values[i] -= 1; update(); });
    plus.addEventListener("click", () => { values[i] += 1; update(); });
    card.querySelector(".allocation-rows").append(row);
    return () => {
      slider.value = values[i];
      slider.style.setProperty("--fill", `${100 * (values[i] - min) / (max - min)}%`);
      minus.disabled = locked || values[i] <= min;
      plus.disabled = locked || values[i] >= max;
      value.textContent = values[i];
    };
  });
  function update() {
    rows.forEach(paint => paint());
    const left = allocationBalance(spec, values);
    budget.querySelector("b").textContent = spec.total - left;
    submit.disabled = !validAllocation(spec, values, codes);
    remaining.dataset.tone = left < 0 ? "over" : submit.disabled ? "open" : "done";
    remaining.textContent = left < 0 ? `超出 ${-left} 点` : left > 0 ? `剩余 ${left} 点`
      : submit.disabled ? "请调整分配" : "已分配完成";
  }
  card.querySelector(".allocation-reset").addEventListener("click", () => {
    values.splice(0, values.length, ...spec.values);
    update();
  });
  submit.addEventListener("click", () => {
    if (!card.inert && validAllocation(spec, values, codes)) confirm([...values]);
  });
  update();
  node.replaceChildren(card);
}
