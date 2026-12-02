import { load, postWorkshop, requestWorkshop } from '../api.js';
import { views } from '../bindings.js';
import { renderMarkdown, renderMdInline } from '../markdown.js';
import { byId, copyText, esc, fileUrl, session, toast } from '../store.js';
import { fetchReferenceBreakdown } from './breakdown-editor.js';

export function resetReader() {
  session.displayedScript = null;
  session.readerRequest++;
  session.selectedQuote = '';
  byId('quoteSelection').hidden = true;
  byId('readingBoard').replaceChildren();
}

export function openMakingTools() {
  session.view = 'script';
  session.makingTools = true;
  views.closeUnitInspector(false);
  views.render();
  views.topOfWork();
}

function latestReading(append = false) {
  const ws = session.projectData.script_workshop || {};
  const {formal, candidate, key} = ws.reader || {};
  const locked = session.projectData.manifest.project.script_locked;
  const draft = candidate && (!locked || append);
  const record = draft ? candidate : formal;
  if (!record) return null;
  const content = draft ? ws.pending_draft?.content || ws.saved_draft?.content : session.projectData.script_pack?.content;
  return {...record, key, content, label: draft ? (locked ? '追加幕待审' : '候选稿') : locked ? '正式剧本' : '待定稿'};
}

export function readLatest(append = false) {
  session.readerRequest++;
  session.displayedScript = latestReading(append);
  byId('readingBoard').replaceChildren();
  renderReadingBoard();
  views.topOfWork();
}

function scriptSections(content) {
  const lines = (content || '').replace(/\r/g,'').split('\n');
  const packed = lines.some(l=>/^##\s+(?:3[.、．]\s*)?(?:分段拍摄剧本|分场剧本|剧本正文)/.test(l));
  const extras = [], scenes = [];
  let body = !packed, scene;
  for (const line of lines) {
    if (packed && /^##\s+/.test(line)) {
      body = /^##\s+(?:3[.、．]\s*)?(?:分段拍摄剧本|分场剧本|剧本正文)/.test(line);
      scene = null;
      if (body) continue;
    }
    if (!body) {extras.push(line); continue;}
    if (/^#{2,3}\s+/.test(line)) {
      scene = {title:line.replace(/^#+\s+/,''), lines:[]};
      scenes.push(scene);
    } else if (line.trim()) {
      if (!scene) {scene = {title:'正文',lines:[]}; scenes.push(scene);}
      scene.lines.push(line);
    }
  }
  return {scenes, extras:extras.join('\n').trim()};
}

function readingLine(line) {
  return /^#{1,6}\s/.test(line) ? '<h4>'+renderMdInline(line.replace(/^#+\s+/,''))+'</h4>' :
    '<p>'+renderMdInline(line)+'</p>';
}

export function renderReadingBoard() {
  const board = byId('readingBoard'), ws = session.projectData.script_workshop || {};
  const latest = latestReading();
  if (!session.displayedScript) session.displayedScript = latest;
  const doc = session.displayedScript;
  if (!board.querySelector('.reading-heading')) {
    board.innerHTML = `<header class="reading-heading"><div><h1>${esc(session.projectData.manifest.project.title)}</h1><p id="readingStatus"></p></div>
      <div class="toolbar"><button data-action="readerReferences">参考片</button><button id="readingHistory" data-action="readerHistory">历史版本</button></div></header>
      <div id="readingActions" class="toolbar"></div><article class="screenplay"></article>`;
    if (doc) {
      board.querySelector('article').dataset.rendered = 'true';
      const {scenes,extras} = scriptSections(doc.content);
      board.querySelector('article').innerHTML = scenes.map(scene=>`<section data-scene="${esc(scene.title)}"><h2>${esc(scene.title)}</h2>${scene.lines.map(readingLine).join('')}</section>`).join('')+
        (extras ? `<details><summary>人物、道具与制作资料</summary><div class="md-doc">${renderMarkdown(extras)}</div></details>`:'');
    } else board.querySelector('article').innerHTML = '<p>这里还没有剧本。在对话里写好第一稿后，就能在这里阅读。</p>';
  } else if (doc && !board.querySelector('article').dataset.rendered) {
    board.replaceChildren(); renderReadingBoard(); return;
  }
  byId('readingHistory').hidden = !(ws.versions || []).length;
  byId('readingStatus').textContent = doc ? doc.version + ' · ' + doc.label : '等待第一稿';
  const actions = byId('readingActions');
  const changed = doc && ws.reader?.key !== doc.key;
  const controls = [];
  if (changed || (doc?.history && latest)) controls.push(`<button data-action="readLatest">${changed ? '新版已到，查看新版' : '回到当前剧本'}</button>`);
  const append = ws.reader?.candidate && session.projectData.manifest.project.script_locked;
  if (append && doc?.digest !== ws.reader.candidate.digest) controls.push('<button data-action="readAppendDraft">查看追加幕 · 待审</button>');
  if (doc && previousVersion(doc)) controls.push('<button data-action="readerCompare">与上一版对比</button>');
  if (doc && !changed && !doc.history && (!session.projectData.manifest.project.script_locked || (append && doc.digest === ws.reader.candidate.digest)))
    controls.push(`<button class="primary" data-action="readerConfirm">${append ? '确认追加幕' : '将 '+esc(doc.version)+' 定为正式剧本'}</button>`);
  const html = controls.join('');
  if (actions.dataset.controls !== html) {actions.innerHTML = html; actions.dataset.controls = html;}
}

function previousVersion(doc) {
  const versions = session.projectData.script_workshop?.versions || [];
  const index = versions.findIndex(v=>v.version_id === doc.version);
  return versions.slice(0,index < 0 ? versions.length : index).reverse().find(v=>v.digest !== doc.digest);
}

function readerModal(title) {
  const dialog = byId('readerDialog');
  byId('readerDialogTitle').textContent = title;
  byId('readerDialogBody').replaceChildren();
  if (!dialog.open) dialog.showModal();
  return byId('readerDialogBody');
}

async function versionText(record) {
  return (await postWorkshop({action:'read_version',version_id:record.version_id}))?.content;
}

export function readerHistory() {
  const body = readerModal('历史版本');
  for (const record of [...session.projectData.script_workshop.versions].reverse()) {
    const button = document.createElement('button');
    button.textContent = record.version_id + ' · ' + (record.summary || '剧本');
    button.onclick = async () => {
      const request = ++session.readerRequest, key = session.projectData.script_workshop.reader.key;
      const content = await versionText(record);
      if (request !== session.readerRequest || !byId('readerDialog').open) return;
      if (!content) return toast('这版正文暂时无法读取');
      session.displayedScript = {version:record.version_id,digest:record.digest,key,content,label:'历史版本',history:true};
      byId('readerDialog').close();
      byId('readingBoard').replaceChildren();
      renderReadingBoard(); views.topOfWork();
    };
    body.append(button);
  }
}

function matchingLines(left, right) {
  const matches = [new Set(), new Set()];
  function align(a,b,c,d) {
    while (a<b && c<d && left[a]===right[c]) {matches[0].add(a++);matches[1].add(c++);}
    while (a<b && c<d && left[b-1]===right[d-1]) {matches[0].add(--b);matches[1].add(--d);}
    if (a===b || c===d) return;
    const indexes = new Map();
    for (let i=c;i<d;i++) indexes.set(right[i],indexes.has(right[i]) ? -1 : i);
    const mid=Math.floor((a+b)/2);
    for (let n=0;n<b-a;n++) {
      const i=mid+(n%2 ? -(n+1)/2 : n/2);
      const j=indexes.get(left[i]);
      if (j>=c) {
        matches[0].add(i); matches[1].add(j);
        align(a,i,c,j); align(i+1,b,j+1,d); return;
      }
    }
    let cursor=c;
    for (let i=a;i<b && cursor<d;i++) {
      if (!indexes.has(left[i])) continue;
      const j=right.indexOf(left[i],cursor);
      if (j>=0 && j<d) {matches[0].add(i);matches[1].add(j);cursor=j+1;}
    }
  }
  align(0,left.length,0,right.length);
  return matches;
}

function sceneKey(title) {
  return title.match(/第\s*[零〇一二三四五六七八九十百\d]+\s*(?:集|幕|场)(?:\s*[/／]\s*第\s*[零〇一二三四五六七八九十百\d]+\s*(?:幕|场))?/)?.[0] || title;
}

export async function readerCompare() {
  const doc = session.displayedScript, prev = previousVersion(doc);
  if (!prev) return;
  const body = readerModal('与上一版对比'), request = ++session.readerRequest;
  const old = await versionText(prev);
  if (request !== session.readerRequest || !byId('readerDialog').open) return;
  if (!old) {body.textContent='上一版正文暂时无法读取'; return;}
  const earlier = scriptSections(old).scenes, now = scriptSections(doc.content).scenes;
  const pairs = now.map(scene=>{
    const i = earlier.findIndex(other=>sceneKey(other.title) === sceneKey(scene.title));
    return [i<0 ? null : earlier.splice(i,1)[0],scene];
  });
  pairs.push(...earlier.map(scene=>[scene,null]));
  const target = [...byId('readingBoard').querySelectorAll('[data-scene]')].find(el=>el.getBoundingClientRect().bottom>byId('workContent').getBoundingClientRect().top);
  const picker=document.createElement('select'); picker.setAttribute('aria-label','选择对比场次');
  pairs.forEach(([a,b],i)=>picker.add(new Option((b||a).title,String(i))));
  const compare=document.createElement('div'); compare.className='reading-diff';
  function paint() {
    const pair = pairs[Number(picker.value)];
    if (!pair) return;
    const match = matchingLines(pair[0]?.lines||[],pair[1]?.lines||[]);
    compare.innerHTML = pair.map((scene,k)=>`<section><h3>${k?'这一版 · '+esc(doc.version):'上一版 · '+esc(prev.version_id)}</h3>`+
      (scene?.lines.map((line,i)=>`<div class="${match[k].has(i)||/^#/.test(line)?'':k?'line-added':'line-removed'}">${readingLine(line)}</div>`).join('') || '<p>这一版没有此场。</p>')+'</section>').join('');
  }
  const index=pairs.findIndex(([,b])=>b?.title===target?.dataset.scene);
  picker.selectedIndex=Math.max(0,index);
  picker.onchange=paint; body.append(picker,compare); paint();
}

export function readerReferences() {
  const body = readerModal('参考片');
    const add=document.createElement('button'); add.textContent='导入参考片';
    add.onclick=()=>byId('refImportDialog').showModal();body.append(add);
  const files=session.projectData.reference_videos || [];
  if (!files.length) {body.insertAdjacentHTML('beforeend','<p>还没有参考片。</p>'); return;}
  for (const ref of files) {
    const section=document.createElement('section'); body.append(section);
    section.innerHTML=`<h3>${esc(ref.name || ref.file.split('/').pop())}</h3>`+`<video controls playsinline preload="metadata" src="${esc(fileUrl(ref.file))}"></video>`;
    const notes=document.createElement('div'); section.append(notes);
    const paint=(bd,report)=>{
      if (report) {notes.innerHTML=renderMarkdown(report); return;}
      if (!bd) {notes.textContent='暂无拆解记录';return;}
      notes.innerHTML=`<p>${esc(bd.core_diagnosis?.one_liner || '')}</p>`+
        (bd.shots||[]).map(s=>`<p><strong>${esc(s.shot_id)}</strong> ${esc(s.visual_action||s.shot_size||'')}</p>`).join('');
    };
    fetchReferenceBreakdown(ref.file).then(data=>paint(data?.breakdown,data?.report));
  }
}

export function readerConfirm() {
  const doc=session.displayedScript, project=session.currentSlug, locked=session.projectData.manifest.project.script_locked;
  const body=readerModal(('确认定稿 · ')+doc.version);
  const p=document.createElement('p');
  const missing=session.projectData.script_workshop?.validation?.p0||[];
  p.textContent=locked?'将此追加幕并入正式剧本，已锁定的前幕继续保留。':`锁定《${session.projectData.manifest.project.title}》的 ${doc.version}，随后可以按这版剧本开始分镜。`;
  body.append(p);
  if (!session.projectData.script_workshop?.reader?.candidate && missing.length) {
    const list=document.createElement('p');list.textContent='尚可补齐：'+missing.map(views.scriptCheckMessage).join('、');body.append(list);
  }
  const ok=document.createElement('button');ok.className='primary';ok.textContent='确认 '+doc.version;
  ok.onclick=()=>views.shellAction(async ()=>{
    ok.disabled=true;
    try {
      const res=await requestWorkshop({project,action:'confirm_reader_version',key:doc.key,digest:doc.digest});
      if (session.currentSlug!==project) return;
      byId('readerDialog').close();
      if (res.confirmed) {resetReader();await load();toast(locked?'追加幕已定稿':'已定为正式剧本');}
      else {await load();toast(res.message);}
    } finally {ok.disabled=false;}
  });body.append(ok);
}

export function bindReaderControls() {
  document.addEventListener('selectionchange',()=>{
    const btn=document.getElementById('quoteSelection'),sel=window.getSelection();
    if (!btn) return;
    const parent=node=>node?.nodeType===1 ? node : node?.parentElement;
    const scene=parent(sel?.anchorNode)?.closest('#readingBoard [data-scene]');
    if (!scene || sel.isCollapsed || !session.displayedScript || !scene.contains(sel.focusNode)) {btn.hidden=true; return;}
    session.selectedQuote=`《${session.projectData.manifest.project.title}》 ${session.displayedScript.version} · ${scene.dataset.scene}\n${sel.toString()}`;
    const rect=sel.getRangeAt(0).getBoundingClientRect();
    btn.style.left=Math.max(4,Math.min(innerWidth-88,rect.left))+'px';
    btn.style.top=Math.max(4,Math.min(innerHeight-40,rect.top-36))+'px';
    btn.hidden=false;
  });
  document.getElementById('quoteSelection').onpointerdown=e=>e.preventDefault();
  document.getElementById('quoteSelection').onclick=()=>copyText(session.selectedQuote,'已复制原句、版本和场次');
  document.getElementById('readerDialog').addEventListener('close',()=>{
    session.readerRequest++;
    document.getElementById('readerDialogBody').replaceChildren();
  });
}
