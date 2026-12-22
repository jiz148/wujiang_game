import { state } from '../core/state.js';
import { academyRules } from './academy-rules.js';
import { renderPracticeSetup } from '../tactical/practice-ui.js';
import { renderModeAcademy } from '../tactical/mode-academy.js';
import { confirmDialog } from '../core/dialog.js';
import { startTutorialBattle, resumeTutorialBattle } from '../tactical/room-api.js';
import { courses, courseById, readProgress, updateProgress, accountKey, markCompleted } from './academy-progress.js';

const sections = [
  ["start","基础训练"], ["special","专项训练"], ["modes","模式教学"], ["rules","机制查询"], ["practice","自由练习"],
];
function add(parent, tag, cls, text) {
  const node = document.createElement(tag);
  node.className = cls;
  if (text != null) node.textContent = text;
  parent.append(node);
  return node;
}
function button(parent, cls, label, action) {
  const node = add(parent, "button", cls, label);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}
function go(id) {
  if (state.quickStartBusy) return;
  state.academyPage = id;
  state.academyHero = "";
  state.roomError = "";
  renderAcademy(true);
}
async function launch(id) {
  if (state.resumableTutorial && !await confirmDialog({
    title: "开始新的练习？",
    body: "新关卡会替换上次未完成的战斗。已通关的记录会保留。",
    confirmLabel: "开始练习",
  })) return;
  await startTutorialBattle(id);
}

function lessonList(host, ids, done) {
  const grid = add(host,"div","academy-grid");
  ids.forEach((id,i) => {
    const [,title,desc,time] = courseById(id);
    const cleared = done.includes(id);
    const item = button(grid,"academy-card" + (cleared ? " passed" : ""), "", () => {
      if (id==="bp" || id==="autochess") go(id);
      else void launch(id);
    });
    item.dataset.lesson = id;
    add(item,"span","academy-id",cleared ? "✓" : String(i+1).padStart(2,"0"));
    const copy = add(item,"span","academy-card-text");
    add(copy,"strong","",title);
    add(copy,"span","",desc);
    add(item,"small","",cleared ? "已完成" : time || "›");
  });
}

function toggleHint(host) {
  const label = add(host,"label","academy-hint-switch");
  const input = add(label,"input","");
  input.type="checkbox";
  input.checked=readProgress().hints;
  input.addEventListener("change", () => updateProgress(data=>{data.hints=input.checked;}));
  label.append("对战中首次遇到时提示");
}

function mainPage(host, done) {
  const resume = state.resumableTutorial;
  const initial = courseById("first_duel");
  const course = courseById(resume?.lesson_id) || initial;
  const lead = add(host,"div","academy-lead");
  const copy = add(lead,"div","academy-lead-copy");
  add(copy,"small","", resume ? "上次进度" : done.includes(initial[0]) ? "已完成 · 可重练" : "推荐入门　约 3 分钟");
  add(copy,"h2","",resume && !resume.lesson_id ? "继续教学" : course[1]);
  add(copy,"p","",resume ? resume.step_title : done.includes(initial[0]) ? initial[2]
    : "跟随战棋教官，指挥洁拉移动、攻击，再用光墙挡下一击。点击讲解可立即读完。");
  const board = add(lead,"div","academy-map");
  board.setAttribute("aria-hidden","true");
  for (let i=0;i<21;i++) add(board,"i",i===8?"red":i===12?"blue":i===9||i===10?"path":"");
  const buttons = add(lead,"div","academy-lead-buttons");
  const primary = button(buttons,"primary", resume ? "继续教学" : done.includes(initial[0]) ? "再练一次" : "开始教学",
    () => resume ? resumeTutorialBattle() : launch(initial[0]));
  primary.id=resume ? "resume-tutorial" : "start-tutorial";
  if (resume) button(buttons,"ghost","重新开始",()=>launch(course[0]));
  if (resume && course[0]!==initial[0]) button(buttons,"ghost","初次交锋",()=>launch(initial[0]));
  const list=courses.slice(1,6).map(row=>row[0]);
  heading(host,"实战练习",list,done);
  lessonList(host,list,done);
}
function heading(host,title,ids,done) {
  const row=add(host,"div","academy-row");
  add(row,"h3","",title);
  add(row,"span","",ids.filter(id=>done.includes(id)).length+" / "+ids.length+" 已完成");
}
function mechanismIndex(host,groups) {
  const filters = add(host,"div","academy-filter");
  const input=add(filters,"input","");
  input.type="search";
  input.placeholder="查问题、武将或关键词，如「破魔」";
  input.setAttribute("aria-label","查找机制");
  const select=add(filters,"select","");
  select.setAttribute("aria-label","机制分类");
  select.add(new window.Option("全部机制",""));
  for (const g of groups) select.add(new window.Option(g.name,g.name));
  const count=add(filters,"span","");
  const results=add(host,"div","academy-rules");
  const normal=s=>s.toLowerCase().replace(/[。·\s.]/g,"");
  function refresh(){
    const term=normal(input.value);
    results.replaceChildren();
    let n=0;
    for (const group of groups) {
      if(select.value && select.value!==group.name) continue;
      const items=group.qs.filter(r=>normal(group.name+r.q+r.a+r.who.join("")).includes(term));
      if(!items.length) continue;
      n+=items.length;
      const block=add(results,"section","");
      add(block,"h3","",group.name);
      for (const item of items) {
        const detail=add(block,"details","");
        detail.open=!!term && items.length<=3;
        add(detail,"summary","",item.q);
        add(detail,"p","",item.a);
        const tags=add(detail,"div","academy-tags");
        for (const name of item.who) {
          const hero=state.heroes.find(h=>h.name===name);
          if(hero) button(tags,"ghost","试用 "+name,()=>{
            state.academyHero=hero.code;
            state.academyPage="practice";
            renderAcademy(true);
          });
        }
      }
    }
    count.textContent=n+" 个问题";
    if (!n) add(results,"p","","没找到匹配问题，试试清空分类或缩短关键词。");
  }
  input.oninput=select.onchange=refresh;
  refresh();
}

let key="";
export function renderAcademy(force=false) {
  const host=document.getElementById("quick-start-panel");
  if (!host || state.screen!=="draft" || state.homeFlow!=="tutorial" || state.room) {
    key="";
    return;
  }
  const page=state.academyPage || "start";
  const {done}=readProgress();
  const next=JSON.stringify([accountKey(),page,done,state.academyHero,state.heroes?.length,
    page==="start" && [state.resumableTutorial?.room_id,state.tutorialResumeError]]);
  if (force || key!==next || !host.firstChild) {
    key=next;
    host.replaceChildren();
    host.dataset.page=page;
    const tools=add(host,"div","academy-head");
    const nav=add(tools,"nav","academy-nav");
    for (const [id,label] of sections) {
      const active=id===page || (id==="modes" && ["bp","autochess"].includes(page));
      const btn=button(nav,active?"is-active":"",label,()=>go(id));
      btn.dataset.trainingTab=id;
      if (active) btn.setAttribute("aria-current","page");
    }
    toggleHint(tools);
    const error=add(host,"p","academy-notice");
    error.setAttribute("role","status");
    const body=add(host,"div","academy-body");
    if(page==="start") mainPage(body,done);
    else if(page==="special" || page==="modes"){
      const ids=(page==="special"?courses.slice(6,-2):courses.slice(-2)).map(row=>row[0]);
      heading(body,page==="special"?"按主题挑一关":"先练习，再进房间",ids,done);
      lessonList(body,ids,done);
    } else if(page==="rules") mechanismIndex(body,academyRules);
    else if(page==="practice") renderPracticeSetup(body,{
      heroCode:state.academyHero, onBack:()=>go("start"), onStart:options=>startTutorialBattle("practice",options),
    });
    else renderModeAcademy(body,page,{
      onBack:()=>go("modes"), onComplete:()=>{markCompleted(page);go("modes");},
    });
  }
  host.setAttribute("aria-busy",String(!!state.quickStartBusy));
  const error=host.querySelector(".academy-notice");
  error.textContent=state.quickStartBusy ? "正在准备战场…" : state.roomError || state.homeLoadError ||
    (page==="start" && state.tutorialResumeError) || "";
}
