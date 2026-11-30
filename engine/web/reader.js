let makingTools = false;
let displayedScript = null;
let readerRequest = 0;
let selectedQuote = '';

function resetReader() {
  displayedScript = null;
  readerRequest++;
  selectedQuote = '';
  byId('quoteSelection').hidden = true;
  byId('readingBoard').replaceChildren();
}

function openMakingTools() {
  view = 'script';
  makingTools = true;
  closeUnitInspector(false);
  render();
  topOfWork();
}

function latestReading(append = false) {
  const ws = state.script_workshop || {};
  const {formal, candidate, key} = ws.reader || {};
  const locked = state.manifest.project.script_locked;
  const draft = candidate && (!locked || append);
  const record = draft ? candidate : formal;
  if (!record) return null;
  const content = draft ? ws.active_job?.content || ws.saved_draft?.content : state.script_pack?.content;
  return {...record, key, content, label: draft ? (locked ? '追加幕待审' : '候选稿') : locked ? '正式剧本' : '待定稿'};
}

function readLatest(append = false) {
  readerRequest++;
  displayedScript = latestReading(append);
  byId('readingBoard').replaceChildren();
  renderReadingBoard();
  topOfWork();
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

function renderReadingBoard() {
  const board = byId('readingBoard'), ws = state.script_workshop || {};
  const latest = latestReading();
  if (!displayedScript) displayedScript = latest;
  const doc = displayedScript;
  if (!board.querySelector('.reading-heading')) {
    board.innerHTML = `<header class="reading-heading"><div><h1>${esc(state.manifest.project.title)}</h1><p id="readingStatus"></p></div>
      <div class="toolbar"><button onclick="readerReferences()">参考片</button><button id="readingHistory" onclick="readerHistory()">历史版本</button></div></header>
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
  if (changed || (doc?.history && latest)) controls.push(`<button onclick="readLatest()">${changed ? '新版已到，查看新版' : '回到当前剧本'}</button>`);
  const append = ws.reader?.candidate && state.manifest.project.script_locked;
  if (append && doc?.digest !== ws.reader.candidate.digest) controls.push('<button onclick="readLatest(true)">查看追加幕 · 待审</button>');
  if (doc && previousVersion(doc)) controls.push('<button onclick="readerCompare()">与上一版对比</button>');
  if (doc && !changed && !doc.history && (!state.manifest.project.script_locked || (append && doc.digest === ws.reader.candidate.digest)))
    controls.push(`<button class="primary" onclick="readerConfirm()">${isOffline() ? '记录离线审阅' : append ? '确认追加幕' : '将 '+esc(doc.version)+' 定为正式剧本'}</button>`);
  const html = controls.join('');
  if (actions.dataset.controls !== html) {actions.innerHTML = html; actions.dataset.controls = html;}
}

function previousVersion(doc) {
  const versions = state.script_workshop?.versions || [];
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
  if (isOffline()) return state.script_workshop?.history_texts?.[record.version_id];
  return (await postWorkshop({action:'read_version',version_id:record.version_id}))?.content;
}

function readerHistory() {
  const body = readerModal('历史版本');
  for (const record of [...state.script_workshop.versions].reverse()) {
    const button = document.createElement('button');
    button.textContent = record.version_id + ' · ' + (record.summary || '剧本');
    button.onclick = async () => {
      const request = ++readerRequest, key = state.script_workshop.reader.key;
      const content = await versionText(record);
      if (request !== readerRequest || !byId('readerDialog').open) return;
      if (!content) return toast('这版正文暂时无法读取');
      displayedScript = {version:record.version_id,digest:record.digest,key,content,label:'历史版本',history:true};
      byId('readerDialog').close();
      byId('readingBoard').replaceChildren();
      renderReadingBoard(); topOfWork();
    };
    body.append(button);
  }
}

// Align exact lines in order. Unique anchors keep repeated dialogue in its own scene.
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

async function readerCompare() {
  const doc = displayedScript, prev = previousVersion(doc);
  if (!prev) return;
  const body = readerModal('与上一版对比'), request = ++readerRequest;
  const old = await versionText(prev);
  if (request !== readerRequest || !byId('readerDialog').open) return;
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

function readerReferences() {
  const body = readerModal('参考片');
  if (!isOffline()) {
    const add=document.createElement('button'); add.textContent='导入参考片';
    add.onclick=()=>byId('refImportDialog').showModal();body.append(add);
  }
  const files=state.reference_videos || [];
  if (!files.length) {body.insertAdjacentHTML('beforeend','<p>还没有参考片。</p>'); return;}
  for (const ref of files) {
    const section=document.createElement('section'); body.append(section);
    section.innerHTML=`<h3>${esc(ref.name || ref.file.split('/').pop())}</h3>`+(hasPlayableVideo(ref.file)?`<video controls playsinline preload="metadata" src="${esc(fileUrl(ref.file))}"></video>`:'<p>完整审片包中可播放。</p>');
    const notes=document.createElement('div'); section.append(notes);
    const paint=(bd,report)=>{
      if (report) {notes.innerHTML=renderMarkdown(report); return;}
      if (!bd) {notes.textContent='暂无拆解记录';return;}
      notes.innerHTML=`<p>${esc(bd.core_diagnosis?.one_liner || '')}</p>`+
        (bd.shots||[]).map(s=>`<p><strong>${esc(s.shot_id)}</strong> ${esc(s.visual_action||s.shot_size||'')}</p>`).join('');
    };
    if (isOffline()) paint(null,state.script_workshop?.reference_notes?.[ref.file]);
    else fetchReferenceBreakdown(ref.file).then(data=>paint(data?.breakdown,data?.report));
  }
}

function readerConfirm() {
  const doc=displayedScript, project=currentSlug, locked=state.manifest.project.script_locked;
  const body=readerModal((isOffline()?'离线审阅 · ':'确认定稿 · ')+doc.version);
  const p=document.createElement('p');
  const missing=state.script_workshop?.validation?.p0||[];
  p.textContent=isOffline()?'保存本机审阅记录。正式定稿请在在线暗房确认。':locked?'将此追加幕并入正式剧本，已锁定的前幕继续保留。':`锁定《${state.manifest.project.title}》的 ${doc.version}，随后可以按这版剧本开始分镜。`;
  body.append(p);
  if (!state.script_workshop?.reader?.candidate && missing.length) {
    const list=document.createElement('p');list.textContent='尚可补齐：'+missing.map(scriptCheckMessage).join('、');body.append(list);
  }
  const ok=document.createElement('button');ok.className='primary';ok.textContent=isOffline()?'保存审阅记录':'确认 '+doc.version;
  ok.onclick=()=>shellAction(async ()=>{
    ok.disabled=true;
    try {
      if (isOffline()) {
        localStorage.setItem(draftStorageKey()+':script-review',JSON.stringify({version:doc.version,digest:doc.digest}));
        toast('已记录这版剧本的离线审阅'); byId('readerDialog').close(); return;
      }
      const res=await readApi('/api/script-workshop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project,action:'confirm_reader_version',key:doc.key,digest:doc.digest})});
      if (currentSlug!==project) return;
      byId('readerDialog').close();
      if (res.confirmed) {resetReader();await load();toast(locked?'追加幕已定稿':'已定为正式剧本');}
      else {await load();toast(res.message);}
    } finally {ok.disabled=false;}
  });body.append(ok);
}

document.addEventListener('selectionchange',()=>{
  const btn=document.getElementById('quoteSelection'),sel=window.getSelection();
  if (!btn) return;
  const parent=node=>node?.nodeType===1 ? node : node?.parentElement;
  const scene=parent(sel?.anchorNode)?.closest('#readingBoard [data-scene]');
  if (!scene || sel.isCollapsed || !displayedScript || !scene.contains(sel.focusNode)) {btn.hidden=true; return;}
  selectedQuote=`《${state.manifest.project.title}》 ${displayedScript.version} · ${scene.dataset.scene}\n${sel.toString()}`;
  const rect=sel.getRangeAt(0).getBoundingClientRect();
  btn.style.left=Math.max(4,Math.min(innerWidth-88,rect.left))+'px';
  btn.style.top=Math.max(4,Math.min(innerHeight-40,rect.top-36))+'px';
  btn.hidden=false;
});
document.getElementById('quoteSelection').onpointerdown=e=>e.preventDefault();
document.getElementById('quoteSelection').onclick=()=>copyText(selectedQuote,'已复制原句、版本和场次');
document.getElementById('readerDialog').addEventListener('close',()=>{
  readerRequest++;
  document.getElementById('readerDialogBody').replaceChildren();
});
