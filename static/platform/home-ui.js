// All profile views use the signed-in seat's results. Never infer ownership from a name.
(function (global) {
  const fields = [
    ["kills", "击破"], ["damage_dealt", "造成伤害"], ["damage_taken", "承受伤害"],
    ["healing_done", "治疗"], ["shields_broken", "破盾"], ["chain_reactions", "连锁响应"],
  ];
  const escapeMap = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => escapeMap[ch]);
  const num = value => Math.round((Number(value) || 0) * 100) / 100;
  const pct = rate => `${Math.round(rate * 1000) / 10}%`;
  const date = (seconds, time = false) => {
    if (!seconds) return "—";
    const d = new Date(seconds * 1000);
    const pad = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}/${pad(d.getMonth()+1)}/${pad(d.getDate())}`
      + (time ? ` ${pad(d.getHours())}:${pad(d.getMinutes())}` : "");
  };
  const duration = seconds => {
    const n = Math.round(Number(seconds) || 0);
    if (n >= 3600) return `${Math.floor(n/3600)} 时 ${Math.floor(n/60)%60} 分`;
    return `${Math.floor(n/60)} 分 ${n%60} 秒`;
  };
  const option = (key, name, current) =>
    `<option value="${esc(key)}"${current === key ? " selected" : ""}>${esc(name)}</option>`;
  const choices = (items, current) => items.map(([key, name]) => option(key, name, current)).join("");
  const metric = (label, value) => `<div class="pp-metric"><span>${label}</span><strong>${value}</strong></div>`;
  const bar = rate => `<span class="pp-bar"><i style="width:${pct(Math.min(1, Math.max(0, rate)))}"></i></span>`;
  const score = item => `<span class="pp-score">${num(item.wins)} 胜 · ${num(item.losses)} 负</span>`;
  const heroAttr = item => `data-pp-hero="${esc(item.hero_code)}"`;
  const resultName = result => result === "win" ? "胜利" : "落败";

  function resultsStrip(results, matches) {
    if (!results.length) return "";
    return `<div class="pp-recent"><span>近 ${results.length} 场</span>
      <div class="pp-streak">${results.map((result, i) => {
        const m = matches[i];
        const label = `${date(m?.finished_at, true)} · ${m?.mode_name || ""} · ${resultName(result)}`;
        return `<button type="button" data-pp-match="${i}" class="pp-${esc(result)}"
          title="${esc(label)}" aria-label="查看 ${esc(label)}">${result === "win" ? "胜" : "负"}</button>`;
      }).join("")}</div><span>最新在左</span></div>`;
  }

  function summaryBlock(item, results, matches, lastMetric) {
    return `<section class="pp-summary pp-box">
      <div class="pp-summary-row">
        <div class="pp-ring" style="--rate:${pct(item.win_rate)}"><div><strong>${pct(item.win_rate)}</strong>胜率</div></div>
        <div class="pp-results"><strong>${num(item.matches)} <small>场</small></strong>${score(item)}</div>
        <div class="pp-summary-stats">
          ${metric("当前连胜", num(item.win_streak))}${metric("最高连胜", num(item.best_win_streak))}
          ${metric("个人 MVP", num(item.mvp_count))}${lastMetric}
        </div>
      </div>
      ${resultsStrip(results, matches)}
    </section>`;
  }

  function combat(item, average) {
    const count = num(item.stats_matches);
    return `<section class="pp-box pp-combat">
      <div class="pp-section-title"><h3>战斗表现</h3>
        ${count ? `<span>有明细的 ${count} 场</span><div class="pp-toggle">
          <button type="button" data-pp-average="yes" aria-pressed="${average}">场均</button>
          <button type="button" data-pp-average="no" aria-pressed="${!average}">累计</button></div>` : ""}
      </div>
      ${count ? `<div class="pp-metrics">${fields.map(([key,label]) => metric(label, num(item[key] / (average ? count : 1)))).join("")}</div>`
        : '<p class="pp-note">这些对局没有可归属到你席位的战斗明细。</p>'}
    </section>`;
  }

  function renderProgression(hero) {
    const next = num(hero.next_mastery_threshold);
    return `<div class="pp-mastery">
      <div class="pp-section-title"><h3>武将熟练度</h3><b>${esc(hero.mastery_level)} · ${num(hero.mastery_points)} 点</b></div>
      ${bar(next ? hero.mastery_points / next : 1)}
      <span>${next ? `距离「${esc(hero.next_mastery_level)}」还差 ${num(hero.points_to_next_level)} 点` : "已达到最高等级"}</span>
      <small>累计全部对局，每次出场获得 1 点，胜利额外获得 1 点。</small>
    </div>`;
  }

  function goal(data) {
    const target = data.next_goal;
    if (!target?.hero_code || !data.heroes.some(h => h.hero_code === target.hero_code)) return "";
    return `<button type="button" class="pp-goal" ${heroAttr(target)}><b>下一目标</b><span>${esc(target.message)}</span><span>›</span></button>`;
  }

  function breakdown(items, modeLinks = false) {
    return items.map(item => {
      const inner = `<div><strong>${esc(item.mode_name || item.hero_name)}</strong><span>${num(item.matches)} 场</span></div>
        ${bar(item.win_rate)}<div>${score(item)}<b>${pct(item.win_rate)}</b></div>`;
      return modeLinks
        ? `<button type="button" class="pp-breakdown" data-pp-mode="${esc(item.mode)}">${inner}</button>`
        : `<div class="pp-breakdown">${inner}</div>`;
    }).join("");
  }

  function renderOverview(data, view) {
    const s = data.summary;
    if (!s.matches) return emptyState(view);
    return `${summaryBlock(s, data.recent_results, data.matches, metric("平均用时", duration(s.average_seconds)))}
      <div class="pp-columns">
        <section class="pp-box">
          <div class="pp-section-title"><h3>常用武将</h3><button type="button" class="pp-link" data-pp-action="heroes">全部 ${data.heroes.length} 位 ›</button></div>
          ${data.heroes.slice(0, 5).map((hero, index) => `<button type="button" class="pp-favorite" ${heroAttr(hero)}>
            <small>0${index+1}</small><strong>${esc(hero.hero_name)}</strong><span>${num(hero.matches)} 场</span>
            <b>${pct(hero.win_rate)}</b><span>›</span></button>`).join("") || '<p class="pp-note">暂无武将记录</p>'}
          ${goal(data)}
        </section>
        <section class="pp-box">
          <div class="pp-section-title"><h3>模式胜率</h3><span>累计 ${duration(s.total_seconds)}</span></div>
          ${breakdown(data.modes, true)}
        </section>
      </div>
      ${combat(s, view.average)}`;
  }

  const sorts = [["matches","出场最多"],["wins","胜场最多"],["win_rate","胜率最高"],["mvp_count","MVP 最多"],
    ["mastery_points","熟练度最高"],["last_played_at","最近使用"]];
  function heroRows(data, view) {
    const query = view.search.trim().toLowerCase();
    const rows = data.heroes.filter(h => h.hero_name.toLowerCase().includes(query) && (!view.minimum || h.matches >= 5))
      .sort((a,b) => b[view.sort] - a[view.sort] || b.matches - a.matches || b.wins - a.wins);
    if (!rows.length) return '<p class="pp-note">没有符合条件的武将。试试其他名称或取消出场限制。</p>';
    return `<div class="pp-hero-row pp-legend"><span>武将</span><span>熟练度</span><span>出场</span><span>胜 / 负</span>
      <span>胜率</span><span>MVP</span><span>最近出场</span><span></span></div>
      ${rows.map(h => `<button type="button" class="pp-hero-row" ${heroAttr(h)}>
        <strong>${esc(h.hero_name)}</strong><span>${esc(h.mastery_level)} · ${num(h.mastery_points)}</span>
        <span>${num(h.matches)} 场</span><span>${num(h.wins)} / ${num(h.losses)}</span>
        <b>${pct(h.win_rate)}</b><span>${num(h.mvp_count)}</span><span>${date(h.last_played_at)}</span><span>›</span>
      </button>`).join("")}`;
  }

  function renderHeroes(data, view) {
    if (!data.heroes.length) return emptyState(view);
    return `<div class="pp-tools">
      <input type="search" aria-label="搜索武将" placeholder="搜索我的武将" data-pp-search value="${esc(view.search)}">
      <select aria-label="武将排序" data-pp-filter="sort">${choices(sorts,view.sort)}</select>
      <label><input type="checkbox" data-pp-minimum ${view.minimum ? "checked" : ""}> 至少 5 场</label>
      <span>已用 ${data.heroes.length} 位 · 熟练度按全部对局累计</span>
    </div>
    ${goal(data)}<section class="pp-box pp-roster">${heroRows(data,view)}</section>`;
  }

  function renderHero(data, view, overall) {
    const hero = data.heroes.find(h => h.hero_code === view.hero);
    const name = data.hero_options.find(h => h.hero_code === view.hero)?.hero_name;
    const head = `<div class="pp-tools"><button type="button" data-pp-action="heroes">‹ 我的武将</button>
      <h3>${esc(name || hero?.hero_name)}</h3>
      <button type="button" class="pp-link" data-pp-action="related">相关对局 ›</button></div>`;
    if (!hero) return head + emptyState(view);
    return `${head}
      ${summaryBlock(hero, hero.recent_results, data.matches, metric("我的出场占比", overall?.matches ? pct(hero.matches / overall.matches) : "—"))}
      ${combat(hero, view.average)}
      <div class="pp-columns"><section class="pp-box">${renderProgression(hero)}
        <div class="pp-dates"><span>所选范围首次登场 <b>${date(hero.first_played_at)}</b></span>
        <span>最近登场 <b>${date(hero.last_played_at)}</b></span></div>
      </section><section class="pp-box">
        <div class="pp-section-title"><h3>常遇对手</h3><span>对方有该武将时的胜率</span></div>
        ${breakdown(hero.opponents || []) || '<p class="pp-note">暂无对手阵容记录</p>'}
      </section></div>`;
  }

  function emptyState(view) {
    const filtered = view.mode !== "all" || view.days !== "0" || view.hero || view.result !== "all";
    return `<div class="pp-empty"><h3>${filtered ? "没有符合条件的对局" : "还没有战绩"}</h3>
      ${filtered ? '<button type="button" data-pp-action="reset">清除筛选</button>' :
        "<p>完成标准选将、随机选人或 BP 对局后，就能在这里查看你的武将表现。</p>"}</div>`;
  }

  function matchDetails(match) {
    const post = match.postgame || {};
    const seat = s => String(s.player_id) === String(match.viewer_seat_id);
    const teams = new Map();
    for (const player of match.seats) {
      const id = String(player.team_id);
      if (!teams.has(id)) teams.set(id, []);
      teams.get(id).push(player);
    }
    const allies = players => players.some(seat);
    const lineups = [...teams.values()].sort((a,b) => Number(allies(b)) - Number(allies(a)));
    const meta = [
      post.round_limit && `第 ${num(post.round_number)}/${num(post.round_limit)} 轮`,
      post.completed_turns && `${num(post.completed_turns)} 个武将回合`,
      match.mvp_name && `MVP ${esc(match.mvp_name)} ${esc(post.mvp?.owner_name)}`,
    ].filter(Boolean);
    const mine = (post.hero_stats || []).filter(h => String(h.owner_seat_id) === String(match.viewer_seat_id)
      && String(h.player_id ?? match.viewer_team_id) === String(match.viewer_team_id));
    return `<div class="pp-detail">
      <p>${esc(match.reason_text)}</p><p>${meta.join(" · ")}</p>
      <div class="pp-lineups">${lineups.map(players => `<div>
        <h4>${allies(players) ? "我方" : "对方"} ${esc(players[0].team_name)}</h4>
        ${players.map(s => `<p><b>${esc(s.name)}${seat(s) ? "（你）" : ""}</b> ${esc(s.hero_summary || s.hero_roster?.map(h => h.name).join("、"))}</p>`).join("")}
      </div>`).join("")}</div>
      ${mine.map(h => `<div class="pp-personal"><b>${esc(h.name || h.hero_code)}</b>
        ${fields.filter(([key]) => h[key] != null).map(([key,label]) => `<span>${label} ${num(h[key])}</span>`).join("")}</div>`).join("")}
      ${(post.key_turns || []).filter(t => !t.detail || t.detail !== match.reason_text)
        .map(t => `<p class="pp-turn">第 ${num(t.turn_index)} 个武将回合 · ${esc(t.title)} ${esc(t.detail)}</p>`).join("")}
      <small>场次 ${esc(match.match_id)}</small>
    </div>`;
  }

  function renderRecentMatches(data, view) {
    const pages = Math.ceil(data.total / data.page_size);
    const heroes = data.hero_options.map(h => [h.hero_code,h.hero_name]);
    return `<div class="pp-tools">
      <select data-pp-filter="hero" aria-label="按我的武将筛选">${choices([["","全部武将"],...heroes],view.hero)}</select>
      <select data-pp-filter="result" aria-label="对局结果">${choices([["all","全部结果"],["win","胜利"],["loss","落败"]],view.result)}</select>
      <span>共 ${num(data.total)} 场</span>
      ${view.hero ? `<button type="button" class="pp-link" data-pp-hero="${esc(view.hero)}">查看武将表现 ›</button>` : ""}
    </div>
    ${!data.matches.length ? emptyState(view) : data.matches.map((m, i) => `<details class="pp-match" ${view.expanded === i ? "open" : ""}>
      <summary>
        <b class="pp-${esc(m.result)}">${resultName(m.result)}</b>
        <strong>${esc(m.my_heroes.map(h => h.name).join("、") || "未记录武将")}</strong>
        <span>${m.is_mvp ? '<b class="pp-mvp">MVP</b>' : ""}</span>
        <span>${esc(m.mode_name)}</span><span>${duration(m.duration_seconds)}</span><time>${date(m.finished_at,true)}</time>
      </summary>${matchDetails(m)}</details>`).join("")}
    ${pages > 1 ? `<div class="pp-pages"><button type="button" data-pp-page="-1" ${data.page <= 1 ? "disabled" : ""}>上一页</button>
      <span>${num(data.page)} / ${pages}</span><button type="button" data-pp-page="1" ${data.page >= pages ? "disabled" : ""}>下一页</button></div>` : ""}`;
  }

  global.WujiangHomeUi = Object.freeze({
    renderOverview, renderHeroes, heroRows, renderHero, renderRecentMatches, renderProgression, combat, esc,
  });
})(globalThis);
