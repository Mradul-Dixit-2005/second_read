"use strict";
const $=s=>document.querySelector(s), esc=v=>String(v??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const inr=n=>"₹"+Math.round(n||0).toLocaleString("en-IN");
const day=d=>d?new Date(d+"T00:00").toLocaleDateString("en-IN",{day:"numeric",month:"short"}):"";
const icons=()=>window.lucide&&lucide.createIcons();
const TONE={RELEASE:"em",HOLD:"am",SITE_VISIT:"ro"}, STATUS={ACTIVE:"em",FORMING:"am",EXPIRED:"ro"};
const STAGES=[[0,"Fresh"],[5,"5 cases"],[20,"20 cases"],[41,"Live, 40+"]];
const PRESETS=[
 ["Tap shut, meter spinning","Bhaiya sab tap band hai phir bhi meter chal raha hai raat bhar. Is baar Rs 48,200 aa gaya, pehle 5,100 aata tha!",48200,5100],
 ["Locked flat","Ghar pe taala hai March se, hum Pune shift ho gaye. Phir bhi ₹22,400 ka bill? Padosi ka toh zero aaya hai.",22400,3600],
 ["Teach 1: dialysis centre","We run a dialysis centre. Bill is ₹96,000, usually 21,000. Nothing is leaking, machines just run all day.",96000,21000],
 ["Teach 2: kidney clinic","Kidney care clinic se bol raha hoon. Do naye bed lagaye, amount ₹74,500 ho gaya, pehle 16,000 tha. Check karo please.",74500,16000]];
let S,A,stage=0,view="triage",id,busy="",runs={},learned={},sand={text:"",amount:"",usual:"",run:null,learned:null},charts=[],shown={},poll;

async function api(path,body){
  const r=await fetch("/api/"+path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const d=await r.json().catch(()=>({}));
  if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Please check your input.");
  return d;
}
function toast(t,err){const b=$("#toast");b.textContent=t;b.className=err?"err":"";b.hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>b.hidden=true,err?8000:4500)}
async function act(name,fn){if(busy)return;busy=name;draw();try{await fn()}catch(e){toast(e.message,true)}busy="";draw()}
async function load(){[S,A]=await Promise.all([api("state?stage="+stage),api("analytics?stage="+stage)]);id=id||S.cases[0].id}
function watch(){clearTimeout(poll);poll=setTimeout(async()=>{try{A=await api("analytics?stage="+stage);if(A.reflect_status==="running")return watch();toast(A.reflect_status==="failed"?"Belief rewrite failed. Correction is still in memory.":"Beliefs rewritten from new evidence.",A.reflect_status==="failed");if(!busy&&!$("#dialog").open&&view!=="sandbox")draw()}catch(e){toast(e.message,true)}},1500)}

/* header */
function header(){
  const live=!S.rehearsal;
  $("#pill").innerHTML=`<span class="pill ${live?"live":"local"}">${live?"LIVE: Hindsight Cloud + Groq":S.memory_backend!==  "rehearsal"?"LOCAL MODEL: add Groq key":S.llm_backend!=="rehearsal"?"LOCAL MEMORY: add Hindsight key":"LOCAL REHEARSAL MODE"}</span>`;
  const k=A.kpis.secondread,o=A.kpis.stateless;
  const rows=k&&o?[["Wrong bills blocked",k.blocked_inr,inr,`No memory: ${inr(o.blocked_inr)}`],["Escalations prevented",k.blocked,n=>Math.round(n),`No memory: ${o.blocked}`],
    ["Working capital unblocked",k.capital_released_inr,inr,`No memory: ${inr(o.capital_released_inr)}`],["Accuracy, no memory to now",k.accuracy,n=>`${o.accuracy}% → ${Math.round(n)}%`,`${k.cases} unseen bills`]]:[];
  if(!rows.length){$("#kpis").innerHTML='<div class="kpi"><b>No results yet</b><span>Run: python -m app.evaluate</span></div>';return}
  $("#kpis").innerHTML=rows.map((r,i)=>`<div class="kpi"><span>${r[0]}</span><b id="k${i}"></b><span>${r[3]}</span></div>`).join("");
  rows.forEach((r,i)=>count($("#k"+i),shown[i]??0,r[1],r[2],i));
}
function count(el,from,to,fmt,i){shown[i]=to;if(from===to||matchMedia("(prefers-reduced-motion:reduce)").matches){el.textContent=fmt(to);return}
  const t0=performance.now();(function f(t){const p=Math.min(1,(t-t0)/700);el.textContent=fmt(from+(to-from)*(1-(1-p)**3));if(p<1&&el.isConnected)requestAnimationFrame(f)})(t0)}

/* shared pieces */
const badge=(t,c="")=>`<span class="badge ${c}">${esc(t)}</span>`;
const caseLink=c=>/^HB-1/.test(c||"")?`<button class="link" data-past="${esc(c)}">${esc(c)}</button>`:`<span class="mono xs">${esc(c||"")}</span>`;
function agentCard(v,star){
  return `<article class="card ${star?"star":""}"><div class="head" style="justify-content:space-between"><h3>${star?"SecondRead":"Stateless agent"}</h3><span class="xs soft">${star?(S.memory_backend==="hindsight"?"Hindsight memory":"Rehearsal memory"):"No memory"}, ${v.seconds}s</span></div>
  <div class="verdict ${TONE[v.action]}">${esc(S.actions[v.action])}</div>
  <div class="conf"><span>Confidence</span><div><i style="width:${+v.confidence}%"></i></div><span class="num">${+v.confidence}%</span></div>
  <p class="why">${esc(v.reason)}</p>${v.failed?badge("Agent failed, safe hold","ro"):""}
  ${v.tool_calls.map(t=>`<div class="tool"><div class="head" style="justify-content:space-between"><code>${esc(t.name)}</code>${badge(t.status==="STAGED"?"Staged":"Approved",t.status==="STAGED"?"":"em")}</div>${t.name==="draft_customer_alert"?`<div class="sms">${esc(t.arguments.message_body)}</div>`:`<details><summary>Payload</summary><pre>${esc(JSON.stringify(t.arguments,null,1))}</pre></details>`}</div>`).join("")}</article>`}
function brain(run,fresh){
  let h=`<h2>Memory inspector</h2>`;
  if(fresh)h+=`<div class="mem new arrive"><div class="head">${badge(fresh.kind==="outcome"?"New outcome saved":fresh.kind==="correction"?"Your rule saved":"Decision saved","bl")}<span class="mono xs soft">${esc(fresh.document_id)}</span></div><p>${esc(short(fresh.text,fresh.kind))}</p></div>`;
  if(!run)return h+`<p class="soft sm" style="margin-top:8px">Run the agents to see which past cases come back, what happened to them, and which rules still hold.</p>`;
  const t=run.secondread.memory_trace,p=t.precedent,dead=new Set(t.active_beliefs.filter(b=>b.status==="EXPIRED").flatMap(b=>b.case_ids));
  const mem=m=>`<div class="mem ${p&&m.id===p.id?"key":""}"><div class="head">${p&&m.id===p.id?badge("Decided this","em"):""}${badge(m.kind==="outcome"?"Verified outcome":m.kind==="correction"?"Human correction":m.kind==="decision"?"Decision only":m.type,m.kind==="correction"?"am":"")}${dead.has(m.case_id)?badge("Expired rule","ro"):""}${caseLink(m.case_id)}<span class="xs soft">${day(m.date)}</span>${m.relevance!=null?`<span class="num xs soft" style="margin-left:auto" title="Relevance score">${(+m.relevance).toFixed(2)}</span>`:""}</div><p>${esc(short(m.text,m.kind))}</p></div>`;
  const list=[...t.recalled_memories].sort((a,b)=>(p&&b.id===p.id)-(p&&a.id===p.id));
  h+=list.length?list.slice(0,3).map(mem).join("")+(list.length>3?`<details><summary>${list.length-3} more recalled</summary>${list.slice(3).map(mem).join("")}</details>`:""):'<p class="soft sm" style="margin:8px 0 14px">Nothing recalled. No experience with this yet.</p>';
  if(t.active_beliefs.length)h+=`<h2 style="margin-top:18px">Rules in play</h2>${t.active_beliefs.map(rule).join("")}`;
  return h+`<details style="margin-top:12px"><summary>Agent steps</summary><pre>${esc(run.secondread.steps.join("\n"))}</pre></details>`;
}
function short(t,kind){
  if(kind==="outcome"){const q=t.match(/(?:note|message): "([\s\S]*?)"/),f=t.match(/Finding: ([\s\S]*?) Analyst decision (\w+) was (\w+)/);if(q&&f)return `“${q[1]}” ${f[1]} Analyst chose ${S.actions[f[2]]||f[2]}: ${f[3].toLowerCase()}.`}
  if(kind==="correction"){const r=t.match(/message: "([\s\S]*?)"|note: "([\s\S]*?)"/),c=t.match(/Correct action: (\w+)\. Analyst's rule: ([\s\S]*)/);if(c)return `Rule: ${c[2]} (${S.actions[c[1]]||c[1]}). ${r?"From: “"+(r[1]||r[2])+"”":""}`}
  return t}
function rule(b){return `<div class="rule ${b.status==="EXPIRED"?"dead":""}"><div class="head">${badge(b.status==="EXPIRED"?`Expired ${day(b.ended_on)}`:b.status==="ACTIVE"?"Active":"Forming",STATUS[b.status])}${badge(S.actions[b.action],"")}<span class="num xs soft" style="margin-left:auto">${b.confidence}%</span></div><h3>${esc(b.pattern)}</h3><p class="sm soft">${esc(b.why)}</p><div class="ids">${b.case_ids.map(caseLink).join("")}</div></div>`}

/* triage */
const cur=()=>S.cases.find(c=>c.id===id), key=()=>stage+"/"+id;
function triage(){
  const c=cur(),r=runs[key()],o=c.outcome,d=c.decision,dis=busy?"disabled":"";
  const left=`<section class="col"><div class="head" style="justify-content:space-between"><h2>Held bills</h2><span class="xs soft">${S.cases.filter(x=>!x.outcome).length} open</span></div>
  <div class="queue">${S.cases.map(x=>`<button data-case="${x.id}" aria-current="${x.id===id}" ${dis}><span>${esc(x.customer)}</span><span class="num">${inr(x.amount)}</span><span class="xs soft mono">${x.id}</span>${x.outcome?`<span class="xs ${x.outcome.was_right?"em":"ro"}">${x.outcome.was_right?"Right call":"Wrong call"}</span>`:x.decision?'<span class="xs am">Waiting</span>':`<span class="xs ro num">${x.ratio}x</span>`}</button>`).join("")}</div>
  <div style="margin-top:16px"><div class="head" style="justify-content:space-between;margin-bottom:8px"><h2>${esc(c.customer)}</h2>${badge(c.ratio+"x usual","ro")}</div><div class="amount">${inr(c.amount)}</div><div class="compare"><i style="width:${100/c.ratio}%"></i></div><p class="sm soft">Usual bill <span class="num">${inr(c.usual_amount)}</span></p>
  <dl><dt>Meter</dt><dd class="mono">${esc(c.meter_id)}</dd><dt>Series</dt><dd>${esc(c.series)}</dd><dt>Sector</dt><dd class="num">${c.sector}</dd><dt>Usage</dt><dd class="num">${c.usage_kl} kL, usual ${c.usual_kl}</dd><dt>Opened</dt><dd>${day(c.opened)}</dd></dl>
  <div class="msg">“${esc(c.message)}”</div></div></section>`;
  let mid=`<section class="col"><div class="head" style="justify-content:space-between;margin-bottom:12px"><h2>Same bill, same model, two agents</h2>${S.writable?"":badge("Read-only snapshot")}</div>`;
  if(!r)mid+=`<div class="empty">${busy==="run"?"Both agents are checking this bill…":"Should this bill go out?"}<br><button class="go" id="run" ${dis}><i data-lucide="play"></i>${busy==="run"?"Running":"Run both agents"}</button></div>`;
  else mid+=`<div class="duo arrive">${agentCard(r.stateless)}${agentCard(r.secondread,true)}</div>`;
  if(r&&!d&&S.writable)mid+=`<div class="acts"><button class="go" id="accept" ${dis}><i data-lucide="check"></i>${busy==="accept"?"Saving to memory…":"Accept SecondRead"}</button><button class="teach" id="teach" ${dis}><i data-lucide="graduation-cap"></i>Disagree & teach</button></div>`;
  if(d&&!o)mid+=`<div class="acts" style="align-items:center"><button class="go" id="advance" ${dis}><i data-lucide="fast-forward"></i>${busy==="advance"?"Saving outcome…":"Advance time, reveal outcome"}</button><span class="soft sm">You chose: ${esc(S.actions[d.action])}. Nobody knows yet if that was right.</span></div>`;
  if(o){const m=o.money;mid+=`<div class="outcome arrive ${o.was_right?"good":"bad"}"><h2 class="${o.was_right?"em":"ro"}">${o.was_right?"That call was right.":"That call was wrong."}</h2><p><b>${o.days_later} days later:</b> ${esc(o.text)}</p>${o.was_right?"":`<p style="margin-top:6px">Better call: <b>${esc(S.actions[o.correct_action])}</b>.</p>`}
   <p class="sm soft" style="margin-top:8px">${[m.blocked_inr&&`${inr(m.blocked_inr)} wrong billing blocked`,m.wrong_release_inr&&`${inr(m.wrong_release_inr)} wrongly billed`,m.capital_released_inr&&`${inr(m.capital_released_inr)} collected on time`,m.capital_stuck_inr&&`${inr(m.capital_stuck_inr)} delayed`,m.needless_visits&&`${inr(A.benchmark.assumptions.visit_cost_inr)} wasted on crew visit`].filter(Boolean).join(", ")}. ${A.reflect_status==="running"?"Rewriting beliefs…":"Saved to memory for next similar bill."}</p></div>`}
  return `<div class="tri">${left}${mid}</section><aside class="col brain">${brain(r,learned[key()])}</aside></div>`}

/* beliefs */
function beliefsView(){
  return `<div class="page"><h2>${A.belief_timeline.some(t=>t.rules.some(r=>r.status==="EXPIRED"))?"It learned a rule, then learned when to drop it":"How its rules changed"}</h2><p class="lead">Accuracy is measured on the same 20 unseen bills. Loss is what analysts' decisions cost across 40 synthetic past cases.${sim()}</p>
  <div class="card"><div class="chart"><canvas id="c1" role="img" aria-label="Accuracy and cumulative loss by number of past cases"></canvas></div></div>
  <div class="life">${A.belief_timeline.map(t=>`<article class="card"><div class="head" style="justify-content:space-between;margin-bottom:10px"><h2>${esc(t.label)}</h2><span class="xs soft">as of ${day(t.as_of)}</span></div>${[...t.rules].sort((a,b)=>(b.status==="EXPIRED")-(a.status==="EXPIRED")).map(rule).join("")}</article>`).join("")||'<p class="soft">No beliefs yet. Run: python -m app.seed</p>'}</div>
  <p class="xs soft" style="margin-top:14px">Confidence = (verified outcomes for + 1) / (all verified outcomes + 2). Calculated in code, not by model.</p></div>`}
const sim=()=>S.rehearsal?' <span class="am">Rehearsal simulation, not Hindsight results.</span>':"";
const COL={stateless:"#9ca3af",keyword:"#f59e0b",secondread:"#ea580c"};
function axes(extra={}){return {responsive:true,maintainAspectRatio:false,animation:{duration:500},interaction:{mode:"index",intersect:false},plugins:{legend:{position:"bottom",labels:{boxWidth:10,boxHeight:10,padding:16}}},scales:{x:{grid:{display:false},border:{color:"#e2cbba"}},y:{beginAtZero:true,grid:{color:"#f0e4da"},border:{display:false}},...extra}}}
function draws(){
  charts.forEach(c=>c.destroy());charts=[];if(!window.Chart)return;
  Chart.defaults.color="#6b5e54";Chart.defaults.font.family="Geist, system-ui, sans-serif";const B=A.benchmark.arms;
  if(view==="beliefs"&&$("#c1")){
    const acc=[{x:0,y:B.stateless.points[0]?.accuracy},...B.secondread.points.map(p=>({x:p.stage,y:p.accuracy}))].filter(p=>p.y!=null);
    const o=axes({x:{type:"linear",min:0,max:40,title:{display:true,text:"Past cases"},grid:{display:false}},y:{min:0,max:100,title:{display:true,text:"Accuracy on unseen bills (%)"},grid:{color:"#f0e4da"}},y2:{position:"right",beginAtZero:true,grid:{display:false},title:{display:true,text:"Cumulative team loss"},ticks:{callback:v=>inr(v)}}});
    o.interaction={mode:"nearest",intersect:false};
    charts.push(new Chart($("#c1"),{type:"line",data:{datasets:[{label:"SecondRead accuracy",data:acc,borderColor:COL.secondread,backgroundColor:COL.secondread,borderWidth:3,pointRadius:5,yAxisID:"y"},{label:"Cumulative loss from past decisions",data:A.team_loss.map(p=>({x:p.case,y:p.loss_inr})),borderColor:"#b91c1c",backgroundColor:"#b91c1c",borderWidth:2,pointRadius:0,stepped:true,yAxisID:"y2"}]},options:o}))}
  if(view==="proof"&&$("#c2")){
    const arms=Object.entries(B).filter(([,a])=>a.points.length),st=[5,20,40];
    const ds=f=>arms.map(([k,a])=>({label:a.label,data:st.map(s=>a.points.find(p=>p.stage===s)).map(p=>p?f(p):null),backgroundColor:COL[k],borderColor:COL[k],borderRadius:3,borderWidth:2,pointRadius:4}));
    const o=axes();o.scales.y.max=100;o.scales.y.ticks={callback:v=>v+"%"};charts.push(new Chart($("#c2"),{type:"bar",data:{labels:st.map(s=>s+" cases"),datasets:ds(p=>p.accuracy).map(d=>({...d,borderWidth:0}))},options:o}));
    const o3=axes();o3.scales.y.ticks={callback:v=>inr(v)};charts.push(new Chart($("#c3"),{type:"line",data:{labels:st.map(s=>s+" cases"),datasets:ds(p=>p.loss_inr+p.capital_stuck_inr)},options:o3}))}
}

/* benchmark */
function proof(){
  const B=A.benchmark,arms=Object.entries(B.arms).filter(([,a])=>a.points.length);
  if(!arms.length)return `<div class="page"><h2>No benchmark yet</h2><p class="lead">Run: python -m app.evaluate</p></div>`;
  const last=a=>a.points[a.points.length-1],g=(a,k)=>{const x=last(a).groups[k];return x?`${x.correct} of ${x.cases}`:"-"};
  return `<div class="page"><h2>Same model, same documents, different memory</h2><p class="lead">${B.test_cases} unseen synthetic bills. All agents share one prompt and one toolset. Test outcomes never enter memory.${sim()}</p>
  <div class="split"><div class="card"><h3>Correct calls</h3><div class="chart"><canvas id="c2" role="img" aria-label="Accuracy by agent and past cases"></canvas></div></div><div class="card"><h3>Money lost or stuck</h3><div class="chart"><canvas id="c3" role="img" aria-label="Rupees lost or delayed by agent"></canvas></div></div></div>
  <div class="card" style="margin-top:14px"><table><thead><tr><th>After 40 cases</th><th>Accuracy</th><th>New wording, same cause</th><th>Rule changed by a fix</th><th>Wrongly billed</th><th>Cash delayed</th><th>Wasted visits</th></tr></thead><tbody>${arms.map(([k,a])=>{const p=last(a);return `<tr class="${k==="secondread"?"us":""}"><td>${esc(a.label)}</td><td>${p.accuracy}%</td><td>${g(a,"wording")}</td><td>${g(a,"drift")}</td><td>${inr(p.wrong_release_inr)}</td><td>${inr(p.capital_stuck_inr)}</td><td>${p.needless_visits}</td></tr>`}).join("")}</tbody></table></div>
  <div class="split" style="margin-top:14px"><div class="card"><h3>Test 1: same cause, new words</h3><p class="soft" style="margin-top:6px">Engineer wrote “Premises vacant, consumption registered.” Customer writes “Ghar pe taala hai, phir bhi itna paisa?” Same fault, no shared words.</p></div><div class="card"><h3>Test 2: rule that expired</h3><p class="soft" style="margin-top:6px">Sector 4 meters were faulty until a 3 Nov patch. Old cases outnumber new ones, so plain search tends to return a rule that no longer holds.</p></div></div>
  <p class="xs soft" style="margin-top:14px">Assumptions: one wrong bill costs ${inr(B.assumptions.complaint_cost_inr)} to handle, one needless visit ${inr(B.assumptions.visit_cost_inr)}. Dense-embedding RAG is not tested here.</p></div>`}

/* sandbox */
function sandbox(){
  const dis=busy?"disabled":"",r=sand.run;
  if(!S.writable)return `<div class="page"><h2>Snapshots are read-only</h2><p class="lead">Switch memory to Fresh or Live to test and teach.</p></div>`;
  return `<div class="page"><h2>Paste any complaint. Correct the agent. Try again.</h2><p class="lead">Use Teach 1, disagree, then run Teach 2. Your rule should come back for a customer who words it differently.</p><div class="sand"><div>
  <div class="presets">${PRESETS.map((p,i)=>`<button data-preset="${i}" ${dis}>${esc(p[0])}</button>`).join("")}</div>
  <label for="text">Customer message, email or technician note</label><textarea id="text" maxlength="2000" placeholder="Paste a WhatsApp message, in any language">${esc(sand.text)}</textarea>
  <div class="fields"><div><label for="amount">Bill amount (₹)</label><input id="amount" class="num" type="number" min="1" value="${esc(sand.amount)}"></div><div><label for="usual">Usual bill (₹)</label><input id="usual" class="num" type="number" min="1" value="${esc(sand.usual)}"></div><button class="go" id="custom" ${dis}><i data-lucide="play"></i>${busy==="custom"?"Running":"Run both agents"}</button></div>
  ${r?`<div class="duo arrive">${agentCard(r.stateless)}${agentCard(r.secondread,true)}</div>${sand.learned?`<p class="em" style="margin-top:14px">Rule saved. Run a related case to see it come back.</p>`:`<div class="acts"><button class="teach" id="teach" ${dis}><i data-lucide="graduation-cap"></i>Disagree & teach</button></div>`}`:""}</div>
  <aside>${brain(r,sand.learned)}</aside></div></div>`}
function keepInputs(){if($("#text")){sand.text=$("#text").value;sand.amount=$("#amount").value;sand.usual=$("#usual").value}}

function draw(){
  keepInputs();header();
  document.querySelectorAll("nav button").forEach(b=>b.dataset.view===view?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current"));
  $("#stages").innerHTML=STAGES.map(([n,t])=>`<button data-stage="${n}" aria-pressed="${n===stage}" ${busy?"disabled":""}>${t}</button>`).join("");
  $("#reset").disabled=!!busy||!S.writable;
  const q=$(".queue")?.scrollTop||0;
  $("#view").innerHTML=(S.seeded?"":'<p class="am" style="padding:12px 20px">Memory is not loaded yet. Stop the server and run: python -m app.seed</p>')+{triage,beliefs:beliefsView,proof,sandbox}[view]();
  if($(".queue"))$(".queue").scrollTop=q;draws();icons();
}
function teachDialog(run,done){
  const now=run.secondread.action;
  $("#dialog").innerHTML=`<form id="tf"><h2>What should it have done?</h2><p class="soft">Agent proposed: ${esc(S.actions[now])}</p><div class="pick">${Object.entries(S.actions).filter(([a])=>a!==now).map(([a,t],i)=>`<label><input type="radio" name="a" value="${a}" ${i?"":"checked"}>${esc(t)}</label>`).join("")}</div><label for="why">Your rule, in one line</label><textarea id="why" required minlength="4" maxlength="300" placeholder="Example: dialysis units flush water all day, so high use is normal"></textarea><div class="acts"><button class="go">Teach agent</button><button type="button" class="ghost" id="cancel">Cancel</button></div></form>`;
  $("#dialog").showModal();$("#why").focus();
  $("#tf").onsubmit=e=>{e.preventDefault();const action=new FormData(e.target).get("a"),reason=$("#why").value;$("#dialog").close();
    act("teach",async()=>{const x=await api("feedback/override",{run_id:run.run_id,action,reason});await done(x.new_learning_written);toast("Rule saved to memory.");watch()})}}

document.addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b||b.disabled)return;const d=b.dataset;
  if(d.view){keepInputs();view=d.view;draw()}
  else if(d.stage!==undefined)act("load",async()=>{const old=stage;stage=+d.stage;sand.run=sand.learned=null;try{await load()}catch(x){stage=old;throw x}});
  else if(d.case){id=d.case;draw()}
  else if(d.preset){const p=PRESETS[d.preset];$("#text").value=p[1];$("#amount").value=p[2];$("#usual").value=p[3];sand.run=sand.learned=null;draw()}
  else if(d.past)api("evidence/"+d.past).then(p=>{$("#dialog").innerHTML=`<h2>${esc(p.customer)}</h2><p class="soft mono xs">${p.id}, ${day(p.opened)}, ${inr(p.amount)} vs usual ${inr(p.usual_amount)}</p><p class="msg" style="margin:14px 0">“${esc(p.message)}”</p><p>Analyst chose <b>${esc(S.actions[p.human_action])}</b> ${badge(p.outcome.was_right?"Right":"Wrong",p.outcome.was_right?"em":"ro")}</p><p style="margin:10px 0 16px"><b>${p.outcome.days_later} days later:</b> ${esc(p.outcome.text)}</p><form method="dialog"><button>Close</button></form>`;$("#dialog").showModal()}).catch(x=>toast(x.message,true));
  else if(b.id==="cancel")$("#dialog").close();
  else if(b.id==="run")act("run",async()=>{const k=key();runs[k]=await api(`cases/${id}/triage`,{stage});delete learned[k]});
  else if(b.id==="accept")act("accept",async()=>{const k=key(),x=await api(`cases/${id}/decide`,{stage,action:runs[k].secondread.action});runs[k].secondread.tool_calls.forEach(t=>t.status="APPROVED");learned[k]=x.new_learning_written;await load()});
  else if(b.id==="advance")act("advance",async()=>{const k=key(),x=await api(`cases/${id}/advance`,{stage});learned[k]=x.new_learning_written;await load();watch()});
  else if(b.id==="teach"){if(view==="sandbox")teachDialog(sand.run,async l=>{sand.learned=l;A=await api("analytics?stage="+stage)});else{const k=key();teachDialog(runs[k],async l=>{learned[k]=l;await load()})}}
  else if(b.id==="custom"){keepInputs();act("custom",async()=>{sand.learned=null;sand.run=await api("triage/custom",{text:sand.text,amount:+sand.amount||null,usual_amount:+sand.usual||null,stage})})}
  else if(b.id==="reset")act("reset",async()=>{await api("reset",{stage});const p=stage+"/";for(const o of [runs,learned])for(const k in o)if(k.startsWith(p))delete o[k];sand.run=sand.learned=null;await load();toast("Session memory cleared.")});
});
load().then(draw).catch(e=>toast(e.message,true));
