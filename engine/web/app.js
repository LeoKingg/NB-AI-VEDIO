let state = null;
let currentSlug = null;
let view = 'create';
let creationMode = 'canvas';
let loadSerial = 0;
let foregroundLoads = 0;
let polling = false;
let pointerBusy = false;
let dropping = false;
let dialogAction = 'create';
let dialogSlug = null;
let projectSaving = false;
const byId = id => document.getElementById(id);
const galleryRatio = project =>
  (state?.platforms || []).find(p => p.id === project.platform)?.aspect_ratio || project.platform;
const viewNames = {script:'剧本与对标', assets:'视觉资产库', create:'创作工作区', videos:'成片放映厅', ledger:'门禁与总账'};

async function readApi(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    const message = typeof data.error === 'string' && /[\u3400-\u9fff]/.test(data.error)
      ? data.error : '操作未完成，请检查剧目和文件后重试';
    throw new Error(message);
  }
  return data;
}
function postProject(action, payload) {
  return readApi('/api/projects' + action, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
  });
}
function projectAssetUrl(slug, file, revision) {
  const url = '/p/' + encodeURIComponent(slug) + '/files/' + file.split('/').map(encodeURIComponent).join('/');
  return revision ? url + '?v=' + encodeURIComponent(revision) : url;
}
function projectCard(project) {
  const slug = esc(project.slug);
  const cover = project.cover_file
    ? '<img loading="lazy" alt="" src="' + esc(projectAssetUrl(project.slug,project.cover_file,project.updated_at)) + '">'
    : '<span class="cover-placeholder">' + icon('film',28) + '</span>';
  const counts = (project.approved_shots || 0) + '/' + (project.shot_count || 0) + ' 镜定稿 · ' +
    (project.video_count || 0) + ' 部视频';
  return '<article class="project-card" data-slug="' + slug + '">' +
    '<button class="project-open" data-card-action="open"><span class="cover-frame">' + cover +
    '<span class="format-tag">' + esc(galleryRatio(project)) + '</span></span>' +
    '<span class="project-brief"><strong>' + esc(project.title) + '</strong><small>' + counts + '</small></span></button>' +
    '<button class="card-more" title="剧目操作" aria-label="剧目操作" aria-expanded="false" data-card-action="menu">' + icon('more') + '</button>' +
    '<div class="card-menu" hidden><button data-card-action="rename">' + icon('edit',14) + '重命名</button>' +
    '<button data-card-action="delete">' + icon('trash',14) + '删除剧目</button></div></article>';
}
function filterProjects() {
  const query = byId('projectSearch').value.trim().toLocaleLowerCase();
  const ratio = byId('aspectFilter').value;
  const projects = state?.projects || [];
  const items = projects.filter(p => (!ratio || galleryRatio(p) === ratio) &&
    (p.title + ' ' + p.slug).toLocaleLowerCase().includes(query));
  byId('projectCount').textContent = String(items.length);
  byId('projectGrid').innerHTML = items.length ? items.map(projectCard).join('') :
    '<div class="gallery-empty">' + icon(projects.length ? 'search':'folder',28) +
    '<span>' + (projects.length ? '没有符合条件的剧目' : '还没有剧目，选择上方任一入口开始创作') + '</span></div>';
}
function renderGallery() {
  const filter = byId('aspectFilter');
  const selected = filter.value;
  filter.replaceChildren(new Option('全部画幅',''));
  const ratios = new Set((state?.platforms || []).map(p=>p.aspect_ratio).filter(Boolean));
  for (const r of ratios) filter.add(new Option(r,r));
  if (ratios.has(selected)) filter.value = selected;
  filterProjects();
}
function closeMenus() {
  for (const el of document.querySelectorAll('.card-menu:not([hidden])')) {
    el.hidden = true;
    el.previousElementSibling.setAttribute('aria-expanded','false');
  }
}
function showProjectDialog(action, slug, mode='original') {
  dialogAction = action;
  dialogSlug = slug;
  const form = byId('projectForm');
  form.reset();
  for (const el of form.elements) el.disabled = false;
  const project = state.projects.find(p=>p.slug === slug);
  const names = {create:'创建剧目',rename:'重命名剧目',delete:'删除剧目'};
  byId('projectDialogTitle').textContent = names[action];
  byId('projectSubmit').textContent = action === 'rename' ? '保存名称' : names[action];
  byId('projectSubmit').classList.toggle('danger',action === 'delete');
  byId('projectSubmit').classList.toggle('primary',action !== 'delete');
  byId('titleLabel').hidden = action === 'delete';
  byId('npTitle').disabled = action === 'delete';
  byId('creationFields').hidden = action !== 'create';
  byId('npPlatform').replaceChildren(...state.platforms.map(p=>new Option(p.name,p.id)));
  byId('npModel').replaceChildren(...state.image_models.map(m=>new Option(m.name,m.id)));
  if (state.platforms.some(p=>p.id==='douyin-9x16')) byId('npPlatform').value='douyin-9x16';
  if (state.image_models.some(m=>m.id==='seedream-5.5')) byId('npModel').value='seedream-5.5';
  byId('npTitle').value = action === 'rename' ? project.title : '';
  byId('npMode').value = mode;
  configureReferenceField();
  byId('deleteNotice').hidden = action !== 'delete';
  byId('deleteNotice').textContent = project ? '将永久删除《' + project.title + '》的剧本、素材、成片与审片记录。' : '';
  byId('projectError').hidden = true;
  byId('projectDialog').showModal();
  if (action !== 'delete') byId('npTitle').focus();
}
function configureReferenceField() {
  const needed = dialogAction === 'create' && byId('npMode').value === 'reference';
  byId('videoLabel').hidden = !needed;
  byId('npVideo').required = needed;
}
async function saveProjectForm(event) {
  event.preventDefault();
  if (projectSaving) return;
  const form = byId('projectForm');
  const submit = byId('projectSubmit');
  const label = submit.textContent;
  const title = byId('npTitle').value.trim();
  const video = byId('npVideo').files[0];
  projectSaving = true;
  for (const el of form.elements) el.disabled = true;
  try {
    if (dialogAction === 'delete' || dialogAction === 'rename') {
      await postProject('/' + dialogAction,{project:dialogSlug,title});
      byId('projectDialog').close();
      await load();
    } else {
      // Keep the new slug if the second step fails: retrying only resends the video.
      if (!dialogSlug) {
        const result = await postProject('',{title,platform:byId('npPlatform').value,image_model:byId('npModel').value});
        dialogSlug = result.slug;
      }
      let intake;
      if (byId('npMode').value === 'reference' && video) {
        submit.textContent = '正在上传与拉片…';
        const params = new URLSearchParams({project:dialogSlug,filename:video.name});
        const result = await readApi('/api/upload-reference?' + params, {method:'POST',body:video});
        intake = result.intake;
      }
      byId('projectDialog').close();
      await openProject(dialogSlug,'script');
      if (intake) toast(intake.status === 'ok' ? '对标片已入库，拉片完成' : '对标片已入库，自动拉片未完成。可在剧本页查看或补充接触表。');
    }
  } catch (err) {
    byId('projectError').textContent = (dialogAction === 'create' && dialogSlug ? '剧目已建档。' : '') + err.message;
    byId('projectError').hidden = false;
  } finally {
    projectSaving = false;
    for (const el of form.elements) el.disabled = false;
    if (byId('projectDialog').open && dialogAction === 'create' && dialogSlug) {
      for (const id of ['npTitle','npPlatform','npModel','npMode']) byId(id).disabled = true;
    }
    submit.textContent = label;
  }
}
function instruction() {
  const m = state.manifest;
  const units = Object.values(m.units || {});
  const clips = [...(state.videos?.clips || []), ...(state.videos?.finals || [])];
  const retakes = clips.filter(c=>['revise','reshoot'].includes(c.review?.status));
  const fixes = units.filter(u=>u.dirty || ['revise','fallback'].includes(u.review_status));
  const readyActs = Object.entries(state.phase4_by_act || {}).filter(([,v])=>v.ready).map(([a])=>a);
  const context = '《' + m.project.title + '》';
  if (retakes.length) return ['跟进视频返工',context + '的放映厅已记录返工。请按以下批注逐镜处理，再交给我亲耳复审。\n' +
    retakes.map(c=>(c.clip_id || c.name) + ' · ' + (c.review.status === 'reshoot' ? '重拍' : '微调') + ' ' + (c.review.note || '')).join('\n')];
  if (!m.project.script_locked) {
    if (state.reference_videos?.length && !state.script_pack?.has_body)
      return ['讨论对标片改编','请为' + context + '拉片，结合对标视频与接触表梳理节奏、转折和可原创改编的方向，给我一份可审阅的剧本。'];
    return ['审阅剧本并锁本', '请和我一起审阅' + context + '的剧本，确认人物、分幕节奏和全片风格，把定稿放到剧本页，等我确认锁本。'];
  }
  if (fixes.length) return ['跟进静帧返工','请跟进' + context + '中待修的静帧和受影响的依赖，保留已定稿版本。\n' +
    fixes.map(u=>u.id + ' · ' + (u.review_note || (u.dirty ? '上游已变更，重新核对' : '按审片意见调整'))).join('\n')];
  if (readyActs.length) return ['为已解锁幕编排动态',context + '的第 ' + readyActs.join('、') + ' 幕已解锁阶段 4。请专家 2 读取过审关键帧和声线锚，按幕编排动态，生成 720p 纯人声与实景音效版本。'];
  if (!units.some(u=>u.layer === 'shot')) {
    const hero = m.units?.['HERO-LOOKDEV'];
    return hero?.review_status === 'approved' && !hero.dirty
      ? ['开始首幕拆镜',context + '已锁本，主视觉定稿。请专家 1 按剧本滚动拆解首幕，登记所需底座和首尾关键帧，并提交门禁检查。']
      : ['准备主视觉定调',context + '已锁本。请专家 1 整理情绪板、洁净底座和主视觉定调图（HERO-LOOKDEV），提交给我挑片。'];
  }
  return ['核对本幕静帧', '请核对' + context + '各幕的静帧、参考血统和门禁记录，告诉我还需挑选哪些版本，以及下一幕何时可以进入动态编导。'];
}
function showInstruction() {
  const [label, text] = instruction();
  byId('agentLabel').textContent = label;
  byId('agentText').textContent = text;
}
function activateTab(name) {
  view = ({story:'create',prompts:'create',review:'create'}[name] || name);
  if (!(view in viewNames)) view = 'create';
  if (name === 'story') creationMode = 'director';
  if (view !== 'create' && view !== 'assets') closeUnitInspector();
  render();
}
function render() {
  const workspace = Boolean(currentSlug && state?.manifest);
  byId('gallery').hidden = workspace;
  byId('workspaceShell').hidden = !workspace;
  document.title = workspace ? state.manifest.project.title + ' · 电影暗房' : '电影暗房 · 项目大厅';
  if (!workspace) {
    for (const media of document.querySelectorAll('#workContent audio, #workContent video')) media.pause();
    renderGallery();
    return;
  }
  byId('homeBtn').disabled = byId('breadcrumbHome').disabled = isOffline();
  byId('exportBundleBtn').hidden = isOffline();
  byId('currentTitle').textContent = state.manifest.project.title;
  byId('projectFormat').textContent = [state.platform?.aspect_ratio, isOffline() ? '离线审片' : ''].filter(Boolean).join(' · ');
  for (const button of document.querySelectorAll('[data-view]')) {
    const selected = button.dataset.view === view;
    button.classList.toggle('active',selected);
    button.setAttribute('aria-current',selected ? 'page' : 'false');
  }
  for (const id of Object.keys(viewNames)) byId(id).hidden = id !== view;
  for (const media of document.querySelectorAll('.work-panel[hidden] video, .work-panel[hidden] audio')) media.pause();
  for (const button of document.querySelectorAll('[data-mode]')) {
    const selected = button.dataset.mode === creationMode;
    button.classList.toggle('active',selected);
    button.setAttribute('aria-pressed',String(selected));
  }
  byId('pipelineCanvas').hidden = creationMode !== 'canvas';
  byId('story').hidden = creationMode !== 'director';
  renderWorkbench(view);
  if (view === 'create' && creationMode === 'canvas') {
    StudioCanvas.render(byId('pipelineCanvas'),state,{
      fileUrl,isOffline:isOffline(),openUnit:openUnitInspector,openScript:()=>activateTab('script'),
      openVideo:clip=>clip ? openVideo(clip) : activateTab('videos'),copyPrompt:copyUnitPrompt,fastReview:openFastReview,
      approve:(id,v)=>submitReview(id,'approved',v),uploadImage,uploadReference:uploadReferenceVideo,
      uploadVideo:(file,group)=>uploadMedia('video',file,{group}), notify:toast
    });
  }
  showInstruction();
  renderProductionDesk();
}
function busyForRefresh() {
  return document.hidden || pointerBusy || dropping || projectSaving || StudioCanvas.busy() ||
    document.querySelector('dialog[open], .card-menu:not([hidden]), #agentText:not([hidden])') ||
    isTypingTarget(document.activeElement) || (view === 'script' && scriptEditMode) ||
    Array.from(document.querySelectorAll('#workContent textarea')).some(el=>el.getClientRects().length && el.value !== el.defaultValue) ||
    Array.from(document.querySelectorAll('video, audio')).some(el=>!el.paused && !el.ended);
}
async function load(slug = currentSlug, background = false) {
  const request = ++loadSerial;
  if (isOffline()) {
    if (!state) {
      state = EMBEDDED_STATE;
      currentSlug = state.manifest.project.slug;
      restoreOfflineDraft();
    }
    render();
    return;
  }
  if (!background) foregroundLoads++;
  try {
    const data = await readApi(slug ? '/api/state?project=' + encodeURIComponent(slug) : '/api/projects');
    if (request !== loadSerial || (background && busyForRefresh())) return;
    currentSlug = slug;
    state = data;
    render();
    if (background) toast('已同步后台更新');
  } finally {
    if (!background) foregroundLoads--;
  }
}
async function openProject(slug, initialView='create') {
  if (currentSlug !== slug) resetWorkbench();
  view = initialView;
  creationMode = 'canvas';
  byId('agentText').hidden = true;
  byId('agentExpand').setAttribute('aria-expanded','false');
  await load(slug);
}
async function returnHome() {
  if (isOffline()) return;
  resetWorkbench();
  await load(null);
}
async function pollRevision() {
  if (isOffline() || polling || foregroundLoads || !state || busyForRefresh()) return;
  polling = true;
  const slug = currentSlug;
  const serial = loadSerial;
  try {
    const result = await readApi('/api/revision' + (slug ? '?project=' + encodeURIComponent(slug) : ''));
    if (serial !== loadSerial || busyForRefresh()) return;
    if (slug && result.project_exists === false) {
      await returnHome();
      toast('此剧目已移除，已返回大厅');
    } else if (result.revision !== state.revision) await load(slug,true);
  } catch {
    // An open project may have been removed from another window.
    if (slug && serial === loadSerial && !busyForRefresh()) {
      try {
        const catalog = await readApi('/api/projects');
        if (serial === loadSerial && !busyForRefresh() && !catalog.projects.some(p=>p.slug === slug)) {
          await returnHome();
          toast('此剧目已移除，已返回大厅');
        }
      } catch { /* Try the next poll when the local server returns. */ }
    }
  } finally { polling = false; }
}
function shellAction(task) { Promise.resolve().then(task).catch(e=>toast(e.message || '操作失败，请重试')); }
function bindShell() {
  byId('productionAct').onchange = () => { productionView = null; renderProductionDesk(); };
  byId('roughAct').onchange = () => { byId('roughResult').replaceChildren(); };
  byId('composeRough').onclick = composeCurrentAct;
  for (const el of document.querySelectorAll('[data-icon]')) el.innerHTML = icon(el.dataset.icon);
  byId('projectSearch').oninput = filterProjects;
  byId('aspectFilter').onchange = filterProjects;
  byId('npMode').onchange = configureReferenceField;
  byId('projectForm').onsubmit = saveProjectForm;
  byId('projectDialog').addEventListener('cancel',e=>{ if (projectSaving) e.preventDefault(); });
  byId('projectDialog').addEventListener('close',()=>{ if (dialogAction==='create' && dialogSlug && !currentSlug && !projectSaving) shellAction(()=>load(null)); });
  byId('homeBtn').onclick = byId('breadcrumbHome').onclick = ()=>shellAction(returnHome);
  byId('exportBundleBtn').onclick = downloadOfflineBundle;
  byId('agentExpand').onclick = () => {
    const p = byId('agentText');
    p.hidden = !p.hidden;
    byId('agentExpand').setAttribute('aria-expanded',String(!p.hidden));
  };
  byId('copyInstruction').onclick = ()=>copyText(byId('agentText').textContent,'协同指令已复制');
  document.addEventListener('click',event=>{
    const button = event.target.closest('button');
    if (!button?.closest('.card-menu') && !button?.matches('.card-more')) closeMenus();
    if (!button) return;
    if (button.dataset.close) byId(button.dataset.close).close();
    if (button.dataset.launch && state) showProjectDialog('create',null,button.dataset.launch);
    if (button.dataset.view) activateTab(button.dataset.view);
    if (button.dataset.mode) { creationMode = button.dataset.mode; render(); }
    if (!button.dataset.cardAction) return;
    const card = button.closest('.project-card');
    const action = button.dataset.cardAction;
    const slug = card.dataset.slug;
    if (action === 'open') shellAction(()=>openProject(slug));
    else if (action === 'menu') {
      const menu = card.querySelector('.card-menu');
      const open = menu.hidden;
      closeMenus(); menu.hidden = !open; button.setAttribute('aria-expanded',String(open));
    } else { closeMenus(); showProjectDialog(action,slug); }
  });
  document.addEventListener('keydown',e=>{if(e.key === 'Escape') closeMenus();});
  window.addEventListener('pointerdown',()=>{pointerBusy=true;},true);
  for (const name of ['pointerup','pointercancel','blur']) window.addEventListener(name,()=>{pointerBusy=false; dropping=false;},true);
  document.addEventListener('dragover',()=>{dropping=true;});
  for (const name of ['drop','dragend']) window.addEventListener(name,()=>{dropping=false;},true);
  document.addEventListener('dragleave',e=>{ if (!e.relatedTarget) dropping=false; });
  shellAction(async () => {
    const project = new URLSearchParams(location.search).get('project');
    if (!isOffline() && project && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(project)) {
      try {
        await openProject(project, location.hash === '#script' ? 'script' : 'create');
        return;
      } catch { toast('这部剧目暂时无法打开，已返回项目大厅'); }
    }
    await load();
  });
  if (!isOffline()) {
    setInterval(pollRevision,2500);
    setInterval(refreshReferenceAnalyses,2500);
    document.addEventListener('visibilitychange', refreshReferenceAnalyses);
  }
}

let selectedAct = null;
let activeShots = [];
let cursor = 0;
let timer = null;
let paused = false;
let speed = 1.0;
let scriptEditMode = false;
let inspectedUnit = null;
let inspectorVersion = null;
let directorUnit = null;
let directorVersion = null;
let returnFocus = null;
let assetToDelete = null;
const workLabels = {
  locked: '固定机位', 'dolly-in': '推镜', 'dolly-out': '拉镜', pan: '摇镜', track: '横移',
  follow: '跟拍', crane: '升降', arc: '环绕', handheld: '手持', 'rack-focus': '移焦',
  establishing: '建立环境', dialogue: '对白', reaction: '反应', insert: '插入', atmosphere: '氛围',
  none: '无', 'j-cut': '声音先入', 'l-cut': '声音延续', start: '首帧', mid: '中间帧', end: '尾帧',
  hero: '定调帧', entity: '实体底座', shot: '分镜', approved: '已定稿', pending: '待审',
  revise: '待微调', fallback: '待换法', reshoot: '待重拍', actors: '角色', spaces: '场景', props: '道具',
};
const workLabel = value => workLabels[value] || value || '—';
function workAct(value) {
  const raw = String(value ?? '').trim();
  const match = /^(?:act|ep|e)?0*(\d+)$/i.exec(raw);
  return match ? match[1].padStart(2, '0') : raw;
}

let cmpUnitId = null;
let cmpSplit = 50;
let cmpDragging = false;
let frUnits = [];
let frIdx = 0;
let frSelectedVer = null;

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[c]));
const isOffline = () => EMBEDDED_STATE !== null;
const fileUrl = p => {
  if (EMBEDDED_ASSETS && Object.prototype.hasOwnProperty.call(EMBEDDED_ASSETS, p)) return EMBEDDED_ASSETS[p];
  if (!isOffline() && currentSlug) return projectAssetUrl(currentSlug, p, state?.revision);
  const encoded = p.split('/').map(encodeURIComponent).join('/');
  if (isOffline()) return OFFLINE_ASSET_PREFIX + encoded;
  return '/files/' + encoded;
};
const hasPlayableVideo = p => {
  if (!isOffline()) return true;
  if (!EMBEDDED_ASSETS) return true;
  return Object.prototype.hasOwnProperty.call(EMBEDDED_ASSETS, p);
};

function clipPosterFile(clip) {
  if (clip?.poster_file) return clip.poster_file;
  const units = Object.values(state?.manifest?.units || {});
  const name = String(clip?.name || '');
  const groupAct = String(clip?.group || '').replace(/^(?:e|ep|act)/i, '').replace(/^0+/, '');
  const pickFile = u => {
    const approved = u?.approved_version;
    if (approved) {
      const rec = (u.versions || []).find(v => v.version === approved);
      if (rec?.file) return rec.file;
    }
    return latestFile(u);
  };
  const candidates = units.filter(u => {
    const uid = String(u.id || '');
    const sid = String(u.shot_id || '');
    const uAct = String(u.act || '').replace(/^0+/, '');
    if (uid === name || sid === name) return true;
    if (uid === name + '-START' || uid.endsWith('-' + name + '-START')) {
      return !groupAct || !uAct || uAct === groupAct;
    }
    if (sid.endsWith('-' + name) || uid.endsWith('-' + name)) {
      return !groupAct || !uAct || uAct === groupAct;
    }
    return false;
  });
  candidates.sort((a, b) => {
    const sa = String(a.keyframe_slot || 'start') === 'start' ? 0 : 1;
    const sb = String(b.keyframe_slot || 'start') === 'start' ? 0 : 1;
    return sa - sb;
  });
  for (const u of candidates) {
    const f = pickFile(u);
    if (f) return f;
  }
  return null;
}


function draftStorageKey() {
  return currentSlug ? 'nb_ai_vedio_draft_' + currentSlug : '';
}

function saveOfflineDraft() {
  if (!isOffline() || !state?.manifest) return;
  try {
    const key = draftStorageKey();
    if (!key) return;
    const unitReviews = {};
    Object.entries(state.manifest.units || {}).forEach(([uid, u]) => {
      unitReviews[uid] = {
        review_status: u.review_status,
        approved_version: u.approved_version,
        review_note: u.review_note,
        fallback_route: u.fallback_route,
        dirty: u.dirty,
      };
    });
    localStorage.setItem(key, JSON.stringify({
      script_locked: state.manifest.project?.script_locked,
      script_content: state.script_pack?.content,
      unitReviews,
      video_reviews: state.manifest.video_reviews || {},
    }));
  } catch (_err) {
    // Sandboxed iframes may disallow localStorage; in-memory state still works cleanly.
  }
}

function restoreOfflineDraft() {
  if (!isOffline() || !state?.manifest) return;
  try {
    const key = draftStorageKey();
    if (!key) return;
    const raw = localStorage.getItem(key);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (typeof saved.script_locked === 'boolean') state.manifest.project.script_locked = saved.script_locked;
    if (typeof saved.script_content === 'string' && state.script_pack) {
      state.script_pack.content = saved.script_content;
      state.script_pack.has_body = Boolean(saved.script_content.trim());
    }
    if (saved.unitReviews) {
      Object.entries(saved.unitReviews).forEach(([uid, rec]) => {
        const u = state.manifest.units?.[uid];
        if (u) Object.assign(u, rec);
      });
    }
    if (saved.video_reviews) {
      state.manifest.video_reviews = saved.video_reviews;
      const v = state.videos || {};
      [...(v.finals || []), ...(v.clips || [])].forEach(item => {
        const cid = item.clip_id || item.name;
        if (saved.video_reviews[cid]) item.review = saved.video_reviews[cid];
      });
    }
    recomputePhase4Local();
  } catch (_err) {
    // Ignore storage access or parse errors safely.
  }
}

function isTypingTarget(el) {
  if (!el) return false;
  const tag = (el.tagName || '').toUpperCase();
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
}

function formatBytes(n) {
  const v = Number(n || 0);
  if (!v) return '';
  if (v < 1024 * 1024) return (v / 1024).toFixed(0) + ' KB';
  return (v / (1024 * 1024)).toFixed(1) + ' MB';
}

function syncSafeButtons() {
  const on = document.body.classList.contains('show-safe');
  document.querySelectorAll('.safe-toggle-btn').forEach(btn => {
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-pressed', String(on));
  });
}

function toggleSafeZone() {
  document.body.classList.toggle('show-safe');
  syncSafeButtons();
}

function downloadOfflineBundle() {
  if (isOffline()) return toast('当前已是离线审片包');
  if (!currentSlug) return toast('请先选择一部剧目');
  toast('正在打包完整离线审片包（含剧本、分镜图与视频）…');
  window.location.href = '/api/export-bundle?project=' + encodeURIComponent(currentSlug);
}


function renderMdInline(raw) {
  let s = esc(raw);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
  return s;
}

function isTableSep(line) {
  const t = line.trim();
  if (!t.includes('|') || !t.includes('-')) return false;
  return /^[|:\-\s]+$/.test(t);
}

function splitTableRow(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  return t.split('|').map(c => c.trim());
}

function renderMarkdown(md) {
  const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) { i++; continue; }
    if (trimmed === '---' || trimmed === '***') {
      out.push('<hr>');
      i++;
      continue;
    }
    if (trimmed.startsWith('### ')) {
      out.push('<h3>' + renderMdInline(trimmed.slice(4)) + '</h3>');
      i++;
      continue;
    }
    if (trimmed.startsWith('## ')) {
      out.push('<h2>' + renderMdInline(trimmed.slice(3)) + '</h2>');
      i++;
      continue;
    }
    if (trimmed.startsWith('# ')) {
      out.push('<h1>' + renderMdInline(trimmed.slice(2)) + '</h1>');
      i++;
      continue;
    }
    if (trimmed.startsWith('> ')) {
      const q = [];
      while (i < lines.length && lines[i].trim().startsWith('> ')) {
        q.push(renderMdInline(lines[i].trim().slice(2)));
        i++;
      }
      out.push('<blockquote>' + q.join('<br>') + '</blockquote>');
      continue;
    }
    if (trimmed.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const heads = splitTableRow(lines[i]);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().includes('|')) {
        bodyRows.push(splitTableRow(lines[i]));
        i++;
      }
      const ths = heads.map(h => '<th>' + renderMdInline(h) + '</th>').join('');
      const trs = bodyRows.map(r => '<tr>' + r.map(c => '<td>' + renderMdInline(c) + '</td>').join('') + '</tr>').join('');
      out.push('<div class="md-table-wrap"><table><thead><tr>' + ths + '</tr></thead><tbody>' + trs + '</tbody></table></div>');
      continue;
    }
    if (/^[-*]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        let itemText = lines[i].trim().replace(/^[-*]\s+/, '');
        itemText = itemText.replace(/^\[ \]\s*/, '').replace(/^\[[xX]\]\s*/, '');
        items.push('<li>' + renderMdInline(itemText) + '</li>');
        i++;
      }
      out.push('<ul>' + items.join('') + '</ul>');
      continue;
    }
    const para = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (!cur || cur === '---' || cur.startsWith('#') || cur.startsWith('> ') || /^[-*]\s+/.test(cur)) break;
      if (cur.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) break;
      para.push(renderMdInline(cur));
      i++;
    }
    if (para.length) out.push('<p>' + para.join('<br>') + '</p>');
    else i++;
  }
  return out.join('');
}

function toast(msg) {
  const el = document.querySelector('#toast');
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(el._t);
  el._t = setTimeout(() => el.style.display = 'none', 2600);
}

function safeMarginStyle() {
  const m = state?.platform?.safe_zone_margins_pct || { top: 13, right: 16, bottom: 28, left: 5 };
  return `top:${m.top}%;right:${m.right}%;bottom:${m.bottom}%;left:${m.left}%;`;
}

function safeLabelText() {
  const m = state?.platform?.safe_zone_margins_pct || { top: 13, right: 16, bottom: 28, left: 5 };
  return `安全区 T${m.top}% R${m.right}% B${m.bottom}% L${m.left}%`;
}

function latestFile(u) {
  if (!u || !u.versions || !u.versions.length) return null;
  const approved = u.versions.find(v => v.version === u.approved_version);
  return (approved || u.versions[u.versions.length - 1]).file || null;
}

async function copyText(text, label = '已复制') {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    toast(label);
  } catch (err) {
    toast('复制失败，请手动选中复制');
  }
}


function statusPillClass(st) {
  if (st === 'approved' || st === 'PASS') return 'ok';
  if (st === 'revise' || st === 'fallback' || st === 'WARN') return 'warn';
  if (st === 'FAIL' || st === 'reshoot') return 'bad';
  return '';
}


function renderRefStrip(u) {
  const units = state.manifest.units || {};
  const refs = u.refs || [];
  const aux = u.aux_inputs || [];
  if (!refs.length && !aux.length) return '';
  let html = '<div class="ref-strip">';
  refs.forEach((refId, idx) => {
    const target = units[refId];
    const img = latestFile(target);
    const fname = img ? img.split('/').pop() : '待出图';
    html += `<div class="ref-chip">${img ? `<img src="${fileUrl(img)}" alt="${esc(refId)}" data-zoom-src="${esc(fileUrl(img))}" data-zoom-caption="图${idx+1} · ${esc(refId)}" onclick="openZoomEl(this)">` : ''}<div><b>图${idx + 1} · ${esc(refId)}</b><div class="muted">${esc(fname)}</div></div></div>`;
  });
  aux.forEach((rel, idx) => {
    html += `<div class="ref-chip" style="border-color:#8a6220"><img src="${fileUrl(rel)}" alt="markup" data-zoom-src="${esc(fileUrl(rel))}" data-zoom-caption="涂鸦${idx+1} · ${esc(u.id)}" onclick="openZoomEl(this)"><div><b>涂鸦${idx + 1}</b><div class="muted">${esc(rel.split('/').pop())}</div></div></div>`;
  });
  html += '</div>';
  return html;
}


function applyCompareSplit(pct) {
  cmpSplit = Math.max(0, Math.min(100, Number(pct)));
  const leftImg = document.querySelector('#cmpImgLeft');
  const div = document.querySelector('#cmpDivider');
  const hdl = document.querySelector('#cmpHandle');
  const rng = document.querySelector('#cmpRange');
  if (leftImg) leftImg.style.clipPath = `inset(0 ${100 - cmpSplit}% 0 0)`;
  if (div) div.style.left = `${cmpSplit}%`;
  if (hdl) hdl.style.left = `${cmpSplit}%`;
  if (rng && Number(rng.value) !== Math.round(cmpSplit)) rng.value = String(Math.round(cmpSplit));
}

function renderComparePair() {
  const u = state?.manifest?.units?.[cmpUnitId];
  if (!u || !(u.versions || []).length) return;
  const lv = document.querySelector('#cmpLeftSel').value;
  const rv = document.querySelector('#cmpRightSel').value;
  const leftObj = u.versions.find(v => v.version === lv) || u.versions[0];
  const rightObj = u.versions.find(v => v.version === rv) || u.versions[u.versions.length - 1];
  document.querySelector('#cmpImgLeft').src = fileUrl(leftObj.file);
  document.querySelector('#cmpImgRight').src = fileUrl(rightObj.file);
  document.querySelector('#cmpBadgeLeft').textContent = `左 · ${leftObj.version}`;
  document.querySelector('#cmpBadgeRight').textContent = `右 · ${rightObj.version}`;
  document.querySelector('#cmpLeftCap').textContent = leftObj.version;
  document.querySelector('#cmpRightCap').textContent = rightObj.version;
  document.querySelector('#cmpApproveLeft').textContent = `锁定左侧 (${leftObj.version})`;
  document.querySelector('#cmpApproveRight').textContent = `锁定右侧 (${rightObj.version})`;
  document.querySelector('#cmpSafeInner').style.cssText = safeMarginStyle();
  applyCompareSplit(cmpSplit);
}

function openCompareModal(unitId) {
  const u = state?.manifest?.units?.[unitId];
  if (!u || (u.versions || []).length < 2) return toast('至少需要 2 个版本才能使用滑块对比');
  cmpUnitId = unitId;
  cmpSplit = 50;
  const vers = u.versions;
  const defaultRight = vers[vers.length - 1].version;
  const defaultLeft = (u.approved_version && u.approved_version !== defaultRight)
    ? u.approved_version
    : vers[vers.length - 2].version;
  const opts = vers.map(v => `<option value="${esc(v.version)}">${esc(v.version)} (${esc(v.model || '')})</option>`).join('');
  const lSel = document.querySelector('#cmpLeftSel');
  const rSel = document.querySelector('#cmpRightSel');
  lSel.innerHTML = opts;
  rSel.innerHTML = opts;
  lSel.value = defaultLeft;
  rSel.value = defaultRight;
  document.querySelector('#compareTitle').textContent = `多版本滑块对比 · ${u.id} · ${u.title || ''}`;
  document.querySelector('#cmpApproveLeft').style.display = 'inline-block';
  document.querySelector('#cmpApproveRight').style.display = 'inline-block';
  renderComparePair();
  document.querySelector('#compareModal').showModal();
  syncSafeButtons();
}

function renderFastReviewCurrent() {
  if (!frUnits.length) return;
  frIdx = (frIdx + frUnits.length) % frUnits.length;
  const id = frUnits[frIdx];
  const u = state?.manifest?.units?.[id];
  if (!u) return;
  const vers = u.versions || [];
  if (!frSelectedVer || !vers.some(v => v.version === frSelectedVer)) {
    const preferred = vers.find(v => v.version === u.approved_version) || vers[vers.length - 1];
    frSelectedVer = preferred ? preferred.version : null;
  }
  const curVerObj = vers.find(v => v.version === frSelectedVer) || null;
  document.querySelector('#frTitle').textContent = `[${frIdx + 1}/${frUnits.length}] ${u.id} · ${u.title || ''}`;
  const pill = document.querySelector('#frStatusPill');
  pill.className = 'pill ' + statusPillClass(u.review_status);
  pill.textContent = workLabel(u.review_status) + (u.approved_version ? ' · ' + u.approved_version : '');

  const img = document.querySelector('#frImage');
  const emp = document.querySelector('#frEmpty');
  if (curVerObj) {
    img.src = fileUrl(curVerObj.file);
    img.style.display = 'block';
    emp.style.display = 'none';
  } else {
    img.style.display = 'none';
    emp.style.display = 'block';
  }
  document.querySelector('#frSafeInner').style.cssText = safeMarginStyle();
  document.querySelector('#frCompareBtn').style.display = vers.length >= 2 ? 'inline-block' : 'none';
  document.querySelector('#frScribbleBtn').style.display = 'inline-block';
  document.querySelector('#frVerStrip').innerHTML = vers.length
    ? `<span class="muted">版本切换：</span>` + vers.map(v => {
        const active = v.version === frSelectedVer ? 'active' : '';
        const mark = u.approved_version === v.version && u.review_status === 'approved' ? ' · 定稿' : '';
        return `<button type="button" class="${active}" onclick="selectFastReviewVer('${esc(v.version)}')">${esc(v.version)}${mark}</button>`;
      }).join('')
    : '<span class="muted">暂无候选版本</span>';

  document.querySelector('#frLiveControls').style.display = 'flex';
  const offNote = document.querySelector('#frOfflineNote');
  offNote.style.display = 'none';
  document.querySelector('#frNote').value = u.review_note || '';
  document.querySelector('#frFallback').value = u.fallback_route || 'scribble';
  const appBtn = document.querySelector('#frApproveBtn');
  appBtn.disabled = !curVerObj;
  appBtn.textContent = curVerObj ? `锁定 ${curVerObj.version} (A)` : '暂无版本可锁';
  syncSafeButtons();
}

function selectFastReviewVer(ver) {
  frSelectedVer = ver;
  renderFastReviewCurrent();
}

function openFastReview(startUnitId) {
  let list = Object.values(state?.manifest?.units || {});
  if (view === 'ledger') list = filteredLedgerUnits(list);
  else if (view === 'create' && creationMode === 'director' && activeShots.some(s => s.id === startUnitId)) list = activeShots;
  if (!list.length) return toast('当前筛选下没有可审镜头');
  frUnits = list.map(u => u.id);
  const pos = startUnitId ? frUnits.indexOf(startUnitId) : 0;
  frIdx = pos >= 0 ? pos : 0;
  frSelectedVer = null;
  renderFastReviewCurrent();
  document.querySelector('#fastReviewModal').showModal();
}

async function fastReviewAction(status) {
  if (!frUnits.length) return;
  const id = frUnits[frIdx];
  const note = document.querySelector('#frNote')?.value || '';
  const fallbackRoute = status === 'fallback' ? (document.querySelector('#frFallback')?.value || 'scribble') : null;
  const version = status === 'approved' ? frSelectedVer : null;
  if (status === 'approved' && !version) return toast('该镜头尚无候选图版本');
  if (!await saveUnitReview(id, status, version, note, fallbackRoute)) return;
  if (status === 'approved' && frIdx + 1 < frUnits.length) {
    frIdx += 1;
    frSelectedVer = null;
  }
  renderFastReviewCurrent();
}


function filteredLedgerUnits(units) {
  const scope = document.getElementById('ledgerScope').value;
  const status = document.getElementById('ledgerStatus').value;
  return units.filter(u => {
    if (scope.startsWith('act:') && (u.layer !== 'shot' || workAct(u.act || '01') !== scope.slice(4))) return false;
    if (['hero','entity'].includes(scope) && u.layer !== scope) return false;
    if (status === 'todo') return u.review_status !== 'approved' || u.dirty;
    if (status === 'rework') return ['revise','fallback'].includes(u.review_status);
    if (status === 'dirty') return u.dirty;
    return status === 'all' || u.review_status === status;
  });
}

async function checkJimengConnection(button) {
  if (isOffline() || button.disabled) return;
  const output = byId('jimengStatus');
  button.disabled = true;
  output.textContent = '正在检查本机即梦 CLI…';
  try {
    const response = await fetch('/api/jimeng-status', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'
    });
    if (!response.ok) throw new Error();
    const result = await response.json();
    const labels = {
      logged_in:'已授权', not_logged_in:'等待授权，可请 Agent 打开即梦授权页',
      missing:'未检测到即梦 CLI，可请 Agent 安装', unknown:'暂时无法确认授权，请稍后重试'
    };
    output.textContent = [result.version && ('即梦 ' + result.version), labels[result.status] || labels.unknown]
      .filter(Boolean).join(' · ');
  } catch {
    output.textContent = '检查失败，请确认已连接本机暗房后重试。';
  } finally {
    button.disabled = false;
  }
}

function renderLedger() {
  const m = state.manifest;
  const units = Object.values(m.units || {});
  document.querySelector('#gateBox').innerHTML = `
    <h3 class="${state.phase4_ready ? 'ok' : 'bad'}">阶段 4 动态编导解锁闸门：${state.phase4_ready ? '已解锁 ' : '未解锁 '}</h3>
    <div class="muted">${state.phase4_blockers.length ? '阻塞项：' + esc(state.phase4_blockers.join(' / ')) : '定调帧及全部镜头关键帧已过审落盘。'}</div>
    <div class="pills">${Object.entries(state.phase4_by_act || {}).map(([act,gate]) => `<span class="pill ${gate.ready ? 'ok' : 'warn'}" title="${esc((gate.blockers || []).join(' / '))}">第 ${esc(act)} 幕 · ${gate.ready ? '已解锁' : '待核对'}</span>`).join('')}</div>
  `;

  const lint = m.last_lint;
  if (lint) {
    const rows = (lint.findings || []).map(f => `<div><span class="pill ${f.level === 'P0' ? 'bad' : 'warn'}">${esc(f.level)} · ${esc(f.rule_id)}</span> <b>${esc(f.unit_id || 'GLOBAL')}</b>：${esc(f.message)}</div>`).join('');
    document.querySelector('#lintBox').innerHTML = `<h3>最近机械门禁结果（模式: ${esc(lint.mode || 'ready')}）· <span class="${lint.status === 'PASS' ? 'ok' : 'bad'}">${esc(lint.status)}</span> (P0=${lint.p0} / P1=${lint.p1})</h3>${rows || '<div class="ok">零告警通过</div>'}`;
  } else {
    document.querySelector('#lintBox').innerHTML = '<h3>机械门禁状态</h3><div class="muted">尚未在看板运行过门禁，点击上方按钮即可实时检测。</div>';
  }

  const ent = m.entities || {};
  const entHtml = ['actors', 'spaces', 'props'].map(group => {
    const items = Object.entries(ent[group] || {});
    if (!items.length) return `<div class="muted">${workLabel(group)}暂无登记</div>`;
    return `<div><b>${workLabel(group)}</b> · ` + items.map(([id, obj]) => {
      const detail = group === 'actors'
        ? [obj.voice_profile?.tone_notes, obj.voice_profile?.ref_audio_path ? `干声:${obj.voice_profile.ref_audio_path}` : ''].filter(Boolean).join(' · ')
        : group === 'props' ? JSON.stringify(obj.states || {}) : (obj.angle_plates || []).join(',');
      return `<span class="pill">${esc(id)} · ${esc(obj.name || '')} ${detail ? '(' + esc(detail) + ')' : ''}</span>`;
    }).join(' ') + '</div>';
  }).join('');
  document.querySelector('#entitiesBox').innerHTML = `<h3>实体资产档案（Actors / Spaces / Props）</h3>${entHtml}`;

  const scope = document.getElementById('ledgerScope');
  const previous = scope.value;
  const acts = [...new Set(units.filter(u => u.layer === 'shot').map(u => workAct(u.act || '01')))].sort();
  scope.replaceChildren(new Option('全部单元','all'), new Option('定调帧','hero'), new Option('实体底座','entity'),
    ...acts.map(a => new Option('第 ' + a + ' 幕', 'act:' + a)));
  if ([...scope.options].some(o => o.value === previous)) scope.value = previous;
  const filtered = filteredLedgerUnits(units);
  const fastButton = document.getElementById('ledgerFastReview');
  fastButton.disabled = !filtered.length;
  fastButton.textContent = `逐镜快审（${filtered.length}）`;
  document.querySelector('#ledgerGrid').innerHTML = filtered.map(u => `
    <article class="card ${u.dirty ? 'dirty' : ''}">
      <h3><button data-unit="${esc(u.id)}" onclick="openUnitInspector(this.dataset.unit)" title="打开属性检查器">${esc(u.title || u.id)}</button><span class="pill ${statusPillClass(u.review_status)}">${esc(workLabel(u.review_status))}</span></h3>
      <div class="pills">
        ${u.title && u.title !== u.id ? `<span class="pill">${esc(u.id)}</span>` : ''}
        <span class="pill">${esc(workLabel(u.layer))}</span>
        <span class="pill ${statusPillClass(u.lint_status)}">lint:${esc(u.lint_status)}</span>
        <span class="pill">版本数:${(u.versions || []).length}</span>
        ${u.approved_version ? `<span class="pill ok">定稿:${esc(u.approved_version)}</span>` : ''}
        ${u.dirty ? `<span class="pill warn">dirty</span>` : ''}
      </div>
      ${(u.depends_on || []).length ? `<div class="muted">依赖：${esc(u.depends_on.join(', '))}</div>` : ''}
      ${u.review_note ? `<div class="muted">批注：${esc(u.review_note)}</div>` : ''}
    </article>
  `).join('') || '<p class="muted">当前条件下没有镜头。</p>';
}

const pendingAnalysisStarts = new Map();
const analysisLabels = {
  loading: '正在读取拆解状态…',
  idle: '暗房会使用已绑定聊天的同款模型在后台拆解，报告保存在这里。',
  queued: '已加入后台队列，可以继续在暗房工作。',
  running: '正在后台拆解，完成后报告会显示在这里。',
  done: '拆解报告已保存',
  failed: '拆解未完成，可以重试。',
  unavailable: '后台拆解暂时不可用，请检查本机 Codex 连接。',
  disconnected: '暂时无法确认拆解状态。'
};

function referenceAnalysisPanel(file) {
  return `<div class="reference-analysis" data-project="${esc(currentSlug)}" data-file="${esc(file)}" data-status="loading">
    <button type="button" class="btn-accent" data-analysis-button disabled onclick="handleAnalysisButton(this)">开始拆解</button>
    <p class="analysis-status" role="status">${analysisLabels.loading}</p>
    <div class="analysis-report md-doc" hidden></div>
    <div data-adapt hidden>
      <label>改编方向 <select data-directions onchange="labelReferenceAction(this)"></select></label>
      <button type="button" onclick="useReferenceForScript(this)">填写改编方向</button>
    </div>
  </div>`;
}

function showAnalysisStatus(panel, status, message, report = '', model = '') {
  panel.dataset.status = status;
  const button = panel.querySelector('[data-analysis-button]');
  const allowStart = status === 'idle' || status === 'failed';
  const allowCheck = status === 'disconnected' || status === 'unavailable';
  button.disabled = !allowStart && !allowCheck;
  button.hidden = status === 'done';
  button.textContent = status === 'failed' ? '重试拆解' : allowCheck ? '重新检查连接' : '开始拆解';
  const description = panel.querySelector('.analysis-status');
  let text = analysisLabels[status];
  if (status === 'idle' && typeof model === 'string' && model) {
    text = `暗房会使用已绑定聊天选用的 ${model} 在后台拆解，报告保存在这里。`;
  }
  if (message && status !== 'idle') text = message;
  if (text !== description.textContent) description.textContent = text;
  description.hidden = !description.textContent;
  const body = panel.querySelector('.analysis-report');
  body.hidden = !report;
  body.innerHTML = report ? renderMarkdown(report) : '';
  const adapt = panel.querySelector('[data-adapt]');
  adapt.hidden = !report || state?.manifest?.project?.script_locked || scriptEditMode;
  if (!adapt.hidden) {
    const choices = adapt.querySelector('select');
    choices.replaceChildren(new Option('在剧本区填写方向', ''));
    const lines = report.split('\n');
    const start = lines.findIndex(line => /^(?:#{1,6}\s*|\*\*)(?:.{0,30})(?:改编方向|原创改编|改编建议)/.test(line.trim()));
    if (start !== -1) {
      for (let i = start + 1; i < lines.length; i++) {
        const line = lines[i].trim();
        if (/^#{1,2}\s/.test(line)) break;
        if (!/^(?:[-*]\s|\d+[.、)]\s*|#{3,}\s)/.test(line)) continue;
        const choice = line.replace(/^(?:[-*]\s+|\d+[.、)]\s*|#{3,}\s+)/,'').replace(/\*\*/g,'').trim();
        if (choice) choices.add(new Option(choice.slice(0, 90), choice.slice(0, 2800)));
      }
    }
    if (choices.length > 1) choices.selectedIndex = 1;
    labelReferenceAction(choices);
  }
}

async function requestReferenceAnalysis(project, file, start) {
  const query = new URLSearchParams({project, file});
  const url = '/api/reference-analysis' + (start ? '' : '?' + query);
  const options = start
    ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({project, file})}
    : {cache:'no-store'};
  const response = await fetch(url, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.message || data?.error;
    const fallback = response.status === 404 ? '未找到拆解服务或原片，请确认打开的是最新本地暗房。' : '暗房暂时无法读取拆解状态。';
    throw new Error(typeof detail === 'string' && /[\u3400-\u9fff]/.test(detail) ? detail : fallback);
  }
  if (!['idle','queued','running','done','failed','unavailable'].includes(data?.status) ||
      (data.status === 'done' && (typeof data.report !== 'string' || !data.report.trim()))) {
    throw new Error('拆解服务返回的状态不完整，请重新检查连接。');
  }
  return data;
}

async function updateReferenceAnalysis(panel, start = false) {
  const {project, file} = panel.dataset;
  if (!panel.isConnected || project !== currentSlug || view !== 'script' || document.hidden || panel.dataset.busy) return;
  const key = JSON.stringify([project, file]);
  panel.dataset.busy = 'true';
  const button = panel.querySelector('[data-analysis-button]');
  button.disabled = true;
  try {
    if (start && !pendingAnalysisStarts.has(key)) {
      showAnalysisStatus(panel, 'loading', '正在提交拆解任务…');
      // A room refresh can replace the button before the POST returns.
      pendingAnalysisStarts.set(key, requestReferenceAnalysis(project, file, true)
        .finally(() => pendingAnalysisStarts.delete(key)));
    }
    const data = await (pendingAnalysisStarts.get(key) || requestReferenceAnalysis(project, file, false));
    if (panel.isConnected && project === currentSlug) {
      showAnalysisStatus(panel, data.status, data.message, data.status === 'done' ? data.report : '', data.model);
    }
  } catch (error) {
    if (panel.isConnected && project === currentSlug) {
      const detail = error instanceof TypeError ? '暂时连不上本地暗房，请检查连接后再试。' : error.message;
      showAnalysisStatus(panel, 'disconnected', detail);
    }
  } finally {
    delete panel.dataset.busy;
  }
}

function handleAnalysisButton(button) {
  const panel = button.closest('.reference-analysis');
  updateReferenceAnalysis(panel, ['idle','failed'].includes(panel.dataset.status));
}

function refreshReferenceAnalyses() {
  if (document.hidden || view !== 'script' || !currentSlug || isOffline()) return;
  for (const panel of document.querySelectorAll('.reference-analysis')) {
    if (['loading','queued','running'].includes(panel.dataset.status)) updateReferenceAnalysis(panel);
  }
  const editor = byId('scriptGeneration');
  if (editor && ['loading','running'].includes(editor.dataset.status)) updateScriptGeneration(editor);
}

function scriptGenerationPanel(hasBody) {
  return `<div id="scriptGeneration" class="card" data-status="loading" data-project="${esc(currentSlug)}">
    <h3>${hasBody ? '剧本改稿' : '起草剧本'}</h3>
    <p data-source hidden><span></span> <button type="button" onclick="clearScriptReference()">移除参考</button></p>
    <label for="scriptBrief">${hasBody ? '修改意见' : '故事点子或改编方向'}</label>
    <textarea id="scriptBrief" maxlength="3000" placeholder="${hasBody ? '例如：让妈妈用一个动作回应，删去解释性的台词。' : '例如：全家福拍了三遍，过生日的人每次都站在镜头外。'}"></textarea>
    <button class="btn-accent" type="button" data-generate disabled onclick="runScriptGeneration(this)">${hasBody ? '生成修改稿' : '生成剧本'}</button>
    <p role="status" class="muted" data-script-status></p>
    <section data-candidate hidden><h3>候选剧本</h3><div class="md-doc" data-content></div>
      <button type="button" data-accept class="btn-ok" onclick="runScriptGeneration(this,'accept')">采用这版剧本</button>
    </section></div>`;
}

function labelReferenceAction(select) {
  select.closest('[data-adapt]').querySelector('button').textContent = select.value ? '按这个方向起草剧本' : '填写改编方向';
}

function useReferenceForScript(button) {
  const panel = button.closest('.reference-analysis');
  const editor = byId('scriptGeneration');
  if (!editor) return;
  editor.dataset.reference = panel.dataset.file;
  const source = editor.querySelector('[data-source]');
  source.hidden = false;
  source.querySelector('span').textContent = '参考拆解 · ' + panel.dataset.file.split('/').pop();
  const direction = panel.querySelector('[data-directions]').value;
  if (direction) byId('scriptBrief').value = direction;
  editor.scrollIntoView({block:'center'});
  if (direction) {
    runScriptGeneration(editor.querySelector('[data-generate]'));
  } else {
    byId('scriptBrief').focus({preventScroll:true});
  }
}

function clearScriptReference() {
  const editor = byId('scriptGeneration');
  delete editor.dataset.reference;
  editor.querySelector('[data-source]').hidden = true;
}

function showScriptGeneration(editor, data) {
  editor.dataset.status = data.status;
  editor.dataset.job = data.job_id || '';
  editor.dataset.candidate = data.content && !data.outdated ? data.job_id : '';
  editor.querySelector('[data-script-status]').textContent = data.outdated
    ? '原剧本已变动。可对照候选稿手动合并，或基于新剧本重新生成。' : data.message || '';
  editor.querySelector('[data-generate]').disabled = data.status === 'running';
  const candidate = editor.querySelector('[data-candidate]');
  candidate.hidden = !data.content;
  if (data.content) {
    candidate.querySelector('[data-content]').innerHTML = renderMarkdown(data.content);
    candidate.querySelector('[data-accept]').disabled = Boolean(data.outdated) || data.status !== 'ready';
    editor.querySelector('[data-generate]').textContent = data.outdated ? '按当前剧本重新生成' : '按意见修改候选稿';
  }
}

async function updateScriptGeneration(editor, payload) {
  if (editor.dataset.busy) return;
  const project = editor.dataset.project;
  editor.dataset.busy = 'true';
  editor.querySelector('[data-generate]').disabled = true;
  editor.querySelector('[data-accept]').disabled = true;
  try {
    const data = payload
      ? await readApi('/api/script-generation', {method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({project, ...payload})})
      : await readApi('/api/script-generation?' + new URLSearchParams({project}), {cache:'no-store'});
    if (!editor.isConnected || currentSlug !== project) return;
    showScriptGeneration(editor, data);
    if (payload?.action === 'accept') { await load(project); toast('已采用剧本，请审阅后锁本'); }
  } catch (error) {
    if (!editor.isConnected) return;
    editor.querySelector('[data-script-status]').textContent = error.message;
    editor.querySelector('[data-generate]').disabled = false;
    editor.querySelector('[data-accept]').disabled = !editor.dataset.candidate;
    if (editor.dataset.status === 'loading') editor.dataset.status = 'failed';
  } finally {
    delete editor.dataset.busy;
  }
}

function runScriptGeneration(button, action = 'generate') {
  const editor = button.closest('#scriptGeneration');
  if (action === 'accept') return updateScriptGeneration(editor, {action, job_id:editor.dataset.job});
  const brief = byId('scriptBrief');
  if (!brief.value.trim()) { brief.focus(); toast('请先填写创作方向或修改意见'); return; }
  const payload = {action, direction:brief.value.trim(), reference:editor.dataset.reference || ''};
  if (editor.dataset.candidate) payload.candidate_id = editor.dataset.candidate;
  return updateScriptGeneration(editor, payload);
}

function renderScriptRoom() {
  const m = state.manifest;
  const sp = state.script_pack || { exists: false, content: '', has_body: false };
  const locked = Boolean(m.project.script_locked);
  const refVids = state.reference_videos || [];
  const sheets = state.contact_sheets || [];
  const mb = state.moodboard || [];

  const tb = [
    `<span class="pill ${locked ? 'ok' : 'warn'}">${locked ? '已锁本' + (m.project.script_locked_at ? ' · ' + esc(m.project.script_locked_at.slice(0, 16).replace('T', ' ')) : '') : '待审阅锁本'}</span>`,
    !locked && sp.has_body ? `<button class="btn-ok" id="lockScriptBtn" onclick="lockProjectScript()">确认并锁本（进入阶段 0 出图）</button>` : '',
    `<button onclick="toggleScriptEdit()">${scriptEditMode ? '返回排版阅读' : '编辑剧本'}</button>`,
    scriptEditMode ? `<button class="btn-accent" onclick="saveProjectScript()"> 保存剧本修改</button>` : '',
    `<button onclick="copyText(state.script_pack?.content || '', '已复制完整剧本原文')">复制剧本原文</button>`,
  ].filter(Boolean).join('');
  document.querySelector('#scriptToolbar').innerHTML = tb;


  const mainCard = scriptEditMode
    ? `<div class="card">
        <h3><span>编辑剧本包 · 01_script_pack.md</span><span class="muted">保存后直接生效</span></h3>
        <textarea id="scriptEditorBox" class="script-editor">${esc(sp.content || '')}</textarea>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button onclick="toggleScriptEdit()">取消</button>
          <button class="btn-accent" onclick="saveProjectScript()"> 保存修改</button>
        </div>
      </div>`
    : `<div class="card">
        ${sp.has_body
          ? `<div class="md-doc">${renderMarkdown(sp.content)}</div>`
          : `<div class="muted" style="padding:24px 0;text-align:center">尚无剧本。可以手动编辑，也可以根据点子或原片拆解起草。</div>`}
      </div>`;

  const sideCards = [];
  if (refVids.length || !isOffline()) {
    const refList = refVids.map(v => `<div class="reference-item">
        ${hasPlayableVideo(v.file) ? `<video controls playsinline preload="metadata" style="width:100%;max-height:240px;background:#000;border-radius:7px" src="${fileUrl(v.file)}"></video>` : `<div class="muted" style="padding:8px 10px;background:#141418;border:1px solid var(--line);border-radius:7px">原片已建档（查看下方拉片接触表对照逐镜画面）</div>`}
        <div class="muted" style="margin-top:4px">${esc(v.name)} ${v.size_bytes ? '· ' + formatBytes(v.size_bytes) : ''} ${deleteButton(v.file)}</div>
        ${isOffline() ? '' : referenceAnalysisPanel(v.file)}
      </div>`).join('');
    const refUpload = isOffline() ? '' : `<div class="dropzone" id="refVideoDropzone" style="margin-top:${refVids.length ? '10px' : '0'}" onclick="document.getElementById('refVideoInput').click()" ondragover="dragOver(event,this)" ondragleave="dragLeave(this)" ondrop="dropReferenceVideo(event,this)">
        <div>${refVids.length ? '追加 / 替换对标参考视频' : '拖拽或点击上传对标参考视频'}</div>
        <div class="muted" style="margin-top:4px">支持 MP4 / MOV / WebM / MKV，上传后自动拆解拉片接触表</div>
        <input type="file" id="refVideoInput" accept=".mp4,.mov,.webm,.mkv,video/*" style="display:none" onclick="event.stopPropagation()" onchange="uploadReferenceVideo(this.files?.[0]);this.value=''">
      </div>`;
    sideCards.push(`<div class="card">
      <h3><span>对标参考原片</span><span class="pill ${refVids.length ? 'info' : ''}">${refVids.length ? refVids.length + ' 条' : '可选'}</span></h3>
      ${refList}
      ${refUpload}
    </div>`);
  }
  if (sheets.length || mb.length) {
    const thumbs = [
      ...sheets.map(x => `<div class="mood-item" style="min-width:140px"><img src="${fileUrl(x.file)}" alt="${esc(x.name)}" data-zoom-src="${esc(fileUrl(x.file))}" data-zoom-caption="参考拆片接触表 · ${esc(x.name)}" onclick="openZoomEl(this)"><div class="muted">${esc(x.name)}</div></div>`),
      ...mb.map(x => `<div class="mood-item" style="min-width:140px"><img src="${fileUrl(x.file)}" alt="${esc(x.name)}" data-zoom-src="${esc(fileUrl(x.file))}" data-zoom-caption="情绪板 · ${esc(x.name)}" onclick="openZoomEl(this)"><div class="muted">${esc(x.name)}</div></div>`),
    ].join('');
    sideCards.push(`<div class="card">
      <h3><span>拉片接触表 &amp; 情绪板</span><span class="muted">点击放大对照</span></h3>
      <div class="mood-strip">${thumbs}</div>
    </div>`);
  }
  if (isOffline()) sideCards.push(`<div class="card">
    <h3><span>导演审阅批注</span><span class="pill">${locked ? '已定本' : '改稿 / 确认'}</span></h3>
    <textarea id="scriptFeedbackNote" placeholder="写下你想调整的场景、角色性别或台词修改意见（例如：把第 4 组天台换成老书店，主角改成女性）…"></textarea>
    <div style="display:flex;flex-wrap:wrap;gap:8px">
      <button onclick="copyScriptFeedback()">复制修改意见给 Agent</button>
      ${!locked && sp.has_body ? `<button class="btn-ok" onclick="lockProjectScript()">满意，立即锁本</button>` : ''}
    </div>
  </div>`);

  document.querySelector('#scriptContainer').innerHTML = `<div class="script-layout ">
    <div>${!isOffline() && !locked && !scriptEditMode ? scriptGenerationPanel(sp.has_body) : ''}${mainCard}</div>
    <aside class="script-sidebar">${sideCards.join('')}</aside>
  </div>`;
  refreshReferenceAnalyses();
}

function videoStatusMeta(status) {
  const map = {
    approved: ['已通过', 'ok'],
    revise: ['需微调', 'warn'],
    reshoot: ['需重拍', 'err'],
    pending: ['待审片', ''],
  };
  return map[status] || map.pending;
}

function renderVideos() {
  const v = state.videos || { finals: [], clips: [], qa_sheets: [] };
  const finals = v.finals || [];
  const clips = v.clips || [];
  const qa = v.qa_sheets || [];
  const scripts = state.video_scripts || [];
  const vlint = state.manifest?.last_video_lint || null;
  const allItems = [...finals, ...clips];
  const approvedCnt = allItems.filter(x => x.review?.status === 'approved').length;
  const reviseCnt = allItems.filter(x => x.review?.status === 'revise').length;
  const reshootCnt = allItems.filter(x => x.review?.status === 'reshoot').length;

  const lintPill = vlint
    ? `<span class="pill ${vlint.status === 'PASS' ? 'ok' : 'err'}">视频提示词门禁：${esc(vlint.status)} (P0=${vlint.p0} / P1=${vlint.p1})</span>`
    : (scripts.length ? '<span class="pill">视频提示词门禁：未运行</span>' : '');

  document.querySelector('#videosToolbar').innerHTML = [
    `<span class="pill ok">通过 ${approvedCnt}</span>`,
    reviseCnt ? `<span class="pill warn">微调 ${reviseCnt}</span>` : '',
    reshootCnt ? `<span class="pill err">重拍 ${reshootCnt}</span>` : '',
    lintPill,
    `<button type="button" class="safe-toggle-btn" onclick="toggleSafeZone()">安全区线框</button>`,
    !isOffline() && scripts.length ? `<button id="runVideoLintBtn" onclick="runVideoLint()">检查视频提示词门禁 (${esc(scripts[0])})</button>` : '',
    allItems.length ? `<button id="copyVideoSummary" class="btn-accent" onclick="copyVideoSummary()">复制视频审片/返工单给 Agent</button>` : '',
  ].filter(Boolean).join('');

  if (vlint && (vlint.findings || []).length) {
    document.querySelector('#videosLintBox').innerHTML = `
      <div class="card" style="margin-bottom:14px">
        <h3><span>视频提示词门禁报告 · ${esc(vlint.file || '')} (${esc(vlint.model || '')})</span><span class="pill ${vlint.status === 'PASS' ? 'ok' : 'err'}">${esc(vlint.status)}</span></h3>
        <div class="muted" style="max-height:180px;overflow:auto">
          ${(vlint.findings || []).map(f => `<div><span class="pill ${f.level === 'P0' ? 'err' : 'warn'}">${esc(f.level)}</span> <strong>${esc(f.unit_id || 'GLOBAL')}</strong> [${esc(f.rule_id)}] ${esc(f.message)}</div>`).join('')}
        </div>
      </div>`;
  } else {
    document.querySelector('#videosLintBox').innerHTML = '';
  }

  const safeStyle = safeMarginStyle();
  const safeLbl = esc(safeLabelText());

  if (finals.length) {
    document.querySelector('#videosFinalBox').innerHTML = finals.map(f => {
      const st = f.review?.status || 'pending';
      const [stLabel, stCls] = videoStatusMeta(st);
      const cid = f.clip_id || f.name;
      const playable = hasPlayableVideo(f.file);
      return `
      <div class="video-theater" data-video-card="1" data-clip-id="${esc(cid)}">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
          <h3 style="margin:0;color:var(--text)">完整成片 · ${esc(f.filename)}</h3>
          <div class="pills">
            <span class="pill ${stCls}">${stLabel}</span>
            ${f.size_bytes ? `<span class="pill">${formatBytes(f.size_bytes)}</span>` : ''}
            ${playable ? `<a href="${fileUrl(f.file)}" download="${esc(f.filename)}" style="color:var(--text);font-size:12.5px;text-decoration:none;padding:2px 9px;border:1px solid var(--line);border-radius:99px">下载 MP4</a>` : ''}
          </div>
        </div>
        <div class="video-stage">
          ${playable ? `<video controls playsinline preload="metadata" src="${fileUrl(f.file)}"></video>` : `<div class="muted" style="padding:36px 16px;text-align:center">独立文件未内嵌此视频。完整离线审片包可播放原片。</div>`}
          <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${safeStyle}"><span class="safe-label">${safeLbl}</span></div></div>
        </div>
        <div style="margin-top:10px;display:flex;flex-direction:column;gap:8px">
          <textarea class="vnote-input" placeholder="记录成片验收意见（如：00:25 字幕偏晚 0.2s、01:05 车铃切点很棒）…">${esc(f.review?.note || '')}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:8px">
            ${playable ? `<a class="btn-accent" href="${esc(fileUrl(f.file))}" download="${esc(f.filename)}">下载视频</a>` : ''}
            <button class="btn-ok" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'approved')">确认成片定稿</button> ${deleteButton(f.file)}
            <button class="btn-warn" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'revise')">需后期微调</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'reshoot')">需返工重剪</button>
          </div>
        </div>
      </div>`;
    }).join('');
  } else {
    document.querySelector('#videosFinalBox').innerHTML = clips.length
      ? '<div class="card" style="margin-bottom:14px"><div class="muted">已生成下方单镜视频，合成整片后完整放映厅会自动出现在这里。</div></div>'
      : '<div class="card" style="margin-bottom:14px"><h3>视频成片放映厅</h3><div class="muted">本项目尚未生成阶段 4 动态视频。完成静态关键帧挑片解锁阶段 4 并开机出片后，完整成片、单镜视频与接缝质检图都会自动汇聚在这里在线放映与逐镜打分。</div></div>';
  }

  if (clips.length) {
    const groups = new Map();
    clips.forEach(c => {
      const g = c.group || '单镜片段';
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(c);
    });
    document.querySelector('#videosClipsBox').innerHTML = Array.from(groups.entries()).map(([gName, items]) => `
      <h3 style="margin:0 0 10px;color:var(--text)">${esc(gName)} · 独立单镜审片（${items.length} 镜）</h3>
      <div class="video-grid">${items.map(c => {
        const st = c.review?.status || 'pending';
        const [stLabel, stCls] = videoStatusMeta(st);
        const cid = c.clip_id || c.name;
        const playable = hasPlayableVideo(c.file);
        const poster = playable ? null : clipPosterFile(c);
        const mediaHtml = playable
          ? `<video controls playsinline preload="metadata" src="${fileUrl(c.file)}"></video>`
          : (poster
              ? `<img src="${fileUrl(poster)}" alt="${esc(c.name)}" style="width:100%;max-height:220px;object-fit:contain;display:block;cursor:zoom-in" data-zoom-src="${esc(fileUrl(poster))}" data-zoom-caption="${esc(cid)} · 首帧参考" onclick="openZoomEl(this)">`
              : `<div class="muted" style="padding:28px 12px;text-align:center">片头/片尾卡 · 请看上方完整成片</div>`);
        return `
        <article class="card video-card" data-video-card="1" data-clip-id="${esc(cid)}">
          <h3>
            <span>${esc(c.name)}</span>
            <span class="pills">
              <span class="pill ${stCls}">${stLabel}</span>
              ${c.duration_sec ? `<span class="pill">${esc(c.duration_sec)}s</span>` : ''}
              <span class="pill">${formatBytes(c.size_bytes)}</span>
            </span>
          </h3>
          <div class="video-stage">
            ${mediaHtml}
            <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${safeStyle}"><span class="safe-label">${safeLbl}</span></div></div>
          </div>
          ${c.dialogue && c.dialogue !== '无' ? `<div style="font-size:12.5px;color:var(--text)">${esc(c.dialogue)}</div>` : ''}
          <div class="muted">${esc(c.file)}${c.camera_move ? ' · 运镜：' + esc(workLabel(c.camera_move)) : ''}</div>
          ${isOffline() ? '' : visualReviewControl('video',cid,'')}
          <textarea class="vnote-input" style="min-height:46px" placeholder="写下本镜具体秒位问题（如：00:02.1 咬字略轻 / 手部轻微穿模）…">${esc(c.review?.note || '')}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:6px">
            <button class="btn-ok" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'approved')">通过</button>
            <button class="btn-warn" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'revise')">裁剪/调音</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'reshoot')">需重拍</button> ${deleteButton(c.file)}
          </div>
        </article>`;
      }).join('')}</div>
    `).join('');
  } else {
    document.querySelector('#videosClipsBox').innerHTML = '';
  }

  document.querySelector('#videosQaBox').innerHTML = qa.length
    ? `<div class="card">
         <h3><span>接缝 / 字幕 / 逐秒抽帧审片拼图（${qa.length} 张）</span><span class="muted">点击大图核查</span></h3>
         <div class="mood-strip">${qa.map(q => `
           <div class="mood-item" style="min-width:200px;max-width:260px">
             <img src="${fileUrl(q.file)}" alt="${esc(q.name)}" style="height:110px" data-zoom-src="${esc(fileUrl(q.file))}" data-zoom-caption="视频审片拼图 · ${esc(q.name)}" onclick="openZoomEl(this)">
             <div class="muted">${esc(q.name)}</div>
           </div>
         `).join('')}</div>
       </div>`
    : '';
  syncSafeButtons();
}


function toggleScriptEdit() {
  scriptEditMode = !scriptEditMode;
  renderScriptRoom();
}

async function saveProjectScript() {
  const content = document.querySelector('#scriptEditorBox')?.value || '';
  if (isOffline()) {
    if (state?.script_pack) {
      state.script_pack.content = content;
      state.script_pack.has_body = Boolean(content.trim());
    }
    scriptEditMode = false;
    saveOfflineDraft();
    render();
    copyText(content, ' 已暂存剧本修改并复制全文，可粘贴发给 Agent 同步落盘');
    return;
  }
  const r = await fetch('/api/script', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: currentSlug, content }),
  });
  if (!r.ok) return showResponseError(r, '保存失败');
  scriptEditMode = false;
  toast(' 剧本包修改已保存');
  await load();
}

async function lockProjectScript() {
  if (isOffline()) {
    if (state?.manifest?.project) {
      state.manifest.project.script_locked = true;
      state.manifest.project.script_locked_at = new Date().toISOString();
    }
    recomputePhase4Local();
    saveOfflineDraft();
    render();
    copyText(`《${state?.manifest?.project?.title || ''}》剧本已审阅确认，请正式锁本并启动阶段 0 定调。`, '已标记锁本并复制确认指令，发回对话即可立即开机');
    return;
  }
  const r = await fetch('/api/lock-script', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: currentSlug }),
  });
  if (!r.ok) return showResponseError(r, '锁本失败');
  toast('已锁本，可以开始定调');
  await load();
  activateTab('create');
}

function copyScriptFeedback() {
  const m = state?.manifest;
  const note = document.querySelector('#scriptFeedbackNote')?.value?.trim() || '';
  const msg = note
    ? `## 剧本修改意见 · 《${m?.project?.title || ''}》(${m?.project?.slug || ''})\n${note}`
    : `《${m?.project?.title || ''}》剧本已审阅确认，可以锁本并进入阶段 0 定调。`;
  copyText(msg, '已复制剧本审阅意见，可直接发给 Agent');
}


function copyUnitPrompt(id) { copyText(state.manifest.units[id]?.prompt || '', `已复制 ${id} 纯净提示词`); }
function copyUnitPromptCn(id) { copyText(state.manifest.units[id]?.prompt_cn || '', `已复制 ${id} 中文对照`); }

function buildAgentSummary() {
  if (!state?.manifest) return '当前尚未选择剧目。';
  const m = state.manifest;
  const units = Object.values(m.units || {});
  const lines = [`## 挑片与返工摘要 · ${m.project.title} (${m.project.slug})`, `- 阶段4解锁状态：${state.phase4_ready ? '已解锁' : '未解锁（阻塞：' + state.phase4_blockers.join(', ') + '）'}`];
  const approved = units.filter(u => u.review_status === 'approved' && !u.dirty);
  const revise = units.filter(u => u.review_status === 'revise');
  const fallback = units.filter(u => u.review_status === 'fallback');
  const dirty = units.filter(u => u.dirty);
  lines.push(`- 已通过 (${approved.length})：${approved.map(u => `${u.id}(${u.approved_version})`).join(', ') || '无'}`);
  if (revise.length) {
    lines.push('### 需单轮微调 (revise)');
    revise.forEach(u => lines.push(`- **${u.id}**：${u.review_note || '（未填具体意见）'}`));
  }
  if (fallback.length) {
    lines.push('### 需换法救场 (fallback)');
    fallback.forEach(u => lines.push(`- **${u.id}** [${u.fallback_route || 'scribble'}]：${u.review_note || '（未填说明）'}`));
  }
  if (dirty.length) {
    lines.push(`### 上游改版触发标脏 (dirty)：${dirty.map(u => u.id).join(', ')}`);
  }
  return lines.join('\n');
}

function dragOver(e, el) { e.preventDefault(); el.classList.add('dragover'); }
function dragLeave(el) { el.classList.remove('dragover'); }
function dropImage(e, unitId, el) {
  e.preventDefault();
  el.classList.remove('dragover');
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadImage(unitId, file);
}

async function uploadImage(id, file) {
  if (!file || isOffline()) return;
  const pv = document.querySelector(`#pv-${CSS.escape(id)}`)?.value || '';
  const mk = document.querySelector(`#mk-${CSS.escape(id)}`)?.value || '';
  const params = new URLSearchParams({ unit_id: id, filename: file.name });
  if (currentSlug) params.set('project', currentSlug);
  if (pv) params.set('parent_version', pv);
  if (mk) params.set('markup_file', mk);
  const r = await fetch('/api/upload?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '上传失败');
  const data = await r.json();
  toast(data.duplicate ? `${id} 已有相同内容图片（已跳过重复）` : `${id} 已归档为 ${data.record.version}`);
  await load();
}

async function uploadMarkup(id, file) {
  if (!file || isOffline()) return;
  const params = new URLSearchParams({ unit_id: id, filename: file.name });
  if (currentSlug) params.set('project', currentSlug);
  const r = await fetch('/api/upload-markup?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '涂鸦上传失败');
  toast(`${id} 已挂载 30s 涂鸦图`);
  await load();
}

function dropReferenceVideo(e, el) {
  e.preventDefault();
  el.classList.remove('dragover');
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadReferenceVideo(file);
}

async function uploadReferenceVideo(file) {
  if (!file || isOffline()) return;
  toast('正在上传并拆解对标视频，请稍候…');
  const params = new URLSearchParams({ filename: file.name });
  if (currentSlug) params.set('project', currentSlug);
  const r = await fetch('/api/upload-reference?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '对标视频上传失败');
  const data = await r.json();
  const frames = data.intake?.frames ? `，已自动拆出 ${data.intake.frames} 帧拉片接触表` : '';
  toast(`对标视频已上传：${data.name}${frames}`);
  await load();
}

async function submitReview(id, status, version) {
  const u = state?.manifest?.units?.[id];
  if (!u) return false;
  const note = (inspectedUnit === id ? document.getElementById('note-' + id)?.value : null) ?? u.review_note ?? '';
  const route = status === 'fallback' ? document.getElementById('fb-' + id)?.value || 'scribble' : null;
  return saveUnitReview(id, status, version, note, route);
}

async function saveUnitReview(id, status, version, note, fallbackRoute) {
  const project = currentSlug;
  if (isOffline()) {
    const units = state.manifest.units;
    const u = units[id];
    if (status === 'approved' && !u.versions?.some(v => v.version === version)) {
      toast('请选择已入账的版本');
      return false;
    }
    const previous = u.approved_version;
    u.review_status = status;
    u.review_note = note;
    u.approved_version = status === 'approved' ? version : null;
    u.fallback_route = status === 'fallback' ? fallbackRoute : null;
    if (status === 'approved') {
      u.dirty = false;
      if (['entity','hero'].includes(u.layer) && previous && previous !== version) {
        for (const other of Object.values(units)) {
          if (other.id !== id && (other.refs?.includes(id) || other.depends_on?.includes(id))) {
            Object.assign(other, {dirty:true, review_status:'pending', approved_version:null});
          }
        }
      }
    }
    recomputePhase4Local();
    saveOfflineDraft();
    render();
    toast(`${id} · ${workLabel(status)}。离线审阅已暂存，可在门禁与总账复制挑片摘要。`);
    return true;
  }
  const r = await fetch('/api/review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project, unit_id: id, status, version, note, fallback_route: fallbackRoute }),
  });
  if (!r.ok) { await showResponseError(r, '保存失败'); return false; }
  if (currentSlug !== project) return false;
  toast(`${id} · ${workLabel(status)}${status === 'approved' ? ' ' + version : ''}`);
  await load();
  return currentSlug === project;
}

async function runLint(mode) {
  if (isOffline()) return toast('独立审片页已附最新门禁结果；需重跑时在对话里通知我即可');
  const r = await fetch('/api/lint', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: currentSlug, mode }),
  });
  if (!r.ok) return showResponseError(r, '门禁未完成');
  const data = await r.json();
  toast(`门禁完成 (${mode})：${data.status} · P0=${data.p0} P1=${data.p1}`);
  await load();
}

async function submitVideoReview(btn, status) {
  const clipId = btn?.dataset?.clipId || '';
  const card = btn?.closest('[data-video-card]');
  const note = card?.querySelector('.vnote-input')?.value || '';
  if (isOffline()) {
    const rec = { clip_id: clipId, status, note, updated_at: new Date().toISOString() };
    if (!state.manifest.video_reviews) state.manifest.video_reviews = {};
    state.manifest.video_reviews[clipId] = rec;
    const v = state.videos || {};
    [...(v.finals || []), ...(v.clips || [])].forEach(item => {
      if ((item.clip_id || item.name) === clipId) item.review = rec;
    });
    saveOfflineDraft();
    render();
    toast(`${clipId} 已暂存为 ${videoStatusMeta(status)[0]} · 点上方「复制视频审片/返工单给 Agent」即可发回`);
    return;
  }
  const r = await fetch('/api/video-review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: currentSlug, clip_id: clipId, status, note }),
  });
  if (!r.ok) return showResponseError(r, '保存视频审片失败');
  toast(`${clipId} 已标记为 ${videoStatusMeta(status)[0]}`);
  await load();
}

async function runVideoLint() {
  if (isOffline()) return toast('离线快照无法运行视频门禁');
  const r = await fetch('/api/lint-video', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: currentSlug }),
  });
  if (!r.ok) return showResponseError(r, '视频门禁运行失败');
  const data = await r.json();
  toast(`视频门禁完成 (${data.model})：${data.status} · P0=${data.p0} P1=${data.p1}`);
  await load();
}

function buildVideoAgentSummary() {
  if (!state?.manifest) return '当前尚未选择剧目。';
  const m = state.manifest;
  const v = state.videos || { finals: [], clips: [] };
  const all = [...(v.finals || []), ...(v.clips || [])];
  const approved = all.filter(x => x.review?.status === 'approved');
  const revise = all.filter(x => x.review?.status === 'revise');
  const reshoot = all.filter(x => x.review?.status === 'reshoot');
  const lines = [`## 视频审片与返工单 · ${m.project.title} (${m.project.slug})`];
  lines.push(`- 已通过 (${approved.length})：${approved.map(x => x.clip_id || x.name).join(', ') || '无'}`);
  if (revise.length) {
    lines.push('### 需后期裁剪/调音微调 (revise)');
    revise.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填具体秒位意见）'}`));
  }
  if (reshoot.length) {
    lines.push('### 需单镜重拍 (reshoot)');
    reshoot.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填重拍原因）'}`));
  }
  if (!revise.length && !reshoot.length) {
    lines.push('- 当前无待返工片段，成片与单镜均已确认或待审。');
  }
  return lines.join('\n');
}

function copyVideoSummary() {
  copyText(buildVideoAgentSummary(), '已复制视频审片/返工单，可直接粘贴给 Agent');
}

function openZoom(url, caption) {
  document.querySelector('#lightboxImg').src = url;
  document.querySelector('#lightboxCaption').textContent = caption;
  document.querySelector('#lightbox').showModal();
  syncSafeButtons();
}
function openZoomEl(el) {
  openZoom(el.dataset.zoomSrc || '', el.dataset.zoomCaption || '');
}

function showShot(i) {
  if (!activeShots.length) return;
  cursor = (i + activeShots.length) % activeShots.length;
  const u = activeShots[cursor];
  const src = latestFile(u);
  document.querySelector('#playerImage').src = src ? fileUrl(src) : '';
  document.querySelector('#playerTitle').textContent = `[${cursor + 1}/${activeShots.length}] ${u.id} · ${u.title || ''}`;
  document.querySelector('#playerHud').textContent = `${u.est_duration_sec || 2} 秒 · ${workLabel(u.shot_function || 'shot')} · 运镜 ${workLabel(u.planned_camera_move || 'locked')} · 声桥 ${workLabel(u.audio_bridge || 'none')}${u.cut_note ? ' · ' + u.cut_note : ''}`;
  const dlg = document.querySelector('#playerDialogue');
  dlg.textContent = u.dialogue_excerpt || '';
  dlg.style.display = u.dialogue_excerpt ? 'block' : 'none';
  document.querySelector('#playerProgress').style.width = `${((cursor + 1) / activeShots.length) * 100}%`;
  clearTimeout(timer);
  const ms = Math.max(250, (Number(u.est_duration_sec || 2) * 1000) / speed);
  if (!paused) timer = setTimeout(() => showShot(cursor + 1), ms);
}


document.querySelector('#playerSafeBtn').onclick = toggleSafeZone;
document.querySelector('#copyAgentSummary').onclick = () => copyText(buildAgentSummary(), '已复制挑片/返工摘要，可直接粘贴给 Agent');

document.querySelector('#runLintReady').onclick = () => runLint('ready');
document.querySelector('#runLintPlan').onclick = () => runLint('plan');
document.querySelector('#playAnimatic').onclick = () => {
  if (!activeShots.length) return toast('本幕尚无可预演镜头');
  paused = false;
  document.querySelector('#pause').textContent = '暂停';
  document.querySelector('#player').showModal();
  showShot(0);
};
document.querySelector('#pause').onclick = () => {
  paused = !paused;
  document.querySelector('#pause').textContent = paused ? '继续' : '暂停';
  if (paused) clearTimeout(timer); else showShot(cursor);
};
document.querySelector('#prev').onclick = () => showShot(cursor - 1);
document.querySelector('#next').onclick = () => showShot(cursor + 1);
document.querySelector('#speedSelect').onchange = e => { speed = Number(e.target.value) || 1; if (!paused) showShot(cursor); };
document.querySelector('#closePlayer').onclick = () => { clearTimeout(timer); document.querySelector('#player').close(); };

// Comparison Slider bindings
const cmpStageEl = document.querySelector('#compareStage');
function updateSplitFromPointer(e) {
  const rect = cmpStageEl.getBoundingClientRect();
  if (!rect.width) return;
  applyCompareSplit(((e.clientX - rect.left) / rect.width) * 100);
}
cmpStageEl.addEventListener('pointerdown', e => {
  cmpDragging = true;
  cmpStageEl.setPointerCapture(e.pointerId);
  updateSplitFromPointer(e);
});
cmpStageEl.addEventListener('pointermove', e => {
  if (cmpDragging) updateSplitFromPointer(e);
});
cmpStageEl.addEventListener('pointerup', () => { cmpDragging = false; });
document.querySelector('#cmpRange').oninput = e => applyCompareSplit(e.target.value);
document.querySelector('#cmpLeftSel').onchange = renderComparePair;
document.querySelector('#cmpRightSel').onchange = renderComparePair;
document.querySelector('#cmpApproveLeft').onclick = async () => {
  const v = document.querySelector('#cmpLeftSel').value;
  if (!cmpUnitId || !v) return;
  if (!await submitReview(cmpUnitId, 'approved', v)) return;
  document.querySelector('#compareModal').close();
  if (document.querySelector('#fastReviewModal').open) renderFastReviewCurrent();
};
document.querySelector('#cmpApproveRight').onclick = async () => {
  const v = document.querySelector('#cmpRightSel').value;
  if (!cmpUnitId || !v) return;
  if (!await submitReview(cmpUnitId, 'approved', v)) return;
  document.querySelector('#compareModal').close();
  if (document.querySelector('#fastReviewModal').open) renderFastReviewCurrent();
};

// Fast-Review bindings
document.querySelector('#frPrev').onclick = () => { frIdx -= 1; frSelectedVer = null; renderFastReviewCurrent(); };
document.querySelector('#frNext').onclick = () => { frIdx += 1; frSelectedVer = null; renderFastReviewCurrent(); };
document.querySelector('#frApproveBtn').onclick = () => fastReviewAction('approved');
document.querySelector('#frReviseBtn').onclick = () => fastReviewAction('revise');
document.querySelector('#frFallbackBtn').onclick = () => fastReviewAction('fallback');
document.querySelector('#frCompareBtn').onclick = () => {
  if (frUnits.length) openCompareModal(frUnits[frIdx]);
};
document.querySelector('#frScribbleBtn').onclick = () => {
  if (!frUnits.length) return;
  const id = frUnits[frIdx];
  const u = state?.manifest?.units?.[id];
  const vObj = (u?.versions || []).find(v => v.version === frSelectedVer);
  openScribble(id, vObj?.file || '');
};

window.addEventListener('keydown', e => {
  const playerDlg = document.querySelector('#player');
  if (playerDlg.open) {
    if (e.code === 'Space') { e.preventDefault(); document.querySelector('#pause').click(); }
    else if (e.code === 'ArrowLeft') { e.preventDefault(); showShot(cursor - 1); }
    else if (e.code === 'ArrowRight') { e.preventDefault(); showShot(cursor + 1); }
    else if (e.code === 'KeyS') { e.preventDefault(); toggleSafeZone(); }
    else if (e.code === 'Escape') { clearTimeout(timer); }
    return;
  }
  const cmpDlg = document.querySelector('#compareModal');
  if (cmpDlg.open && !isTypingTarget(e.target)) {
    if (e.code === 'ArrowLeft') { e.preventDefault(); applyCompareSplit(cmpSplit - 5); }
    else if (e.code === 'ArrowRight') { e.preventDefault(); applyCompareSplit(cmpSplit + 5); }
    else if (e.code === 'KeyS') { e.preventDefault(); toggleSafeZone(); }
    return;
  }
  const frDlg = document.querySelector('#fastReviewModal');
  if (frDlg.open && !isTypingTarget(e.target)) {
    if (e.code === 'ArrowLeft' || e.code === 'KeyK') { e.preventDefault(); frIdx -= 1; frSelectedVer = null; renderFastReviewCurrent(); }
    else if (e.code === 'ArrowRight' || e.code === 'KeyJ') { e.preventDefault(); frIdx += 1; frSelectedVer = null; renderFastReviewCurrent(); }
    else if (e.code === 'KeyA') { e.preventDefault(); fastReviewAction('approved'); }
    else if (e.code === 'KeyR') { e.preventDefault(); document.querySelector('#frNote')?.focus(); }
    else if (e.code === 'KeyC' && frUnits.length) { e.preventDefault(); openCompareModal(frUnits[frIdx]); }
    else if (e.code === 'KeyS') { e.preventDefault(); toggleSafeZone(); }
  }
});

let scUnitId = null, scColor = '#ff3b30', scBgImg = null, scOps = [], scDrawing = null;
const scCanvas = document.querySelector('#scribbleCanvas');
const scCtx = scCanvas.getContext('2d');

function scPoint(e) {
  const rect = scCanvas.getBoundingClientRect();
  return {
    x: (e.clientX - rect.left) * (scCanvas.width / rect.width),
    y: (e.clientY - rect.top) * (scCanvas.height / rect.height),
  };
}

function scDrawArrow(ctx, x1, y1, x2, y2) {
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const head = Math.max(14, Math.min(26, Math.hypot(x2 - x1, y2 - y1) * 0.28));
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(angle - Math.PI / 6), y2 - head * Math.sin(angle - Math.PI / 6));
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(angle + Math.PI / 6), y2 - head * Math.sin(angle + Math.PI / 6));
  ctx.stroke();
}

function scRedraw() {
  scCtx.fillStyle = '#ffffff';
  scCtx.fillRect(0, 0, scCanvas.width, scCanvas.height);
  if (scBgImg) scCtx.drawImage(scBgImg, 0, 0, scCanvas.width, scCanvas.height);
  const all = scDrawing ? [...scOps, scDrawing] : scOps;
  all.forEach(op => {
    scCtx.strokeStyle = op.color;
    scCtx.lineWidth = Math.max(4, Math.round(scCanvas.width / 150));
    scCtx.lineCap = 'round';
    scCtx.lineJoin = 'round';
    if (op.tool === 'rect') {
      scCtx.strokeRect(op.x1, op.y1, op.x2 - op.x1, op.y2 - op.y1);
    } else if (op.tool === 'arrow') {
      scDrawArrow(scCtx, op.x1, op.y1, op.x2, op.y2);
    } else if (op.tool === 'pen' && op.pts?.length) {
      scCtx.beginPath();
      scCtx.moveTo(op.pts[0].x, op.pts[0].y);
      op.pts.slice(1).forEach(pt => scCtx.lineTo(pt.x, pt.y));
      scCtx.stroke();
    }
  });
}

function openScribble(unitId, relPath) {
  scUnitId = unitId;
  scOps = [];
  scDrawing = null;
  scBgImg = null;
  const u = state.manifest.units[unitId];
  const srcRel = relPath || latestFile(u) || '';
  document.querySelector('#scribbleTitle').textContent = `30秒涂鸦定框 · ${unitId}`;
  if (srcRel) {
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(720 / img.naturalWidth, 960 / img.naturalHeight, 1.5);
      scCanvas.width = Math.max(320, Math.round(img.naturalWidth * scale));
      scCanvas.height = Math.max(320, Math.round(img.naturalHeight * scale));
      scBgImg = img;
      scRedraw();
    };
    img.src = fileUrl(srcRel);
  } else {
    const ratio = String(u?.aspect_ratio || state.platform?.aspect_ratio || '9:16');
    if (ratio === '9:16' || ratio === '3:4') {
      scCanvas.width = 450;
      scCanvas.height = ratio === '9:16' ? 800 : 600;
    } else {
      scCanvas.width = 800;
      scCanvas.height = 450;
    }
    scRedraw();
  }
  document.querySelector('#scribbleModal').showModal();
}

scCanvas.addEventListener('pointerdown', e => {
  scCanvas.setPointerCapture(e.pointerId);
  const pt = scPoint(e);
  const tool = document.querySelector('#scTool').value;
  scDrawing = tool === 'pen' ? { tool, color: scColor, pts: [pt] } : { tool, color: scColor, x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y };
  scRedraw();
});
scCanvas.addEventListener('pointermove', e => {
  if (!scDrawing) return;
  const pt = scPoint(e);
  if (scDrawing.tool === 'pen') scDrawing.pts.push(pt);
  else { scDrawing.x2 = pt.x; scDrawing.y2 = pt.y; }
  scRedraw();
});
scCanvas.addEventListener('pointerup', () => {
  if (!scDrawing) return;
  scOps.push(scDrawing);
  scDrawing = null;
  scRedraw();
});

document.querySelector('#scColorRed').onclick = () => {
  scColor = '#ff3b30';
  document.querySelector('#scColorRed').classList.add('active');
  document.querySelector('#scColorBlue').classList.remove('active');
};
document.querySelector('#scColorBlue').onclick = () => {
  scColor = '#2e8bff';
  document.querySelector('#scColorBlue').classList.add('active');
  document.querySelector('#scColorRed').classList.remove('active');
};
document.querySelector('#scUndo').onclick = () => { scOps.pop(); scRedraw(); };
document.querySelector('#scClear').onclick = () => { scOps = []; scRedraw(); };
document.querySelector('#scSave').onclick = () => {
  if (!scUnitId) return;
  if (isOffline()) {
    const dataUrl = scCanvas.toDataURL('image/png');
    const key = `assets/markups/${scUnitId}_scribble_${Date.now()}.png`;
    if (EMBEDDED_ASSETS) EMBEDDED_ASSETS[key] = dataUrl;
    const u = state?.manifest?.units?.[scUnitId];
    if (u) {
      if (!u.aux_inputs) u.aux_inputs = [];
      u.aux_inputs.push(key);
    }
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `${scUnitId}_scribble.png`;
    a.click();
    document.querySelector('#scribbleModal').close();
    render();
    toast(`${scUnitId} 涂鸦已下载到本地，直接拖进对话框发给我即可按涂鸦精修`);
    return;
  }
  scCanvas.toBlob(async blob => {
    if (!blob) return toast('生成涂鸦失败');
    const params = new URLSearchParams({ unit_id: scUnitId, filename: `${scUnitId}_scribble.png` });
    if (currentSlug) params.set('project', currentSlug);
    const r = await fetch('/api/upload-markup?' + params.toString(), { method: 'POST', body: blob });
    if (!r.ok) return showResponseError(r, '涂鸦保存失败');
    document.querySelector('#scribbleModal').close();
    toast(`${scUnitId} 涂鸦已保存并挂载到参考槽`);
    await load();
  }, 'image/png');
};

function resetWorkbench() {
  productionView = null;
  byId('roughResult').replaceChildren();
  byId('roughAct').value = byId('productionAct').value = 1;
  selectedAct = directorUnit = directorVersion = null;
  activeShots = [];
  scriptEditMode = false;
  clearTimeout(timer);
  closeUnitInspector(false);
  const body = document.getElementById('inspectorBody');
  body.replaceChildren();
  delete body.dataset.unit;
  document.getElementById('ledgerScope').value = 'all';
  document.getElementById('ledgerStatus').value = 'all';
  for (const dialog of document.querySelectorAll('#player, #compareModal, #fastReviewModal, #scribbleModal, #lightbox, #deleteMediaDialog')) {
    if (dialog.open) dialog.close();
  }
}

function renderWorkbench(view) {
  if (!state?.manifest) return;
  document.querySelectorAll('.online-only').forEach(el => { el.hidden = isOffline(); });
  if (view === 'script' || !view) renderScriptRoom();
  if (view === 'assets' || !view) renderAssetLibrary();
  if (view === 'create' || !view) renderDirector();
  if (view === 'videos' || !view) renderScreeningRoom();
  if (view === 'ledger' || !view) renderLedger();
  if (inspectedUnit) renderInspector();
  for (const id of ['playerSafeInner', 'lightboxSafeInner']) {
    document.getElementById(id).style.cssText = safeMarginStyle();
  }
  syncSafeButtons();
}

function chooseVersion(unit, requested) {
  const list = unit?.versions || [];
  return list.find(v => v.version === requested) || list.find(v => v.version === unit.approved_version) || list[list.length - 1];
}

function openUnitInspector(id) {
  const unit = state?.manifest?.units?.[id];
  if (!unit) return;
  if (!inspectedUnit) returnFocus = document.activeElement;
  inspectedUnit = id;
  inspectorVersion = directorUnit === id ? directorVersion : null;
  renderInspector();
  document.getElementById('unitInspector').hidden = false;
  document.getElementById('closeInspector').focus({preventScroll:true});
}

function closeUnitInspector(restoreFocus = true) {
  inspectedUnit = inspectorVersion = null;
  document.getElementById('unitInspector').hidden = true;
  if (restoreFocus && returnFocus?.isConnected) returnFocus.focus({preventScroll:true});
  returnFocus = null;
}

function versionOptions(versions) {
  return versions.map(v => `<option value="${esc(v.version)}">${esc(v.version)}</option>`).join('');
}

function stageFrame(record, caption, emptyText) {
  if (!record?.file) return `<span class="stage-empty">${esc(emptyText)}</span>`;
  const url = esc(fileUrl(record.file));
  return `<button class="stage-frame" type="button" data-zoom-src="${url}" data-zoom-caption="${esc(caption)}" onclick="openZoomEl(this)" aria-label="放大 ${esc(caption)}">
    <img src="${url}" alt="${esc(caption)}">
    <span class="safe-overlay"><span class="safe-inner" style="${safeMarginStyle()}"><span class="safe-label">安全区</span></span></span>
  </button>`;
}

function renderInspector() {
  const unit = state?.manifest?.units?.[inspectedUnit];
  if (!unit) return closeUnitInspector(false);
  const versions = unit.versions || [];
  const version = chooseVersion(unit, inspectorVersion);
  inspectorVersion = version?.version || null;
  const uid = esc(unit.id);
  const aux = unit.aux_inputs || [];
  const body = document.getElementById('inspectorBody');
  const sameUnit = body.dataset.unit === unit.id;
  const prevNote = sameUnit ? body.querySelector('textarea') : null;
  const unsavedNote = prevNote && prevNote.value !== prevNote.defaultValue ? prevNote.value : null;
  const parent = sameUnit ? document.getElementById('pv-' + unit.id)?.value : '';
  const markup = sameUnit ? document.getElementById('mk-' + unit.id)?.value : '';
  const scrollTop = sameUnit ? body.scrollTop : 0;
  const lang = unit.prompt_cn ? `<details class="prompt-copy"><summary>中文对照</summary><pre>${esc(unit.prompt_cn)}</pre><button onclick="copyUnitPromptCn(this.closest('[data-unit]').dataset.unit)">复制中文对照</button></details>` : '';
  body.dataset.unit = unit.id;
  body.innerHTML = `
    <div class="inspector-overview"><div class="inspector-kicker">${esc(workLabel(unit.layer))} · ${uid}</div><h3>${esc(unit.title || unit.id)}</h3>
      <div class="pills"><span class="pill ${statusPillClass(unit.review_status)}">${esc(workLabel(unit.review_status))}</span>
      ${unit.dirty ? '<span class="pill warn">上游改版 · 待重审</span>' : ''}
      ${unit.model ? `<span class="pill">${esc(unit.model)}</span>` : ''}
      ${unit.aspect_ratio ? `<span class="pill">${esc(unit.aspect_ratio)}</span>` : ''}</div></div>
    <div class="inspector-preview">${stageFrame(version, unit.title || unit.id, '待上传候选图')}</div>
    <div class="inspector-block"><div class="asset-heading"><h3>版本血统</h3><span class="muted">${versions.length} 版</span></div>
      <div class="version-rail">${versions.map(v => `<button data-version="${esc(v.version)}" aria-pressed="${v.version === inspectorVersion}" title="${esc(v.original_filename || '')}" onclick="selectInspectorVersion(this.dataset.version)">${esc(v.version)}${v.version === unit.approved_version ? ' · 定稿' : ''}</button>`).join('') || '<span class="muted">尚无版本</span>'}</div>
      ${version ? `<p class="muted">${esc(version.version)} · ${version.parent_version ? '源自 ' + esc(version.parent_version) : '初始版本'}${version.markup_file ? ' · 已关联涂鸦' : ''} · ${esc(version.original_filename || '')}</p>` : ''}
      <div class="toolbar">
        <button data-action="compare" ${versions.length < 2 ? 'disabled' : ''}>滑块对比</button>
        <button data-action="scribble">30 秒涂鸦</button><button data-action="fast">逐镜快审</button>
      </div></div>
    <div class="inspector-block"><h3>参考图与提示词</h3>${renderRefStrip(unit)}
      <pre>${esc(unit.prompt || '尚无提示词')}</pre>
      ${unit.prompt ? '<button data-action="copy">复制纯净提示词</button>' : ''}${lang}
    </div>
    ${isOffline() ? '' : `<div class="inspector-block"><h3>上传下一版</h3>
      <div class="upload-options"><label>父版本<select id="pv-${uid}"><option value="">接续最新版</option>${versionOptions(versions)}</select></label>
      <label>参考涂鸦<select id="mk-${uid}"><option value="">不关联涂鸦</option>${aux.map((path,i) => `<option value="${esc(path)}">涂鸦 ${i+1} · ${esc(path.split('/').pop())}</option>`).join('')}</select></label></div>
      <div class="dropzone" ondragover="dragOver(event,this)" ondragleave="dragLeave(this)" ondrop="dropImage(event,this.closest('[data-unit]').dataset.unit,this)">
        <label class="drop-file">拖入候选图或选择文件<input type="file" accept=".png,.jpg,.jpeg,.webp" onchange="uploadImage(this.closest('[data-unit]').dataset.unit,this.files[0])"></label>
      </div><label class="file-button">挂载本地涂鸦<input type="file" accept=".png,.jpg,.jpeg,.webp" onchange="uploadMarkup(this.closest('[data-unit]').dataset.unit,this.files[0])"></label>
    </div>`}
    <div class="inspector-block"><h3>挑片意见</h3>
      ${version && !isOffline() ? visualReviewControl('image',unit.id,version.version) : ''}
      <textarea id="note-${uid}" aria-label="挑片意见" placeholder="写下需要调整的画面和位置">${esc(unit.review_note || '')}</textarea>
      <div class="toolbar"><button class="btn-accent" data-action="approve" ${version ? '' : 'disabled'}>锁定 ${esc(version?.version || '当前版')}</button><button data-action="revise">退回微调</button></div>
      <div class="toolbar"><select id="fb-${uid}" aria-label="换法路线"><option value="scribble">涂鸦定框</option><option value="nano-banana-2.1">Nano Banana 2.1</option><option value="chatgpt-image">ChatGPT Image</option><option value="bridge-to-seedream">跨模桥接回 Seedream</option></select><button data-action="fallback">提交换法</button></div>
    </div>`;
  document.getElementById('fb-' + unit.id).value = unit.fallback_route || 'scribble';
  if (unsavedNote !== null) document.getElementById('note-' + unit.id).value = unsavedNote;
  if (parent) document.getElementById('pv-' + unit.id).value = parent;
  if (markup) document.getElementById('mk-' + unit.id).value = markup;
  body.scrollTop = scrollTop;
}

function selectInspectorVersion(version) {
  inspectorVersion = version;
  if (directorUnit === inspectedUnit) { directorVersion = version; renderDirector(); }
  renderInspector();
}

document.getElementById('inspectorBody').addEventListener('click', event => {
  const action = event.target.closest('[data-action]')?.dataset.action;
  if (!action) return;
  const unit = state.manifest.units[inspectedUnit];
  const record = chooseVersion(unit, inspectorVersion);
  if (action === 'compare') openCompareModal(unit.id);
  else if (action === 'scribble') openScribble(unit.id, record?.file);
  else if (action === 'fast') openFastReview(unit.id);
  else if (action === 'copy') copyUnitPrompt(unit.id);
  else submitReview(unit.id, action === 'approve' ? 'approved' : action, record?.version);
});
document.getElementById('closeInspector').onclick = () => closeUnitInspector();
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && inspectedUnit && !document.querySelector('dialog[open]')) closeUnitInspector();
});

function renderDirector() {
  const shots = (state.storyboard || []).map(s => state.manifest.units[s.id] || s);
  const actEntries = Object.entries(state.manifest.acts || {});
  const acts = [...new Set([...actEntries.map(([key]) => workAct(key)), ...shots.map(s => workAct(s.act || '01'))])].sort();
  if (!acts.includes(selectedAct)) selectedAct = acts[0] || '01';
  const actPicker = document.getElementById('actSelect');
  actPicker.innerHTML = acts.map(a => `<option value="${esc(a)}">第 ${esc(a)} 幕</option>`).join('');
  actPicker.value = selectedAct;
  actPicker.disabled = !acts.length;
  activeShots = shots.filter(u => workAct(u.act || '01') === selectedAct);
  if (!activeShots.some(s => s.id === directorUnit)) {
    directorUnit = activeShots[0]?.id;
    directorVersion = null;
  }
  const unit = activeShots.find(s => s.id === directorUnit);
  const version = chooseVersion(unit, directorVersion);
  directorVersion = version?.version || null;
  const duration = activeShots.reduce((n,s) => n + Number(s.est_duration_sec || 0), 0);
  document.getElementById('storyStats').textContent = `${activeShots.length} 个关键帧 · ${duration.toFixed(1)} 秒`;
  document.getElementById('playAnimatic').disabled = !activeShots.length;
  document.getElementById('directorStage').innerHTML = stageFrame(version, unit?.title || directorUnit, unit ? '此关键帧待出图' : '本幕尚无分镜');
  document.getElementById('stageControls').innerHTML = unit ? `
    <div><strong>${esc(unit.title || unit.id)}</strong><p class="muted">${esc(unit.id)} · ${esc(workLabel(unit.keyframe_slot || 'start'))} · ${esc(workLabel(unit.planned_camera_move || 'locked'))} · ${esc(unit.est_duration_sec || 0)} 秒</p>
    ${unit.dialogue_excerpt ? `<p>「${esc(unit.dialogue_excerpt)}」</p>` : ''}${unit.cut_note ? `<p class="muted">${esc(unit.cut_note)}</p>` : ''}</div>
    <div class="toolbar"><div class="version-rail">${(unit.versions || []).map(v => `<button aria-pressed="${v.version === directorVersion}" data-version="${esc(v.version)}" onclick="selectDirectorVersion(this.dataset.version)">${esc(v.version)}</button>`).join('')}</div>
      <button onclick="openUnitInspector(directorUnit)">检查器</button><button onclick="openScribble(directorUnit,chooseVersion(state.manifest.units[directorUnit], directorVersion)?.file)">涂鸦</button>
      <button onclick="openCompareModal(directorUnit)" ${(unit.versions || []).length < 2 ? 'disabled' : ''}>对比</button><button onclick="openFastReview(directorUnit)">键盘快审</button>
    </div>` : '';
  document.getElementById('storyboard').innerHTML = activeShots.map(s => {
    const path = latestFile(s);
    return `<button class="film-frame" data-shot="${esc(s.id)}" aria-pressed="${s.id === directorUnit}" onclick="selectDirectorUnit(this.dataset.shot)">
      <span class="film-image">${path ? `<img src="${esc(fileUrl(path))}" alt="" loading="lazy">` : '<span>待出图</span>'}<small>${esc(s.est_duration_sec || 0)}s</small></span>
      <b>${esc(s.title || s.id)}</b><span class="muted">${esc(workLabel(s.keyframe_slot || 'start'))} · ${esc(workLabel(s.planned_camera_move || 'locked'))}</span>
    </button>`;
  }).join('');
  const warnings = Object.entries(state.breathing_warnings || {}).filter(([key]) => workAct(key) === selectedAct).flatMap(([,items]) => items);
  document.getElementById('breathingBox').innerHTML = warnings.map(w => `<p class="warning-banner">呼吸节奏 · ${esc(w.message)}</p>`).join('');
  const arc = actEntries.find(([key]) => workAct(key) === selectedAct)?.[1]?.visual_arc || [];
  document.getElementById('arcBox').innerHTML = arc.length ? `<details open><summary>全幕视觉弧线 · Visual Arc</summary>${arc.map(line => `<p>${esc(line)}</p>`).join('')}</details>` : '';
}

function selectDirectorUnit(id) {
  directorUnit = id;
  directorVersion = null;
  renderDirector();
  if (inspectedUnit) openUnitInspector(id);
}
function selectDirectorVersion(version) {
  directorVersion = version;
  renderDirector();
  if (inspectedUnit === directorUnit) { inspectorVersion = version; renderInspector(); }
}
document.getElementById('actSelect').onchange = event => {
  selectedAct = event.target.value;
  renderDirector();
  if (inspectedUnit && directorUnit) openUnitInspector(directorUnit);
};

function deleteButton(file) {
  if (isOffline()) return '';
  return `<button class="media-delete" data-file="${esc(file)}" aria-label="删除 ${esc(file.split('/').pop())}" title="删除文件" onclick="confirmMediaDelete(this.dataset.file)">${icon('trash')}</button>`;
}

function confirmMediaDelete(file) {
  assetToDelete = file;
  document.getElementById('deleteMediaName').textContent = file;
  document.getElementById('deleteMediaDialog').showModal();
}
document.getElementById('deleteMediaConfirm').onclick = async () => {
  const project = currentSlug;
  const button = document.getElementById('deleteMediaConfirm');
  button.disabled = true;
  try {
    const r = await fetch('/api/delete-asset', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({project, file:assetToDelete})});
    if (!r.ok) return showResponseError(r, '删除失败');
    document.getElementById('deleteMediaDialog').close();
    if (currentSlug === project) { await load(); toast('文件已删除'); }
  } catch { toast('未能连接本地暗房'); }
  finally { button.disabled = false; }
};

function renderAssetLibrary() {
  const actors = state.manifest.entities?.actors || {};
  const picker = document.getElementById('audioActor');
  const selected = picker.value;
  picker.innerHTML = '<option value="">仅存入资产库</option>' + Object.entries(actors).map(([id,actor]) =>
    `<option value="${esc(id)}">${esc(actor.name || id)}</option>`).join('');
  picker.value = Object.hasOwn(actors, selected) ? selected : '';
  const stills = [
    ...(state.moodboard || []).map(item => [item, '情绪板']),
    ...(state.contact_sheets || []).map(item => [item, '拆片接触表']),
  ];
  const bases = Object.values(state.manifest.units || {}).filter(u => u.layer === 'entity' || u.layer === 'hero');
  const audio = state.audio_assets || [];
  document.getElementById('assetCount').textContent = `${stills.length + bases.length} 项视觉资产 · ${audio.length} 条干声`;
  document.getElementById('moodboardBox').innerHTML = stills.map(([item,kind]) => `<figure class="asset-thumb">
    <button class="asset-preview" data-zoom-src="${esc(fileUrl(item.file))}" data-zoom-caption="${esc(item.name)}" onclick="openZoomEl(this)"><img loading="lazy" src="${esc(fileUrl(item.file))}" alt="${esc(item.name)}"></button>
    <figcaption><div><strong>${esc(item.name)}</strong><small>${kind}</small></div>${deleteButton(item.file)}</figcaption></figure>`).join('')
    || '<p class="muted">上传情绪板，或在剧本页上传对标片生成接触表。</p>';
  document.getElementById('audioLibrary').innerHTML = audio.map(item => {
    const names = Object.entries(actors).filter(([,a]) => a.voice_profile?.ref_audio_path === item.file).map(([id,a]) => a.name || id);
    return `<div class="audio-row"><div><strong>${esc(item.name || item.file.split('/').pop())}</strong><small>${esc(names.join('、') || '未绑定角色')}</small></div>
      ${hasPlayableVideo(item.file) ? `<audio controls preload="none" src="${esc(fileUrl(item.file))}"></audio>` : '<span class="muted">完整离线包内可试听</span>'}${deleteButton(item.file)}</div>`;
  }).join('') || '<p class="muted">可上传 WAV、MP3、M4A、AAC、FLAC 或 OGG 干声。</p>';
  document.getElementById('baseLibrary').innerHTML = bases.map(u => {
    const file = latestFile(u);
    return `<button class="asset-thumb unit-thumb" data-unit="${esc(u.id)}" onclick="openUnitInspector(this.dataset.unit)">
      <span class="asset-preview">${file ? `<img loading="lazy" src="${esc(fileUrl(file))}" alt="">` : icon('image')}</span>
      <strong>${esc(u.title || u.id)}</strong><small>${esc(workLabel(u.layer))} · ${esc(workLabel(u.review_status))}</small></button>`;
  }).join('') || '<p class="muted">实体底座和定调帧会随剧目登记出现在这里。</p>';
}

async function showResponseError(response, label) {
  const data = await response.json().catch(() => ({}));
  const message = typeof data.error === 'string' ? data.error.trim() : '';
  toast(message && /[\u3400-\u9fff]/.test(message) ? label + ' · ' + message : label + '，请检查文件类型、大小和关联项目后重试。');
}

async function uploadMedia(kind, file, extra = {}) {
  if (!file || isOffline()) return;
  const labels = {audio: '参考干声', moodboard: '情绪板', video: '视频'};
  if (!Object.hasOwn(labels, kind)) return;
  if (kind === 'video' && file.size > 256 * 1024 * 1024) return toast('视频超过 256 MiB 上传上限');
  const project = currentSlug;
  const query = new URLSearchParams({project, filename:file.name});
  for (const [key, value] of Object.entries(extra)) if (value) query.set(key, value);
  try {
    const response = await fetch('/api/upload-' + kind + '?' + query, {method:'POST', body:file});
    if (!response.ok) return showResponseError(response, labels[kind] + '上传失败');
    if (currentSlug === project) { await load(); toast(labels[kind] + '已入库'); }
  } catch { toast('上传未完成，请检查本地暗房连接'); }
}

document.getElementById('moodUpload').onchange = e => { uploadMedia('moodboard', e.target.files[0]); e.target.value = ''; };
document.getElementById('audioUpload').onchange = e => {
  uploadMedia('audio', e.target.files[0], {actor_id:document.getElementById('audioActor').value});
  e.target.value = '';
};

function renderScreeningRoom() {
  const groups = new Set((state.videos?.clips || []).map(c => c.group).filter(Boolean));
  for (const act of Object.keys(state.manifest.acts || {})) groups.add('E' + act);
  const picker = document.getElementById('videoGroup');
  const selected = picker.value;
  picker.innerHTML = '<option value="">整片</option>' + [...groups].sort().map(g => `<option value="${esc(g)}">单镜 · ${esc(g)}</option>`).join('') + '<option value=":new">自定义单镜分组</option>';
  picker.value = groups.has(selected) || selected === ':new' ? selected : '';
  document.getElementById('groupNameLabel').hidden = picker.value !== ':new';
  renderVideos();
}
document.getElementById('videoGroup').onchange = event => {
  const label = document.getElementById('groupNameLabel');
  label.hidden = event.target.value !== ':new';
  if (!label.hidden) document.getElementById('groupName').focus();
};
document.getElementById('videoUpload').onchange = e => {
  const selected = document.getElementById('videoGroup').value;
  const group = selected === ':new' ? document.getElementById('groupName').value.trim() : selected;
  if (selected === ':new' && !group) toast('请先填写单镜分组名称');
  else uploadMedia('video', e.target.files[0], {group});
  e.target.value = '';
};

function openVideo(clip) {
  if (!clip) return;
  activateTab('videos');
  const cid = clip.clip_id || clip.name;
  const card = [...document.querySelectorAll('[data-video-card]')].find(el => el.dataset.clipId === cid);
  if (card) { card.setAttribute('tabindex','-1'); card.focus({preventScroll:true}); card.scrollIntoView({block:'center'}); }
}

document.getElementById('safeToggle').onclick = toggleSafeZone;
document.getElementById('ledgerScope').onchange = renderLedger;
document.getElementById('ledgerStatus').onchange = renderLedger;
document.getElementById('closeInspector').innerHTML = icon('x');
document.getElementById('player').addEventListener('close', () => clearTimeout(timer));

// A local review draft can change decisions. File availability stays tied to the exported snapshot.
function recomputePhase4Local() {
  if (!isOffline() || !state?.manifest) return;
  const manifest = state.manifest;
  const units = manifest.units || {};
  const files = new Set(state.available_version_files || Object.keys(EMBEDDED_ASSETS || {}));
  const check = act => {
    const blockers = manifest.project.script_locked ? [] : ['script-not-locked'];
    const shots = Object.values(units).filter(u => u.layer === 'shot' && (u.kind || 'image') === 'image' && (!act || workAct(u.act) === workAct(act)));
    if (!shots.length) blockers.push(act ? 'no-shot-keyframes:' + act : 'no-shot-keyframes');
    const required = new Set(['HERO-LOOKDEV', ...shots.map(u => u.id)]);
    const visited = new Set();
    const queue = [...required];
    while (queue.length) {
      const id = queue.pop();
      if (visited.has(id)) continue;
      visited.add(id);
      const unit = units[id];
      if (!unit) continue;
      if (unit.layer === 'entity') required.add(id);
      queue.push(...(unit.refs || []), ...(unit.depends_on || []));
    }
    for (const id of required) {
      const unit = units[id];
      if (!unit || unit.review_status !== 'approved' || unit.dirty || !unit.approved_version) blockers.push(id);
      else if (unit.lint_status !== 'PASS') blockers.push(id + ':lint');
      else if (!unit.versions?.some(v => v.version === unit.approved_version && files.has(String(v.file || '').replaceAll('\\','/')))) blockers.push(id + ':file-missing');
    }
    return {ready: blockers.length === 0, blockers};
  };
  const whole = check(null);
  state.phase4_ready = whole.ready;
  state.phase4_blockers = whole.blockers;
  for (const act of Object.keys(state.phase4_by_act || {})) state.phase4_by_act[act] = check(act);
}

let productionView = null;
function visualReviewControl(kind,target,version) {
  return `<div class="visual-review" data-kind="${esc(kind)}" data-target="${esc(target)}" data-version="${esc(version)}">
    <button type="button" onclick="runVisualReview(this)">${kind==='image'?'五项几何复核':'复核片段画面'}</button>
    <span role="status"></span></div>`;
}
async function runVisualReview(button) {
  const box=button.parentElement, output=box.querySelector('[role=status]');
  const payload={project:currentSlug,...box.dataset};
  button.disabled=true;
  output.textContent='正在独立复核画面…';
  try {
    let check=await productionPost('artifact-review',payload);
    while (check.status==='running' || check.status==='queued') {
      await new Promise(resolve=>setTimeout(resolve,3000));
      if (!box.isConnected || currentSlug!==payload.project) return;
      check=await readApi('/api/artifact-review?'+new URLSearchParams(payload),{cache:'no-store'});
    }
    output.textContent=[check.verdict,check.report || check.message].filter(Boolean).join(' · ');
  } catch(e) {output.textContent=e.message;}
  finally {button.disabled=false;}
}
const prepLabels = {bases:'准备角色和场景', hero:'准备定调图', shots:'编排本幕分镜', video:'编排视频片段'};
const genLabels = {idle:'待报价',quoted:'已报价',submitting:'正在提交',running:'正在生成',uncertain:'等待即梦确认',done:'已入库',failed:'未完成'};
function productionPost(path, payload) {
  return readApi('/api/' + path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
}
function productionAct(id) {
  const n = Number(byId(id).value);
  return Number.isInteger(n) && n >= 1 && n <= 99999 ? String(n).padStart(2,'0') : '';
}
function activeDesk(p) {
  return productionView === p && currentSlug === p.slug && view === 'create' && !isOffline();
}
function renderProductionDesk() {
  if (isOffline() || view !== 'create' || !currentSlug) return;
  const body = byId('productionBody');
  if (!state.manifest.project.script_locked) {
    productionView = null;
    body.innerHTML = '<p>先在剧本页起草并确认剧本，再准备角色和场景。</p><button type="button">打开剧本页</button>';
    body.querySelector('button').onclick = () => activateTab('script');
    return;
  }
  const act = productionAct('productionAct');
  if (!act) { productionView = null; body.textContent = '请输入 1 至 99999 的幕号。'; return; }
  if (productionView?.slug !== currentSlug || productionView.act !== act) {
    productionView = {slug:currentSlug, act, selected:'', job:{}, revision:null, message:''};
  }
  const p = productionView;
  if (p.revision !== state.revision && !p.working) {
    p.revision = state.revision;
    refreshDesk(p);
  } else if (!p.working) drawDesk(p);
}
async function fetchProduction(p,path,extra={}) {
  const query = new URLSearchParams({project:p.slug,act:p.act,...extra});
  return readApi('/api/' + path + '?' + query,{cache:'no-store'});
}
function deskTargets(p) {
  const items = Object.values(state.manifest.units || {}).filter(u=>['entity','hero','shot'].includes(u.layer) && (u.layer !== 'shot' || workAct(u.act) === p.act));
  return items.map(u=>({kind:'image',id:u.id,label:(u.title || u.id) + (u.review_status === 'approved' ? ' · 已定稿' : ''),unit:u}))
    .concat((p.episode?.segments || []).map(s=>({kind:'video',id:'E'+p.act+'/'+s,label:'视频片段 '+s})));
}
function targetOf(p, targets) {
  return targets.find(t=>t.id===p.selected) || targets.find(t=>!t.unit || t.unit.review_status !== 'approved') || targets[0];
}
async function refreshDesk(p) {
  if (p.working || !activeDesk(p)) return;
  p.working = true;
  drawDesk(p);
  try {
    [p.prep,p.episode] = await Promise.all([fetchProduction(p,'production-prepare'),fetchProduction(p,'production-episode')]);
    if (!activeDesk(p)) return;
    const t = targetOf(p,deskTargets(p));
    if (t) {
      p.selected = t.id;
      p.job = await fetchProduction(p,'generation-status',{kind:t.kind,target:t.id});
    } else p.job = {};
    p.message='';
  } catch(e) { p.message=e.message; }
  finally { p.working=false; if (activeDesk(p)) drawDesk(p); }
}
function drawDesk(p) {
  if (!activeDesk(p)) return;
  const body=byId('productionBody');
  body.replaceChildren();
  const row=(parent=body)=>{ const el=document.createElement('div'); el.className='production-line'; parent.append(el); return el; };
  const say=(parent,text)=>{ const el=document.createElement('span'); el.textContent=text; parent.append(el); return el; };
  function button(parent,label,action,disabled=false) {
    const b=document.createElement('button'); b.type='button'; b.textContent=label; b.disabled=disabled || !!p.working;
    b.onclick=action; parent.append(b); return b;
  }
  const run=async (path,params,job=false)=>{
    if (p.working || !activeDesk(p)) return;
    p.working=true; p.message='正在处理…'; drawDesk(p);
    try {
      const result=await productionPost(path,{...params,project:p.slug});
      if (!activeDesk(p)) return;
      if (job) p.job=result;
      else if (path==='production-prepare') p.prep=result;
      else p.episode={...p.episode,canvas:result};
      p.message=result.message || '';
      if (result.status==='done') {
        await load(p.slug);
        if (activeDesk(p)) p.prep=await fetchProduction(p,'production-prepare');
      }
    } catch(e) { p.message=e.message; }
    finally { p.working=false; if (activeDesk(p)) drawDesk(p); }
  };
  const nextStage=p.prep?.steps.find(step=>!step.done);
  if (nextStage?.reason && !nextStage.enabled) say(row(),nextStage.reason);
  const planning=row();
  for (const step of p.prep?.steps || []) {
    const label=prepLabels[step.stage] || step.stage;
    const b=button(planning,step.done ? label+' ✓' : label,()=>run('production-prepare',{stage:step.stage,act:p.act}),!step.enabled || p.prep.status==='running');
    if (step===nextStage && step.enabled) b.className='btn-accent';
    if (step.reason) b.title=step.reason;
  }
  if (p.prep?.message) say(row(),p.prep.message);
  if (p.episode?.canvas?.status === 'unbound') {
    const cloud=row();
    button(cloud,'新建本剧即梦个人画布',()=>run('production-canvas',{canvas_id:''}));
    button(cloud,'绑定已有个人画布',()=>{
      const id=window.prompt('输入即梦画布网址中的 projectId 数字编号');
      if (id?.trim()) run('production-canvas',{canvas_id:id.trim()});
    });
  }
  const targets=deskTargets(p);
  const t=targetOf(p,targets);
  if (t) {
    const media=row();
    const selector=document.createElement('select');
    selector.setAttribute('aria-label','要制作的素材或片段'); media.append(selector);
    for (const item of targets) selector.add(new Option(item.label,item.id));
    selector.value=t.id; selector.disabled=!!p.working;
    selector.onchange=()=>{p.selected=selector.value; p.job={}; refreshDesk(p);};
    if (p.episode?.canvas?.status==='bound') {
      const args={kind:t.kind,target:t.id};
      const j=p.job || {};
      const status=j.status || 'idle';
      if (['idle','done','failed'].includes(status)) {
        button(media,status==='done'?'重新报价':'获取即梦报价',()=>run('generation-quote',args,true));
      } else if (status==='quoted') {
        say(media,`预计 ${j.credits} 积分 · 余额 ${j.balance} 积分`);
        button(media,`确认花费 ${j.credits} 积分并生成`,()=>run('generation-confirm',{...args,quote_id:j.quote_id},true));
      } else {
        button(media,'查询生成结果',()=>run('generation-poll',args,true));
      }
      say(media,j.message || genLabels[status] || status);
    }
    if (t.kind==='image' && t.unit.versions?.length) button(media,'查看并挑片',()=>openUnitInspector(t.id));
    if (t.kind==='video') button(media,'到放映厅听审',()=>activateTab('videos'));
  }
  if (p.episode?.segments?.length) button(row(),'前往放映厅合成粗剪',()=>{ byId('roughAct').value=Number(p.act); activateTab('videos'); });
  if (p.message) say(row(),p.message).setAttribute('role','status');
  if (!p.prep && !p.working) button(row(),'重新读取制作状态',()=>refreshDesk(p));
}
setInterval(async ()=>{
  const p=productionView;
  if (!p || document.hidden || !activeDesk(p) || p.working) return;
  if (p.prep?.status==='running' || p.prep?.status==='queued') {
    await refreshDesk(p);
    if (activeDesk(p) && p.prep?.status==='done') await load(p.slug);
  } else if (['running','submitting'].includes(p.job?.status)) {
    const t=targetOf(p,deskTargets(p)); if (!t) return;
    p.working=true;
    drawDesk(p);
    try {
      p.job=await productionPost('generation-poll',{project:p.slug,kind:t.kind,target:t.id});
      if (activeDesk(p) && p.job.status==='done') await load(p.slug);
    } catch(e) {p.message=e.message;}
    finally {p.working=false; if (activeDesk(p)) drawDesk(p);}
  }
}, 4000);
async function composeCurrentAct() {
  const slug=currentSlug, act=productionAct('roughAct'), b=byId('composeRough'), result=byId('roughResult');
  if (!act) {result.textContent='请输入 1 至 99999 的幕号。'; return;}
  b.disabled=true; result.textContent='正在检查已通过的片段并拼接…';
  try {
    const data=await productionPost('rough-cut',{project:slug,act});
    if (currentSlug!==slug || productionAct('roughAct')!==act) return;
    await load(slug);
    if (currentSlug!==slug || productionAct('roughAct')!==act) return;
    const link=document.createElement('a'); link.href=fileUrl(data.file); link.download=data.file.split('/').pop(); link.textContent='下载本幕粗剪';
    result.replaceChildren(link);
  } catch(e) { if (currentSlug===slug && productionAct('roughAct')===act) result.textContent=e.message; }
  finally {b.disabled=false;}
}
bindShell();
