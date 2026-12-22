import { typeBubble, finishBubble } from './bubble-text.js';
import { layoutLessonDialogue } from './lesson-dialogue.js';

// A single transparent layer for the lesson. Keep it outside the transformed
// board: cells, the action wheel, the dossier and the turn bar all use CSS pixels.
let layer = null;
let timer = 0;
let phaseKey = "";
let phase = 0;
let frame = 0;
let scene = null;

function createLayer() {
  const el = document.createElement("div");
  el.id = "lesson-spotlight";
  el.innerHTML = `
    <svg aria-hidden="true" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <defs><mask id="lesson-windows" maskUnits="userSpaceOnUse" x="0" y="0" width="100%" height="100%">
        <rect width="100%" height="100%" fill="white"/><g fill="black"></g>
      </mask></defs>
      <rect width="100%" height="100%" fill="#020a14" opacity=".62" mask="url(#lesson-windows)"/>
      <line class="lesson-swipe" stroke="#ffda88" stroke-width="2.5" stroke-dasharray="6 4"/>
    </svg>
    <div class="lesson-frame"></div>
    <div class="lesson-hand" aria-hidden="true">
      <svg width="32" height="40" viewBox="0 0 32 40" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <defs>
          <linearGradient id="lesson-silk" x1=".25" y1=".15" x2=".85" y2=".94">
            <stop stop-color="#fffef5"/><stop offset=".55" stop-color="#fff9eb"/><stop offset="1" stop-color="#e3bd82"/>
          </linearGradient>
          <linearGradient id="lesson-gold">
            <stop stop-color="#c78c42"/><stop offset=".38" stop-color="#ffebad"/><stop offset="1" stop-color="#d29b4c"/>
          </linearGradient>
        </defs>
        <path d="M10.1 21.8Q10.4 19.2 9.3 16L8.1 5.3C7.8 1.3 12.1.5 12.8 4.8L15.1 15.2C16 12.6 19 12.9 19.9 15.7 21.4 13.8 24 15.4 24.7 17.9 27.3 17.3 28.7 20 28.6 22.3 28.5 26.2 26.1 28.5 26.2 31.5L14.4 33Q13.2 30.1 9.8 27.3C7.4 25.4 6.4 21.7 3.8 20.1 1.8 18.8 3.2 16.1 5.8 17.1 7.9 18 8.2 19.8 10.1 21.8Z" fill="url(#lesson-silk)" stroke="#102131" stroke-width="1.45"/>
        <path d="M15 15.2q.8 2.6 1.8 3.8M19.9 15.6q.8 2.8 1.8 4.2M24.7 17.9q.6 2 1.2 3.1" stroke="#83674c" stroke-width="1.3"/>
        <path d="M10.3 21.6Q12 22.7 13.5 25.2 M16.2 27.2Q21.2 24.4 23.3 24.6" stroke="#eacc9d" stroke-width=".9"/>
        <path d="M14 30.7Q20 30.6 27 28.9L29 35Q23 38.2 14.8 38Z" fill="#142539" stroke="#09151d" stroke-width="1.6"/>
        <path d="M13.5 31Q19.7 31 27.3 29M14.6 37.1Q21.7 37.4 28.8 34.7" stroke="url(#lesson-gold)" stroke-width="1.4"/>
        <path d="M20.3 29.1 24.6 32.8 21.3 37.6 16.8 33.6Z" fill="#ffe1a0"/><path d="M20.5 31 22.8 33 21.1 35.3 18.8 33.3Z" fill="#129c94"/>
      </svg>
    </div>
    <div class="lesson-callout" hidden>
      <strong id="lesson-topic"></strong><span id="lesson-detail"><span class="lesson-comparison"></span><span class="lesson-caption"></span></span>
      <button type="button" aria-describedby="lesson-topic lesson-detail">明白了</button>
    </div>`;
  const note = el.querySelector(".lesson-callout");
  const caption = note.querySelector(".lesson-caption");
  caption.onclick = () => finishBubble(caption);
  const button = note.querySelector("button");
  button.addEventListener("click", () => {
    const topic = scene?.cues[phase]?.topic;
    if (!topic || note.hidden || note.dataset.topic !== topic) return;
    note.hidden = true;
    scene.onRead(topic);
  });
  document.body.append(el);
  return el;
}

function bounds(node) {
  if (!node?.isConnected) return null;
  const r = node.getBoundingClientRect();
  if (!r.width || !r.height) return null;
  // A long skill or a tab can be partly outside its scrolling container.
  const parent = node.parentElement?.closest("#selected-card, #hover-card, .cr-scroll, #board-stage, #action-wheel");
  const clip = parent?.getBoundingClientRect();
  const left = Math.max(0, r.left, clip?.left ?? 0);
  const right = Math.min(window.innerWidth, r.right, clip?.right ?? window.innerWidth);
  const top = Math.max(0, r.top, clip?.top ?? 0);
  const bottom = Math.min(window.innerHeight, r.bottom, clip?.bottom ?? window.innerHeight);
  if (right <= left || bottom <= top) return null;
  return {left, right, top, bottom, x:(left+right)/2, y:(top+bottom)/2, w:right-left, h:bottom-top};
}

function openWindows(nodes) {
  const group = layer.querySelector("mask g");
  const boxes = [...new Set(nodes)].map(bounds).filter(Boolean);
  while (group.children.length > boxes.length) group.lastChild.remove();
  boxes.forEach((box, i) => {
    let rect = group.children[i];
    if (!rect) {
      rect = document.createElementNS("http://www.w3.org/2000/svg","rect");
      group.append(rect);
    }
    for (const [name, n] of Object.entries({x:box.left-5, y:box.top-5, width:box.w+10, height:box.h+10, rx:7})) {
      rect.setAttribute(name, n);
    }
  });
  return boxes;
}

const clamp = (a,n,b) => Math.max(a,Math.min(n,b));

// Search just beyond obstacles on both axes. An empty spot on the same
// row can still be a whole board away from the highlighted text.
function freeSlot(box, w, h, avoid, width, height) {
  const xs = new Set([clamp(8,box.x-w/2,width-w-8)]);
  const ys = new Set([clamp(8,box.y-h/2,height-h-8)]);
  for (const r of avoid) {
    xs.add(r.left-w-10).add(r.right+10);
    ys.add(r.top-h-10).add(r.bottom+10);
  }
  let best;
  for (const left of xs) {
    if (left < 8 || left+w > width-8) continue;
    for (const top of ys) {
      if (top < 8 || top+h > height-8) continue;
      const distance = (left+w/2-box.x)**2 + (top+h/2-box.y)**2;
      if (best && distance >= best.distance) continue;
      if (avoid.every(r => left+w+6 <= r.left || left >= r.right+6 || top+h+6 <= r.top || top >= r.bottom+6)) {
        best = {left,top,distance};
      }
    }
  }
  return best;
}

// Lay out the fingertip and caption together on the least crowded side.
// The header retains the instruction even when no caption fits.
function placePointer(box, cue, avoid) {
  const hand = layer.querySelector(".lesson-hand");
  const note = layer.querySelector(".lesson-callout");
  note.hidden = !cue.title;
  note.classList.remove("is-compact");
  note.dataset.topic = cue.topic || "";
  note.querySelector("strong").textContent = cue.title || "";
  typeBubble(note.querySelector(".lesson-caption"),cue.text || "");
  const detail = note.querySelector(".lesson-comparison");
  detail.replaceChildren();
  if (cue.compare) {
    const lines = cue.compare.map(({label, amount, current}) => {
      const row = document.createElement("div");
      row.className = current ? "is-answer" : "";
      const loss = document.createElement("b");
      loss.textContent = "−" + amount + " 血";
      row.append(label,loss);
      return row;
    });
    detail.prepend(...lines);
  }
  const rail = cue.node?.closest("#selected-card")?.closest("#battle-right-rail");
  const options = {width:window.innerWidth, height:window.innerHeight,
    rail:bounds(rail), allowance:cue.node?.matches(".action-allowance")};
  const measure = () => lessonPlacement(box, note.offsetWidth, note.offsetHeight, avoid, options);
  let result = measure();
  if (cue.title && !result.placement) {
    note.classList.add("is-compact");
    result = measure();
  }
  const {best,placement} = result;
  note.hidden = !cue.title || !placement;
  note.style.left = (placement?.left || 0)+"px";
  note.style.top = (placement?.top || 0)+"px";
  hand.style.left = best.x+"px";
  hand.style.top = best.y+"px";
  hand.style.setProperty("--turn",best.turn+"deg");
  hand.style.setProperty("--facing",best.turn === -90 ? "-1" : "1");
}

export function lessonPlacement(box, w, h, avoid, {width,height,rail,allowance}) {
  // A side dock has a vertical tab strip between the board and the text.
  // Keep the finger on the text and the note just outside that strip.
  // A bottom drawer has no space on its left and uses the normal layout.
  const beside = rail && rail.left >= w+18;
  let best;
  let alternate;
  for (const [dx,dy,turn] of [[0,1,0],[1,0,-90],[-1,0,90],[0,-1,180]]) {
    const x = box.x + dx*(box.w/2+2);
    const y = box.y + dy*(box.h/2+2);
    const u = beside && dx === -1 ? rail.left-w-10 : x + dx*(48+w/2) - w/2;
    const v = y + dy*(48+h/2) - h/2;
    const left = clamp(7,u,width-w-7);
    const top = clamp(7,v,height-h-7);
    const overlap = (a,b,rw,rh) => avoid.reduce((sum,r) => sum +
      Math.max(0,Math.min(a+rw,r.right)-Math.max(a,r.left)) *
      Math.max(0,Math.min(b+rh,r.bottom)-Math.max(b,r.top)),0);
    const finger = overlap(x+dx*22-17,y+dy*22-17,34,34);
    const blocked = w && (overlap(left,top,w,h) > 20 ||
      (dx ? Math.abs(left-u) : Math.abs(top-v)) > 8);
    // Leave space for the rotated cuff, shadow and the small tapping motion.
    const clipped = x+dx*24 < 24 || x+dx*24 > width-24 || y+dy*24 < 24 || y+dy*24 > height-24;
    // Leave the second line of the button (speed and price) unobscured.
    const price = allowance && dy > 0;
    const score = (clipped ? 1000000 : 0) + (price ? 20000 : 0) + (blocked ? 10000 : 0) +
      (beside && dx !== -1 ? 3000 : 0) + finger + Math.abs(left-u) + Math.abs(top-v);
    if (!blocked && !alternate) alternate = {left,top};
    if (!best || score < best.score) best = {score,x,y,left,top,turn,blocked,dx,dy};
  }
  // On narrow boards the hand may need to sit beside the button with the
  // explanation below it. Keep that explanation if it still fits.
  let placement = best.blocked ? alternate : best;
  if (w && !placement) {
    const cx = best.x + best.dx*22;
    const cy = best.y + best.dy*22;
    const occupied = [...avoid, {left:cx-22,right:cx+22,top:cy-22,bottom:cy+22}];
    placement = freeSlot(box,w,h,occupied,width,height);
  }
  return {best,placement};
}

function paint() {
  if (!scene || !layer) return;
  const {targets, drag, cues, guide} = scene;
  const cue = cues[phase] || {};
  const focus = bounds(cue.node) || bounds(targets[0]);
  const end = drag && bounds(targets[1]);
  if (!focus || guide.hidden || !guide.isConnected) {
    layer.hidden = true;
    return;
  }
  layer.hidden = false;
  const caption = cue.node?.closest("#hover-card, #attack-preview, .cr-pick, .unit-details-skill, .board-piece");
  layoutLessonDialogue(guide);
  const areas = openWindows([guide.closest("#lesson-guide"), guide.querySelector(".lesson-tutor"), ...targets,
    ...(scene.context || []), cue.node, caption, ...(cue.keep || [])]);
  const mode = end ? "drag" : cue.node ? "read" : "click";
  if (layer.dataset.mode !== mode) layer.dataset.mode = mode;
  const ring = layer.querySelector(".lesson-frame");
  Object.assign(ring.style, {left:focus.left-4+"px", top:focus.top-4+"px",
    width:focus.w+8+"px", height:focus.h+8+"px",
    borderRadius:cue.node?.matches(".piece-ring") ? "50%" : "7px"});
  const hand = layer.querySelector(".lesson-hand");
  if (end) {
    const line = layer.querySelector("line");
    for (const [attr,n] of Object.entries({x1:focus.x,y1:focus.y,x2:end.x,y2:end.y})) line.setAttribute(attr,n);
    hand.style.left = focus.x+"px";
    hand.style.top = focus.y+"px";
    hand.style.setProperty("--turn","-12deg");
    hand.style.setProperty("--facing","1");
    hand.style.setProperty("--drag-x",(end.x-focus.x)+"px");
    hand.style.setProperty("--drag-y",(end.y-focus.y)+"px");
    layer.querySelector(".lesson-callout").hidden = true;
  } else {
    const obstacles = cue.node?.closest("#selected-card")
      ? ".battle-hud, .battle-dock__tabs, .unit-details-nav"
      : ".battle-hud, .battle-dock__tabs, #action-wheel, #chain-response, #attack-preview, #selection-tools, #hover-card:not(.is-empty), .board-piece";
    const avoid = [...document.querySelectorAll(obstacles)];
    placePointer(focus,cue,areas.concat(avoid.map(bounds).filter(Boolean)));
  }
  // Keep a readable explanation until acknowledged or the player acts.
  // Unlabelled pointers and off-screen captions must not stall the tour.
  if (cue.topic && !layer.querySelector(".lesson-callout").hidden) {
    clearTimeout(timer);
    timer = 0;
  } else if (!timer && phase+1 < cues.length) {
    timer = setTimeout(advance, 3400);
  }
}

function layout() {
  if (!frame) frame = requestAnimationFrame(() => { frame = 0; paint(); });
}

function advance() {
  timer = 0;
  if (!scene) return;
  phase++;
  layout();
}

export function showLessonSpotlight(next) {
  if (!document.body) return;
  if (!next) {
    if (!layer) return;
    scene = null;
    layer.remove();
    layer = null;
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    frame = timer = 0;
    phaseKey = "";
    window.removeEventListener("resize", layout);
    document.removeEventListener("scroll",layout,true);
    document.removeEventListener("transitionend",layout,true);
    return;
  }
  if (!layer) {
    layer = createLayer();
    window.addEventListener("resize",layout);
    document.addEventListener("scroll",layout,true);
    document.addEventListener("transitionend",layout,true);
  }
  scene = next;
  if (next.key !== phaseKey) {
    clearTimeout(timer);
    phaseKey = next.key;
    phase = timer = 0;
  }
  layout();
}
