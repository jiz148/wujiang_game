// Isolated practice boards. The roster is read-only. No live room, purchases,
// player history, match clocks or AI decisions are involved.
import { createButton } from '../core/components.js';
import { state } from '../core/state.js';
import { renderHeroDetails } from './hero-hover.js';
import { typeBubble, finishBubble } from './bubble-text.js';

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}

const box = cls => node('div', '', 'ma-' + cls);
const note = txt => node('p', txt, 'ma-note');
const button = (label, onClick, variant = 'ghost', className = '') =>
  createButton({ label, onClick, variant, className });

function details(hero, summary = '武将资料') {
  const section = node('details', '', 'ma-details');
  const body = box('bio');
  section.append(node('summary', summary), body);
  renderHeroDetails(body, hero);
  return section;
}
const detailRow = (section, label) => [...section.children[1].children]
  .find(row => row.firstElementChild?.textContent === label);

// A possible five-point tier round. The two training drafts are independent.
const TIER = ['fire_funeral','excel_r188','excel_r049','excel_r068',
  'excel_r030','excel_r036','excel_r114','excel_r126'];
const LAST = ['excel_r158','excel_r226','bard','elite_soldier',
  'excel_r089','excel_r235','excel_r031','element_hunter'];
const SUPPORT = '光墙';
const BP_CAP = 15;

// All featured shop units deploy on one square, without entrance companions.
const FISH = 'excel_r235';
const SHOPS = [
  [FISH, 'excel_r224', 'fire_funeral', 'excel_r226', FISH],
  ['elite_soldier', 'bard', 'excel_r254', 'excel_r188', 'excel_r030'],
];
const ABBR = { [FISH]:'鱼', excel_r224:'龙', excel_r226:'麟', bard:'诗', excel_r254:'弩',
  fire_funeral:'火', elite_soldier:'兵', excel_r188:'洁', excel_r030:'聚' };
const STATS = {attack:'攻', defense:'守', speed:'速', attack_range:'范', mana:'魔'};
const price = hero => 1 + Math.ceil(29 * (hero.level - 1) ** 2 / 81);
const interest = gold => Math.min(3, Math.floor(gold / 10));
const field = s => s.pieces.filter(piece => piece.cell !== null);
const budget = s => s.level === 1 ? 6 : 9;

export function renderModeAcademy(host, mode, { onBack, onComplete }) {
  const bp = mode === 'bp';
  const chapters = bp ? ['标准禁选','沙盒预算','接管武将'] : ['组建阵容','升级留息','读懂结算'];
  const index = new Map(state.heroes.map(h => [h.code, h]));
  const hero = code => index.get(code);
  const root = node('section', '', 'mode-academy');
  host.replaceChildren(root);
  const required = bp ? [...TIER, ...LAST, 'ellie', 'excel_r074'] : SHOPS.flat();
  if (required.some(code => !hero(code))) {
    root.append(note('武将资料尚未加载完整。请返回教学后重试。'), button('返回教学', onBack));
    return;
  }
  let s;
  let checkpoint;
  // Only the instructor speaks. One persistent bubble pairs the actual
  // consequence of an action with the next available control.
  const feedback = box('feedback');
  const exchange = node('button', '', 'ma-dialogue');
  const coach = node('span', '', 'ma-coach');
  feedback.setAttribute('role', 'status');
  feedback.setAttribute('aria-atomic', 'true');
  exchange.type = 'button';
  exchange.title = '点一下显示完整讲解';
  exchange.append(node('b', '战棋教官'), coach);
  exchange.addEventListener('click', () => finishBubble(coach));
  feedback.append(exchange);
  let report = '';
  let highlights = [];
  const undo = [];
  const copy = value => JSON.parse(JSON.stringify(value));
  // Only guide attention. Reading the suggested card is never a prerequisite.
  function guide(answer, ...targets) {
    for (const el of highlights) el.classList.remove('ma-next');
    highlights = targets.filter(Boolean);
    for (const el of highlights) el.classList.add('ma-next');
    feedback.classList.remove('is-warning');
    typeBubble(coach, report + answer, {interval:24});
    report = '';
    // An expanded dossier can push the confirm button or attribute choice
    // off screen. Move only as far as needed to reveal the next control.
    const next = highlights[0];
    if (next && typeof requestAnimationFrame === 'function') requestAnimationFrame(() => {
      if (!next.isConnected || next !== highlights[0]) return;
      const rect = next.getBoundingClientRect();
      const top = feedback.getBoundingClientRect().bottom + 8;
      const bottom = Math.min(window.innerHeight, root.getBoundingClientRect().bottom) - 10;
      if (rect.top < top && root.scrollTop) root.scrollTop -= top - rect.top;
      else if (rect.bottom > bottom && (undo.length || s.target || s.score || feedback.classList.contains('is-warning'))) {
        const focus = next.classList.contains('ma-grid') ? next.querySelector('button:empty') || next : next;
        focus.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
      }
    });
  }
  const tell = (answer, ...targets) => {
    guide(answer, ...targets);
    feedback.classList.add('is-warning');
  };
  function draw(message = '') {
    report = message;
    const focused = document.activeElement;
    const refocus = root.contains(focused) && focused.dataset.focus;
    const head = box('head');
    const title = node('h2', bp ? 'BP 禁选练习' : '自走棋练习');
    const steps = box('steps');
    chapters.forEach((name, i) => {
      const label = node('span', `${i < s.part ? '✓' : i + 1}  ${name}`, i === s.part ? 'current' : '');
      if (i === s.part) label.setAttribute('aria-current', 'step');
      steps.append(label);
    });
    const back = button('返回教学', onBack);
    const reset = button('重练本节', () => {
      undo.length = 0;
      s = copy(checkpoint);
      draw();
    });
    const reverse = button('撤销', () => {
      if (!undo.length) return;
      s = undo.pop();
      draw('已撤销上一步。');
    });
    reverse.disabled = !undo.length;
    head.append(title, reverse, reset, back);
    const main = box('main');
    root.replaceChildren(head, steps, main);
    if (bp) renderDraft(main);
    else if (s.part < 2) renderShop(main, reverse);
    else renderResults(main);
    if (refocus) root.querySelector(`[data-focus="${refocus}"]`)?.focus({preventScroll:true});
  }
  function start(next, message) {
    s = next;
    checkpoint = copy(s);
    undo.length = 0;
    draw(message);
    root.scrollTop = 0;
  }
  function save() {
    if (undo.length >= 32) undo.shift();
    undo.push(copy(s));
  }
  function lesson(main, title, help) {
    const task = box('task');
    task.append(node('h3', title), note(help));
    main.append(task, feedback);
  }
  function finish(main, summary) {
    const footer = box('finish');
    const done = button('完成练习', () => {
      if (done.disabled) return;
      done.disabled = true;
      onComplete();
    }, 'primary');
    footer.append(node('strong', summary), done);
    guide(bp ? '已切回**手动**。点**完成练习**记录进度，练习不会创建房间或开战。'
      : '可以回放这笔账，或点**完成练习**记录进度。', done);
    main.append(footer);
  }

  // Standard round order from tier_round_steps. In the sandbox we resume at
  // the last ban pair, with blue starting this second stage.
  function renderDraft(main) {
    const tier = s.part === 0;
    const recruits = side => s.moves.filter(m => m.side === side && m.pick).map(m => hero(m.code));
    const names = side => recruits(side).map(h => h.name).join('、') || '尚未选将';
    const spent = side => recruits(side).reduce((n, h) => n + h.level, 0);
    if (s.part === 2) {
      lesson(main, '切换战斗控制权', '标准和沙盒 BP 每局默认勾选「交给 AI」，只影响开战后的操作。两席对局按队切换，多人独立禁选时仅接管本人选的武将。');
      const lineup = box('lineup');
      for (const h of recruits(1)) lineup.append(details(h, `${h.name} · ${h.level} 点`));
      const label = node('label', '', 'ma-switch');
      const ai = node('input');
      ai.type = 'checkbox';
      ai.checked = s.ai;
      ai.addEventListener('change', () => {
        save();
        s.ai = ai.checked;
        draw();
      });
      label.append(ai, node('span', '交给 AI'));
      lineup.append(label);
      main.append(lineup);
      if (!s.ai) finish(main, '本例中红方三将归你操作，蓝方不变。正式对局需房主点「开战」。');
      else guide('这是两席练习。想亲自操作红方三将，取消勾选阵容下方的**交给 AI**。', label);
      return;
    }

    const order = tier ? [1,1,2,2,1,2] : [2,1,2,1];
    const last = s.moves.slice(tier ? 0 : 8);
    const done = last.length === order.length;
    const pick = last.length >= (tier ? 4 : 2);
    const verb = pick ? '选取' : '禁用';
    const acted = code => s.moves.find(m => m.code === code);
    const guard = code => SUPPORT in hero(code).skill_costs;
    const goal = tier ? '标准 BP · 留一名会光墙的武将' : '沙盒 BP · 拦住蓝方，再补齐第三将';
    const prompt = tier ? 'BP 就是禁用与选取。禁用后双方都不能选，选取后加入本方。本轮只看 5 级，双方各禁两名、选一名。你是红方，蓝方自动操作。'
      : '独立预设，双方已各禁两名、选两名。每方选满三名，总等级不超过 15 点。第二阶段蓝方先禁先选。这里只展示部分候选。';
    lesson(main, goal, prompt);
    const track = box('track');
    order.forEach((side, i) => {
      const m = last[i];
      const item = box('step');
      if (i === last.length) item.classList.add('current');
      const kind = i < order.length - 2 ? '禁' : '选';
      item.append(node('small', (side === 1 ? '我方' : '蓝方') + kind, side === 1 ? 'ma-red' : 'ma-blue'),
        node('strong', m ? hero(m.code).name : i === last.length ? '轮到你' : '等待'));
      track.append(item);
    });
    main.append(track);
    if (!tier) {
      const teams = box('teams');
      for (const side of [1,2]) {
        const info = box('side');
        info.append(node('strong', `${side === 1 ? '我方' : '蓝方'}　${spent(side)} / 15　还剩 ${BP_CAP - spent(side)} 点`,
          side === 1 ? 'ma-red' : 'ma-blue'), note(names(side)));
        teams.append(info);
      }
      main.append(teams);
    }
    if (done) {
      const recap = box('finish');
      recap.append(note(tier ? '已选到光墙。标准 BP 各轮按计划限定等级，下一轮换先手。下节切换到另一局固定的沙盒示例。' :
        '双方各自选满三将。用不完的点数不影响开战。'),
      button(tier ? '练习沙盒 BP' : '分配控制权', () => {
        if (!tier) return start({ ...s, part: 2, ai: true });
        // Fixed legal opening: 4 bans then two picks per side, then blue's ban.
        const opening = ['excel_r030','excel_r068','excel_r114','excel_r126',
          'excel_r188','fire_funeral','excel_r049','ellie','excel_r074'];
        start({part:1, moves: opening.map((code,i) => ({code, side: [1,1,2,2,1,1,2,2,2][i], pick: i>=4 && i<8}))},
          `已换局。蓝方先禁了**${hero(opening.at(-1)).name}**。`);
      }, 'primary'));
      main.append(recap);
      const next = recap.children[1];
      if (tier) guide('**光墙**能给受到攻击的队友加盾。点**练习沙盒 BP**，试试按总等级选人。', next);
      else guide(`红方 **${spent(1)} / ${BP_CAP} 点**，蓝方 **${spent(2)} / ${BP_CAP} 点**。双方都选齐了，点**分配控制权**。`, next);
      return;
    }

    const pool = tier ? TIER : LAST;
    function hint(code) {
      if (tier) {
        if (pick && !guard(code)) return '本节要选会**光墙**的武将，请看卡上的技能标记。';
        if (!pick && guard(code) && pool.filter(c => guard(c) && !acted(c)).length === 1)
          return '只剩最后一名会**光墙**的武将。练习要留住这位，请改禁其他人。';
      } else {
        const left = BP_CAP - spent(pick ? 1 : 2);
        if (hero(code).level > left) return pick
          ? `选入要 **${hero(code).level} 点**，超过红方剩余的 **${left} 点**。改选低等级武将。`
          : hero(code).level > BP_CAP - spent(1)
            ? '双方都没预算选这位，不能禁用。'
            : `蓝方只剩 **${left} 点**，选不到这位。这次练习要求禁一名蓝方能选的武将。`;
      }
      return '';
    }
    const poolView = box('picks');
    const preview = box('preview');
    let reading;
    const confirm = button('确认' + verb, () => {
      const code = s.target;
      if (!code || acted(code) || hint(code)) return;
      save();
      s.moves.push({code, side:1, pick});
      s.target = '';
      const automatic = [];
      while (order[s.moves.length - (tier ? 0 : 8)] === 2) {
        const botPick = s.moves.length >= (tier ? 4 : 10);
        const other = pool.find(c => !acted(c) && (tier ? !guard(c) : hero(c).level <= BP_CAP - spent(2)));
        s.moves.push({code:other, side:2, pick:botPick});
        automatic.push((botPick ? '选' : '禁') + hero(other).name);
      }
      const name = hero(code).name;
      draw(`已${verb}**${name}**。` + (automatic.length ? '蓝方自动' + automatic.join('、') + '。' : ''));
    }, 'primary', pick ? '' : 'ma-ban');
    confirm.disabled = true;
    function inspect(code) {
      if (reading?.open && s.target && code !== s.target) return;
      const h = hero(code);
      const label = s.target !== code ? '仅预览' : confirm.disabled ? '已点选 · 不可确认' : '已点选 · 待确认';
      // Leaving a selected card to open its details must preserve the summary
      // element between pointerdown and click.
      const key = h ? label + code : '';
      if (preview.dataset.preview === key) return;
      preview.dataset.preview = key;
      preview.replaceChildren();
      reading = null;
      if (!h) {
        preview.append(note('先点一张候选卡才能确认。青框是推荐，悬停只看资料，金框才是已点选。'));
        return;
      }
      const stats = Object.entries(STATS).map(([key,n]) => n + ' ' + h.stats[key]).join('　');
      reading = details(h, '技能与特性原文');
      preview.append(node('strong', label + '　' + h.name), note(stats), reading);
      if (tier && pick && code === s.target && guard(code)) {
        const text = detailRow(reading, '技能')?.children[1];
        if (text?.textContent.includes(SUPPORT)) {
          const [before, ...rest] = text.textContent.split(SUPPORT);
          text.replaceChildren(before, node('mark', SUPPORT), rest.join(SUPPORT));
        }
        guide('已点选。展开**技能与特性原文**看看光墙的费用，也可以直接点**确认选取**。', reading.firstElementChild);
        reading.addEventListener('toggle', event => {
          if (reading !== event.currentTarget || !root.contains(reading) || s.target !== code) return;
          guide(`留意「**${h.skill_costs[SUPPORT]}**」。护住两人要 **2 魔**。点**确认选取**。`, confirm);
          if (reading.open) reading.querySelector?.('mark')?.scrollIntoView({block:'nearest', behavior:'instant'});
        });
      }
    }
    function select(code) {
      s.target = code;
      const reason = hint(code);
      for (const cell of poolView.children) {
        const selected = cell.dataset.focus === code;
        cell.setAttribute('aria-pressed', String(selected));
        cell.children[2].textContent = selected ? '已点选' : reason && suggested.includes(cell) ? '推荐' : '';
      }
      confirm.disabled = Boolean(reason);
      confirm.textContent = '确认' + verb + ' ' + hero(code).name;
      if (reason) tell(reason, ...suggested);
      else if (!tier || !pick) guide(pick
        ? `红方 **${spent(1)} + ${hero(code).level} = ${spent(1) + hero(code).level} 点**，未超 15 点。点**确认选取**。`
        : '点**确认禁用**后，双方都选不到这位了。禁用不花选将点数。', confirm);
      else if (preview.dataset.preview) delete preview.dataset.preview;
      inspect(code);
    }
    for (const code of pool) {
      const h = hero(code);
      const taken = acted(code);
      const side = pick ? 1 : 2;
      const total = spent(side) + h.level;
      const projection = (pick ? '红' : '蓝') + ' ' + spent(side) + ' + ' + h.level + ' = ' + total +
        (total > BP_CAP ? ' · 超 ' + (total - BP_CAP) + ' 点' : ' / 15');
      const card = button('', () => select(code), 'ghost', 'ma-card');
      card.dataset.focus = code;
      card.setAttribute('aria-pressed', String(code === s.target));
      card.disabled = Boolean(taken);
      card.append(node('strong', h.name),
        note(taken ? (taken.side === 1 ? '我方' : '蓝方') + (taken.pick ? '已选' : '已禁') :
          tier ? `${h.level} 级 · ${h.role}${guard(code) ? ' · 光墙' : ''}` : projection), node('small','', 'ma-badge'));
      if (!tier && !taken && total > BP_CAP) card.classList.add('ma-over');
      for (const type of ['mouseenter','focus']) card.addEventListener(type, () => inspect(code));
      for (const type of ['mouseleave','blur']) card.addEventListener(type, () => inspect(s.target));
      poolView.append(card);
    }
    const decision = box('decision');
    const candidates = [...poolView.children].filter(card => !card.disabled && !hint(card.dataset.focus)
      && (!tier || pick || !guard(card.dataset.focus)));
    const suggested = tier && pick ? candidates : candidates.slice(0, 1);
    if (s.target) select(s.target);
    else {
      inspect('');
      if (tier && pick) guide('轮到你选了！点带**光墙**标记的武将。', ...suggested);
      else if (tier) guide((last.length ? '请**再禁一人**。' : '红方先**禁两人**，留住会光墙的武将。') +
        '试试点**' + suggested[0].firstElementChild.textContent + '**。', ...suggested);
      else {
        const side = pick ? 1 : 2;
        const left = BP_CAP - spent(side);
        if (pick) guide(`红方还剩 **${left} 点**，选一位不超过 ${left} 级的武将。`, ...suggested);
        else guide(`蓝方只剩 **${left} 点**。看卡上蓝方选入后的总点数，禁一名蓝方选得起的武将。`, ...suggested);
      }
    }
    if (!s.target) {
      for (const card of suggested) card.children[2].textContent = '推荐';
    }
    decision.append(preview, confirm);
    main.append(poolView, decision);
  }

  // These two preparation puzzles share the three deployed machines. The
  // second starts with a specified midgame balance, not a simulated reward.
  function renderShop(main, reverse) {
    const opening = s.part === 0;
    const own = code => s.pieces.find(p => p.code === code);
    const used = field(s).reduce((sum,p) => sum + hero(p.code).level,0);
    const machines = field(s).filter(p => hero(p.code).race === '机甲').length;
    const pending = s.pieces.find(p => p.pending);
    const chosen = own(s.active);
    const ready = opening ? machines === 3 && own(FISH)?.star === 2 && !pending
      : machines === 3 && field(s).length === 4 && used === 9 && s.gold >= 10 && !pending;
    lesson(main, opening ? '买齐三名机甲，再强化一次' : '增加一名 3 级队友，留足 10 金',
      opening ? '金币用来买将和升级。武将几级，上场就占几点。玩家等级决定点数上限。商店有两张电子三脚鱼，可练习强化。'
        : '中盘预设只沿用阵容，金币重新设为 17 金。后备席不占上场点数。每存满 10 金，下一轮多 1 金利息，最多 3 金。');
    const resources = box('resources');
    for (const [label,value] of [['金币',s.gold],['上场点数',used + ' / ' + budget(s)],
      ['机甲',machines + ' / 3'],['预计利息','+' + interest(s.gold)],['场上人数',field(s).length]]) {
      const stat = box('stat');
      stat.append(node('small',label), node('strong', String(value)));
      resources.append(stat);
    }
    main.append(resources);
    const content = box('chess');
    const left = box('supply');
    const top = box('line');
    top.append(node('h4', '商店 · 玩家 ' + s.level + ' 级'));
    if (!opening && s.level === 1) {
      top.append(button('升至 2 级 · 4 金', () => {
        if (s.gold < 4) return tell('升级要 **4 金**。点顶部的**撤销**，退回上一笔购买。', reverse);
        save();
        s.level++;
        s.gold -= 4;
        draw(`花 **4 金**升至 2 级，还剩 **${s.gold} 金**。上场上限 **6 → 9**。`);
      },'primary'));
    }
    left.append(top);
    const store = box('store');
    const offers = [];
    s.shop.forEach((code,i) => {
      const h = hero(code || SHOPS[s.part][i]);
      const row = box('offer');
      const value = price(h);
      const info = details(h, h.name);
      info.firstElementChild.append(note([h.level + ' 级',h.race,h.attribute].join(' · ')));
      const buy = button(!code ? '已购买' : (own(code) ? '强化' : '购买') + ' ' + value + ' 金', () => {
        if (!s.shop[i]) return;
        if (s.gold < value) return tell(`这位要 **${value} 金**，你只剩 **${s.gold} 金**。可以**撤销**上一步，重新分配金币。`, reverse);
        const piece = own(code);
        save();
        s.gold -= value;
        s.shop[i] = null;
        s.active = code;
        if (piece) {
          piece.star = Math.min(3,piece.star + 1);
          piece.pending = true;
        } else {
          s.pieces.push({code,star:1,cell:null});
        }
        draw(`花了 **${value} 金**，${piece ? h.name + '升到 **2 星**' : h.name + '到了后备席'}。还剩 **${s.gold} 金**。`);
      }, 'ghost', 'ma-buy');
      buy.disabled = !code;
      buy.dataset.focus = 'buy' + i;
      buy.setAttribute('aria-label', h.name + ' ' + buy.textContent);
      row.append(info,buy);
      store.append(row);
      if (code) offers.push({code, h, info, buy});
    });
    left.append(store);
    const controls = box('stats');
    if (pending) {
      const promote = box('promote');
      for (const [key,name] of Object.entries(STATS)) {
        const base = hero(pending.code).stats[key];
        const delta = name + ' ' + base + ' → ' + (base + 1);
        controls.append(button(delta, () => {
          save();
          pending.pending = false;
          pending.upgrade = delta;
          s.active = pending.cell === null ? pending.code : '';
          draw(`强化后 **${delta}**。人数、上场点数都没变。`);
        }));
      }
      promote.append(node('strong', hero(pending.code).name + '　任选一项 +1'), controls);
      left.append(promote);
    }
    const right = box('deployment');
    const bench = box('pieces');
    for (const p of s.pieces) {
      const active = p === chosen;
      const label = (p.cell === null ? '后备' : '场上') + ' · ' + hero(p.code).name;
      const b = button('', () => {
        s.active = active ? '' : p.code;
        const name = hero(p.code).name;
        draw(active ? '已取消点选。' : `已点选**${name}**。`);
      }, 'ghost', 'ma-piece');
      b.append(node('strong',label),node('small', '★'.repeat(p.star) + ' ' + hero(p.code).level + ' 点' + (p.upgrade ? ' · '+p.upgrade : '')));
      b.setAttribute('aria-pressed',String(active));
      b.dataset.focus = 'piece' + p.code;
      bench.append(b);
    }
    if (!s.pieces.length) bench.append(note('购买的武将会进入后备席。'));
    const boardTitle = box('line');
    boardTitle.append(node('h4', '布阵 · 己方左四列'));
    if (chosen && chosen.cell !== null) {
      boardTitle.append(button('撤回' + hero(chosen.code).name, () => {
        save();
        chosen.cell = null;
        draw(`${hero(chosen.code).name}回到后备席，空出了 **${hero(chosen.code).level} 点**。`);
      }));
    }
    const board = box('grid');
    board.setAttribute('role','group');
    board.setAttribute('aria-label','布阵区，共十行十列');
    for (let i=0; i<100; i++) {
      const column = i%10;
      const occupant = s.pieces.find(p=>p.cell === i);
      const cell = node(column < 4 ? 'button' : 'span', occupant ? ABBR[occupant.code] : '', 'ma-tile');
      if (column < 4) {
        cell.type = 'button';
        cell.dataset.focus = 'tile' + i;
        const label = (Math.floor(i/10)+1) + ' 行 ' + (column+1) + ' 列 ' + (occupant ? hero(occupant.code).name : '空格');
        cell.setAttribute('aria-label',label);
        cell.title = label;
        if (occupant) cell.classList.add(occupant === chosen ? 'is-selected' : 'is-unit');
        cell.addEventListener('click', () => {
          if (occupant) {
            s.active = occupant.code;
            draw(`已点选**${hero(occupant.code).name}**。点空格换位，点撤回可腾出点数。`);
          } else if (!chosen) {
            if (s.pieces.length) tell('先点布阵上方的**武将**，再点空格。', bench);
            else tell('先点商店里电子三脚鱼旁的**购买**。', offers[0].buy);
          } else if (chosen.cell === null && used + hero(chosen.code).level > budget(s)) {
            const over = `上场预算不足。**${used} + ${hero(chosen.code).level}** 超过上限 **${budget(s)} 点**。`;
            if (s.level === 1 && !opening) tell(over + '点商店上方的**升至 2 级**，上限涨到 **9 点**。', top.children[1]);
            else tell(over + '先选场上的武将，点**撤回**腾些点数。', bench);
          } else {
            save();
            const deploying = chosen.cell === null;
            chosen.cell = i;
            s.active = '';
            const left = budget(s) - used - hero(chosen.code).level;
            draw(deploying
              ? `${hero(chosen.code).name}上场了！用了 **${hero(chosen.code).level} 点**，${left ? '还剩 **' + left + ' 点**' : '**点数用满了**'}。`
              : `${hero(chosen.code).name}换好了位置，**不多占点数**。`);
          }
        });
      } else if (column >= 6) cell.classList.add('is-enemy');
      board.append(cell);
    }
    const confirm = button('确认备战', () => {
      if (!ready) return;
      if (opening) start({...s,part:1,gold:17,shop:[...SHOPS[1]],active:''},
        `上一节剩 **${s.gold} 金**。现在换到 **17 金预设**，没有发放战斗奖励。`);
      else start({...s,part:2,score:0}, '本节用固定数字练习结算，不会实际开战。');
    }, 'primary');
    confirm.disabled = !ready;
    const action = box('finish');
    action.append(note(machines === 3 ? '两种羁绊生效。机甲 ×3 在开场时尝试召出一座炮塔。雷 ×3 让被雷属性武将普攻命中的目标在一轮内移动时有 1/4 概率失败。' :
      '羁绊是同类武将一起上场的加成。同职业、同属性或同种族的武将上场满 3 名激活，满 6 名加强。后备和战斗中召出的单位不计。'), confirm);
    right.append(boardTitle,bench,board);
    content.append(left,right);
    main.append(content,action);

    if (opening && own('fire_funeral')) return tell(
      '火葬者要 **7 金**，余款不够买齐机甲。点**撤销**，换个选择。', reverse);
    if (!opening && s.pieces.some(p => hero(p.code).level > 3)) return tell(
      '保留三名机甲只剩 **3 点**，装不下这位。点**撤销**，换个选择。', reverse);
    if (!opening && s.gold - (s.level === 1 ? 4 : 0) < 10) return tell(
      '算上升级，就留不住 **10 金**了。点**撤销**，退回刚才的花费。', reverse);
    if (ready) return guide(opening
      ? '**3 名机甲**激活炮塔，三人也都是雷属性。点**确认备战**切换到中盘预设。'
      : '第四名武将上场，正好留了 **10 金**。点**确认备战**练习结算。', confirm);
    if (pending) return guide('同名强化不增加人数。选一项**本局 +1**，上场点数不变。', controls);
    if (!opening && s.level === 1) return guide('花 **4 金**升至 2 级，上限 **6 → 9**，够再带一名 3 级武将。', top.children[1]);
    if (chosen?.cell === null) {
      const cost = hero(chosen.code).level;
      return guide(`后备不占点数。点**左四列**的绿色空格，上场后 **${used} + ${cost} = ${used + cost} 点**，上限 ${budget(s)}。`, board);
    }
    const reserve = s.pieces.findIndex(p => p.cell === null);
    if (reserve >= 0) return guide(
      `点布阵上方的**后备 · ${hero(s.pieces[reserve].code).name}**，再选绿色空格。`, bench.children[reserve]);
    const suitable = offers.filter(({h}) => opening ? h.race === '机甲' : h.level === 3);
    function read({code, h, info, buy}) {
      if (own(code)) return guide('买同名武将能**升星**。点另一张电子三脚鱼右侧的**强化**试试。', buy);
      if (!info.open) return guide(
        opening ? `点商店里的**${h.name}**，看看数值和技能。`
          : `空了 **3 点**。点商店里的**${h.name}**，看看这位 3 级武将的技能。`, info.firstElementChild);
      const stats = detailRow(info, '数值');
      guide(`看「数值」一行，**范 ${h.stats.attack_range}** 就是射程。读完技能，点右侧**${buy.textContent}**，还剩 **${s.gold - price(h)} 金**。`, buy, stats);
    }
    for (const offer of suitable) offer.info.addEventListener('toggle', () => {
      if (root.contains(offer.info)) read(offer.info.open ? offer : suitable.find(o => o.info.open) || suitable[0]);
    });
    if (suitable.length) read(suitable[0]);
  }

  // This is a worked example, not a recording or a reward-bearing game.
  // The reveal changes only the local illustration. Score and undo stay intact.
  function settlement(main, frames) {
    const demo = box('demo');
    const bar = box('line');
    const label = node('strong','第 30 轮末 · 存活单位');
    const strip = box('survivors');
    const actors = ['我方武将', '敌方武将', '召唤物', '召唤物'];
    actors.forEach((name,i) => strip.append(node('span',name,i ? 'ma-blue' : 'ma-red')));
    const result = box('formula');
    result.setAttribute('aria-live','polite');
    const steps = box('sequence');
    let timer;
    let index = -1;
    function show(i) {
      clearTimeout(timer);
      timer = null;
      index = i;
      const [title, value, why] = frames[i];
      label.textContent = '结算示例 · ' + title;
      result.replaceChildren(node('strong',value),note(why));
      [...steps.children].forEach((step,j) => step.setAttribute('aria-pressed',String(i === j)));
      play.textContent = '播放结算';
    }
    function advance() {
      if (!demo.isConnected) return;
      show((index + 1) % frames.length);
      if (index < frames.length - 1) {
        play.textContent = '暂停';
        timer = setTimeout(advance,2350);
      }
    }
    const play = button('播放结算', () => {
      if (timer) {
        show(index);
        play.textContent = '继续播放';
        return;
      }
      if (play.textContent === '播放结算') index = -1;
      advance();
    });
    frames.forEach(([name],i) => steps.append(button(name,()=>show(i))));
    bar.append(label,play);
    demo.append(bar,strip,steps,result);
    main.append(demo);
    if (s.score) show(s.score === 1 ? 1 : frames.length - 1);
  }

  function renderResults(main) {
    const frames = [
      ['数单位','我方 1　对方 1 + 2 = 3','存活且在场才计数。召唤物各算一个，一名大型单位也只算一个。'],
      ['扣血','3 − 1 = 2　·　30 血 → 28 血','第 30 轮末按数量差扣败方玩家的血。数量相同时随机判胜，败方扣 1 血。'],
      ['算奖励','10 金 + 0 金 = 10 金','本例首次落败，没有胜利金、连败金或装备奖励。结算后的存款才用来算利息。'],
      ['开店','10 + 7 + 1 = 18 金','下轮开店加 7 金基础收入。每存满 10 金加 1 金利息，最多 3 金。'],
    ];
    const rows = [
      {
        title: '打满 30 个战斗轮，这次扣几血？',
        help: '假设双方仍有武将，你有 30 血。下面列出存活单位，可先答题，也可点「播放结算」看分步算例。',
        values: ['扣 1 血','扣 2 血','扣 3 血'], answer: 1,
      },
      {
        title: '下一轮开店时，你有多少金币？',
        help: '本轮首次落败，剩 28 血。没有连败金或装备奖励，保留了 ' + s.gold + ' 金。',
        values: ['17 金','19 金','18 金'], answer: 2,
      },
    ];
    const q = rows[s.score];
    lesson(main, q ? q.title : '备战与结算完成', q ? q.help : '对手由系统配对。备战时经营自己的阵容，战斗时观察双方表现。玩家血量降至 0 淘汰，最后一名幸存者获胜。');
    settlement(main,frames);
    const extras = node('details','','ma-rewards');
    extras.append(node('summary','什么时候还有额外金币？'),
      note('获胜加 1 金。连胜或连败从第 3 场起加 1 金，每延续一场再多 1 金。连胜奖励最多 4 金，连败最多 2 金。胜负变化时重新计数。'),
      note('上场武将带的「点金手」生效时，每件随机发放金币，最少 1 金，最多等于开局人数。这些奖励先入账，下轮再算利息。'));
    main.append(extras);
    if (!q) {
      finish(main, '本例 30 血 → 28 血，10 金 → 18 金。');
      return;
    }
    const choices = box('choices');
    q.values.forEach((label,i)=>choices.append(button(label, () => {
      if (i !== q.answer) {
        tell(`再看一眼，**${label}** 对不上。` + (s.score
          ? '存款加 **7 金**基础收入，每满 **10 金**再加 **1 金**利息，最多 3 金。'
          : '用**敌方存活数减我方存活数**。别漏掉两个召唤物。'), choices);
        return;
      }
      save();
      s.score++;
      draw(s.score === 1 ? '算对了！扣了 **2 血**，还剩 **28 血**。' : '算对了！下轮有 **18 金**，其中 **1 金利息**。');
    })));
    main.append(choices);
    if (s.score) guide('开店时给 **7 金**基础收入，存款每满 **10 金**另加 **1 金**利息。总共多少？', choices);
    else guide('按**存活数之差**扣血，召唤物也计数。你算出差几个了吗？', choices);
  }
  start(bp ? {part:0,moves:[],target:''} :
    {part:0, level:1,gold:10,shop:[...SHOPS[0]],pieces:[],active:''});
}
