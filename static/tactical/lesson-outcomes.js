// Explain the action that just resolved, not the action suggested by the coach.
// Some successful steps immediately replace the board with the next exercise.
// In those cases only describe what the completed step guarantees.
const friend = battle => battle.units.find(u => u.player_id === 1);
const enemy = battle => battle.units.find(u => u.player_id === 2);
const skill = (unit, code) => unit.skills.find(s => s.code === code);
const lastEvent = battle => battle.visual_events?.at(-1);

const location = unit => "第" + (unit.position.y+1) + "行第" + (unit.position.x+1) + "列";
const movesLeft = unit => Math.max(0,unit.normal_move_actions_per_turn-unit.normal_move_actions_used);

function snowGiantHit(previous, current) {
  const zela = friend(current);
  const attack = zela.attacks_used > friend(previous).attacks_used;
  const left = enemy(current)?.hp ?? 0;
  const loss = enemy(previous).hp - left;
  if (!left) {
    return attack
      ? `这记普攻打掉了最后 **${loss} 血**。你看，龙息用完了，**普攻还在**。`
      : `龙息打掉了最后 **${loss} 血**。这回合你打出了**两次龙息和一次普攻**。`;
  }
  if (attack) return `普攻打掉了 **${loss} 血**。洁拉还有 **${zela.mana} 魔**，龙息的次数也没变。`;
  const breath = skill(zela, "remote_dragon_breath");
  const casts = breath.max_uses_per_turn - breath.uses_this_turn;
  if (!casts) return `龙息用完了，雪巨人只剩 **${left} 血**。放心，**普攻不用魔**。`;
  return `这口龙息打掉了 **${loss} 血**。洁拉的魔从 ${friend(previous).mana} 降到 **${zela.mana}**，还能再喷一次。`;
}

function ellieHit(previous, current) {
  const fire = friend(current);
  if (current.winner === 1) return "你先靠近再普攻，**没用主动技能**，艾莉的免伤就没生效。";
  if (fire.attacks_used > friend(previous).attacks_used) {
    return "普攻打中了，艾莉却**没掉血**。她能免疫用过主动技能的对手造成的伤害。";
  }
  if (fire.performed_active_skill) {
    return "火葬者用过主动技能了。艾莉的特性让她**这回合不怕他的攻击**。";
  }
  const attack = current.active_units?.find(u => u.unit_id === fire.id)
    ?.actions?.actions?.find(a => a.code === "attack");
  return attack?.preview?.target_unit_ids?.includes(enemy(current).id)
    ? "你已经走进射程了。**普通移动不算技能**，艾莉的免伤还没触发。"
    : "移动机会用掉了，这里却**打不到艾莉**。普攻还得对准直线。";
}

export function lessonOutcome(before, after) {
  const step = before?.lesson;
  const next = after?.lesson;
  const previous = before?.battle;
  const current = after?.battle;
  if (!step?.lesson_id || step.completed_at || step.lesson_id !== next?.lesson_id ||
      step.started_at !== next.started_at || step.retry_count !== next.retry_count ||
      !previous?.units || !current?.units) return "";
  // Combo, pursuit and repeated summons can resolve several times in one step.
  // A poll, a changed selection or opening the dossier isn't a new resolution.
  if (step.step_id === next.step_id && lastEvent(previous)?.id === lastEvent(current)?.id) return "";
  const was = friend(previous);
  const now = friend(current);
  switch (step.step_id) {
    case "select_unit":
      return "选中了洁拉。**外圈满，血是 1**。现在看她的射程和距离。";
    case "move": {
      const foe = enemy(current);
      return `确认后，距离从 ${foe.position.x-was.position.x} 格缩到 **${foe.position.x-now.position.x} 格**。走了 ${now.normal_move_steps_used} 步，**1 次移动已用完**，还能普攻。`;
    }
    case "basic_attack":
      return `洁拉攻 ${now.stats.attack}，魔战士守 ${enemy(current).stats.defense}。**攻守相等扣 ${enemy(previous).hp-enemy(current).hp} 血**，血 ${enemy(previous).hp} → ${enemy(current).hp}。`;
    case "end_turn":
      return "你结束了回合，魔战士发起普攻。**连锁**给你一次抢先响应的机会。";
    case "reaction":
      return now.hp < was.hp
        ? `你没开光墙，洁拉剩 **${now.hp} 血**，手里还留着 **${now.mana} 魔**。`
        : `**${was.mana-now.mana} 魔** → 光墙先加 1 层临时盾 → 普攻击碎盾，洁拉**没掉血**。`;
    case "finish":
      return now.attacks_used > was.attacks_used
        ? `新回合，普攻次数恢复了。你**没花魔**就打掉了最后 **${enemy(previous).hp} 血**。`
        : `龙息覆盖了魔战士站的格子，花 **${was.mana-now.mana} 魔**打掉了最后 **${enemy(previous).hp} 血**。`;
    case "combo":
      return snowGiantHit(previous, current);
    case "speed":
      return "神速让火葬者**下次能走 5 格**。他还没迈步，移动机会还在。";
    case "approach":
      return `你一口气走了 **${now.normal_move_steps_used} 格**！神速让这一步走得远，移动次数还是用掉了。`;
    case "pierce":
      return "穿刺沿**同一排**命中了两名敌人。换一个方向，命中的格子也会变。";
    case "area":
      return "这次你把龙息往上挪了。**两个敌人都掉了血**，下方的队友毫发无伤。";
    case "harden":
      return `魔战士的守从 ${was.stats.defense} 升到了 **${now.stats.defense}**。现在对面攻 ${enemy(current).stats.attack}，打中只扣半血。`;
    case "yield":
      return `火葬者出手了。刚才你留下了 **${now.mana} 魔**，现在还能用保护。`;
    case "protect":
      return "**1 魔** → 保护先加 2 层盾 → 普攻击碎 1 层，魔战士**没掉血**。";
    case "jump":
      return `你花 **${was.mana-now.mana} 魔**飞过队友，落在 **${now.position.x-was.position.x} 格**外。飞跃能越过挡路的单位。`;
    case "jump_end":
      return "对面的洁拉放了龙息。她瞄准的是**这四个格子**，伤害还没落下。";
    case "dodge":
      return "**0.5 魔** → 上衫先移动 1 格 → 龙息落在原选区，**没打中**。";
    case "repel":
      return "**1 魔** → 先加盾，再把敌人推开 1 格。普攻仍打原格，**护盾挡下了伤害**。";
    case "position":
      return "洁拉和盖泽尔站在了**同一排**，距离也够近。光墙能护住队友了。";
    case "wait":
      return "魔战士盯上了半血的盖泽尔。虽然轮到敌人，**洁拉仍能连锁救人**。";
    case "support":
      return "**1 魔** → 光墙先加临时盾 → 盾挡住普攻，盖泽尔保住了 **0.5 血**。";
    case "together":
      return `2 人 × 1 魔＝**${was.mana-now.mana} 魔**。光墙先给每人 1 层临时盾，龙息打碎护盾，**两人都没掉血**。`;
    case "first_strike":
      return "上衫完全躲开了这一击。盲人剑士的特性把**普攻次数还给了你**。";
    case "chase":
      if (next.step_id !== step.step_id) return "追上了！你用刚才**恢复的普攻**击败了上衫。";
      if (was.mana > now.mana) return `剑士的速是 0，却照样能走。刚才这段路花了 **${was.mana-now.mana} 魔**，每格 1 魔。`;
      return "这一击**没碰到上衫**。剑士的普攻只能打到身边的八格。";
    case "investigate":
      return ellieHit(previous, current);
    case "hide":
      return "你还能看见红衣。**隐身**让对手没法直接点她，范围技能仍可能打中。";
    case "reveal":
      return "**使用技能 → 隐身解除**。蓄力没有攻击，红衣仍然现形了。";
    case "detect":
      return "红衣还在隐身。靠式的**特性1**，你能看见她，直接选中她，一击取胜。";
    case "test_magic":
      return "同一口龙息，猎手靠**魔免**挡住了。天使只有物免，掉了半血。";
    case "test_attack":
      return "猎手这次掉血了。魔免挡得住龙息，却**挡不住普攻**。";
    case "dive":
      return "钻地获得**无敌**，同时有物免和魔免。不能普通移动，前两次本人回合末另选钻行路径。点「演示」看受击和第三回合。";
    case "store":
      return `岩石兵**一被锁定**就拿到了 **${now.mana_points} 魔力点**。震开挡住了普攻，点数照拿。`;
    case "grow":
      return `岩石兵花了 **${was.mana_points-now.mana_points} 魔力点**，变成 **${now.occupied_cells.length} 格**大。蓝色的魔没少。`;
    case "large_move":
      return `左上参照格从${location(was)}到${location(now)}，走了 **${now.normal_move_steps_used} 步**。每一步都要放得下四格身体。`;
    case "many_cells": {
      const foe = enemy(current);
      const hit = lastEvent(current)?.metadata?.hits?.find(h => h.target_id === foe.id);
      const power = hit?.attack ?? now.stats.attack + 1;
      return `覆盖 **4 格** → 护卫特性封顶 **2 格** → 攻 ${now.stats.attack}＋1。攻 ${power} 对守 ${foe.stats.defense}，从 0.5 减半两次，扣 **${enemy(previous).hp-foe.hp} 血**。`;
    }
    case "ride":
      return `坐骑带着骑士到了${location(now)}。只用了马的移动，**骑士还可移动 ${movesLeft(now)} 次**。`;
    case "dismount": {
      const horse = current.units.find(u=>u.id===was.mounted_on_unit_id);
      return `走出坐骑占格，**自动下马**。骑士在${location(now)}，还可移动 ${movesLeft(now)} 次。马在${location(horse)}，还可移动 ${movesLeft(horse)} 次。`;
    }
    case "bind":
      return "**同格两个单位**。捆绑期间蛇跟着魔战士移动。点「演示」看看能选谁、什么时候分开。";
    case "clone":
      return "这次分裂造出了完整的龙骑。仔细看，两名龙骑**各用各的魔**。";
    case "split":
      return `本体花 **${was.mana-now.mana} 魔**，剩 ${now.mana}，完整复制体仍有 ${current.units.find(u=>u.hero_code==='dragon_rider_copy').mana} 魔。新出的 **${current.units.filter(u => u.is_clone).length} 个分身**本回合不能动，本体停手。`;
    case "summon_three": {
      const count = skill(now, "super_messenger_crow").uses_this_turn;
      return count < 3
        ? `第 ${count} 只乌鸦来了，魔还是 ${now.mana}。本回合还能**免费召唤 ${3-count} 次**。`
        : "第三只也没花魔。现在**免费次数用完了**，再召就得花魔。";
    }
    case "summon_paid":
      return `第四只乌鸦花了 **${was.mana-now.mana} 魔**。你看，场上多了帮手，行动条却没多出一个回合。`;
    case "destroy":
      return "穿刺击破了银角。对面还有一名武将，战斗继续，银角就有机会**回场**。";
    case "return": {
      const unit=current.units.find(u=>u.hero_code==="excel_r108");
      return `技能击破 → 红方回合末 → **银角回场**。本题教学代蓝方选了${location(unit)}，银角血 ${unit.hp}，魔 ${unit.mana}。普攻击破不触发。`;
    }
    case "charge":
      return `**魔 ${was.mana} → ${now.mana}**　**◆ 魔力点 ${was.mana_points} → ${now.mana_points}**。蓄力增加点数，不花魔。`;
    case "spend":
      return `**魔 ${was.mana} → ${now.mana}**　**◆ 魔力点 ${was.mana_points} → ${now.mana_points}**。确认时记下攻值并清零点数。攻 ${was.mana_points} 高于守 ${enemy(previous).stats.defense}，扣 **1 血**。`;
    case "eye":
      return "天眼看到了火葬者的特性。你刚选好**向谁借**，还没选借哪一项。";
    case "trait": {
      const borrowed = now.statuses.find(s => s.name === "天眼借特性");
      const label = borrowed?.trait_label || (borrowed?.trait_number ? "特性" + borrowed.trait_number : "一项特性");
      return `小十郎借到了**火葬者的${label}**，能用两个自己的回合。火葬者也还留着它。`;
    }
    case "take":
      return "花 1 魔，魔战士从蓝方变为**红方指挥**，行动顺序不变。";
    case "yield_control":
      return "轮到魔战士了。你看，**行动顺序没变**，这次却由你来操作。";
    case "controlled_move":
      return "魔战士在原顺位行动了。移动终点要在操纵者周围 **9×9 区域**内。点「演示」看解除条件。";
    case "snow":
      return `大雪崩不耗魔。雪巨人属冰，速 ${was.stats.speed} → **${now.stats.speed}**。火葬者非冰，被**禁移**。`;
    case "snow_move":
      return `你让雪巨人一次走了 **${now.normal_move_steps_used} 格**。多出来的两格，正是大雪崩给冰属性的加速。`;
    case "forge":
      return "阿瓦隆出现在两人之间。它是召唤物，**刚登场还不能行动**。";
    case "equip_wait":
      return "对手也结束了回合。现在轮到上衫，他是**剑士**，符合圣剑的装备条件。";
    case "equip_ally":
      return "新一轮开始了。又轮到纹章，**阿瓦隆也能行动**，可以给剑士装备了。";
    case "sword": {
      const general = b => b.units.find(u => u.hero_code === "excel_r215");
      return `阿瓦隆**不再占格**。上衫的守从 ${general(previous).stats.defense} 升到 **${general(current).stats.defense}**，多了取消装备的技能。点「演示」看回血和取消。`;
    }
    case "outnumber":
      return "这只乌鸦也算一名单位。你把人数变成了 **2 比 1**，现在是你领先。";
    case "round_end":
      return `第 ${current.round_number} 轮双方都结束了回合。超级信鸦和报信乌鸦 **2 比 1** 胜过魔战士。点「判胜规则」核对计数。`;
    default:
      return "";
  }
}
