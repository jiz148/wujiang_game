// 连接信息独立于各模式的渲染。登录校验还未完成时外壳不可见，
// 战斗中重画整张棋盘也会打断正在进行的操作。
import { state, ui } from './state.js';

let noticeTimer = 0;

export function showConnectionNotice(message = "", tone = "busy", duration = 0) {
  const notice = document.getElementById?.("connection-notice");
  if (!notice) return;
  clearTimeout(noticeTimer);
  notice.hidden = !message;
  notice.dataset.tone = tone;
  const caption = notice.querySelector("span");
  if (caption.textContent !== message) caption.textContent = message;
  const retry = notice.querySelector("button");
  retry.hidden = !["retry", "resubmit"].includes(tone);
  retry.textContent = tone === "resubmit" ? "重试提交" : "立即重连";
  if (duration) noticeTimer = setTimeout(() => showConnectionNotice(), duration);
}

export function markConnectionLost({ uncertain = false, timeout = false } = {}) {
  state.connectionLostAt ||= Date.now();
  state.reconcilingAction ||= uncertain;
  // 失败之前已经出发的读请求不能确认之后的写入结果。
  ui.roomRequestEpoch += 1;
  ui.pollBackoffMs = Math.min(8000, ui.pollBackoffMs ? ui.pollBackoffMs * 2 : 1500);
  ui.nextHomePollAt = ui.nextRoomPollAt = Date.now() + ui.pollBackoffMs;
  const message = state.reconcilingAction
    ? (timeout ? "提交超时" : "连接中断") + "，正在核对上次操作。请勿重复提交。"
    : state.room ? "连接中断，正在重连房间。对局可能仍在继续。"
      : "暂时无法连接服务器，正在自动重试。";
  showConnectionNotice(message, "retry");
}

export function connectionRestored() {
  const wasLost = Boolean(state.connectionLostAt);
  const needsReview = state.reconcilingAction;
  state.reconcilingAction = false;
  state.connectionLostAt = 0;
  ui.pollBackoffMs = 0;
  if (wasLost) {
    ui.nextRoomPollAt = 0;
    state.reconnectedAt = Date.now();
    showConnectionNotice(needsReview
      ? "已同步最新房间。请核对上次操作，系统未自动重发。"
      : "连接已恢复", "ok", needsReview ? 5000 : 2200);
  } else if (document.body.classList.contains("is-booting")) {
    showConnectionNotice();
  }
}
