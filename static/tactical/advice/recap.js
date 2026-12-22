// Text only. Never retain a battle snapshot or replay old ranges on today's board.
let session;
let panel;
let previous;

export function syncAdviceRecap(key) {
  if (key === session) return;
  session = key;
  previous = null;
  panel?.remove();
  panel = null;
}

export function rememberAdvice(key, round, byline, text) {
  if (!session) return;
  const id = JSON.stringify([key, byline, text]);
  if (previous === id) return;
  if (!panel) {
    const recent = document.getElementById("recent-actions");
    if (!recent) return;
    panel = document.createElement("details");
    panel.className = "advice-recap";
    const summary = document.createElement("summary");
    summary.textContent = "武将提示回顾";
    panel.append(summary, document.createElement("ol"));
    recent.before(panel);
  }
  previous = id;
  const list = panel.children[1];
  const duplicate = Array.from(list.children).find(item => item.dataset.key === id);
  if (duplicate) return list.prepend(duplicate);
  const item = document.createElement("li");
  item.dataset.key = id;
  const label = document.createElement("b");
  label.textContent = "第 " + round + " 轮 · " + byline;
  item.append(label, document.createTextNode(text));
  list.prepend(item);
  if (list.children.length > 12) list.lastElementChild.remove();
}
