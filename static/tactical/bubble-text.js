// Reserve all lines up front. A screen reader gets one complete utterance,
// and the board, focus ring and controls don't move as the words appear.
const lines = new WeakMap();
const parts = text => text.split(/(\*\*[^*]+\*\*)/g).filter(Boolean);
const reduced = () => document.body?.classList?.contains("reduce-motion")
  || globalThis.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
let segmenter;
function characters(text) {
  if (!globalThis.Intl?.Segmenter) return Array.from(text);
  segmenter ??= new Intl.Segmenter("zh", {granularity:"grapheme"});
  return Array.from(segmenter.segment(text), item => item.segment);
}

export function stopBubble(element) {
  const line = lines.get(element);
  if (!line) return;
  if (line.frame) cancelAnimationFrame(line.frame);
  lines.delete(element);
}

export function finishBubble(element) {
  const line = lines.get(element);
  if (!line?.letters) return false;
  if (line.frame) cancelAnimationFrame(line.frame);
  line.frame = 0;
  for (let i=line.index; i<line.letters.length; i++) line.letters[i].style.opacity = "";
  line.letters = null;
  const done = line.done;
  line.done = null;
  done?.();
  return true;
}

export function typeBubble(element, text, {onDone, delay=0, interval=32, instant=false} = {}) {
  const old = lines.get(element);
  const chunks = parts(text);
  const plain = chunks.map(s => s.startsWith("**") ? s.slice(2,-2) : s).join("");
  const animate = !instant && typeof requestAnimationFrame === "function" &&
    typeof document.createTextNode === "function" && !reduced();
  if (old?.text === text && element.textContent === plain) {
    if (!old.letters) onDone?.();
    else {
      old.done = onDone;
      if (!animate) finishBubble(element);
    }
    return;
  }
  stopBubble(element);
  const line = {text, frame:0, index:0, letters:[], done:onDone};
  lines.set(element,line);
  if (typeof document.createTextNode !== "function") {
    element.textContent = plain;
    finishBubble(element);
    return;
  }
  const fragment = document.createDocumentFragment();
  for (const chunk of chunks) {
    const bold = chunk.startsWith("**");
    const host = bold ? document.createElement("strong") : fragment;
    const value = bold ? chunk.slice(2,-2) : chunk;
    if (bold) fragment.append(host);
    if (!animate) host.append(document.createTextNode(value));
    else for (const ch of characters(value)) {
      const letter = document.createElement("i");
      letter.style.fontStyle = "inherit";
      letter.style.opacity = "0";
      letter.textContent = ch;
      host.append(letter);
      line.letters.push(letter);
    }
  }
  element.replaceChildren(fragment);
  if (!line.letters.length) return void finishBubble(element);
  let next = performance.now() + delay;
  function tick(now) {
    if (!element.isConnected) return stopBubble(element);
    if (reduced()) return finishBubble(element);
    while (line.index < line.letters.length && now >= next) {
      const letter = line.letters[line.index++];
      letter.style.opacity = "";
      next += interval + (/[。！？]/.test(letter.textContent) ? 125 : /[，、；]/.test(letter.textContent) ? 55 : 0);
    }
    if (line.index === line.letters.length) finishBubble(element);
    else line.frame = requestAnimationFrame(tick);
  }
  line.frame = requestAnimationFrame(tick);
}
