import { fetchJson } from '../core/net.js';
import { state } from '../core/state.js';

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(label, onClick, style = "") {
  const node = element("button", "pf-button " + style, label);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

const messages = {
  request: "申请已发送，等待对方确认。",
  accept: "已添加好友。",
  decline: "已拒绝申请。",
  cancel: "已撤回申请。",
  remove: "已移除好友。",
};

export function mountProfileFriends(host) {
  const account = state.authUser;
  const page = element("section", "pf-page");
  const form = element("form", "pf-form");
  const input = element("input", "pf-input");
  input.type = "text";
  input.placeholder = "对方账号名";
  input.setAttribute("aria-label", "好友账号名");
  input.autocomplete = "off";
  input.maxLength = 32;
  const submit = element("button", "pf-button pf-primary", "发送申请");
  submit.type = "submit";
  const refresh = button("刷新", () => load());
  const toolbar = element("div", "pf-toolbar");
  form.append(input, submit);
  toolbar.append(form, refresh);
  const notice = element("p", "pf-note");
  notice.setAttribute("role", "status");
  const lists = element("div", "pf-lists");
  page.append(toolbar, notice, lists);
  host.replaceChildren(page);

  const active = () => page.parentNode === host && state.authUser === account;
  let busy = false;
  function tell(text, error = false) {
    notice.classList.toggle("pf-error", error);
    notice.textContent = text;
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    const username = input.value.trim();
    if (username) load({ action: "request", username });
    else {
      tell("请先输入对方的账号名。", true);
      input.focus();
    }
  });

  // Sharing is always initiated by the player. No message is sent to another account.
  const lobbyInvite = () => state.playerToken && state.room?.status === "lobby"
    && (state.room.invite_url || state.room.invite_path);
  if (lobbyInvite()) {
    const roomId = state.room.room_id;
    toolbar.append(button("复制本房邀请链接", async () => {
      const invite = lobbyInvite();
      if (state.room?.room_id !== roomId || !invite) {
        tell("房间已变化，请返回大厅查看。", true);
        return;
      }
      const url = new URL(invite, location.href).href;
      try {
        await navigator.clipboard.writeText(url);
        if (active()) tell("邀请链接已复制，可分享给好友。");
      } catch {
        if (!active() || lobbyInvite() !== invite) return;
        tell("请手动复制邀请链接");
        const link = element("textarea", "pf-input");
        link.rows = 2;
        link.setAttribute("aria-label", "房间邀请链接");
        link.readOnly = true;
        link.value = url;
        link.addEventListener("click", () => link.select());
        notice.append(link);
        link.focus();
        link.select();
      }
    }));
  }

  function row(item, type) {
    const line = element("li", "pf-row");
    const info = element("div", "pf-info");
    const label = {friends: "成为好友", incoming: "收到申请", outgoing: "等待确认"}[type];
    const date = new Date(item.since * 1000).toLocaleDateString("zh-CN");
    info.append(element("strong", "pf-name", item.username), element("span", "pf-date", label + " · " + date));
    const actions = element("div", "pf-actions");
    const act = action => () => load({ action, id: item.id });
    if (type === "incoming") {
      actions.append(button("拒绝", act("decline")), button("接受", act("accept"), "pf-primary"));
    } else if (type === "outgoing") {
      actions.append(button("撤回申请", act("cancel")));
    } else {
      // Keep the confirmation inside this row and the native profile dialog's focus scope.
      const remove = button("移除", () => {
        const cancel = button("取消", () => {
          actions.replaceChildren(remove);
          remove.focus();
        });
        actions.replaceChildren(cancel, button("确认移除", act("remove"), "pf-danger"));
        cancel.focus();
      }, "pf-quiet");
      actions.append(remove);
    }
    line.append(info, actions);
    return line;
  }

  function render(data) {
    lists.replaceChildren();
    for (const [type, title] of [["incoming", "收到的申请"], ["friends", "我的好友"], ["outgoing", "已发出的申请"]]) {
      const items = data[type];
      if (!items.length && type !== "friends") continue;
      const section = element("section", "pf-group");
      const heading = element("h3", "pf-title", title);
      heading.append(element("span", "pf-count", items.length));
      section.append(heading);
      if (items.length) {
        const list = element("ul", "pf-list");
        for (const item of items) list.append(row(item, type));
        section.append(list);
      } else {
        section.append(element("p", "pf-empty", "暂无好友，输入账号名发送申请。"));
      }
      lists.append(section);
    }
  }

  async function load(command) {
    if (!active() || busy) return;
    busy = true;
    const controls = page.querySelectorAll("button, input");
    controls.forEach(node => { node.disabled = true; });
    page.setAttribute("aria-busy", "true");
    tell(command ? "正在提交…" : "正在刷新好友列表…");
    try {
      const write = command ? { method: "POST", body: JSON.stringify(command) } : {};
      const data = await fetchJson("/api/friends", { ...write, timeoutMs: 8000, cache: "no-store" });
      if (!active()) return;
      render(data);
      if (command?.action === "request") input.value = "";
      tell(command ? messages[command.action] : "");
    } catch (error) {
      if (active()) tell(error.error || "暂时无法更新好友列表，请刷新重试。", true);
    } finally {
      busy = false;
      controls.forEach(node => { node.disabled = false; });
      page.removeAttribute("aria-busy");
    }
  }

  load();
  return () => page.remove();
}

