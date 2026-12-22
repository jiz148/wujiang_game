// One temporary reader per battlefield. Polls must not add listeners or
// force a second tap. A completed hold or a drag consumes the following click.
let openChoiceReader = null;

export const percentageControls = `
  <div class="percentage-choice" role="group" aria-label="选择百分比">
    <input aria-label="百分比" type="range" min="0" max="100" step="1" value="50">
    <button type="button" data-adjust="-1" aria-label="减少一个百分点">−</button>
    <button type="button" class="board-alert-choice" data-option-code="50" aria-pressed="false">50%</button>
    <button type="button" data-adjust="1" aria-label="增加一个百分点">＋</button>
  </div>`;

export function updatePercentage(panel, chosen, stage) {
  const slider = panel.querySelector("input");
  const value = panel.querySelector("[data-option-code]");
  const adjust = panel.querySelectorAll("[data-adjust]");
  function display() {
    value.dataset.optionCode = slider.value;
    value.textContent = slider.value + "%";
    value.setAttribute("aria-pressed", String(slider.value === chosen));
    slider.setAttribute("aria-valuetext", value.textContent);
    for (const button of adjust) {
      button.disabled = slider.value === (button.dataset.adjust === "1" ? "100" : "0");
    }
  }
  // Keep a drag in progress intact across room polls. The initial thumb
  // position is only a preview until the player moves it or taps the value.
  if (panel.dataset.staged !== chosen) {
    panel.dataset.staged = chosen;
    slider.value = chosen || "50";
    display();
  }
  slider.oninput = display;
  slider.onchange = () => stage(slider.value);
  for (const button of adjust) {
    button.onclick = () => stage(String(Number(slider.value) + Number(button.dataset.adjust)));
  }
}

// Native <option> popups don't expose reliable pointer events. Keep the
// select as the form value, and let each visible option use the same reader.
export function bindSkillSelect(select, inspect) {
  if (!select.options.length) return;
  const menu = document.createElement("details");
  menu.className = "skill-choice-menu";
  const summary = document.createElement("summary");
  menu.append(summary);
  function sync() {
    summary.textContent = select.selectedOptions[0].textContent;
    for (const button of menu.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.value === select.value));
    }
  }
  for (const option of select.options) {
    const button = document.createElement("button");
    button.type = "button";
    button.value = option.value;
    button.textContent = option.textContent;
    inspect(button, option.value);
    button.addEventListener("click", () => {
      select.value = option.value;
      sync();
      menu.open = false;
      select.dispatchEvent(new Event("change", {bubbles:true}));
    });
    menu.append(button);
  }
  inspect(summary);
  sync();
  select.hidden = true;
  select.after(menu);
}
export function activeReader() {
  if (openChoiceReader && (!openChoiceReader.button.isConnected ||
      openChoiceReader.button.closest("[hidden], .hidden"))) openChoiceReader.close();
  return openChoiceReader;
}

export function bindReader(button, {show, hide, detail = null}) {
  let press;
  let held = false;
  // Some desktop Firefox pointer events arrive with an empty pointerType.
  const isMouse = event => !event.pointerType || event.pointerType === "mouse";
  const cancel = () => {
    if (press) clearTimeout(press.timer);
    press = null;
  };
  function close() {
    if (openChoiceReader?.button !== button) return;
    openChoiceReader.listeners.abort();
    openChoiceReader = null;
    hide();
  }
  function open(touch = false) {
    if (detail && !detail()) return;
    if (openChoiceReader?.button !== button) openChoiceReader?.close();
    openChoiceReader?.listeners.abort();
    const listeners = new AbortController();
    const {signal} = listeners;
    openChoiceReader = {button, detail, touch, close, listeners};
    const card = document.getElementById("hover-card");
    if (touch) card.addEventListener("click", close, {signal});
    document.addEventListener("pointerdown", event => {
      if (!card.contains(event.target) && !button.contains(event.target)) close();
    }, {capture:true, signal});
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && touch) {
        event.stopPropagation();
        close();
      }
    }, {capture:true, signal});
    card.addEventListener("pointerleave", event => {
      if (!touch && !button.contains(event.relatedTarget)) close();
    }, {signal});
    show();
  }
  button.addEventListener("pointerenter", event => {
    // Touch-only WebKit can synthesize a mouse entry over the replacement
    // button after a tap. Keep the board clear until a deliberate hold.
    if (isMouse(event) && !globalThis.matchMedia?.("(any-hover: none) and (pointer: coarse)")?.matches) open();
  });
  button.addEventListener("pointerleave", event => {
    if (!isMouse(event) || openChoiceReader?.button !== button) return;
    const card = document.getElementById("hover-card");
    if (!card.contains(event.relatedTarget)) close();
  });
  button.addEventListener("focus", () => {
    if (!press && button.matches(":focus-visible")) open();
  });
  button.addEventListener("blur", () => {
    if (!openChoiceReader?.touch) close();
  });
  button.addEventListener("pointerdown", event => {
    cancel();
    held = false;
    if (isMouse(event) || !event.isPrimary) return;
    press = {x:event.clientX,y:event.clientY,timer:setTimeout(() => {
      if (!button.isConnected || (detail && !detail())) return;
      held = true;
      open(true);
    }, 360)};
  });
  button.addEventListener("pointermove", event => {
    if (press && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) {
      held = true;
      cancel();
    }
  });
  button.addEventListener("pointerup", cancel);
  button.addEventListener("pointercancel", cancel);
  button.addEventListener("contextmenu", event => { if (press || held) event.preventDefault(); });
  button.addEventListener("click", event => {
    if (held && event.detail) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    close();
  }, true);
  // Scroll long text from the launcher without zooming the board. A long
  // menu keeps its own vertical scrolling when the text already fits.
  button.addEventListener("wheel", event => {
    if (openChoiceReader?.button !== button || event.ctrlKey) return;
    const card = document.getElementById("hover-card");
    if (card.scrollHeight <= card.clientHeight + 1) return;
    event.stopPropagation();
    event.preventDefault();
    card.scrollTop += event.deltaY * (event.deltaMode === 1 ? 18 : event.deltaMode === 2 ? card.clientHeight : 1);
  }, {passive:false});
}
