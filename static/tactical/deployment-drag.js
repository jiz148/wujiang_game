// 拖放与点击共用选中和放置按钮。只观察已经画出的合法落点，
// 因此镜像棋盘、占格和预算仍然只有 renderDeployment 一处判断。
import { state } from '../core/state.js';
import { hideHeroHover } from './hero-hover.js';

const PIECE = '.autochess-deployment.can-drag .autochess-board-piece.is-selectable';
const CELL = '.autochess-friendly-cell[data-chess-action="place"]';

function ownPiece(pieceId) {
  const chess = state.room?.autochess;
  if (state.screen !== 'autochess' || chess?.phase !== 'preparation') return null;
  const player = chess.players.find((item) => item.seat_id === chess.viewer_id);
  return player?.fielded?.find((piece) => String(piece.id) === pieceId);
}

function cellAt(panel, x, y) {
  return panel.querySelector(`${CELL}[data-x="${x}"][data-y="${y}"]`);
}

export function bindDeploymentDrag(panel) {
  if (!panel) return;
  let ignoreClick = false;
  // 原生 click 可能在 pointerup、甚至 Esc 取消之后才送到。键盘和代码的
  // click 没有按键次数，下一次真实按下也立即恢复，无须阻塞连点。
  panel.addEventListener('click', (event) => {
    if (ignoreClick && event.detail > 0) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  panel.addEventListener('pointerdown', (down) => {
    ignoreClick = false;
    const source = down.target.closest?.(PIECE);
    if (!source || down.button !== 0 || !down.isPrimary || panel.getAttribute('aria-busy') === 'true') return;
    const pieceId = source.dataset.pieceId;
    const piece = ownPiece(pieceId);
    if (!piece) return;
    // 棋子上按下只暂留手势，空地拖动仍交给棋盘平移。
    down.stopImmediatePropagation();
    const roomId = state.room.room_id;
    const round = state.room.autochess.round;
    const pointerId = down.pointerId;
    const threshold = down.pointerType === 'touch' ? 10 : 6;
    // 多格棋子抓的是哪一格，松开时那一格就留在指针下。
    const grip = document.elementsFromPoint(down.clientX, down.clientY).find((item) => item.matches(CELL));
    const dx = grip ? Number(grip.dataset.x) - piece.x : 0;
    const dy = grip ? Number(grip.dataset.y) - piece.y : 0;
    const events = new AbortController();
    const options = {capture: true, signal: events.signal};
    let moving = false;
    let selected = null;
    let target = null;
    let last = down;

    function cancel() {
      events.abort();
      changes.disconnect();
      if (panel.hasPointerCapture(pointerId)) panel.releasePointerCapture(pointerId);
      target?.classList.remove('is-drop-target');
      panel.classList.remove('is-deploying', 'can-drop');
      selected?.style.removeProperty('translate');
    }

    function update(event) {
      if (pointerId !== event.pointerId) return;
      if (event.type === 'pointermove' && event.buttons === 0) return cancel();
      last = event;
      const mx = event.clientX - down.clientX;
      const my = event.clientY - down.clientY;
      if (!moving && Math.hypot(mx, my) < threshold) return;
      ignoreClick = true;
      const current = ownPiece(pieceId);
      if (!current || current.x !== piece.x || current.y !== piece.y ||
          state.room.room_id !== roomId || state.room.autochess.round !== round ||
          panel.getAttribute('aria-busy') === 'true') return cancel();
      if (!moving) {
        const control = source.isConnected ? source :
          Array.from(panel.querySelectorAll(PIECE)).find((item) => item.dataset.pieceId === pieceId);
        if (!control) return cancel();
        moving = true;
        // 稳定的外层保有指针。选中和后续轮询都可能替换整个棋盘。
        panel.setPointerCapture(pointerId);
        hideHeroHover();
        if (!control.classList.contains('is-picked')) control.click();
        panel.classList.add('is-deploying');
        changes.observe(panel, {childList: true});
      }
      selected = panel.querySelector(`${PIECE}.is-picked`);
      const origin = cellAt(panel, piece.x, piece.y);
      if (!origin || !origin.offsetWidth || selected?.dataset.pieceId !== pieceId) return cancel();
      const hit = document.elementFromPoint(event.clientX, event.clientY)?.closest(CELL);
      const cell = hit && cellAt(panel, Number(hit.dataset.x) - dx, Number(hit.dataset.y) - dy);
      const legal = cell && cell !== origin && cell.dataset.pieceId === pieceId &&
        cell.matches('.is-legal:enabled');
      if (target !== cell || !legal) target?.classList.remove('is-drop-target');
      target = legal ? cell : null;
      target?.classList.add('is-drop-target');
      panel.classList.toggle('can-drop', Boolean(target));
      // 两格的 offset 差位于未缩放的棋盘坐标系，只有自由跟随时才需换算。
      const scale = target ? 1 : origin.getBoundingClientRect().width / origin.offsetWidth;
      const x = target ? target.offsetLeft - origin.offsetLeft : mx / scale;
      const y = target ? target.offsetTop - origin.offsetTop : my / scale;
      selected.style.translate = `${x}px ${y}px`;
    }

    const changes = new MutationObserver(() => update(last));
    window.addEventListener('pointermove', update, options);
    window.addEventListener('pointerup', (event) => {
      if (pointerId !== event.pointerId) return;
      if (moving) update(event);
      if (events.signal.aborted) return;
      cancel();
      target?.click();
    }, options);
    window.addEventListener('pointercancel', (event) => {
      if (pointerId === event.pointerId) cancel();
    }, options);
    panel.addEventListener('lostpointercapture', (event) => {
      if (event.target === panel && pointerId === event.pointerId) cancel();
    }, options);
    window.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      ignoreClick = true;
      cancel();
    }, options);
    // 只处理整个窗口失焦。按下棋子时前一个按钮也会 blur，不能在捕获阶段取消。
    window.addEventListener('blur', cancel, {signal: events.signal});
    window.addEventListener('pointerdown', cancel, options);
  });
}
