// Only public positions and the existing staged selection are read here.
import { state } from '../core/state.js';
import { coverageHint } from './lesson-prompts.js';

export function usefulDirection(id,buttons) {
  return buttons.find(btn => {
    const cells=JSON.parse(btn.dataset.lessonArea || "[]");
    return cells.length && !coverageHint(id,cells);
  });
}

export function lessonPreview(id,actor,code,draft={},battle=state.battle) {
  if (!actor) return "";
  const path=draft?.path || [];
  if (code==="move" && path.length) {
    if (id==="large_move" || id==="ride") {
      const rightTwo=path.length===2 && path.every((p,i)=>p.x===actor.position.x+1+i && p.y===actor.position.y);
      const why=id==="large_move" && rightTwo ? "从左上格起，先到右上格，再到右侧空格。" : "整块轮廓一起移动。";
      return `预览 ${path.length} 步。${why}确认才落位。`;
    }
    if (id==="chase") return `预览 ${path.length} 步，每步 1 魔。确认后才会移动并付费。`;
    if (id==="move" || id==="approach") {
      const max=id==="approach" ? 5 : actor.stats.speed;
      return `预览 ${path.length}/${max} 步，还可加 ${max-path.length} 步。确认才移动并用掉这回合的 1 次移动机会。`;
    }
    return "这是路线预览。还可撤销，确认后才移动。";
  }
  if (code==="attack" && ["combo","basic_attack","finish","investigate","detect","test_attack"].includes(id))
    return "这次普攻只需选人，点中就发起攻击，不用再确认。对方仍可能响应。";
  if (code==="remote_dragon_breath" || code==="pierce") {
    if (!draft?.cells?.length) return "拖出范围，或点一格再用箭头调整方向。选区能改，点完成选择才出手。";
    return "箭头从点选格向外延伸选区。只调整方向，不会施放。核对敌友后再提交。";
  }
  if (code==="light_wall") return "每选 1 人花 1 魔，先给每人 1 层临时盾，再结算攻击。连锁结束，剩余临时盾消失。";
  if (id==="summon_three" || id==="summon_paid" || id==="outnumber") {
    const caster=battle.units.find(u=>u.hero_code==="excel_r324");
    const crow=caster?.skills?.find(skill=>skill.code==="super_messenger_crow");
    if (!crow) return "";
    const free=Math.max(0,3-crow.uses_this_turn);
    const price=free?0:crow.mana_cost;
    const lead=id==="outnumber" ? "第 30 轮末比在场单位数。召鸦也计数。" : `信鸦本回合还可免费召 ${free} 次。`;
    return `${lead}下一只花 ${price} 魔，魔 ${caster.mana} → ${caster.mana-price}。`;
  }
  if (id==="charge" || id==="spend") {
    const pay=id==="spend";
    const red=battle.units.find(u=>u.hero_code==="excel_r029");
    if (!red) return "";
    return `魔 ${red.mana} → ${red.mana-Number(pay)}　◆ 魔力点 ${red.mana_points} → ${pay?0:red.mana_points+1}。${pay?"确认施放就清零，本击攻 "+red.mana_points+"。":"本回合可蓄力 1 次。"}`;
  }
  if (id==="snow_move") {
    const effect=battle.field_effects?.find(f=>f.weather_name==="大雪崩");
    if (effect) return `大雪崩剩 ${effect.duration} 次武将回合末，双方都计。雪巨人速 3＋2＝5，火葬者禁移、禁主动技能。`;
  }
  return "";
}

const marked = new Set();
export function clearLessonMarks() {
  for (const el of marked) {
    delete el.dataset.lessonEdge;
    if (el.classList.contains("lesson-map-tag") || el.classList.contains("lesson-boundary")) el.remove();
  }
  marked.clear();
}

export function markLessonBoard(id,battle) {
  clearLessonMarks();
  const units=battle.units;
  const pieces=document.getElementById("board-pieces");
  if (!pieces) return;
  if (["large_move","controlled_move","yield_control","ride","dismount","sword","summon_three","summon_paid"].includes(id)) {
    const width=pieces.getBoundingClientRect().width;
    if (width) pieces.style.setProperty("--lesson-tag-size",Math.min(36,11*pieces.offsetWidth/width)+"px");
  }
  // A footprint and its rider are distinct even when both occupy one cell.
  function mark(p,edge,tag,below=false) {
    if (!p) return;
    const el=document.querySelector(`#board .cell[data-x="${p.x}"][data-y="${p.y}"]`);
    if (!el) return;
    if (edge) el.dataset.lessonEdge=edge;
    marked.add(el);
    if (tag) {
      // Tiles sit below the pieces. Labels need the same grid as the tokens.
      const label=document.createElement("span");
      label.className="lesson-map-tag";
      if (below) label.classList.add("is-below");
      label.textContent=tag;
      label.style.gridColumn=String(p.x+1);
      label.style.gridRow=String(p.y+1);
      pieces.append(label);
      marked.add(label);
    }
  }
  if (id==="controlled_move" || id==="yield_control") {
    const center=units.find(u=>u.hero_code==="excel_r078")?.position;
    if (!center) return;
    // Clip the moving 9×9 square to the visible board. Do not add grid
    // tracks past the edge when the controller is near a corner.
    let farX=center.x;
    let farY=center.y;
    document.querySelectorAll("#board .cell").forEach(el=>{
      const distance=Math.max(Math.abs(Number(el.dataset.x)-center.x),Math.abs(Number(el.dataset.y)-center.y));
      if (distance>4) {
        el.dataset.lessonEdge="outside";
        marked.add(el);
      } else {
        farX=Math.max(farX,Number(el.dataset.x));
        farY=Math.max(farY,Number(el.dataset.y));
      }
    });
    const boundary=document.createElement("span");
    boundary.className="lesson-boundary";
    boundary.style.gridColumn=Math.max(1,center.x-3)+" / "+(farX+2);
    boundary.style.gridRow=Math.max(1,center.y-3)+" / "+(farY+2);
    pieces.append(boundary);
    marked.add(boundary);
    mark(center,null,"中心");
    mark(units.find(u=>u.statuses?.some(s=>s.name==="操纵"))?.position,null,"红方",true);
  } else if (id==="ride" || id==="dismount") {
    const rider=units.find(u=>u.mounted_on_unit_id);
    if (!rider) return;
    const horse=units.find(u=>u.id===rider.mounted_on_unit_id);
    for (const p of horse?.occupied_cells || []) mark(p,"body");
    if (!document.querySelector(".large-move-layer")) mark(rider.position,"body","骑乘");
  } else if (id==="sword") {
    mark(units.find(u=>u.hero_code==="excel_r215")?.position,"body","目标");
    mark(units.find(u=>u.hero_code==="excel_r311")?.position,null,"召唤者");
  } else if (id==="summon_three" || id==="summon_paid") {
    units.filter(u=>u.is_summon).forEach((u,i)=>mark(u.position,null,"鸦 "+(i+1)));
  }
}

