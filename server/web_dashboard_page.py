"""Self-contained dashboard assets, shipped without external scripts or fonts."""

PAGE = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Battle Aces · Server</title><link rel="stylesheet" href="/dashboard.css"><script src="/dashboard.js" defer></script></head>
<body><header><a class="brand" href="/">BA<span>BATTLE ACES</span></a><span class="header-label">SERVER OVERVIEW</span>
<span id="connection" class="connection" role="status">Connecting…</span></header>
<main><div class="intro"><div><p class="eyebrow">BATTLE ACES / RESURRECTION</p><h1>Server activity</h1>
<p class="muted">Live connections and game results</p></div><div class="refresh"><span id="updated">Waiting for server</span><button id="refresh" type="button">Refresh ↻</button></div></div>
<p id="warning" class="warning" role="alert" hidden></p>
<section class="metrics" aria-label="Server totals"><article><span>Players online</span><strong id="online-count">—</strong><small>Connected right now</small></article>
<article><span>Active games</span><strong id="active-count">—</strong><small>Preparing, loading & playing</small></article>
<article><span>Completed matches</span><strong id="completed-count">—</strong><small>Latest 1,000 matches</small></article>
<article><span>Server uptime</span><strong id="uptime">—</strong><small>Since dashboard started</small></article></section>
<div class="live-grid"><section class="panel"><div class="panel-heading"><h2>Online players</h2><span class="eyebrow">LIVE ROSTER</span></div><div id="players" class="list"><p class="empty">Loading players…</p></div></section>
<section class="panel"><div class="panel-heading"><h2>Active games</h2><span class="eyebrow">ON THE BATTLEFIELD</span></div><div id="games" class="list"><p class="empty">Loading games…</p></div></section></div>
<section id="activity" hidden>
<div class="intro"><div><p class="eyebrow">HOST ONLY</p><h2 id="report-title">Daily report</h2></div><small id="storage"></small></div>
<form id="filters">
<label>Date · UTC<input id="day" type="date"></label>
<label>Player<input id="pilot" type="search" placeholder="Name or profile ID" maxlength="80"></label>
<label>Mode<select id="mode"><option value="">All modes</option><option>1v1</option><option>2v2</option><option>2vAI</option></select></label>
<label>Result<select id="outcome"><option value="">All results</option><option>win</option><option>loss</option><option>completed</option><option>aborted</option><option>interrupted</option><option>surrender</option><option>timeout</option><option>disconnect</option></select></label>
<button id="clear-filters" type="button">Reset</button></form>
<p id="health" class="warning" hidden role="alert"></p>
<div class="metrics" id="totals"></div>
<section class="panel chart"><div class="panel-heading"><h2>Starts by hour</h2><span id="modes"></span></div>
<div id="hours"></div><div class="axis"><span>00 UTC</span><span>06</span><span>12</span><span>18</span><span>24</span></div></section>
<div class="panel"><div class="panel-heading"><h2 id="log-title">Activity log</h2><div id="tabs"><button id="players-tab" aria-pressed="false">Players</button> <button id="games-tab" aria-pressed="true">Games</button> <button id="sessions-tab" aria-pressed="false">Sessions</button></div></div>
<div class="table-scroll"><table><thead id="columns"></thead><tbody id="activity-rows"></tbody></table></div>
<p class="empty" id="no-rows" hidden>No activity matches these filters.</p>
<div class="pagination"><button id="earlier">← Previous</button><span id="slice"></span><button id="later">Next →</button></div></div>
<dialog id="details"><button id="dismiss">Close ×</button><div id="detail-body"></div></dialog>
</section>
<section class="panel history"><div class="panel-heading"><div><h2>Match history</h2><p class="muted" id="retention">Results are saved across server restarts.</p></div><span id="history-count" class="eyebrow"></span></div>
<div class="table-scroll"><table><thead><tr><th>Started</th><th>Match</th><th>Players</th><th>Game time</th><th>Outcome</th></tr></thead><tbody id="history"></tbody></table></div>
<p id="history-empty" class="empty" hidden>No matches yet. Completed and aborted games will appear here.</p>
<div class="pagination"><button id="previous" type="button" disabled>← Previous</button><span id="page">Page 1</span><button id="next" type="button" disabled>Next →</button></div></section>
<footer>Battle Aces Resurrection <span>Live view refreshes every 3 seconds · Read-only dashboard</span></footer></main></body></html>'''

STYLE = '''
:root{color-scheme:dark;--bg:#081421;--panel:#102333;--line:#2c4254;--ink:#f6f9fc;--dim:#bdcddd;--accent:#7bdcff;--orange:#ffcc42}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 "Segoe UI",Arial,sans-serif}
header{height:78px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:40px;padding:0 max(24px,calc((100% - 1240px)/2));background:#081421}
.brand{display:flex;align-items:center;gap:13px;font-size:28px;font-weight:900;letter-spacing:-2px;color:var(--accent);text-decoration:none}.brand span{font-size:13px;letter-spacing:2px;color:var(--ink)}
.header-label,.eyebrow{font-size:11px;font-weight:600;letter-spacing:1.5px;color:var(--dim)}.connection{margin-left:auto;font-size:12px;white-space:nowrap;color:var(--orange)}.connection.live{color:var(--accent)}.connection:before{content:"●";margin-right:8px}
main{max-width:1288px;margin:auto;padding:42px 24px 24px}.intro{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:32px}.eyebrow{margin:0 0 8px}h1{font-size:clamp(32px,4vw,46px);font-weight:600;letter-spacing:-1.5px;margin:0 0 6px}h2{margin:0;font-size:19px;font-weight:600;letter-spacing:-.4px}.muted{color:var(--dim);margin:4px 0;font-size:13px}.refresh{display:flex;align-items:center;gap:15px;color:var(--dim);font-size:12px}
button{font:inherit;color:var(--ink);background:transparent;border:1px solid var(--line);padding:8px 13px;border-radius:6px;cursor:pointer}button:hover{background:#1d4058}button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:4px}button:disabled{opacity:.35;cursor:default}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:24px}.metrics article{border:1px solid var(--line);border-radius:9px;padding:20px 24px;background:var(--panel)}.metrics article:first-child{border-top:2px solid var(--accent)}.metrics span{font-size:13px;color:var(--dim)}.metrics strong{display:block;font-size:38px;font-weight:500;letter-spacing:-1px;margin:8px 0}.metrics small{color:var(--dim);font-size:11px}
.live-grid{display:grid;grid-template-columns:1fr 1.4fr;gap:24px;margin-bottom:24px}.panel{border:1px solid var(--line);border-radius:9px;background:var(--panel);overflow:hidden}.panel-heading{padding:20px 24px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:14px;align-items:center}.panel-heading .eyebrow{margin:0;font-size:10px}.list{padding:4px 24px;max-height:430px;overflow:auto;min-height:150px}.player{display:flex;align-items:center;gap:13px;padding:15px 0;border-bottom:1px solid var(--line)}.player:last-child{border:0}.avatar{height:36px;width:36px;flex-shrink:0;display:grid;place-items:center;border-radius:50%;background:#173b53;color:var(--accent);font-weight:600}.player-info{min-width:0;flex:1}.name{overflow-wrap:anywhere;font-weight:600}.identity{color:var(--dim);font-size:10px;overflow-wrap:anywhere}.badge{font-size:11px;padding:3px 8px;border:1px solid #356284;border-radius:4px;color:var(--accent);white-space:nowrap}.badge.aborted,.badge.interrupted{color:var(--orange);border-color:#745438}
.game{padding:18px 0;border-bottom:1px solid var(--line)}.game:last-child{border:0}.game-top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:9px}.match-meta{font-size:12px;color:var(--dim)}.versus{display:flex;gap:12px;align-items:center;flex-wrap:wrap;overflow-wrap:anywhere}.vs{font-size:10px;color:var(--orange);letter-spacing:1px}.bot{font-size:10px;color:var(--dim)}
.empty{padding:34px 12px;text-align:center;color:var(--dim);font-size:13px}.table-scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;text-align:left;min-width:720px}th{font-size:10px;letter-spacing:1.1px;text-transform:uppercase;color:var(--dim);font-weight:500;padding:14px 24px;background:#0c1c2c}td{padding:16px 24px;border-top:1px solid var(--line);font-size:12px;vertical-align:top}td .name{max-width:320px}.outcome{color:var(--accent);font-size:11px;margin-top:5px;overflow-wrap:anywhere}.pagination{display:flex;align-items:center;justify-content:flex-end;gap:20px;padding:16px 24px;border-top:1px solid var(--line);font-size:12px;color:var(--dim)}footer{display:flex;justify-content:space-between;gap:20px;padding:25px 0 0;color:var(--dim);font-size:11px}.warning{border:1px solid #85603c;background:#34291d;color:#f6cf9e;border-radius:6px;padding:12px 16px}.history .panel-heading{align-items:start}
@media(max-width:800px){header{padding:0 20px;gap:14px}.header-label{display:none}main{padding-top:26px}.intro{align-items:start;flex-direction:column}.metrics{grid-template-columns:repeat(2,1fr)}.live-grid{grid-template-columns:1fr}.panel-heading{padding:18px}.list{padding:4px 18px}footer{flex-direction:column;gap:5px}.metrics article{padding:17px}.brand span{font-size:11px}.panel-heading .eyebrow{font-size:9px}}
body{background:linear-gradient(150deg,#10283a,transparent 640px),var(--bg)}
header{border-bottom:2px solid var(--orange)}h1,h2,.brand,.eyebrow,th{font-family:"Arial Narrow",Arial,sans-serif;font-weight:800;text-transform:uppercase}
h1{line-height:1.08;font-size:clamp(34px,5vw,60px);font-style:italic}.eyebrow,.brand,#modes{color:var(--orange)}
.panel,.metrics article,button{border-radius:2px}.metrics article:first-child{border-top-color:var(--orange)}
.metrics strong{font-variant-numeric:tabular-nums;font-weight:700;color:var(--accent)}
#activity.directory #totals,#activity.directory .chart,#activity.directory #storage,
#activity.directory #filters label:not(:nth-child(2)){display:none}
#tabs{display:flex;flex-wrap:wrap;gap:4px}
#activity,.chart,#filters{margin-bottom:24px}#activity .intro{margin-bottom:16px}
#storage{color:var(--dim)}#filters{display:flex;align-items:end;gap:14px;flex-wrap:wrap}
#filters label{flex:1;min-width:130px;color:var(--dim);font-size:13px}#filters label:nth-child(2){flex:2}
input,select{display:block;width:100%;height:42px;margin-top:5px;padding:8px;color:var(--ink);background:var(--panel);border:1px solid var(--line);font:inherit}
button[aria-pressed=true],#refresh{background:var(--orange);color:var(--bg);font-weight:700;clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px)}
#hours,.axis{display:flex;margin:18px 24px 0;gap:4px;justify-content:space-between}
.axis{margin:4px 24px 16px;color:var(--dim);font-size:11px}
#hours progress{writing-mode:vertical-lr;direction:rtl;flex:1;width:1px;height:80px;accent-color:var(--accent);border:none;background:transparent}
progress::-webkit-progress-bar{background:#193448}progress::-webkit-progress-value{background:var(--accent)}
dialog{width:min(570px,94vw);background:var(--bg);border:1px solid var(--line);color:var(--ink);padding:24px;overflow-wrap:anywhere}
dialog::backdrop{background:#020b16bf}#dismiss{float:right}dialog article{padding:14px 0;border-top:1px solid var(--line)}
#activity td button,dialog article button{color:var(--accent);padding:5px 9px}
@media(max-width:700px){#activity .panel-heading{align-items:start;flex-direction:column}#totals strong{font-size:24px}.metrics article{padding:12px}#hours{gap:2px}#filters label{flex-basis:42%}#storage{font-size:12px}}
'''

SCRIPT = '''
'use strict';
const el=id=>document.getElementById(id);
let page=0,busy=false;
const mode=id=>({1:'1v1',2:'2v2',5:'2vAI'}[id]||'Match');
const title=s=>s.charAt(0).toUpperCase()+s.slice(1);
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function duration(s){s=Math.floor(s);return s>=3600?`${Math.floor(s/3600)}h ${Math.floor(s%3600/60)}m`:`${Math.floor(s/60)}m ${s%60}s`;}
function roster(m){return m.players.map(p=>p.name+(p.bot?' [Bot]':'')).join(' · ');}
function outcome(m){if(m.state!=='completed')return m.state==='interrupted'?'Server stopped before a result was recorded':'No winner recorded';const winners=m.players.filter(p=>p.alliance===m.winning_alliance);return winners.length?winners.map(p=>p.name).join(' + ')+' won':'Match completed';}
function render(data){
 el('connection').textContent=data.closing?'Stopping':'Live';el('connection').className='connection live';
 el('updated').textContent='Updated '+new Date(data.utc).toLocaleTimeString();
 el('online-count').textContent=data.online.length;el('active-count').textContent=data.active.length;
 document.querySelector('.history').hidden=data.recording===false;
 el('completed-count').textContent=data.recording===false?'Off':data.completed;el('uptime').textContent=duration(data.uptime_seconds);
 el('warning').hidden=data.persistence_ok;el('warning').textContent='Match history could not be saved. Live information is still available; check server storage.';
 const players=el('players');players.replaceChildren();
 for(const p of data.online){const row=node('div',undefined,'player'),info=node('div',undefined,'player-info');info.append(node('div',p.name,'name'),node('div',p.id,'identity'));row.append(node('div',Array.from(p.name)[0]||'?','avatar'),info,node('span',p.status,'badge'));players.append(row);}
 if(!data.online.length)players.append(node('p','No players online. Ready when you are.','empty'));
 const games=el('games');games.replaceChildren();
 for(const m of data.active){const card=node('article',undefined,'game'),top=node('div',undefined,'game-top');top.append(node('span',`${m.kind} / ${mode(m.mode)} · ${duration(m.seconds)}`,'match-meta'),node('span',title(m.state),'badge'));card.append(top,node('div',roster(m),'name'),node('div',m.id,'identity'));games.append(card);}
 if(!data.active.length)games.append(node('p','The battlefield is quiet. New games will appear here.','empty'));
 const history=el('history');history.replaceChildren();
 for(const m of data.history){const row=node('tr');row.append(node('td',new Date(m.started_at||m.created_at).toLocaleString()));const match=node('td');match.append(node('div',`${m.kind} / ${mode(m.mode)}`),node('div',m.id.slice(0,12),'identity'));row.append(match,node('td',roster(m),'name'),node('td',duration(m.seconds)));const result=node('td');result.append(node('span',title(m.state),'badge '+m.state),node('div',outcome(m),'outcome'));row.append(result);history.append(row);}
 el('history-empty').hidden=data.history_total>0;el('history-count').textContent=data.history_total+' RECORDED';
 el('retention').textContent=`Latest ${data.history_limit.toLocaleString()} matches retained across restarts. Game time excludes loading.`;
 page=data.page;el('page').textContent=`Page ${page+1} of ${data.pages}`;
 el('previous').disabled=page===0;el('next').disabled=page+1>=data.pages;
}
async function refresh(){if(busy)return;busy=true;el('refresh').disabled=true;try{const response=await fetch('/api/status?page='+page,{cache:'no-store',signal:AbortSignal.timeout(5000)});if(!response.ok)throw new Error('unavailable');render(await response.json());}catch(e){el('connection').textContent='Disconnected';el('connection').className='connection';el('warning').hidden=false;el('warning').textContent='Server unavailable. Showing the last received information; reconnecting automatically.';}finally{busy=false;el('refresh').disabled=false;}}
el('refresh').addEventListener('click',refresh);
el('previous').addEventListener('click',()=>{if(busy)return;page=Math.max(0,page-1);refresh();});
el('next').addEventListener('click',()=>{if(busy)return;page++;refresh();});
let activityPage=0,tab='games',sequence=0,timer,followToday=true;
const clock=iso=>iso.slice(11,19);
function addressButton(session){
 const b=node('button','Show IP');
 b.type='button';
 b.onclick=async()=>{
  if(b.textContent.startsWith('IP ')){b.textContent='Show IP';return;}
  b.disabled=true;
  try{
   const response=await fetch('/api/session-ip?session='+encodeURIComponent(session),{
    cache:'no-store',headers:{'X-Dashboard-Action':'reveal'},signal:AbortSignal.timeout(5000)});
   if(!response.ok)throw new Error();
   const data=await response.json();
   b.textContent=data.ip?'IP '+data.ip+' · Hide':data.unavailable?'Try again':'IP unavailable';
  }catch{b.textContent='Try again';}
  finally{b.disabled=false;}
 };
 return b;
}
el('details').addEventListener('close',()=>el('detail-body').replaceChildren());
function detail(r){
 const box=el('detail-body');
 if(tab==='players'){
  box.replaceChildren(node('p','PLAYER','eyebrow'),node('h2',r.name),node('p','Profile '+r.profile,'identity'));
  if(r.aliases.length)box.append(node('p','Also seen as '+r.aliases.join(' · ')));
  box.append(node('p','First seen · '+utc(r.first)),node('p','Last seen · '+(r.online?'Online now':utc(r.last))),
             node('p','Latest connection'),addressButton(r.session));
  const link=related(r.profile,'sessions');
  link.textContent='View latest session day';
  link.onclick=()=>{el('details').close();el('pilot').value=r.profile;followToday=r.online;el('day').value=r.last.slice(0,10);switchTab('sessions');};
  box.append(link);el('details').showModal();return;
 }
 box.replaceChildren(node('p',r.type==='session'?'SESSION':'GAME','eyebrow'),node('h2',r.name||r.kind+' / '+r.mode),node('p',r.id,'identity'));
 box.append(node('p',r.created.slice(0,10)+' · '+clock(r.started||r.created)+' UTC · '+(r.reason||r.state)));
 if(r.type==='match'){
  box.append(node('p','Map '+r.map+' · '+duration(r.seconds)+(r.winner!=null?' · Team '+(r.winner+1)+' won':'')));
  for(const p of r.players){
   const a=node('article');
   a.append(node('strong','Team '+(p.team+1)+' · '+p.name+(p.bot?' [Bot]':'')));
   let info=[p.difficulty,p.mmr!=null?p.mmr+' MMR':null,p.projected_mmr!=null?'Projected '+p.projected_mmr:null,p.wait!=null?'Queue '+p.wait+'s':null,p.outcome];
   a.append(node('p',info.filter(Boolean).join(' · '),'muted'));
   if(p.profile)a.append(node('p','Profile '+p.profile,'identity'));
   if(p.session&&!p.bot)a.append(node('p','Session '+p.session,'identity'),addressButton(p.session));
   if(p.profile)a.append(related(p.profile,'sessions'));
   box.append(a);
  }
 }else{
  box.append(node('p','Profile '+r.profile),node('p','Network '+(r.network||'unknown')),node('p',r.previous?'Reconnected after '+r.previous:'First retained connection'));
  if(r.seconds!=null)box.append(node('p',duration(r.seconds)+' connected'));
  box.append(addressButton(r.id),related(r.profile,'games'));
 }
 box.append(node('p','Server '+r.version+' · Build '+r.build+' · '+r.server.slice(0,8),'muted'));
 el('details').showModal();
}
function related(profile,target){
 const b=node('button','View player '+target);
 b.onclick=()=>{el('details').close();el('pilot').value=profile;el('mode').value=el('outcome').value='';switchTab(target);};
 return b;
}
const utc=value=>value.slice(0,10)+' '+clock(value);
function switchTab(value){
 tab=value;activityPage=0;
 for(const id of ['games','sessions','players'])el(id+'-tab').setAttribute('aria-pressed',String(value===id));
 const directory=tab==='players';
 el('activity').classList.toggle('directory',directory);
 el('report-title').textContent=directory?'Player directory':'Daily report';
 el('log-title').textContent=directory?'Players':'Activity log';
 el('day').disabled=directory;
 el('mode').disabled=el('outcome').disabled=tab!=='games';
 el('activity-rows').replaceChildren();el('columns').replaceChildren();
 activity();
}
function draw(d){
 el('activity').hidden=false;
 const health=el('health');
 health.hidden=false;
 if(d.unavailable){health.textContent='Activity unavailable. Check storage and host permissions.';return;}
 if(tab==='players'){
  health.hidden=true;
  el('log-title').textContent=d.total+' '+(d.total===1?'profile':'profiles');
  const head=node('tr');
  for(const label of ['Player','Status','Sessions','First seen · UTC','Last seen · UTC',''])head.append(node('th',label));
  el('columns').replaceChildren(head);
  const body=el('activity-rows');body.replaceChildren();
  for(const p of d.players){
   const tr=node('tr'),name=node('td'),td=node('td'),button=node('button','Details');
   name.append(node('strong',p.name),node('div',p.profile,'identity'));
   button.onclick=()=>detail(p);td.append(button);
   tr.append(name,node('td',p.online?'Online':'Offline'),node('td',p.sessions),node('td',utc(p.first)),node('td',p.online?'Now':utc(p.last)),td);
   body.append(tr);
  }
  pagination(d);return;
 }
 const s=d.storage;
 health.hidden=s.healthy&&!s.errors&&!s.dropped;
 health.textContent='Check storage · '+s.errors+' errors · '+s.dropped+' events dropped';
 el('storage').textContent=(s.bytes/1048576).toFixed(2)+' / '+(s.cap/1048576)+' MiB · '+s.days+' days · '+(s.free/1073741824).toFixed(1)+' GiB free · '+(s.ip_hours?'IP expiry '+s.ip_hours+'h':'IP recording off');
 if(followToday)el('day').value=d.day;
 const totals=el('totals');totals.replaceChildren();
 for(const [label,value,note] of [['Unique players',d.unique,'Peak online '+d.peak],['Games started',d.starts,d.completed+' completed'],['Abort rate',d.abort_rate+'%',d.aborted+' unfinished'],['Median game',d.median==null?'—':duration(d.median),'Completed games']]){
  const a=node('article');a.append(node('span',label),node('strong',value),node('small',note));totals.append(a);
 }
 el('modes').textContent=['1v1','2v2','2vAI'].map(k=>k+' × '+(d.modes[k]||0)).join('   /   ');
 const hours=el('hours');hours.replaceChildren();
 d.hours.forEach((n,i)=>{const bar=node('progress');bar.max=Math.max(1,...d.hours);bar.value=n;bar.title=i+':00 UTC · '+n+' starts';bar.setAttribute('aria-label',bar.title);hours.append(bar);});
 const games=tab==='games',head=node('tr');
 for(const name of games?['Start · UTC','Mode','Players','Duration','Result','']:['Connected · UTC','Player','Network','Duration','Status',''])head.append(node('th',name));
 el('columns').replaceChildren(head);
 const body=el('activity-rows');body.replaceChildren();
 for(const r of d[tab]){
  const tr=node('tr');
  const values=games?[r.started?clock(r.started):'—',r.kind+' / '+r.mode,roster(r),duration(r.seconds),r.winner!=null?'Team '+(r.winner+1)+' won':r.reason||r.state]:[clock(r.created),r.name,r.network||'Unknown',r.seconds==null?'Live':duration(r.seconds),r.reason||r.state];
  for(const value of values)tr.append(node('td',value));
  const td=node('td'),button=node('button','Details');button.onclick=()=>detail(r);td.append(button);tr.append(td);body.append(tr);
 }
 pagination(d);
}
function pagination(d){
 el('no-rows').hidden=!!d[tab].length;
 const pages=d[tab+'_pages'];
 if(d.page>=pages){activityPage=pages-1;activity();return;}
 activityPage=d.page;el('slice').textContent='Page '+(d.page+1)+' of '+pages;
 el('earlier').disabled=!d.page;el('later').disabled=d.page+1>=pages;
}
async function activity(){
 const id=++sequence,params=new URLSearchParams({page:activityPage});
 for(const [key,input] of [['day','day'],['player','pilot'],['mode','mode'],['outcome','outcome']])if((input!=='day'||!followToday)&&el(input).value&&!el(input).disabled)params.set(key,el(input).value);
 try{
  const res=await fetch((tab==='players'?'/api/players?':'/api/activity?')+params,{cache:'no-store',signal:AbortSignal.timeout(5000)});
  if(id!==sequence)return;
  if([403,404].includes(res.status)){el('activity').hidden=true;return;}
  const data=await res.json();if(id===sequence)draw(data);
 }catch(e){if(id===sequence&&!el('activity').hidden)draw({unavailable:true});}
}
el('filters').onsubmit=e=>e.preventDefault();
el('filters').oninput=e=>{if(e.target.id==='day')followToday=!e.target.value;clearTimeout(timer);activityPage=0;timer=setTimeout(activity,250);};
el('clear-filters').onclick=()=>{el('filters').reset();followToday=true;activityPage=0;activity();};
el('dismiss').onclick=()=>el('details').close();
for(const id of ['games','sessions','players'])el(id+'-tab').onclick=()=>switchTab(id);
el('earlier').onclick=()=>{activityPage--;activity();};
el('later').onclick=()=>{activityPage++;activity();};
el('refresh').addEventListener('click',activity);
activity();setInterval(activity,3000);
refresh();setInterval(refresh,3000);
'''
