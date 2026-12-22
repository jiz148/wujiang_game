// Keep the explanation in the preview the player is already using. Never
// change which actions are available or hide the normal, repeatable forecast.
import { state } from '../core/state.js';
import { accountKey, readProgress, updateProgress } from '../platform/academy-progress.js';

export function unitTip(unit, links, points) {
  if (unit.mounted_on_unit_id) return ["rider","骑手自己走开就会下马。想一起走，请移动坐骑。"];
  if (unit.ridden_by_unit_id || unit.ridden_by_unit_ids?.length) return ["mount","移动坐骑会带上骑手。点骑手的棋子可以单独操作。"];
  if (links.length) return ["linked","同格单位有各自的状态。选中名字，确认你查看的是谁。"];
  if (unit.traits?.some(t=>t.name==="技能后免伤")) return ["ward","想靠普攻打伤这名武将，本回合别先用主动技能。"];
  if (unit.traits?.some(t=>t.name==="回避后重置普攻")) return ["extra","完全躲开他的普攻，会让他恢复普攻次数。"];
  if (unit.physical_immunity && unit.magic_immunity) return ["invulnerable","无敌同时包含物免和魔免。查看状态来源，留意结束时间。"];
  if (unit.magic_immunity) return ["magic","魔免通常能挡住技能。看看普通攻击是否可用。"];
  if (unit.physical_immunity) return ["physical","物免通常能挡普攻。检查技能能否生效。"];
  if (unit.cannot_normal_move && !unit.cannot_move) return ["root","禁普通移动时，部分位移技能仍然可用。"];
  if (points.length) return ["points","计数和魔分开计算。点数的来源和用途可以在「状态」里查看。"];
  if (unit.occupied_cells?.length > 1) return ["large","大单位移动时看整片落脚区。范围技能可能命中它的多格。"];
  if (unit.is_clone) return ["clone","分身能做什么、还能留多久，要看产生它的技能。"];
  if (unit.is_summon) return ["summon","召唤物通常跟随主人行动。看上方顺序，确认现在轮到谁。"];
  if (unit.weather_effect_text) return ["weather","天气会改变能力。打开「详情」看这名武将受到的影响。"];
}

export function attackTip(actor, target, info) {
  if (!actor || !target || info.healing) return;
  if (target.mounted_on_unit_id || target.ridden_by_unit_id || target.ridden_by_unit_ids?.length) {
    return ["recipient","同格时以预览里的名字为准。这次选中的是"+target.name+"。"];
  }
  if (target.traits?.some(t=>t.name==="技能后免伤")) return ["ward-attack",actor.performed_active_skill ?
    "你已用过主动技能，本回合这名目标能免去你的伤害。" : "若先用主动技能，本回合再普攻她会免伤。"];
  if (target.total_shields > 0) return ["shield","普通伤害可能被盾挡下。检查攻击有没有破魔或半破魔。"];
  if (target.magic_immunity && !target.physical_immunity) return ["magic-basic","魔免本身挡不住普通攻击。"];
  if (target.occupied_cells?.length > 1) return ["large-hit","先确认攻击选中的格子，再看目标有没写多格受击的特性。"];
  if (info.amount && Number(actor.stats?.attack)===Number(target.stats?.defense) && Number(info.amount)===0.5)
    return ["equal","攻守相等时，这次基础伤害是半血。连锁和特性还会影响结果。"];
}

export function actionTip(action, actor) {
  if (!actor || !action) return;
  if (action.kind==="move") {
    if (actor.mounted_on_unit_id) return ["rider-move","单独移动就会下马。要带着骑手走，请改选坐骑。"];
    if (actor.occupied_cells?.length > 1) return ["large-move","先看整片新占地，再确认移动。红色斜纹是将离开的格子。"];
    return ["path","点终点自动寻路，也可以逐格调整。确认之前能撤回。"];
  }
  if (action.kind==="attack") return ["basic","悬停在高亮目标上能看伤害估算。普攻次数和技能次数分开算。"];
  if (action.code==="pierce") return ["pierce","看高亮的直线选区。穿刺有自己的范围，和普攻射程分开。"];
  if (action.code==="remote_dragon_breath") return ["square","从一个角拖到对角，再确认选区。先看看会不会打到自己人。"];
  if (action.preview?.selection?.mode==="pattern_cells") return ["area","确认高亮区域里的敌我单位。拖动选区可以调整覆盖方向。"];
  if (action.mana_point_cost > 0) return ["charge","魔力点和魔是两种资源。先在状态里确认点数。"];
  if (action.timing==="instant") return ["instant","随时技也要满足发动条件。对方行动时留意响应窗口。"];
}

export function responseTip(choices, source, targets) {
  if (choices.some(a=>a.code==="evasion" && a.preview?.resets_attack))
    return ["reset", "完全躲开这一击，"+(source?.name || "对手")+"的普攻次数会重置。先看看他还追不追得上。"];
  if (choices.some(a=>Object.keys(a.preview?.shield_break || {}).length))
    return ["break","护盾可能被击碎。先看选项上的破盾提示，再决定是否响应。"];
  if (choices.some(a=>a.code==="evasion"))
    return ["evade","能移动的格子不一定安全。选回避后看哪些格能脱离原范围。"];
  if (choices.some(a=>a.code==="light_wall") && targets.length>1)
    return ["wall","光墙按目标付费。先确认保护谁，再看剩余魔力。"];
  if (choices.length) return ["chain","攻击还没结算。响应会先执行，在下方可以查看结算顺序。"];
}

const slots = new WeakMap();
export function placeTrainingTip(host, suggestion, before=null) {
  if (!host?.isConnected) return;
  const last = slots.get(host);
  const enabled = suggestion && state.screen==="battle" && !state.room?.tutorial && !state.replayMode && !state.historicalMatchId;
  const progress = enabled && readProgress();
  const key = progress?.hints && [accountKey(),state.room?.match_id,state.room?.input_version,...suggestion].join("/");
  if (last?.key && last.key===key && last.line.parentNode===host) return;
  if (last) {
    clearTimeout(last.timer);
    last.line.remove();
    slots.delete(host);
  }
  if (!key || progress.seen.includes(suggestion[0])) return;
  const [id, text] = suggestion;
  const line=document.createElement("div");
  line.className="academy-tip";
  line.textContent=text;
  host.insertBefore(line,before);
  const account=accountKey();
  // A quick pointer pass or invisible panel should not consume a first hint.
  const timer=setTimeout(()=>{
    if (account!==accountKey() || !line.isConnected || !line.getClientRects().length) return;
    if (host.classList.contains("cr-scroll")) {
      const view = host.getBoundingClientRect();
      const tip = line.getBoundingClientRect();
      if (tip.top < view.top || tip.bottom > view.bottom) return;
    }
    updateProgress(data=>{if (data.hints && !data.seen.includes(id)) data.seen.push(id);});
  },900);
  slots.set(host,{key,line,timer});
}
