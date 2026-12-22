import { academyRules } from '../platform/academy-rules.js';
import { typeBubble, finishBubble } from './bubble-text.js';
import { labExample } from './lesson-lab.js';
import { lateExample } from './lesson-late-lab.js';

function node(host,tag,text,cls="") {
  const el=document.createElement(tag);
  el.className=cls;
  el.textContent=text;
  host.append(el);
  return el;
}

function button(host,text,fn,cls="ghost") {
  const el=node(host,"button",text,cls);
  el.type="button";
  el.onclick=fn;
  return el;
}

export function lessonExample(turn) {
  const id=turn.lesson.lesson_id;
  const example=labExample(id,turn.battle) || lateExample(id,turn.battle);
  if (id==="final_round") {
    const rule=academyRules.flatMap(g=>g.qs).find(q=>q.q==="第 30 轮末比什么？");
    return {title:"判胜规则",pages:[...example.pages,{title:"机制查询 · "+rule.q,lines:[rule.a]}]};
  }
  return example;
}

function showBoard(host,board) {
  const grid=node(host,"div","","lab-board");
  grid.style.gridTemplateColumns="repeat("+board.width+", 1fr)";
  for (let y=0;y<board.height;y++) for (let x=0;x<board.width;x++) {
    const cell=board.cells.find(c=>c.x===x && c.y===y);
    const tile=node(grid,"span",cell?.label || "");
    if (cell) tile.dataset.team=cell.team;
  }
}

export function openExample({title,pages}, markRead) {
  const dialog=node(document.body,"dialog","","lesson-lab");
  dialog.setAttribute("aria-label",title);
  let index=0;
  const decisions=new Map();
  const heading=node(dialog,"header","");
  node(heading,"b","战棋教官 · "+title);
  button(heading,"返回棋盘",()=>dialog.close());
  const content=node(dialog,"section","");
  content.setAttribute("aria-live","polite");
  const nav=node(dialog,"footer","");
  const prev=button(nav,"上一步",()=>go(-1));
  const counter=node(nav,"span","");
  const next=button(nav,"下一步",()=>go(1),"primary");
  function go(delta) {
    if (index+delta===pages.length) {
      markRead?.();
      return dialog.close();
    }
    index+=delta;
    const page=pages[index];
    content.replaceChildren();
    node(content,"h3",page.title);
    if (page.board) showBoard(content,page.board);
    const lines=node(content,"div","","lab-lines");
    for (const line of page.lines) typeBubble(node(lines,"p",""),line,{instant:true});
    if (page.choice) {
      const {question,options}=page.choice;
      node(content,"b",question);
      const buttons=node(content,"div","","lab-options");
      const answer=node(content,"p","","lab-feedback");
      function choose(i) {
        decisions.set(index,i);
        const option=options[i];
        Array.from(buttons.children).forEach((el,j)=>el.setAttribute("aria-pressed",String(i===j)));
        answer.classList.toggle("is-correct",option.correct);
        typeBubble(answer,(option.correct?"答对了。":"再看一下。")+option.feedback,{interval:21});
      }
      answer.onclick=()=>finishBubble(answer);
      options.forEach((o,i)=>button(buttons,o.text,()=>choose(i)));
      if (decisions.has(index)) choose(decisions.get(index));
    }
    prev.disabled=!index;
    counter.textContent="只读演示　"+(index+1)+" / "+pages.length;
    next.textContent=index===pages.length-1?"明白了":"下一步";
    content.scrollTop=0;
  }
  go(0);
  dialog.onclose=()=>dialog.remove();
  dialog.showModal();
}

