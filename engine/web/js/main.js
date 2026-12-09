import { bindActions } from './actions.js';
import { hasEditedField, load, pollRevision, postWorkshop, uploadMedia } from './api.js';
import { views } from './bindings.js';
import { icon } from './icons.js';
import { bindModalsControls, openFastReview, showHandoff, syncSafeButtons, toggleSafeZone } from './modals.js';
import { bindScribbleControls } from './scribble.js';
import {
  activeReplica,
  approvedStill,
  byId,
  chooseVersion,
  copyText,
  fileUrl,
  getCachedAnalysis,
  readableScript,
  refAnalysisCache,
  safeMarginStyle,
  session,
  toast,
  viewNames,
  workAct,
} from './store.js';
import {
  captureReplicaDraft,
  createReplicaFromBreakdown,
  renderActiveReplicaBanner,
  renderReplicaPanel,
} from './views/adaptation.js';
import {
  bindAssetsControls,
  renderAssetLibrary,
  submitReview,
  uploadImage,
  uploadReferenceVideo,
} from './views/assets.js';
import { StudioCanvas, unitDisplayName } from './views/canvas.js';
import {
  bindDirectorControls,
  closeUnitInspector,
  openUnitInspector,
  renderDirector,
  renderInspector,
  selectDirectorUnit,
} from './views/director.js';
import {
  closeMenus,
  configureReferenceField,
  filterProjects,
  projectStage,
  renderGallery,
  saveProjectForm,
  showProjectDialog,
} from './views/gallery.js';
import { copyUnitPrompt, renderLedger } from './views/ledger.js';
import { bindReaderControls, readLatest, resetReader } from './views/reader.js';
import { bindVideosControls, buildVideoAgentSummary, openVideo, renderScreeningRoom } from './views/videos.js';
import { renderScriptRoom } from './views/workshop.js';
import {
  collectBriefFromDom,
  collectOutlineFromDom,
  lockProjectScript,
  renderQaBanner,
  saveProjectScript,
  scriptCheckMessage,
  toggleScriptEdit,
} from './views/workshop-editor.js';

function resolveDefaultView() {
  return projectStage({script_locked:session.projectData.manifest.project.script_locked,
    hero_approved:approvedStill(session.projectData.manifest.units?.['HERO-LOOKDEV']), final_count:session.projectData.videos?.finals?.length});
}

export function topOfWork() { byId('workContent').scrollTop = 0; }

export function scriptPage(sub, step) {
  session.makingTools = true;
  if (sub === 'workshop') {
    session.showGeneratedScript = step === 3 || (!step && Boolean(session.scriptEditDraft || readableScript()));
    if (!step && session.scriptEditDraft) session.scriptEditMode = true;
  }
  session.view = 'script';
  session.scriptSubView = sub;
  if (step && session.projectData.script_workshop) session.projectData.script_workshop.step = step;
  render();
  topOfWork();
}

export function computeNextStep() {
  const m = session.projectData.manifest;
  const stage = resolveDefaultView();
  const prefix = '请协助《' + m.project.title + '》：';
  const ws = session.projectData.script_workshop || {};
  const step = (label, hint, prompt, run) => ({label, hint, prompt, run:run || (()=>showHandoff(prompt))});
  if (stage === 'videos') {
    const clips = [...(session.projectData.videos.finals || []), ...(session.projectData.videos.clips || [])];
    const issue = clips.find(c=>['revise','reshoot'].includes(c.review?.status));
    if (issue) return step('跟进视频修改','已有听审批注',buildVideoAgentSummary());
    const target = clips.find(c=>c.review?.status !== 'approved') || clips[0];
    return step(target.review?.status === 'approved' ? '查看定稿成片' : '观看并听审成片',
      '视频已入库', prefix+'整理最新审片意见和剪映终剪所需素材。', ()=>openVideo(target));
  }
  if (stage === 'script') {
    if (session.view === 'script' && session.scriptSubView === 'workshop' && session.scriptEditMode)
      return step('保存剧本修改','正在编辑正文',prefix+'协助整理并检查剧本正文。',saveProjectScript);
    if (ws.saved_draft) {
      const canEdit = session.view === 'script' && session.scriptSubView === 'workshop' && byId('generatedScript');
      return step(canEdit ? '修改这版剧本' : '查看已生成的剧本','上次保存的草稿仍在',ws.handoff_prompts?.script,
        ()=>canEdit ? toggleScriptEdit() : scriptPage('workshop',3));
    }
    if (ws.pending_draft)
      return step('审阅候选剧本','新稿已就绪',ws.handoff_prompts?.script,()=>scriptPage('workshop',3));
    if (session.projectData.script_pack?.has_body) {
      const reading = session.view === 'script' && session.scriptSubView === 'workshop' && (session.showGeneratedScript || ws.step === 3);
      return step(reading ? '确认定稿并锁本' : '审阅定稿剧本','正文已保存',prefix+'按当前正文检查人物、场景和分幕节奏，等我确认锁本。',
        ()=>reading ? lockProjectScript() : scriptPage('workshop',3));
    }
    if (session.view === 'script' && session.scriptSubView === 'breakdown' && session.replicaDraft?.dirty && session.replicaDraft.profile !== 'free') {
      const route = session.replicaDraft.profile === 'reskin' ? '换设定复刻' : '原味复刻';
      return step('保存并交给 AI 助手',route+'要求待保存',
        prefix+'按'+route+'的要求起草剧本。\n'+session.replicaDraft.note,()=>createReplicaFromBreakdown(session.replicaDraft.file));
    }
    if (activeReplica()) return step('交接复刻要求','复刻要求已保存',activeReplica().handoff_prompt);
    const file = session.selectedRefFile || session.projectData.reference_videos?.[0]?.file;
    if (file && !ws.brief?.premise && !ws.brief?.direction_id && !ws.outline && session.scriptSubView !== 'workshop') {
      const done = session.projectData.reference_breakdowns?.[file]?.has_breakdown || getCachedAnalysis(file)?.breakdown;
      return step(done ? '选择创作方式' : '查看参考片', done ? '参考片已拆解' : '从原片梳理镜头与节奏',
        getCachedAnalysis(file)?.handoff_prompt || prefix+'拆解参考片并整理可供选择的改编方向。',
        ()=>{scriptPage('breakdown'); if (done) byId('replicaPanel')?.scrollIntoView({block:'start'});});
    }
    if (session.view === 'script' && byId('wsPremise')?.value.trim() && [...byId('scriptContainer').querySelectorAll('input,select,textarea')].some(hasEditedField))
      return step('保存创作简报','故事点子待保存',ws.handoff_prompts?.outline,()=>postWorkshop({action:'save_brief',brief:collectBriefFromDom()},'创作简报已保存'));
    if (ws.outline) {
      if (session.view !== 'script' || !byId('olLogline'))
        return step('审阅故事蓝图','大纲已就绪',ws.handoff_prompts?.script,()=>scriptPage('workshop',2));
      if (session.outlineDraftDirty || [...byId('scriptContainer').querySelectorAll('input,select,textarea')].some(hasEditedField))
        return step('保存故事蓝图','蓝图尚有修改',ws.handoff_prompts?.script,()=>postWorkshop({action:'save_outline',outline:collectOutlineFromDom()},'故事蓝图已保存'));
      return step('交给 AI 助手写剧本','故事蓝图已保存',ws.handoff_prompts?.script);
    }
    if (ws.brief?.premise) return step('交给 AI 助手起草蓝图','创作简报已保存',ws.handoff_prompts?.outline);
    return step('填写故事点子','从一句话开始',prefix+'和我一起确定故事、人物与情绪基调。',()=>{
      if (session.view !== 'script' || !byId('wsPremise')) scriptPage('workshop',1);
      byId('wsPremise')?.focus({preventScroll:true});
    });
  }
  if (stage === 'assets') {
    const tr = m.treatments || {};
    const hero = m.units?.['HERO-LOOKDEV'];
    if ((tr.proposals || []).length && !tr.selected_id) {
      return step('先盲选视听定调','第 1 步：盲选定调 → 再审底座与 HERO',
        prefix+'请根据我的盲选样片偏好锁定风格句与镜头基线，再出 A 级底座与真 HERO。',()=>activateTab('assets'));
    }
    if (tr.rematch_requested && !approvedStill(hero)) {
      return step('查看混搭样片','已发起混搭重出 → 再审底座与 HERO',
        tr.rematch_handoff_prompt || (prefix+'请按混搭意见补出第 2 轮混搭样片。'),()=>activateTab('assets'));
    }
    if (hero?.versions?.some(v=>session.projectData.available_version_files?.includes(v.file))) return step('挑选真 HERO 定调图','第 2 步：底座与 HERO 验光',
      prefix+'整理全片定调图的候选版本和我的挑片意见。',()=>{activateTab('assets');openUnitInspector(hero.id);});
    return step('准备底座与真 HERO','第 1 步定调完成 → 第 2 步 A 级底座与 HERO 验光',prefix+'先出 A 级核心主角与主空间底座，再合成真实 HERO-LOOKDEV 交给我验光。');
  }
  const act = session.selectedAct || workAct(Object.keys(m.acts || {})[0] || '01');
  const clips = (session.projectData.videos?.clips || []).filter(c=>workAct(c.group) === act);
  if (clips.length) {
    const issue = clips.find(c=>['revise','reshoot'].includes(c.review?.status));
    if (issue) return step('跟进本幕修改','第 '+act+' 幕已有听审批注',buildVideoAgentSummary());
    const pendingClip = clips.find(c=>c.review?.status !== 'approved');
    if (pendingClip) return step('听审本幕片段','第 '+act+' 幕已有视频',prefix+'整理本幕供我亲耳审阅的视频和已有批注。',()=>openVideo(pendingClip));
    return step('查看本幕成片进度','第 '+act+' 幕已有通过听审的片段',prefix+'核对本幕编排表与已通过的片段，补齐后交给剪映终剪。',()=>{
      activateTab('videos');
    });
  }
  const shots = (session.projectData.storyboard || []).map(s=>m.units[s.id] || s).filter(s=>workAct(s.act || '01') === act);
  const pending = shots.find(s=>!approvedStill(s));
  const gate = session.projectData.phase4_by_act?.[act];
  if (gate?.ready) return step('制作本幕视频','第 '+act+' 幕静帧检查已通过',prefix+'请专家 2 根据第 '+act+' 幕已过审的关键帧编排视频，先出 720p，保留人声与实景音效。');
  if (pending?.versions?.some(v=>session.projectData.available_version_files?.includes(v.file)))
    return step('挑选本幕画面','第 '+act+' 幕有画面待审',prefix+'整理本幕候选画面和我的挑片意见。',()=>{
      session.creationMode='director'; activateTab('create'); selectDirectorUnit(pending.id); openUnitInspector(pending.id);
    });
  if (shots.length && !pending) return step('查看开拍条件','本幕画面已选定',prefix+'检查本幕所需底图、文件和检查结果，列出待补项。',()=>activateTab('ledger'));
  return step(shots.length ? '准备本幕画面' : '编排本幕分镜','第 '+act+' 幕 · 全片定调已通过',
    prefix+'请专家 1 按已定稿的风格与剧本编排第 '+act+' 幕，补齐待选的静态画面，再交给我挑片。');
}

export function renderNextActionBar() {
  const next = session.makingTools ? computeNextStep() : null;
  const ws = session.projectData.script_workshop || {};
  const locked = session.projectData.manifest.project.script_locked;
  const script = ws.reader?.candidate || (!locked && ws.reader?.formal);
  const unit = Object.values(session.projectData.manifest.units || {}).find(u => !approvedStill(u) && chooseVersion(u));
  const clip = [...(session.projectData.videos?.finals || []), ...(session.projectData.videos?.clips || [])].find(c => !c.review?.status || c.review.status === 'pending');
  const primary = byId('nextAction');
  byId('nextStage').textContent = '';
  const tr = session.projectData.manifest.treatments || {};
  const needBlind = locked && (tr.proposals || []).length && !tr.selected_id;
  const needHero = locked && !approvedStill(session.projectData.manifest.units?.['HERO-LOOKDEV']);
  byId('nextHint').textContent = script ? (locked ? '追加幕 ' : '剧本 ') + script.version + ' 待你定稿'
    : needBlind ? '闸 2 第 1 步：先盲选视听定调 → 再审底座与 HERO'
    : needHero ? '闸 2 第 2 步：审阅 A 级底座与真实 HERO-LOOKDEV 验光'
    : unit ? unitDisplayName(unit,session.projectData.manifest.entities) + ' 有画面待选'
    : clip ? '有视频待你听审'
    : locked ? '剧本已定稿' : '等待第一版剧本';
  primary.hidden = !(script || needBlind || unit || clip) || (script && session.view === 'script' && !session.makingTools);
  primary.textContent = script ? '查看剧本' : needBlind ? '去盲选定调' : unit ? '查看画面' : '查看视频';
  primary.onclick = () => { if (script) {activateTab('script'); if (locked) readLatest(true);} else if (needBlind) {activateTab('assets');} else if (unit) {activateTab(unit.layer === 'shot' ? 'create' : 'assets'); openUnitInspector(unit.id);} else if (clip) openVideo(clip); };
  byId('showHandoff').onclick = ()=>showHandoff(next?.prompt || '');
}

export function activateTab(name) {
  session.makingTools = false;
  byId("quoteSelection").hidden = true;
  session.view = ({story:'create',prompts:'create',review:'create'}[name] || name);
  if (!(session.view in viewNames)) session.view = 'create';
  if (name === 'story') session.creationMode = 'director';
  closeUnitInspector(false);
  render();
  topOfWork();
}

export function render() {
  const workspace = Boolean(session.currentSlug && session.projectData?.manifest);
  byId('gallery').hidden = workspace;
  byId('workspaceShell').hidden = !workspace;
  document.title = workspace ? session.projectData.manifest.project.title + ' · 电影暗房' : '电影暗房 · 项目大厅';
  if (!workspace) {
    for (const media of document.querySelectorAll('#workContent audio, #workContent video')) media.pause();
    renderGallery();
    return;
  }
  byId('currentTitle').textContent = session.projectData.manifest.project.title;
  byId('projectFormat').textContent = session.projectData.platform?.aspect_ratio || '';
  for (const button of document.querySelectorAll('[data-view]')) {
    const selected = button.dataset.view === session.view;
    button.classList.toggle('active',selected);
    button.setAttribute('aria-current',selected ? 'page' : 'false');
  }
  for (const id of Object.keys(viewNames)) byId(id).hidden = id !== session.view;
  for (const media of document.querySelectorAll('.work-panel[hidden] video, .work-panel[hidden] audio')) media.pause();
  for (const button of document.querySelectorAll('[data-mode]')) {
    const selected = button.dataset.mode === session.creationMode;
    button.classList.toggle('active',selected);
    button.setAttribute('aria-pressed',String(selected));
  }
  byId('pipelineCanvas').hidden = session.creationMode !== 'canvas';
  byId('story').hidden = session.creationMode !== 'director';
  renderWorkbench(session.view);
  if (session.view === 'create' && session.creationMode === 'canvas') {
    StudioCanvas.render(byId('pipelineCanvas'),session.projectData,{
      fileUrl,openUnit:openUnitInspector,openScript:()=>activateTab('script'),
      openVideo:clip=>clip ? openVideo(clip) : activateTab('videos'),copyPrompt:copyUnitPrompt,fastReview:openFastReview,
      approve:(id,v)=>submitReview(id,'approved',v),uploadImage,uploadReference:uploadReferenceVideo,
      uploadVideo:(file,group)=>uploadMedia('video',file,{group}), notify:toast
    });
  }
  if (session.view !== 'script') renderNextActionBar();
}

export async function openProject(slug, initialView=null, initialScriptSub=null) {
  if (session.currentSlug !== slug) resetWorkbench();
  session.scriptSubView = initialScriptSub;
  session.creationMode = 'director';
  await load(slug, false, initialView);
  topOfWork();
}

export async function returnHome() {
  resetWorkbench();
  await load(null);
}

export function shellAction(task) { Promise.resolve().then(task).catch(e=>toast(e.message || '操作失败，请重试')); }

function bindShell() {
  byId('workContent').addEventListener('focusin',({target})=>{
    if (target.tagName === 'SELECT' && target.dataset.initialValue === undefined) target.dataset.initialValue = target.value;
  });
  byId('workContent').addEventListener('change',({target})=>{
    if (target.tagName === 'SELECT') target.dataset.edited = 'true';
  });
  byId('workContent').addEventListener('input',({target})=>{
    if (target.id === 'scriptEditorBox' && session.scriptEditDraft) session.scriptEditDraft.text = target.value;
    if (target.closest('#replicaPanel')) captureReplicaDraft();
    if (session.view === 'script' && target.closest('.ws-main,#replicaPanel')) renderNextActionBar();
  });
  for (const el of document.querySelectorAll('[data-icon]')) el.innerHTML = icon(el.dataset.icon);
  byId('projectSearch').oninput = filterProjects;
  byId('aspectFilter').onchange = filterProjects;
  byId('npMode').onchange = configureReferenceField;
  byId('projectForm').onsubmit = saveProjectForm;
  byId('projectDialog').addEventListener('cancel',e=>{ if (session.projectSaving) e.preventDefault(); });
  byId('projectDialog').addEventListener('close',()=>{ if (session.dialogAction==='create' && session.dialogSlug && !session.currentSlug && !session.projectSaving) shellAction(()=>load(null)); });
  byId('homeBtn').onclick = byId('breadcrumbHome').onclick = ()=>shellAction(returnHome);
  byId('copyInstruction').onclick = ()=>copyText(byId('agentText').textContent,'指令已复制，贴给当前对话里的 AI 助手即可');
  byId('lockFill').onclick = ()=>{ byId('lockConfirmDialog').close(); if (!session.scriptEditMode) toggleScriptEdit(true); };
  byId('lockAnyway').onclick = ()=>{ byId('lockConfirmDialog').close(); shellAction(()=>lockProjectScript(true)); };
  document.addEventListener('click',event=>{
    const button = event.target.closest('button');
    if (!button?.closest('.card-menu') && !button?.matches('.card-more')) closeMenus();
    if (!button) return;
    if (button.dataset.close) byId(button.dataset.close).close();
    if (button.dataset.launch && session.projectData) showProjectDialog('create',null,button.dataset.launch);
    if (button.dataset.view) activateTab(button.dataset.view);
    if (button.dataset.scriptSub) scriptPage(button.dataset.scriptSub);
    if (button.dataset.mode) { session.creationMode = button.dataset.mode; render(); }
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
  window.addEventListener('pointerdown',()=>{session.pointerBusy=true;},true);
  for (const name of ['pointerup','pointercancel','blur']) window.addEventListener(name,()=>{session.pointerBusy=false; session.dropping=false;},true);
  document.addEventListener('dragover',()=>{session.dropping=true;});
  for (const name of ['drop','dragend']) window.addEventListener(name,()=>{session.dropping=false;},true);
  document.addEventListener('dragleave',e=>{ if (!e.relatedTarget) session.dropping=false; });
  shellAction(async () => {
    const project = new URLSearchParams(location.search).get('project');
    if (project && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(project)) {
      try {
        await openProject(project, Object.hasOwn(viewNames,location.hash.slice(1)) ? location.hash.slice(1) : null);
        return;
      } catch { toast('这部剧目暂时无法打开，已返回项目大厅'); }
    }
    await load();
  });
  setInterval(pollRevision,2500);
}

function resetWorkbench() {
  resetReader();
  session.makingTools = false;
  session.scriptEditDraft = null;
  session.showGeneratedScript = false;
  const notice = byId('toast');
  clearTimeout(notice._t);
  notice.style.display = 'none';
  session.lastManualToastAt = -Infinity;
  session.selectedAct = session.directorUnit = session.directorVersion = null;
  session.activeShots = [];
  session.scriptEditMode = false;
  session.scriptSubView = null;
  session.selectedRefFile = '';
  session.breakdownEditMode = false;
  session.breakdownMdMode = false;
  session.bdFactFormOpen = false;
  session.bdFactDirty = false;
  session.preservedCustomNotice = null;
  session.outlineDraftDirty = false;
  session.replicaDraft = null;
  session.routeSaving = false;
  session.lastScriptPage = '';
  session.refDrawerOpen = false;
  session.workshopCandidateTab = 'preview';
  session.workshopVersionDiff = null;
  session.directorReplicaCompare = true;
  session.directorReplicaRefId = '';
  refAnalysisCache.clear();
  clearTimeout(session.timer);
  closeUnitInspector(false);
  const body = document.getElementById('inspectorBody');
  body.replaceChildren();
  delete body.dataset.unit;
  document.getElementById('ledgerScope').value = 'all';
  document.getElementById('ledgerStatus').value = 'all';
  for (const dialog of document.querySelectorAll('#workspaceShell dialog')) {
    if (dialog.open) dialog.close();
  }
}

function renderWorkbench(view) {
  if (!session.projectData?.manifest) return;
  if (view === 'script' || !view) renderScriptRoom();
  if (view === 'assets' || !view) renderAssetLibrary();
  if (view === 'create' || !view) renderDirector();
  if (view === 'videos' || !view) renderScreeningRoom();
  if (view === 'ledger' || !view) renderLedger();
  if (session.inspectedUnit) renderInspector();
  for (const id of ['playerSafeInner', 'lightboxSafeInner']) {
    document.getElementById(id).style.cssText = safeMarginStyle();
  }
  syncSafeButtons();
}

export function bindMainControls() {
  document.getElementById('safeToggle').onclick = toggleSafeZone;
  document.getElementById('ledgerScope').onchange = renderLedger;
  document.getElementById('ledgerStatus').onchange = renderLedger;
  document.getElementById('closeInspector').innerHTML = icon('x');
  document.getElementById('player').addEventListener('close', () => clearTimeout(session.timer));
}

Object.assign(views, {
  activateTab,
  closeUnitInspector,
  collectOutlineFromDom,
  computeNextStep,
  openProject,
  render,
  renderActiveReplicaBanner,
  renderNextActionBar,
  renderQaBanner,
  renderReplicaPanel,
  renderScriptRoom,
  returnHome,
  scriptCheckMessage,
  scriptPage,
  shellAction,
  topOfWork,
});
bindMainControls();
bindModalsControls();
bindDirectorControls();
bindVideosControls();
bindAssetsControls();
bindScribbleControls();
bindReaderControls();
bindActions();
bindShell();
