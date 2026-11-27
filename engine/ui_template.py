from __future__ import annotations

import html
import json
from typing import Any


def render_workbench(embedded_state: dict[str, Any] | None = None) -> str:
    state_json = json.dumps(embedded_state, ensure_ascii=False).replace("</", "<\\/") if embedded_state is not None else "null"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NB-AI-VEDIO 暗房</title>
<style>
:root{{--bg:#0d0f12;--panel:#171a20;--line:#303642;--text:#eef1f5;--muted:#9ba5b4;--accent:#e5b85c;--ok:#5ed09a;--bad:#ee6b6e}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 system-ui,sans-serif}}
header{{position:sticky;top:0;z-index:4;background:#0d0f12e8;backdrop-filter:blur(8px);padding:18px 24px;border-bottom:1px solid var(--line)}}
h1{{font-size:18px;margin:0}} .muted{{color:var(--muted)}} nav{{display:flex;gap:8px;margin:16px 24px}}
button{{background:#252a33;color:var(--text);border:1px solid var(--line);border-radius:7px;padding:8px 12px;cursor:pointer}} button:hover,button.active{{border-color:var(--accent)}}
main{{padding:0 24px 48px}} section{{display:none}} section.active{{display:block}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;overflow:hidden}} .pill{{display:inline-block;border:1px solid var(--line);border-radius:99px;padding:2px 7px;margin:0 3px 5px 0;color:var(--muted)}}
pre{{white-space:pre-wrap;word-break:break-word;background:#101217;padding:10px;border-radius:6px;max-height:230px;overflow:auto}} img{{max-width:100%;border-radius:6px;background:#090a0c}}
.versions{{display:flex;gap:8px;overflow:auto}} .version{{min-width:230px;position:relative}} .safe{{position:absolute;inset:8% 7% 15%;border:1px dashed #ffd45b;pointer-events:none;display:none}} body.show-safe .safe{{display:block}}
.storyboard{{display:flex;gap:12px;overflow:auto;padding-bottom:14px}} .shot{{min-width:230px}} .ok{{color:var(--ok)}} .bad{{color:var(--bad)}}
dialog{{width:min(1000px,92vw);height:min(760px,88vh);background:#090b0e;color:var(--text);border:1px solid var(--line);border-radius:12px}} #playerImage{{width:100%;height:70%;object-fit:contain}}
textarea{{width:100%;min-height:70px;background:#101217;color:var(--text);border:1px solid var(--line)}}
</style>
</head>
<body><header><h1>电影暗房 · 本地手动通道</h1><span id="project" class="muted">载入中…</span></header>
<nav><button data-tab="prompts" class="active">出图复制台</button><button data-tab="review">单镜挑片室</button><button data-tab="story">故事板联排</button><button data-tab="ledger">总账与门禁</button><button id="safeToggle">安全区</button></nav>
<main>
<section id="prompts" class="active"><div id="promptGrid" class="grid"></div></section>
<section id="review"><div id="reviewGrid" class="grid"></div></section>
<section id="story"><div id="arc" class="card"></div><p><button id="play">▶ Animatic 0积分预演</button></p><div id="storyboard" class="storyboard"></div></section>
<section id="ledger"><div id="gate" class="card"></div><div id="ledgerGrid" class="grid"></div></section>
</main>
<dialog id="player"><img id="playerImage"><h3 id="playerTitle"></h3><p id="playerHud"></p><p id="playerDialogue"></p><button id="prev">◀</button><button id="pause">暂停</button><button id="next">▶</button><button id="close">关闭</button></dialog>
<script>
const EMBEDDED_STATE={state_json}; let state, shots=[], cursor=0, timer=null, paused=false;
const esc=s=>String(s??'').replace(/[&<>\"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}}[c]));
const fileUrl=p=>EMBEDDED_STATE ? '../'+p : '/files/'+p.split('/').map(encodeURIComponent).join('/');
const safeStyle=()=>{{let m=state?.platform?.safe_zone_margins_pct||{{top:8,right:7,bottom:15,left:7}};return `inset:${{m.top}}% ${{m.right}}% ${{m.bottom}}% ${{m.left}}%`}};
async function load(){{state=EMBEDDED_STATE||await (await fetch('/api/state')).json(); render()}}
function card(u){{return `<article class="card"><h3>${{esc(u.id)}} · ${{esc(u.title||'')}}</h3><p><span class="pill">${{esc(u.model)}}</span><span class="pill">${{esc(u.aspect_ratio)}}</span><span class="pill">${{esc(u.review_status)}}</span></p><pre>${{esc(u.prompt)}}</pre>${{u.prompt_cn?`<details><summary>中文对照</summary><pre>${{esc(u.prompt_cn)}}</pre></details>`:''}}<button onclick="copyPrompt('${{encodeURIComponent(String(u.prompt||''))}}')">复制提示词</button><label><br>上传候选图 <input type="file" accept="image/*" onchange="uploadImage('${{esc(u.id)}}',this.files[0])"></label><label><br>上传涂鸦 <input type="file" accept="image/*" onchange="uploadMarkup('${{esc(u.id)}}',this.files[0])"></label></article>`}}
function latest(u){{let v=(u.versions||[]).find(x=>x.version===u.approved_version)||u.versions?.at(-1);return v?.file}}
function versionCards(u){{return (u.versions||[]).map(v=>`<div class="version"><div style="position:relative"><img src="${{fileUrl(v.file)}}"><i class="safe" style="${{safeStyle()}}"></i></div><b>${{esc(v.version)}}</b> ← ${{esc(v.parent_version||'root')}}</div>`).join('')||'<p class="muted">等待上传</p>'}}
function render(){{let m=state.manifest, units=Object.values(m.units||{{}}); document.querySelector('#project').textContent=`${{m.project.title}} · ${{m.project.slug}}`;document.querySelector('#promptGrid').innerHTML=units.map(card).join('');document.querySelector('#reviewGrid').innerHTML=units.map(u=>`<article class="card"><h3>${{esc(u.id)}}</h3><div class="versions">${{versionCards(u)}}</div><p><button onclick="review('${{esc(u.id)}}','approved')">approved</button><button onclick="review('${{esc(u.id)}}','revise')">revise</button><button onclick="review('${{esc(u.id)}}','fallback')">fallback</button></p></article>`).join('');shots=state.storyboard||[];document.querySelector('#storyboard').innerHTML=shots.map(u=>`<article class="card shot">${{latest(u)?`<div style="position:relative"><img src="${{fileUrl(latest(u))}}"><i class="safe" style="${{safeStyle()}}"></i></div>`:''}}<h3>${{esc(u.id)}}</h3><span class="pill">${{esc(u.est_duration_sec||0)}}s</span><span class="pill">${{esc(u.planned_camera_move||'locked')}}</span><span class="pill">${{esc(u.audio_bridge||'straight')}}</span><p>${{esc(u.dialogue_excerpt||'')}}</p></article>`).join('');let act=Object.values(m.acts||{{}})[0];document.querySelector('#arc').innerHTML='<h3>Visual Arc</h3>'+((act?.visual_arc||[]).map(x=>`<p>${{esc(x)}}</p>`).join('')||'<p class="muted">暂无视觉弧线</p>');document.querySelector('#gate').innerHTML=`<h3 class="${{state.phase4_ready?'ok':'bad'}}">阶段4：${{state.phase4_ready?'已解锁':'未解锁'}}</h3><p>${{esc(state.phase4_blockers.join(', '))}}</p>`;document.querySelector('#ledgerGrid').innerHTML=units.map(u=>`<div class="card"><b>${{esc(u.id)}}</b><p>lint=${{esc(u.lint_status)}} · review=${{esc(u.review_status)}} · dirty=${{!!u.dirty}}</p></div>`).join('')}}
async function uploadImage(id,file){{if(!file||EMBEDDED_STATE)return;let r=await fetch('/api/upload?unit_id='+encodeURIComponent(id),{{method:'POST',headers:{{'X-Filename':file.name}},body:file}});if(!r.ok)return alert(await r.text());await load()}}
async function uploadMarkup(id,file){{if(!file||EMBEDDED_STATE)return;let r=await fetch('/api/upload-markup?unit_id='+encodeURIComponent(id),{{method:'POST',headers:{{'X-Filename':file.name}},body:file}});if(!r.ok)return alert(await r.text());await load()}}
function copyPrompt(encoded){{navigator.clipboard?.writeText(decodeURIComponent(encoded))}}
async function review(id,status){{if(EMBEDDED_STATE)return alert('离线快照为只读');let u=state.manifest.units[id],version=status==='approved'?u.versions?.at(-1)?.version:null;let r=await fetch('/api/review',{{method:'POST',headers:{{'content-type':'application/json'}},body:JSON.stringify({{unit_id:id,status,version,fallback_route:status==='fallback'?'scribble':null}})}});if(!r.ok)return alert(await r.text());await load()}}
function showShot(i){{if(!shots.length)return;cursor=(i+shots.length)%shots.length;let u=shots[cursor],src=latest(u);document.querySelector('#playerImage').src=src?fileUrl(src):'';document.querySelector('#playerTitle').textContent=u.id+' · '+(u.title||'');document.querySelector('#playerHud').textContent=`${{u.est_duration_sec||0}}s · ${{u.planned_camera_move||'locked'}} · ${{u.audio_bridge||'straight'}}`;document.querySelector('#playerDialogue').textContent=u.dialogue_excerpt||'';clearTimeout(timer);if(!paused)timer=setTimeout(()=>showShot(cursor+1),Math.max(250,Number(u.est_duration_sec||2)*1000))}}
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{{document.querySelectorAll('[data-tab],section').forEach(x=>x.classList.remove('active'));b.classList.add('active');document.querySelector('#'+b.dataset.tab).classList.add('active')}});document.querySelector('#safeToggle').onclick=()=>document.body.classList.toggle('show-safe');document.querySelector('#play').onclick=()=>{{paused=false;document.querySelector('#player').showModal();showShot(0)}};document.querySelector('#pause').onclick=()=>{{paused=!paused;paused?clearTimeout(timer):showShot(cursor)}};document.querySelector('#prev').onclick=()=>showShot(cursor-1);document.querySelector('#next').onclick=()=>showShot(cursor+1);document.querySelector('#close').onclick=()=>{{clearTimeout(timer);document.querySelector('#player').close()}};load();
</script></body></html>"""

