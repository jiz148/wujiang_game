import { traitReadout } from './trait-text.js';

function el(tag, cls, text) {
  const node = document.createElement(tag);
  node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function peekText(label, original, extra, skills = []) {
  const section = el("div", "peek-text");
  section.append(el("b", "peek-label", original ? label + "原文" : label));
  // Keep all punctuation and unmatched clauses. Start a new line before
  // long bound skills, leaving short keywords together.
  let cursor = 0;
  for (const skill of skills) {
    const fragment = skill.source_fragment?.trim();
    if (!fragment || fragment.length < 12) continue;
    const start = original.indexOf(fragment, cursor);
    if (start < 0) continue;
    if (start > cursor) section.append(el("span", "", original.slice(cursor, start)));
    const line = el("span", start ? "peek-skill-line" : "");
    const title = (fragment.startsWith("￥") ? "￥" : "") + skill.name;
    if (skill.name && fragment.startsWith(title)) {
      line.append(el("b", "", title), el("span", "", fragment.slice(title.length)));
    } else line.textContent = fragment;
    section.append(line);
    cursor = start + fragment.length;
  }
  if (cursor < original.length) section.append(el("span", "", original.slice(cursor)));
  for (const {name, fragment, description} of extra) {
    const line = el("div", "peek-granted");
    if (fragment && fragment !== name) line.textContent = fragment;
    else {
      line.append(el("b", "", name));
      if (description && description !== name) line.append(el("span", "", description));
    }
    section.append(line);
  }
  return section;
}

export function peekSources(unit) {
  // Always read the inspected public snapshot, including clones and summons.
  const {rows} = traitReadout(unit);
  const skillText = unit.raw_skill_text?.trim() || "";
  const skills = skillText === "无" ? "" : skillText;
  const compact = skills.replace(/\s/g, "");
  const others = (unit.skills || []).filter(skill =>
    !skills || !compact.includes((skill.source_fragment || skill.name || "").replace(/\s/g, "")));
  if (!rows.length && !skills && !others.length) return null;
  const box = el("div", "peek-sources");
  for (const {label, source, description} of rows) {
    const line = el("div", "peek-text peek-trait");
    line.append(el("b", "peek-label", label), el("span", "", source || description || "暂无原文"));
    box.append(line);
  }
  if (skills || others.length) box.append(peekText("技能", skills, others.map(skill =>
    ({name:skill.name, fragment:skill.source_fragment, description:skill.description})), unit.skills));
  return box;
}

export function scrollSourceText(pane, event) {
  if (!event.deltaY || event.ctrlKey || event.metaKey) return false;
  // The text pane itself already scrolls natively. Ignore rounding overflow
  // on short cards using the same threshold as the reading hint.
  if (!pane?.clientHeight || pane.scrollHeight <= pane.clientHeight + 1 || pane.contains(event.target)) return false;
  event.preventDefault();
  const scale = event.deltaMode === 1 ? 18 : event.deltaMode === 2 ? pane.clientHeight : 1;
  pane.scrollTop += event.deltaY * scale;
  // Keep consuming this gesture at both ends to avoid a sudden camera zoom.
  return true;
}
