let state = null;
let currentSlug = null;
let view = 'script';
let creationMode = 'director';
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
const viewNames = {script:'剧本', assets:'角色与定调', create:'分镜', videos:'视频与成片', ledger:'项目体检'};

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
  const counts = galleryStageLabel(project);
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
      const createdMode = byId('npMode').value;
      byId('projectDialog').close();
      await openProject(dialogSlug,'script',createdMode === 'reference' ? 'breakdown' : 'workshop');
      if (intake) toast(intake.status === 'ok' ? '对标片已入库，拉片完成' : '对标片已入库，自动拉片未完成。可在对标拉片室一键抽取镜头证据。');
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
function projectStage(progress) {
  if (progress.final_count) return 'videos';
  if (!progress.script_locked) return 'script';
  return progress.hero_approved ? 'create' : 'assets';
}
function galleryStageLabel(project) {
  switch (projectStage(project)) {
    case 'script': return project.has_script_body ? '剧本待定稿' : project.ref_video_count ? '参考片创作中' : '待写剧本';
    case 'assets': return '角色与定调';
    case 'create': return project.shot_count ? `分镜 ${project.approved_shots}/${project.shot_count} 镜定稿` : '待编排分镜';
    case 'videos': return `已有 ${project.final_count} 部成片`;
  }
}
function approvedStill(unit) {
  if (!unit || unit.review_status !== 'approved' || unit.dirty) return false;
  const record = unit.versions?.find(v=>v.version === unit.approved_version);
  return Boolean(record?.file && (!state.available_version_files || state.available_version_files.includes(record.file)));
}
function resolveDefaultView() {
  return projectStage({script_locked:state.manifest.project.script_locked,
    hero_approved:approvedStill(state.manifest.units?.['HERO-LOOKDEV']), final_count:state.videos?.finals?.length});
}
function topOfWork() { byId('workContent').scrollTop = 0; }
function scriptPage(sub, step) {
  makingTools = true;
  if (sub === 'workshop') {
    showGeneratedScript = step === 3 || (!step && Boolean(scriptEditDraft || readableScript()));
    if (!step && scriptEditDraft) scriptEditMode = true;
  }
  view = 'script';
  scriptSubView = sub;
  if (step && state.script_workshop) state.script_workshop.step = step;
  render();
  topOfWork();
}
function showHandoff(prompt) {
  byId('agentText').textContent = prompt;
  byId('syncHint').textContent = isOffline() ? '当前是离线审片包，回到本机暗房查看助手保存的作品。' : '助手保存作品后，回到暗房即可自动同步。';
  if (!byId('handoffDialog').open) byId('handoffDialog').showModal();
}
function computeNextStep() {
  const m = state.manifest;
  const stage = resolveDefaultView();
  const prefix = '请协助《' + m.project.title + '》：';
  const ws = state.script_workshop || {};
  const step = (label, hint, prompt, run) => ({label, hint, prompt, run:run || (()=>showHandoff(prompt))});
  if (stage === 'videos') {
    const clips = [...(state.videos.finals || []), ...(state.videos.clips || [])];
    const issue = clips.find(c=>['revise','reshoot'].includes(c.review?.status));
    if (issue) return step('跟进视频修改','已有听审批注',buildVideoAgentSummary());
    const target = clips.find(c=>c.review?.status !== 'approved') || clips[0];
    return step(target.review?.status === 'approved' ? '查看定稿成片' : '观看并听审成片',
      '视频已入库', prefix+'整理最新审片意见和剪映终剪所需素材。', ()=>openVideo(target));
  }
  if (stage === 'script') {
    if (view === 'script' && scriptSubView === 'workshop' && scriptEditMode)
      return step('保存剧本修改','正在编辑正文',prefix+'协助整理并检查剧本正文。',saveProjectScript);
    if (ws.saved_draft) {
      const canEdit = view === 'script' && scriptSubView === 'workshop' && byId('generatedScript') &&
        !isOffline() && ws.active_job?.status !== 'running';
      return step(canEdit ? '修改这版剧本' : '查看已生成的剧本','上次保存的草稿仍在',ws.handoff_prompts?.script,
        ()=>canEdit ? toggleScriptEdit() : scriptPage('workshop',3));
    }
    if (ws.active_job?.kind === 'script' && ws.active_job.status === 'ready')
      return step('审阅候选剧本','新稿已就绪',ws.handoff_prompts?.script,()=>scriptPage('workshop',3));
    if (state.script_pack?.has_body) {
      const reading = view === 'script' && scriptSubView === 'workshop' && (isOffline() || showGeneratedScript || ws.step === 3);
      return step(reading ? '确认定稿并锁本' : '审阅定稿剧本','正文已保存',prefix+'按当前正文检查人物、场景和分幕节奏，等我确认锁本。',
        ()=>reading ? lockProjectScript() : scriptPage('workshop',3));
    }
    if (ws.active_job?.status === 'running') return step('查看起草进度','AI 助手正在起草',ws.handoff_prompts?.script,()=>scriptPage('workshop',ws.step));
    if (!isOffline() && view === 'script' && scriptSubView === 'breakdown' && replicaDraft?.dirty && replicaDraft.profile !== 'free') {
      const route = replicaDraft.profile === 'reskin' ? '换设定复刻' : '原味复刻';
      return step(state.capabilities?.codex ? '保存并起草复刻剧本' : '保存并交给 AI 助手',route+'要求待保存',
        prefix+'按'+route+'的要求起草剧本。\n'+replicaDraft.note,()=>createReplicaFromBreakdown(replicaDraft.file));
    }
    if (activeReplica()) return step('交接复刻要求','复刻要求已保存',activeReplica().handoff_prompt);
    if (isOffline()) return step('查看剧本草稿','离线审片',prefix+'和我一起完善剧本。',()=>scriptPage('workshop',3));
    const file = selectedRefFile || state.reference_videos?.[0]?.file;
    if (file && !ws.brief?.premise && !ws.brief?.direction_id && !ws.outline && scriptSubView !== 'workshop') {
      const done = state.reference_breakdowns?.[file]?.has_breakdown || getCachedAnalysis(file)?.breakdown;
      return step(done ? '选择创作方式' : '查看参考片', done ? '参考片已拆解' : '从原片梳理镜头与节奏',
        getCachedAnalysis(file)?.handoff_prompt || prefix+'拆解参考片并整理可供选择的改编方向。',
        ()=>{scriptPage('breakdown'); if (done) byId('replicaPanel')?.scrollIntoView({block:'start'});});
    }
    if (view === 'script' && byId('wsPremise')?.value.trim() && [...byId('scriptContainer').querySelectorAll('input,select,textarea')].some(hasEditedField))
      return step('保存创作简报','故事点子待保存',ws.handoff_prompts?.outline,()=>postWorkshop({action:'save_brief',brief:collectBriefFromDom()},'创作简报已保存'));
    if (ws.outline) {
      if (view !== 'script' || !byId('olLogline'))
        return step('审阅故事蓝图','大纲已就绪',ws.handoff_prompts?.script,()=>scriptPage('workshop',2));
      if (outlineDraftDirty || [...byId('scriptContainer').querySelectorAll('input,select,textarea')].some(hasEditedField))
        return step('保存故事蓝图','蓝图尚有修改',ws.handoff_prompts?.script,()=>postWorkshop({action:'save_outline',outline:collectOutlineFromDom()},'故事蓝图已保存'));
      return step('起草拍摄剧本','故事蓝图已保存',ws.handoff_prompts?.script,
        state.capabilities?.codex ? ()=>postWorkshop({action:'generate_script',outline:ws.outline},'已提交剧本起草') : undefined);
    }
    if (ws.brief?.premise) return step('起草故事蓝图','创作简报已保存',ws.handoff_prompts?.outline,
      state.capabilities?.codex ? ()=>postWorkshop({action:'generate_outline',brief:ws.brief},'已提交大纲起草') : undefined);
    return step('填写故事点子','从一句话开始',prefix+'和我一起确定故事、人物与情绪基调。',()=>{
      if (view !== 'script' || !byId('wsPremise')) scriptPage('workshop',1);
      byId('wsPremise')?.focus({preventScroll:true});
    });
  }
  if (stage === 'assets') {
    const hero = m.units?.['HERO-LOOKDEV'];
    if (hero?.versions?.some(v=>state.available_version_files?.includes(v.file))) return step('挑选全片定调图','已有定调图待挑选',
      prefix+'整理全片定调图的候选版本和我的挑片意见。',()=>{activateTab('assets');openUnitInspector(hero.id);});
    return step('准备全片定调图','剧本已锁定',prefix+'根据锁定的剧本整理角色与场景底图、情绪板和全片定调图，交给我挑选。');
  }
  const act = selectedAct || workAct(Object.keys(m.acts || {})[0] || '01');
  const clips = (state.videos?.clips || []).filter(c=>workAct(c.group) === act);
  if (clips.length) {
    const issue = clips.find(c=>['revise','reshoot'].includes(c.review?.status));
    if (issue) return step('跟进本幕修改','第 '+act+' 幕已有听审批注',buildVideoAgentSummary());
    const pendingClip = clips.find(c=>c.review?.status !== 'approved');
    if (pendingClip) return step('听审本幕片段','第 '+act+' 幕已有视频',prefix+'整理本幕供我亲耳审阅的视频和已有批注。',()=>openVideo(pendingClip));
    return step('查看本幕成片进度','第 '+act+' 幕已有通过听审的片段',prefix+'核对本幕编排表与已通过的片段，补齐后交给剪映终剪。',()=>{
      byId('roughAct').value=Number(act); activateTab('videos');
    });
  }
  const shots = (state.storyboard || []).map(s=>m.units[s.id] || s).filter(s=>workAct(s.act || '01') === act);
  const pending = shots.find(s=>!approvedStill(s));
  const gate = state.phase4_by_act?.[act];
  if (gate?.ready) return step('制作本幕视频','第 '+act+' 幕静帧检查已通过',prefix+'请专家 2 根据第 '+act+' 幕已过审的关键帧编排视频，先出 720p，保留人声与实景音效。');
  if (pending?.versions?.some(v=>state.available_version_files?.includes(v.file)))
    return step('挑选本幕画面','第 '+act+' 幕有画面待审',prefix+'整理本幕候选画面和我的挑片意见。',()=>{
      creationMode='director'; activateTab('create'); selectDirectorUnit(pending.id); openUnitInspector(pending.id);
    });
  if (shots.length && !pending) return step('查看开拍条件','本幕画面已选定',prefix+'检查本幕所需底图、文件和检查结果，列出待补项。',()=>activateTab('ledger'));
  return step(shots.length ? '准备本幕画面' : '编排本幕分镜','第 '+act+' 幕 · 全片定调已通过',
    prefix+'请专家 1 按已定稿的风格与剧本编排第 '+act+' 幕，补齐待选的静态画面，再交给我挑片。');
}
function renderNextActionBar() {
  const next = makingTools ? computeNextStep() : null;
  const ws = state.script_workshop || {};
  const locked = state.manifest.project.script_locked;
  const script = ws.reader?.candidate || (!locked && ws.reader?.formal);
  const unit = Object.values(state.manifest.units || {}).find(u => !approvedStill(u) && chooseVersion(u));
  const clip = [...(state.videos?.finals || []), ...(state.videos?.clips || [])].find(c => !c.review?.status || c.review.status === 'pending');
  const primary = byId('nextAction');
  byId('nextStage').textContent = '';
  byId('nextHint').textContent = script ? (locked ? '追加幕 ' : '剧本 ') + script.version + ' 待你定稿' : unit ? unitDisplayName(unit,state.manifest.entities) + ' 有画面待选' : clip ? '有视频待你听审' : locked ? '剧本已定稿' : '等待第一版剧本';
  primary.hidden = !(script || unit || clip) || (script && view === 'script' && !makingTools);
  primary.textContent = script ? '查看剧本' : unit ? '查看画面' : '查看视频';
  primary.onclick = () => { if (script) {activateTab('script'); if (locked) readLatest(true);} else if (unit) {activateTab(unit.layer === 'shot' ? 'create' : 'assets'); openUnitInspector(unit.id);} else if (clip) openVideo(clip); };
  byId('showHandoff').onclick = ()=>showHandoff(next?.prompt || '');
  byId('openProduction').hidden = isOffline() || !locked;
}
function activateTab(name) {
  makingTools = false;
  byId("quoteSelection").hidden = true;
  view = ({story:'create',prompts:'create',review:'create'}[name] || name);
  if (!(view in viewNames)) view = 'create';
  if (name === 'story') creationMode = 'director';
  closeUnitInspector(false);
  render();
  topOfWork();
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
  if (view !== 'script') renderNextActionBar();
  renderProductionDesk();
}
function hasEditedField(el) {
  if (!el.getClientRects().length) return false;
  if (el.tagName === 'SELECT') {
    if (el.matches('#actSelect,#ledgerScope,#ledgerStatus')) return false;
    const initial = [...el.options].find(option=>option.defaultSelected) || el.options[0];
    return el.dataset.edited === 'true' && el.value !== (el.dataset.initialValue ?? initial?.value ?? '');
  }
  if (['checkbox','radio'].includes(el.type)) return el.checked !== el.defaultChecked;
  if (el.id === 'roughAct') return false;
  return el.value !== el.defaultValue;
}
function busyForRefresh() {
  return document.hidden || pointerBusy || dropping || projectSaving || StudioCanvas.busy() ||
    document.querySelector('dialog[open], .card-menu:not([hidden])') ||
    isTypingTarget(document.activeElement) || (view === 'script' && (scriptEditMode || breakdownEditMode ||
      breakdownMdMode || outlineDraftDirty || replicaDraft?.dirty || routeSaving)) ||
    [...document.querySelectorAll('#workContent input, #workContent select, #workContent textarea')].some(hasEditedField) ||
    [...document.querySelectorAll('video, audio')].some(el=>!el.paused && !el.ended);
}
async function load(slug = currentSlug, background = false, initialView = undefined) {
  const request = ++loadSerial;
  if (isOffline()) {
    if (!state) {
      state = EMBEDDED_STATE;
      currentSlug = state.manifest.project.slug;
      restoreOfflineDraft();
      view = 'script';
    }
    render();
    return;
  }
  if (!background) foregroundLoads++;
  try {
    const data = await readApi(slug ? '/api/state?project=' + encodeURIComponent(slug) : '/api/projects');
    if (request !== loadSerial || (background && busyForRefresh())) return;
    if (currentSlug === slug && data.revision !== state?.revision) {
      for (const [file,summary] of Object.entries(data.reference_breakdowns || {})) {
        if (JSON.stringify(state?.reference_breakdowns?.[file]) !== JSON.stringify(summary))
          refAnalysisCache.delete(analysisCacheKey(slug,file));
      }
    }
    currentSlug = slug;
    state = data;
    if (slug && initialView !== undefined) view = initialView || 'script';
    render();
    if (background) toast('已同步后台更新', true);
  } finally {
    if (!background) foregroundLoads--;
  }
}
async function openProject(slug, initialView=null, initialScriptSub=null) {
  if (currentSlug !== slug) resetWorkbench();
  scriptSubView = initialScriptSub;
  creationMode = 'director';
  await load(slug, false, initialView);
  topOfWork();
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
  byId('productionAct').onchange = () => {
    const act = productionAct('productionAct');
    if (act) changeAct(act);
    else renderProductionDesk();
  };
  byId('workContent').addEventListener('focusin',({target})=>{
    if (target.tagName === 'SELECT' && target.dataset.initialValue === undefined) target.dataset.initialValue = target.value;
  });
  byId('workContent').addEventListener('change',({target})=>{
    if (target.tagName === 'SELECT') target.dataset.edited = 'true';
  });
  byId('workContent').addEventListener('input',({target})=>{
    if (target.id === 'scriptEditorBox' && scriptEditDraft) scriptEditDraft.text = target.value;
    if (target.closest('#replicaPanel')) captureReplicaDraft();
    if (view === 'script' && target.closest('.ws-main,#replicaPanel')) renderNextActionBar();
  });
  byId('roughAct').onchange = () => { byId('roughResult').replaceChildren(); updateRoughControls(); };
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
  byId('openProduction').onclick = () => {
    byId('autoProductionDialog').showModal();
    renderProductionDesk();
  };
  byId('autoProductionDialog').addEventListener('close',()=>{ productionView=null; });
  byId('copyInstruction').onclick = ()=>copyText(byId('agentText').textContent,'指令已复制，贴给当前对话里的 AI 助手即可');
  byId('lockFill').onclick = ()=>{ byId('lockConfirmDialog').close(); if (!scriptEditMode) toggleScriptEdit(true); };
  byId('lockAnyway').onclick = ()=>{ byId('lockConfirmDialog').close(); shellAction(()=>lockProjectScript(true)); };
  document.addEventListener('click',event=>{
    const button = event.target.closest('button');
    if (!button?.closest('.card-menu') && !button?.matches('.card-more')) closeMenus();
    if (!button) return;
    if (button.dataset.close) byId(button.dataset.close).close();
    if (button.dataset.launch && state) showProjectDialog('create',null,button.dataset.launch);
    if (button.dataset.view) activateTab(button.dataset.view);
    if (button.dataset.scriptSub) scriptPage(button.dataset.scriptSub);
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
        await openProject(project, Object.hasOwn(viewNames,location.hash.slice(1)) ? location.hash.slice(1) : null);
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
let scriptEditDraft = null;
let showGeneratedScript = false;
function readableScript() {
  const ws = state?.script_workshop;
  return ws?.active_job?.content || state?.script_pack?.has_body || ws?.saved_draft?.content;
}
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
  hero: '全片定调图', entity: '角色与场景底图', shot: '分镜', approved: '已定稿', pending: '待审',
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
        const rec = saved.video_reviews[cid];
        if (rec && (!rec.media_version || rec.media_version === item.media_version)) item.review = rec;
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

let lastManualToastAt = -Infinity;
function toast(msg, background = false) {
  if (background && performance.now() - lastManualToastAt < 4000) return;
  if (!background) lastManualToastAt = performance.now();
  const el = document.querySelector('#toast');
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(el._t);
  el._t = setTimeout(() => el.style.display = 'none', background ? 2400 : 4000);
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
  return chooseVersion(u)?.file || null;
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

function reviewTitle(unit) {
  return unit.title && unit.title !== unit.id ? unit.id + ' · ' + unit.title : unit.id;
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
  document.querySelector('#compareTitle').textContent = `多版本滑块对比 · ${reviewTitle(u)}`;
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
  document.querySelector('#frTitle').textContent = `[${frIdx + 1}/${frUnits.length}] ${reviewTitle(u)}`;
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
  const gates = Object.entries(state.phase4_by_act || {});
  byId('gateBox').innerHTML = `<h3>视频开拍条件</h3><p>${state.phase4_ready ? '所需画面已通过检查，可以编排视频。' :
    !m.project.script_locked ? '先确认剧本，再挑选定调图和分镜画面。' : '先补齐本幕底图与关键帧，并完成检查。'}</p>
    <div class="pills">${gates.map(([act,g])=>`<span class="pill ${g.ready ? 'ok' : 'warn'}">第 ${esc(act)} 幕 · ${g.ready ? '可以开拍' : '待检查'}</span>`).join('')}</div>`;
  const lint = m.last_lint;
  const findings = lint?.findings || [];
  const details = findings.map(f=>`<li>${esc(f.level)} · ${esc(f.rule_id)} · ${esc(f.unit_id || '全片')}　${esc(f.message)}</li>`).join('');
  const blockers = (state.phase4_blockers || []).map(id=>`<li>${esc(id)}</li>`).join('');
  byId('lintBox').innerHTML = `<h3>最近一次检查</h3><p>${!lint ? '尚未检查，可以先检查分镜计划。' :
    findings.length ? `有 ${Number(lint.p0 || 0)} 项必改，${Number(lint.p1 || 0)} 条建议。` :
    lint.mode === 'plan' ? '分镜计划已检查，开拍前还需核对实际画面。' : '检查已通过。'}</p>
    ${details || blockers ? `<details><summary>查看详细技术清单</summary><ul>${blockers}${details}</ul></details>` : ''}`;
  const entities = m.entities || {};
  byId('entitiesBox').innerHTML = '<h3>角色、场景与道具档案</h3>' + ['actors','spaces','props'].map(group=>{
    const rows = Object.entries(entities[group] || {}).map(([id,item])=>{
      let info;
      if (group === 'actors') info = [item.voice_profile?.tone_notes, item.voice_profile?.ref_audio_path ? '已绑定干声' : ''].filter(Boolean).join(' · ');
      if (group === 'spaces') info = item.angle_plates?.length ? '已登记 '+item.angle_plates.length+' 个补充视角' : '';
      if (group === 'props') info = Object.values(item.states || {}).map(value=>unitDisplayName(m.units?.[value],entities) || value).join(' → ');
      const name = item.name && item.name !== id ? item.name : workLabel(group);
      return `<span class="pill">${esc(name)}${info ? ' · '+esc(info) : ''}</span>`;
    });
    return `<div class="pills"><b>${workLabel(group)}</b> ${rows.join('') || '<span class="muted">尚未登记</span>'}</div>`;
  }).join('');
  byId('checkJimeng').disabled = !state.capabilities?.jimeng_cli;
  byId('checkJimeng').title = state.capabilities?.jimeng_cli ? '' : '本机尚未发现即梦制作工具';
  const scope = document.getElementById('ledgerScope');
  const previous = scope.value;
  const acts = [...new Set(units.filter(u => u.layer === 'shot').map(u => workAct(u.act || '01')))].sort();
  scope.replaceChildren(new Option('全部单元','all'), new Option('全片定调图','hero'), new Option('角色与场景底图','entity'),
    ...acts.map(a => new Option('第 ' + a + ' 幕', 'act:' + a)));
  if ([...scope.options].some(o => o.value === previous)) scope.value = previous;
  const filtered = filteredLedgerUnits(units);
  const fastButton = document.getElementById('ledgerFastReview');
  fastButton.disabled = !filtered.length;
  fastButton.textContent = `逐镜快审（${filtered.length}）`;
  document.querySelector('#ledgerGrid').innerHTML = filtered.map(u => `
    <article class="card ${u.dirty ? 'dirty' : ''}">
      <h3><button data-unit="${esc(u.id)}" onclick="openUnitInspector(this.dataset.unit)" title="打开属性检查器">${esc(unitDisplayName(u,m.entities))}</button><span class="pill ${statusPillClass(u.review_status)}">${esc(workLabel(u.review_status))}</span></h3>
      <div class="pills">
        <span class="pill">${esc(workLabel(u.layer))}</span>
        <span class="pill">${u.lint_status === 'PASS' ? '检查通过' : u.lint_status === 'FAIL' ? '需修正' : '待检查'}</span>
        <span class="pill">版本数:${(u.versions || []).length}</span>
        ${u.approved_version ? `<span class="pill ok">定稿:${esc(u.approved_version)}</span>` : ''}
        ${u.dirty ? `<span class="pill warn">上游画面已更新</span>` : ''}
      </div>
      <details><summary>查看登记信息</summary><small>${esc([u.id, ...(u.depends_on || [])].join(" / "))}</small></details>
      ${u.review_note ? `<div class="muted">批注：${esc(u.review_note)}</div>` : ''}
    </article>
  `).join('') || '<p class="muted">当前条件下没有镜头。</p>';
}

let scriptSubView = null;
let selectedRefFile = '';
let lastScriptPage = '';
let outlineDraftDirty = false;
let referenceRenderPending = false;
let routeSaving = false;
let breakdownEditMode = false;
let breakdownMdMode = false;
let refDrawerOpen = false;
let workshopCandidateTab = 'preview';
let workshopVersionDiff = null;
const refAnalysisCache = new Map();
const refAnalysisBusy = new Set();

const transcriptSourceLabels = {
  user_srt: '已导入 SRT 字幕',
  user_transcript: '已补充逐字稿',
  embedded_subtitle: '视频内嵌字幕',
  local_asr: '本机语音转写',
  none: '仅画面与音轨静音节拍（无语音转写）',
};

function analysisCacheKey(slug, file) {
  return JSON.stringify([slug || '', file || '']);
}

function getCachedAnalysis(file) {
  return refAnalysisCache.get(analysisCacheKey(currentSlug, file)) || null;
}

function seekReferenceVideo(seconds) {
  const player = byId('refMainPlayer');
  if (!player) return;
  const target = Math.max(0, Number(seconds) || 0);
  player.currentTime = target;
  player.play().catch(() => {});
}

async function fetchReferenceAnalysis(file, { forceRefresh = false } = {}) {
  if (!currentSlug || !file || isOffline()) return null;
  const key = analysisCacheKey(currentSlug, file);
  if (refAnalysisBusy.has(key) && !forceRefresh) return getCachedAnalysis(file);
  refAnalysisBusy.add(key);
  const slug = currentSlug;
  try {
    const query = new URLSearchParams({ project: slug, file });
    const data = await readApi('/api/reference-analysis?' + query, { cache: 'no-store' });
    if (currentSlug !== slug) return null;
    refAnalysisCache.set(key, data);
    if (currentSlug === slug && view === 'script') {
      if (busyForRefresh()) referenceRenderPending = true;
      else renderScriptRoom();
    }
    return data;
  } catch (err) {
    const fallback = { status: 'disconnected', message: err.message || '暂时无法读取拆解状态。' };
    refAnalysisCache.set(key, fallback);
    if (currentSlug === slug && view === 'script') {
      if (busyForRefresh()) referenceRenderPending = true;
      else renderScriptRoom();
    }
    return fallback;
  } finally {
    refAnalysisBusy.delete(key);
  }
}

async function extractReferenceEvidence(file) {
  if (!currentSlug || !file || isOffline()) return;
  const focus = byId('bdFocusInput')?.value?.trim() || '';
  const transcript = byId('bdTranscriptInput')?.value?.trim() || '';
  toast('正在检测真实切镜、抽取高清镜头帧与字幕/音轨节拍…');
  try {
    const data = await readApi('/api/reference-evidence', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: currentSlug, file, focus_note: focus, transcript }),
    });
    const prev = getCachedAnalysis(file) || {};
    refAnalysisCache.set(analysisCacheKey(currentSlug, file), {
      ...prev,
      evidence: data.evidence,
      handoff_prompt: data.handoff_prompt,
    });
    toast(`镜头证据已就绪：共 ${data.evidence?.shots?.length || 0} 镜`);
    await load(currentSlug);
  } catch (err) {
    toast(err.message || '抽取镜头证据失败');
  }
}

async function triggerReferenceAnalysis(file, force = false) {
  if (!currentSlug || !file || isOffline()) return;
  const focus = byId('bdFocusInput')?.value?.trim() || '';
  const transcript = byId('bdTranscriptInput')?.value?.trim() || '';
  const payload = { project: currentSlug, file };
  if (force) payload.force = true;
  if (focus) payload.focus_note = focus;
  if (transcript) payload.transcript = transcript;
  try {
    const data = await readApi('/api/reference-analysis', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    refAnalysisCache.set(analysisCacheKey(currentSlug, file), data);
    if (data.status === 'unavailable') {
      toast('当前未绑定本机 Codex，可直接复制接力指令给反重力或当前对话 Agent 完成拆解');
    } else {
      toast(data.message || '已提交结构化拉片任务');
    }
    renderScriptRoom();
  } catch (err) {
    toast(err.message || '提交拆解失败');
  }
}

function handleSrtFileInput(input) {
  const file = input.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const box = byId('bdTranscriptInput');
    if (box) box.value = String(reader.result || '');
    toast(`已载入字幕/逐字稿：${file.name}`);
  };
  reader.readAsText(file, 'utf-8');
  input.value = '';
}

async function saveBreakdownInlineEdits(file) {
  const cached = getCachedAnalysis(file);
  if (!cached?.breakdown) return;
  const next = JSON.parse(JSON.stringify(cached.breakdown));
  const oneLiner = byId('bdEditOneLiner');
  if (oneLiner) next.core_diagnosis.one_liner = oneLiner.value.trim();
  const hook3s = byId('bdEditHook3s');
  if (hook3s) next.core_diagnosis.hook_3s = hook3s.value.trim();
  const ending = byId('bdEditEnding');
  if (ending) next.core_diagnosis.ending_hook = ending.value.trim();
  document.querySelectorAll('[data-bd-shot-row]').forEach(row => {
    const idx = Number(row.dataset.bdShotRow);
    if (!next.shots[idx]) return;
    next.shots[idx].shot_size = row.querySelector('[data-field="shot_size"]')?.value?.trim() || next.shots[idx].shot_size;
    next.shots[idx].camera_angle_move = row.querySelector('[data-field="camera_angle_move"]')?.value?.trim() || next.shots[idx].camera_angle_move;
    next.shots[idx].visual_action = row.querySelector('[data-field="visual_action"]')?.value?.trim() || next.shots[idx].visual_action;
    next.shots[idx].dialogue_or_caption = row.querySelector('[data-field="dialogue_or_caption"]')?.value?.trim() || next.shots[idx].dialogue_or_caption;
    next.shots[idx].narrative_role = row.querySelector('[data-field="narrative_role"]')?.value?.trim() || next.shots[idx].narrative_role;
  });
  try {
    const res = await readApi('/api/reference-breakdown-save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: currentSlug, file, breakdown: next }),
    });
    refAnalysisCache.set(analysisCacheKey(currentSlug, file), {
      ...cached,
      status: 'done',
      breakdown: res.breakdown,
      report: res.markdown,
      files: res.files,
    });
    breakdownEditMode = false;
    toast('结构化拉片修订已双格式落盘');
    await load(currentSlug);
  } catch (err) {
    toast(err.message || '保存拉片失败');
  }
}

async function saveBreakdownMarkdownEdit(file) {
  const md = byId('bdMdEditor')?.value || '';
  if (!md.trim()) return toast('拉片报告不能为空');
  try {
    const res = await readApi('/api/reference-breakdown-save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: currentSlug, file, markdown: md }),
    });
    const cached = getCachedAnalysis(file) || {};
    refAnalysisCache.set(analysisCacheKey(currentSlug, file), {
      ...cached,
      report: res.markdown,
      files: res.files,
    });
    breakdownMdMode = false;
    toast('Markdown 拉片报告已保存');
    await load(currentSlug);
  } catch (err) {
    toast(err.message || '保存失败');
  }
}

let replicaDraft = null;
function referenceDraft(file) {
  if (replicaDraft?.file !== file || !replicaDraft?.dirty) {
    const previous = state.reference_replica?.source_file === file ? state.reference_replica : null;
    const free = state.script_workshop?.free_reference === file;
    replicaDraft = {file, profile:previous?.enabled ? previous.profile : free ? 'free' : 'faithful',
      note:previous?.note || '', overrides:{...previous?.overrides}, dirty:false};
  }
  return replicaDraft;
}
const replicaFields = {repStyleOverride:'style_override', repActorSwap:'actor_swap', repSpaceSwap:'space_swap',
  repPropSwap:'prop_swap', repDialoguePolicy:'dialogue_policy'};
function captureReplicaDraft() {
  if (!replicaDraft || !byId('replicaPanel')) return;
  if (byId('repDirectorNote')) replicaDraft.note = byId('repDirectorNote').value;
  for (const [id,key] of Object.entries(replicaFields)) {
    const field = byId(id);
    if (field) replicaDraft.overrides[key] = field.value;
  }
  replicaDraft.dirty = true;
}
function selectReferenceFile(file) {
  if (selectedRefFile !== file) replicaDraft = null;
  selectedRefFile = file;
  breakdownEditMode = breakdownMdMode = false;
  scriptPage('breakdown');
}
async function chooseReferenceRoute(profile) {
  if (routeSaving || isOffline() || state.manifest.project.script_locked) return;
  const file = selectedRefFile || activeReplica()?.source_file, slug = currentSlug;
  const draft = referenceDraft(file);
  captureReplicaDraft();
  if (profile !== 'free') {
    draft.dirty = true;
    draft.profile = profile;
    renderScriptRoom();
    return;
  }
  routeSaving = true;
  try {
    const brief = {...state.script_workshop.brief, mode:'original', reference_file:'', direction_id:'', keep_items:[], swap_items:{}};
    const ws = await productionPost('script-workshop',{project:slug,action:'save_brief',brief,step:1,reference:file,disable_replica:true});
    if (currentSlug !== slug) return;
    state.script_workshop = ws;
    if (state.reference_replica) state.reference_replica.enabled = false;
    replicaDraft = null;
    refDrawerOpen = false;
    scriptPage('workshop',1);
    toast('已进入自由原创，原片可随时打开速查');
  } catch (err) { toast(err.message || '切换创作方式失败'); }
  finally { if (currentSlug === slug) routeSaving = false; }
}
function applyReferenceDirection(index) {
  const direction = getCachedAnalysis(selectedRefFile)?.breakdown?.adaptation_blueprint?.directions?.[index];
  if (!direction) return;
  captureReplicaDraft();
  const draft = referenceDraft(selectedRefFile);
  if (direction.target_space) draft.overrides.space_swap = direction.target_space;
  if (direction.core_prop) draft.overrides.prop_swap = direction.core_prop;
  const idea = [direction.premise, direction.hook_idea, ...(direction.swap || [])].filter(Boolean).join('。');
  if (idea && !draft.note.includes(idea)) draft.note = [draft.note,idea].filter(Boolean).join('\n');
  renderScriptRoom();
}
let directorReplicaCompare = true;
let directorReplicaRefId = '';

function activeReplica() {
  const rep = state?.reference_replica;
  return rep && rep.enabled ? rep : null;
}

function findReplicaShot({ shotId = '', unitId = '', clipName = '', shotOrder = null } = {}) {
  const rep = activeReplica();
  if (!rep || !Array.isArray(rep.shot_map) || !rep.shot_map.length) return null;
  const list = rep.shot_map;
  const normSid = String(shotId || '').trim().toUpperCase();
  const normUid = String(unitId || '').trim().toUpperCase();
  const normClip = String(clipName || '').trim().toUpperCase();
  if (normSid) {
    const exact = list.find(s => String(s.target_shot_id || '').toUpperCase() === normSid || String(s.ref_shot_id || '').toUpperCase() === normSid);
    if (exact) return exact;
    const suffix = normSid.split('-').pop();
    const bySuffix = list.find(s => String(s.ref_shot_id || '').toUpperCase() === suffix);
    if (bySuffix) return bySuffix;
  }
  if (normClip) {
    const byClip = list.find(s => String(s.ref_shot_id || '').toUpperCase() === normClip || String(s.target_shot_id || '').toUpperCase() === normClip);
    if (byClip) return byClip;
  }
  if (normUid) {
    const m = normUid.match(/\b(S\d{1,3})\b/);
    if (m) {
      const byToken = list.find(s => String(s.ref_shot_id || '').toUpperCase() === m[1]);
      if (byToken) return byToken;
    }
  }
  if (Number.isInteger(Number(shotOrder)) && Number(shotOrder) >= 1) {
    const byOrder = list.find(s => Number(s.order) === Number(shotOrder));
    if (byOrder) return byOrder;
  }
  return list[0] || null;
}

async function createReplicaFromBreakdown(file) {
  if (!currentSlug || !file || isOffline()) return;
  if (routeSaving || state.script_workshop?.active_job?.status === 'running') return;
  const slug = currentSlug;
  captureReplicaDraft();
  const {profile,note,overrides} = referenceDraft(file);
  routeSaving = true;
  try {
    const res = await readApi('/api/reference-replica', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        project: currentSlug,
        action: 'generate',
        reference: file,
        profile,
        note,
        overrides: profile === 'reskin' ? overrides : {dialogue_policy:overrides.dialogue_policy || 'keep'},
      }),
    });
    if (currentSlug !== slug) return;
    state.reference_replica = res.replica;
    replicaDraft = null;
    if (res.needs_agent_handoff) {
      showHandoff(res.handoff_prompt);
      toast('复刻要求已保存');
    } else {
      scriptSubView = 'workshop';
      toast('AI 助手正在撰写复刻剧本');
    }
    await load(slug);
  } catch (err) {
    toast(err.message || '启动原片复刻失败');
  } finally { if (currentSlug === slug) routeSaving = false; }
}

async function polishReplicaScript() {
  if (!currentSlug || isOffline()) return;
  const feedback = byId('repDirectorNote')?.value?.trim() || '';
  try {
    const res = await readApi('/api/reference-replica', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: currentSlug, action: 'polish', feedback }),
    });
    if (res.needs_agent_handoff) {
      copyText(res.handoff_prompt || '', '未绑定 Codex：已复制复刻精修指令给对话中的 AI 助手');
      return;
    }
    toast(res.message || '正在后台精修复刻剧本…');
    await refreshWorkshopState();
  } catch (err) {
    toast(err.message || '发起复刻精修失败');
  }
}

function renderActiveReplicaBanner() {
  const rep = activeReplica();
  if (!rep) return '';
  const locked = Boolean(state?.manifest?.project?.script_locked);
  const label = rep.profile === 'reskin' ? '换设定复刻' : '原味复刻';
  const isCodex = state?.script_workshop?.execution_mode === 'codex';
  const hasBody = Boolean(state?.script_pack?.has_body);
  const isRunning = state?.script_workshop?.active_job?.status === 'running';
  return `<div class="replica-banner">
    <div>
      <strong>${esc(label)} · 参考原片 ${rep.shot_map?.length || 0} 镜</strong>
      <div class="muted" style="font-size:12px">原片画面可在导演台并排对照。</div>
    </div>
    ${!isOffline() ? `<div class="toolbar">
      ${!locked && isCodex ? `<button type="button" class="btn-accent" ${isRunning ? 'disabled' : ''} onclick="polishReplicaScript()">${isRunning ? 'AI 撰写中…' : (hasBody ? 'AI 精修复刻剧本' : 'AI 撰写复刻剧本')}</button>` : ''}
      ${!locked ? `<button type="button" onclick="copyText(state.reference_replica?.handoff_prompt || '', '已复制原片复刻撰写指令给对话中的 AI 助手')">复制给对话中的 AI 助手 撰写</button>` : ''}
      ${!locked ? `<button type="button" onclick="chooseReferenceRoute('free')">退出复刻模式</button>` : ''}
    </div>` : ''}
  </div>`;
}

function renderCompactReplicaCompare(shot, label = '原片对照') {
  if (!shot) return '';
  const thumb = shot.frame_file
    ? `<img loading="lazy" src="${esc(fileUrl(shot.frame_file))}" alt="${esc(shot.ref_shot_id)}" data-zoom-src="${esc(fileUrl(shot.frame_file))}" data-zoom-caption="原片 ${esc(shot.ref_shot_id)} (${Number(shot.start_sec || 0).toFixed(2)}s–${Number(shot.end_sec || 0).toFixed(2)}s)" onclick="openZoomEl(this)">`
    : '<div class="muted" style="padding:18px 6px;text-align:center;border:1px dashed var(--line);border-radius:5px">无帧</div>';
  return `<div class="replica-compare-card">
    ${thumb}
    <div style="display:grid;gap:3px">
      <div><strong>${esc(label)} · ${esc(shot.ref_shot_id)}</strong> <span class="pill">${Number(shot.start_sec || 0).toFixed(1)}s–${Number(shot.end_sec || 0).toFixed(1)}s (${Number(shot.duration_sec || 0).toFixed(1)}s)</span></div>
      <div class="muted">${esc(shot.shot_size || '')} · ${esc(shot.camera_angle_move || '')}</div>
      <div>${esc(shot.visual_action || '—')}</div>
    </div>
  </div>`;
}

function renderReplicaPanel(file, bd) {
  if (isOffline() || state.manifest.project.script_locked) return '';
  const draft = referenceDraft(file);
  const choices = [['faithful','原味复刻','沿用原片的人物气质、场面与节奏'],
    ['reskin','换设定复刻','保留镜头节奏，换人物、场景或道具'], ['free','自由原创','把原片留作参考，从自己的点子开始']];
  const reskin = draft.profile === 'reskin';
  const dirs = bd.adaptation_blueprint?.directions || [];
  const names = {repStyleOverride:'新画风',repActorSwap:'替换角色',repSpaceSwap:'替换场景',repPropSwap:'替换道具'};
  return `<section class="card" id="replicaPanel"><h3>这部片子怎么写？</h3>
    <div class="route-choice-grid" role="group" aria-label="创作方式">${choices.map(([profile,label,hint])=>
      `<button type="button" data-route="${profile}" aria-pressed="${draft.profile === profile}" onclick="chooseReferenceRoute(this.dataset.route)">
        <strong>${label}</strong><small>${hint}</small></button>`).join('')}</div>
    ${draft.profile === 'free' ? '<button onclick="chooseReferenceRoute(\'free\')">打开原创简报</button>' : `
    ${reskin && dirs.length ? `<div class="toolbar"><span class="muted">一键填入灵感</span>${dirs.map((d,i)=>
      `<button type="button" data-direction="${i}" onclick="applyReferenceDirection(${i})">${esc(d.title || '方案 '+(i+1))}</button>`).join('')}</div>` : ''}
    <label class="ws-field">导演微调说明<textarea id="repDirectorNote" rows="2" placeholder="写下你想保留或调整的细节">${esc(draft.note)}</textarea></label>
    ${reskin ? `<div class="ws-form-grid">${Object.entries(names).map(([id,label])=>
      `<label class="ws-field">${label}<input id="${id}" value="${esc(draft.overrides[replicaFields[id]] || '')}"></label>`).join('')}</div>` : ''}
    <label class="ws-field">新剧本里的角色怎么说话？<select id="repDialoguePolicy" aria-describedby="repDialogueHelp" onchange="byId('repDialogueHelp').textContent=dialogueHelp[this.value]">
      ${[['keep','保留原意和停顿'],['rewrite_same_beat','按新人物重写对白'],['silent','全片无人物对白']].map(([v,label])=>
        `<option value="${v}" ${(draft.overrides.dialogue_policy || 'keep') === v ? 'selected' : ''}>${label}</option>`).join('')}
    </select></label><small id="repDialogueHelp" class="muted">${esc(dialogueHelp[draft.overrides.dialogue_policy || 'keep'])}</small><div class="toolbar"><button type="button" onclick="createReplicaFromBreakdown(selectedRefFile)" ${state.script_workshop?.active_job?.status === 'running' ? 'disabled' : ''}>${state.capabilities?.codex ? '按此方向起草剧本' : '保存要求并交给 AI 助手'}</button></div>`}
    </section>`;
}

const dialogueHelp = {
  keep:'写新剧本时，保留原片每句话的意思和停顿。有逐字稿时可参照原话。',
  rewrite_same_beat:'保留原片情绪转折的时机，让新人物用自己的话表达。',
  silent:'角色全程不说话，用动作、眼神和现场声音讲故事。'
};
function refreshReferenceAnalyses() {
  if (!makingTools || document.hidden || view !== 'script' || !currentSlug || isOffline()) return;
  if (referenceRenderPending && !busyForRefresh()) { renderScriptRoom(); return; }
  const refVids = state?.reference_videos || [];
  const activeFile = selectedRefFile && refVids.some(v => v.file === selectedRefFile)
    ? selectedRefFile
    : (refVids[0]?.file || '');
  if (activeFile) {
    const cached = getCachedAnalysis(activeFile);
    if (!cached || ['loading', 'queued', 'running'].includes(cached.status)) {
      fetchReferenceAnalysis(activeFile);
    }
  }
  const wsJob = state?.script_workshop?.active_job;
  if (wsJob && wsJob.status === 'running') {
    refreshWorkshopState();
  }
}

async function refreshWorkshopState() {
  if (!currentSlug || isOffline()) return;
  const slug = currentSlug;
  try {
    const ws = await readApi('/api/script-workshop?' + new URLSearchParams({ project: slug }), { cache: 'no-store' });
    if (currentSlug !== slug || busyForRefresh()) return;
    const prevStatus = state?.script_workshop?.active_job?.status;
    state.script_workshop = ws;
    if (prevStatus === 'running' && ws.active_job?.status !== 'running') {
      toast(ws.active_job?.message || '剧本创作进度已更新', true);
      await load(slug, true);
      return;
    }
    if (view === 'script' && !busyForRefresh()) renderScriptRoom();
  } catch { /* retry on next poll */ }
}

async function postWorkshop(payload, successToast = '') {
  if (!currentSlug || isOffline()) return null;
  const slug = currentSlug;
  try {
    const res = await readApi('/api/script-workshop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: currentSlug, ...payload }),
    });
    if (currentSlug !== slug) return null;
    if (payload.action === 'diff_versions' || payload.action === 'read_version') return res;
    state.script_workshop = res;
    if (payload.action === 'save_outline' || payload.outline || payload.action === 'set_step') outlineDraftDirty = false;
    if (payload.action === 'set_step') {
      showGeneratedScript = res.step === 3;
      scriptEditMode = res.step === 3 && Boolean(scriptEditDraft);
    }
    if (payload.action === 'accept_candidate' || payload.action === 'restore_version') {
      await load(currentSlug);
    } else {
      renderScriptRoom();
    }
    if (res.needs_agent_handoff) {
      toast(res.message || '已保存，请复制接力指令给反重力或当前对话 Agent');
    } else if (successToast) {
      toast(successToast);
    }
    return res;
  } catch (err) {
    toast(err.message || '剧本工坊操作失败');
    return null;
  }
}

function collectBriefFromDom() {
  const ws = state?.script_workshop || {};
  const existing = ws.brief || {};
  const keepChecks = Array.from(document.querySelectorAll('[data-ws-keep]:checked')).map(el => el.value);
  const extraKeep = (byId('wsCustomKeep')?.value || '').split(/\n|；|;/).map(s => s.trim()).filter(Boolean);
  const keep_items = [...new Set([...keepChecks, ...extraKeep])];
  return {
    mode: byId('wsMode')?.value || existing.mode || 'original',
    target_act: byId('wsTargetAct')?.value || existing.target_act || ws.next_act_id || '01',
    premise: byId('wsPremise')?.value?.trim() || '',
    target_duration: byId('wsDuration')?.value || existing.target_duration || '60-90秒',
    act_count: Number(byId('wsActCount')?.value || existing.act_count || 1),
    tone: byId('wsTone')?.value?.trim() || '',
    style_hint: byId('wsStyleHint')?.value?.trim() || '',
    ending_type: byId('wsEndingType')?.value || existing.ending_type || 'aftertaste',
    reference_file: byId('wsRefSelect')?.value ?? existing.reference_file ?? '',
    direction_id: existing.direction_id || '',
    keep_items,
    swap_items: {
      theme: byId('wsSwapTheme')?.value?.trim() || '',
      characters: byId('wsSwapChars')?.value?.trim() || '',
      space: byId('wsSwapSpace')?.value?.trim() || '',
      prop: byId('wsSwapProp')?.value?.trim() || '',
      hook_idea: byId('wsSwapHook')?.value?.trim() || '',
    },
    apply_subtraction: byId('wsApplySub') ? Boolean(byId('wsApplySub').checked) : true,
  };
}

function collectOutlineFromDom() {
  const base = JSON.parse(JSON.stringify(state?.script_workshop?.outline || {
    logline: '', fixed_style_sentence: '', asset_style_sentence: '', mood_and_anti_ai: '',
    actors: [], spaces: [], props: [], acts: [], adaptation_table: [],
  }));
  if (byId('olLogline')) base.logline = byId('olLogline').value.trim();
  if (byId('olFixedStyle')) base.fixed_style_sentence = byId('olFixedStyle').value.trim();
  if (byId('olAssetStyle')) base.asset_style_sentence = byId('olAssetStyle').value.trim();
  if (byId('olMood')) base.mood_and_anti_ai = byId('olMood').value.trim();
  base.actors = Array.from(document.querySelectorAll('[data-ol-actor]')).map((row, idx) => ({
    id: row.querySelector('[data-f="id"]')?.value?.trim() || `ACT-${String(idx + 1).padStart(2, '0')}`,
    name: row.querySelector('[data-f="name"]')?.value?.trim() || '',
    baseline_look: row.querySelector('[data-f="baseline_look"]')?.value?.trim() || '',
    voice_anchor: row.querySelector('[data-f="voice_anchor"]')?.value?.trim() || '',
    ref_audio_path: row.dataset.audio || '',
  })).filter(a => a.name || a.baseline_look);
  base.spaces = Array.from(document.querySelectorAll('[data-ol-space]')).map((row, idx) => ({
    id: row.querySelector('[data-f="id"]')?.value?.trim() || `SPC-${String(idx + 1).padStart(2, '0')}`,
    name: row.querySelector('[data-f="name"]')?.value?.trim() || '',
    topology_and_lights: row.querySelector('[data-f="topology_and_lights"]')?.value?.trim() || '',
  })).filter(s => s.name || s.topology_and_lights);
  base.props = Array.from(document.querySelectorAll('[data-ol-prop]')).map((row, idx) => ({
    id: row.querySelector('[data-f="id"]')?.value?.trim() || `PRP-${String(idx + 1).padStart(2, '0')}`,
    name: row.querySelector('[data-f="name"]')?.value?.trim() || '',
    s0: row.querySelector('[data-f="s0"]')?.value?.trim() || '',
    s1: row.querySelector('[data-f="s1"]')?.value?.trim() || '',
  })).filter(p => p.name || p.s0 || p.s1);
  base.acts = Array.from(document.querySelectorAll('[data-ol-act]')).map((card, aIdx) => {
    const beats = Array.from(card.querySelectorAll('[data-ol-beat]')).map((row, bIdx) => ({
      beat_id: row.querySelector('[data-f="beat_id"]')?.value?.trim() || `B${String(bIdx + 1).padStart(2, '0')}`,
      phase: row.querySelector('[data-f="phase"]')?.value?.trim() || '推进',
      summary: row.querySelector('[data-f="summary"]')?.value?.trim() || '',
      visual_subtext: row.querySelector('[data-f="visual_subtext"]')?.value?.trim() || '',
      dialogue_hint: row.querySelector('[data-f="dialogue_hint"]')?.value?.trim() || '',
    })).filter(b => b.summary || b.visual_subtext || b.dialogue_hint);
    const hApp = card.querySelector('[data-h4="appearance"]');
    const handoff_4d = hApp ? {
      appearance: hApp.value.trim(),
      emotion_voice: card.querySelector('[data-h4="emotion_voice"]')?.value?.trim() || '',
      blocking_gaze: card.querySelector('[data-h4="blocking_gaze"]')?.value?.trim() || '',
      space_prop: card.querySelector('[data-h4="space_prop"]')?.value?.trim() || '',
    } : null;
    return {
      act_id: card.querySelector('[data-f="act_id"]')?.value?.trim() || String(aIdx + 1).padStart(2, '0'),
      title: card.querySelector('[data-f="title"]')?.value?.trim() || `第 ${String(aIdx + 1).padStart(2, '0')} 幕`,
      hook_3s: card.querySelector('[data-f="hook_3s"]')?.value?.trim() || '',
      beats,
      ending: card.querySelector('[data-f="ending"]')?.value?.trim() || '',
      handoff_4d,
    };
  });
  return base;
}

function addOutlineRow(kind) {
  const ws = state?.script_workshop;
  if (!ws) return;
  const ol = collectOutlineFromDom();
  if (kind === 'actor') ol.actors.push({ id: `ACT-${String(ol.actors.length + 1).padStart(2, '0')}`, name: '', baseline_look: '', voice_anchor: '', ref_audio_path: '' });
  else if (kind === 'space') ol.spaces.push({ id: `SPC-${String(ol.spaces.length + 1).padStart(2, '0')}`, name: '', topology_and_lights: '' });
  else if (kind === 'prop') ol.props.push({ id: `PRP-${String(ol.props.length + 1).padStart(2, '0')}`, name: '', s0: '', s1: '' });
  else if (kind === 'act') ol.acts.push({ act_id: String(ol.acts.length + 1).padStart(2, '0'), title: `第 ${String(ol.acts.length + 1).padStart(2, '0')} 幕`, hook_3s: '', beats: [{ beat_id: 'B01', phase: '起势', summary: '', visual_subtext: '', dialogue_hint: '' }], ending: '', handoff_4d: ws.script_locked ? { appearance: '', emotion_voice: '', blocking_gaze: '', space_prop: '' } : null });
  ws.outline = ol;
  outlineDraftDirty = true;
  renderScriptRoom();
}

function addOutlineBeat(actIdx) {
  const ws = state?.script_workshop;
  if (!ws) return;
  const ol = collectOutlineFromDom();
  const act = ol.acts[actIdx];
  if (!act) return;
  act.beats.push({ beat_id: `B${String(act.beats.length + 1).padStart(2, '0')}`, phase: '推进', summary: '', visual_subtext: '', dialogue_hint: '' });
  ws.outline = ol;
  outlineDraftDirty = true;
  renderScriptRoom();
}

function removeOutlineItem(kind, idx, subIdx = -1) {
  const ws = state?.script_workshop;
  if (!ws) return;
  const ol = collectOutlineFromDom();
  if (kind === 'actor') ol.actors.splice(idx, 1);
  else if (kind === 'space') ol.spaces.splice(idx, 1);
  else if (kind === 'prop') ol.props.splice(idx, 1);
  else if (kind === 'beat' && ol.acts[idx]) ol.acts[idx].beats.splice(subIdx, 1);
  ws.outline = ol;
  outlineDraftDirty = true;
  renderScriptRoom();
}

function renderDiffHtml(rows) {
  if (!rows || !rows.length) return '<div class="muted" style="padding:10px 12px">两版内容完全一致，无行级差异。</div>';
  return `<div class="ws-diff-box">${rows.map(r => {
    const prefix = r.kind === 'add' ? '+ ' : r.kind === 'del' ? '- ' : r.kind === 'hunk' ? '' : '  ';
    return `<div class="ws-diff-line ${esc(r.kind)}">${esc(prefix + r.text)}</div>`;
  }).join('')}</div>`;
}

async function openVersionDiff() {
  const left = byId('wsDiffLeft')?.value;
  if (!left) return toast('请先选择一个历史版本');
  const res = await postWorkshop({ action: 'diff_versions', left_version: left, right_version: 'current' });
  if (res) {
    workshopVersionDiff = res;
    renderScriptRoom();
  }
}

async function readScriptVersion() {
  const version = await postWorkshop({action:'read_version',version_id:byId('wsDiffLeft').value});
  if (!version || view !== 'script' || scriptSubView !== 'workshop') return;
  byId('historyTitle').textContent = '历史剧本 · '+version.version_id;
  byId('historyBody').innerHTML = renderMarkdown(version.content);
  byId('scriptHistoryDialog').showModal();
}

const scriptChecks = {
  MISSING_FIXED_STYLE:'用一句话写清全片的画面风格。', MISSING_ASSET_STYLE:'补充角色和道具底图的风格。',
  MISSING_CAST:'写下主要人物和他们说话的特点。', MISSING_SPACE:'写明故事发生的主要场景。',
  MISSING_SCRIPT_BEATS:'补充本幕的开场、转折与收尾。', MISSING_ADAPTATION_TABLE:'补充哪些原片节奏会保留、哪些内容会改编。'
};
function scriptCheckMessage(item) { return scriptChecks[item.code] || item.message; }
function renderQaBanner(qa, title = '剧本检查') {
  if (!qa) return '';
  const p0 = qa.p0 || [];
  const p1 = qa.p1 || [];
  const cls = qa.ok ? 'pass' : 'fail';
  const stats = qa.stats || {};
  return `<div class="ws-qa-box ${cls}">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>${esc(title)} · ${qa.ok ? '关键内容齐全' : `存在 ${p0.length} 项待补齐`}</strong>
      <span class="pills">
        <span class="pill ${qa.ok ? 'ok' : 'bad'}">必补 ${p0.length}</span>
        <span class="pill ${p1.length ? 'warn' : 'ok'}">建议 ${p1.length}</span>
        ${stats.actors ? `<span class="pill">角色 ${stats.actors}</span>` : ''}
        ${stats.spaces ? `<span class="pill">空间 ${stats.spaces}</span>` : ''}
        ${stats.props ? `<span class="pill">道具 ${stats.props}</span>` : ''}
      </span>
    </div>
    ${p0.map(item => `<div class="bad" style="font-size:13px">• ${esc(scriptCheckMessage(item))}</div>`).join('')}
    ${p1.map(item => `<div class="muted" style="font-size:12.5px">• [制片建议] ${esc(item.message)}</div>`).join('')}
  </div>`;
}

function renderBreakdownRoom() {
  const refVids = state.reference_videos || [];
  const summaries = state.reference_breakdowns || {};
  if (!selectedRefFile || !refVids.some(v => v.file === selectedRefFile)) {
    selectedRefFile = refVids[0]?.file || '';
  }
  const activeVid = refVids.find(v => v.file === selectedRefFile) || null;
  const analysis = activeVid ? getCachedAnalysis(activeVid.file) : null;
  const evidence = analysis?.evidence || null;
  const bd = analysis?.breakdown || null;
  const status = analysis?.status || (activeVid ? 'loading' : 'idle');

  if (!activeVid) return '';
  const selectorHtml = `<div class="ref-selector-bar">
    ${refVids.map(v => {
      const sum = summaries[v.file] || {};
      const badge = sum.has_breakdown ? ` · ${sum.shot_count || 0}镜已拆` : (sum.has_evidence ? ` · ${sum.shot_count || 0}镜待拆` : '');
      return `<button type="button" class="ref-pill-btn ${v.file === activeVid.file ? 'active' : ''}" data-reference="${esc(v.file)}" onclick="selectReferenceFile(this.dataset.reference)">${esc(v.name)}<small class="muted">${esc(badge)}</small></button>`;
    }).join('')}
  </div>`;

  const tsLabel = transcriptSourceLabels[bd?.transcript_source || evidence?.transcript_source || 'none'] || '仅画面证据';
  const isBusy = status === 'queued' || status === 'running';
  const isCodex = state.capabilities?.codex && state.capabilities.ffmpeg && analysis?.execution_mode === 'codex';

  const leftRail = `<aside class="breakdown-rail">
    <div class="card" style="display:grid;gap:10px">
      <h3><span>原片监视器</span><span>${deleteButton(activeVid.file)}</span></h3>
      ${hasPlayableVideo(activeVid.file)
        ? `<video id="refMainPlayer" controls playsinline preload="metadata" style="width:100%;max-height:260px;background:#000;border-radius:8px" src="${fileUrl(activeVid.file)}"></video>`
        : `<div class="muted" style="padding:12px;border:1px solid var(--line);border-radius:8px">离线轻量包未内嵌原视频，可对照右侧逐镜缩略图与时间码。</div>`}
      <div class="muted" style="font-size:12px">${esc(activeVid.name)} ${activeVid.size_bytes ? '· ' + formatBytes(activeVid.size_bytes) : ''} · ${esc(tsLabel)}</div>
      ${!isOffline() ? `
        <div class="ws-field">
          <label for="bdFocusInput">拆解侧重点（可选，重拆时生效）</label>
          <input id="bdFocusInput" type="text" placeholder="例如：重点看前 5 秒情绪钩子、景别递进与反转物证" value="${esc(bd?.focus_note || evidence?.focus_note || '')}">
        </div>
        <div class="ws-field">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <label for="bdTranscriptInput">补充原片逐字稿或 SRT 字幕（可选）</label>
            <label class="muted" style="cursor:pointer;text-decoration:underline;font-size:12px">导入 .srt/.txt<input type="file" accept=".srt,.vtt,.txt" style="display:none" onchange="handleSrtFileInput(this)"></label>
          </div>
          <textarea id="bdTranscriptInput" rows="3" placeholder="若原片无内嵌字幕，可粘贴对白或导入 SRT，模型将精准对齐到每个镜头…">${esc(evidence?.transcript_text || '')}</textarea>
        </div>
        <div class="toolbar">
          <button type="button" onclick="extractReferenceEvidence(selectedRefFile)" ${isBusy || !state.capabilities?.ffmpeg ? 'disabled title="抽帧需要本机 FFmpeg"' : ''}>${evidence ? '重新抽取镜头证据' : '抽取镜头证据'}</button>
          ${isCodex
            ? `<button type="button" class="btn-accent" onclick="triggerReferenceAnalysis(selectedRefFile, ${Boolean(bd || analysis?.legacy_report)})" ${isBusy ? 'disabled' : ''}>${isBusy ? '后台拆解中…' : (bd ? '重新结构化拆解' : '开始 2.0 拆解')}</button>`
            : `<button type="button" onclick="showHandoff(getCachedAnalysis(selectedRefFile)?.handoff_prompt || computeNextStep().prompt)">交给 AI 助手拆解</button>`}
        </div>
        ${isCodex && analysis?.handoff_prompt ? `<button type="button" class="quiet" style="text-align:left;font-size:12px" onclick="copyText(getCachedAnalysis(selectedRefFile)?.handoff_prompt || '', '已复制对话 Agent 接力指令')">也可复制指令给对话中的 AI 助手 接力</button>` : ''}
        <p class="muted" style="font-size:12.5px;margin:0" role="status">${esc(analysis?.message || (status === 'loading' ? '正在读取拆解状态…' : '准备就绪'))}</p>
      ` : ''}
    </div>
  </aside>`;

  let rightMain = '';
  if (bd) {
    const core = bd.core_diagnosis || {};
    const beats = bd.beats || [];
    const shots = bd.shots || [];
    const dna = bd.visual_dna_and_subtraction || {};
    const stats = dna.editing_stats || {};

    const topTools = `<div class="card" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
      <div>
        <strong>参考片拆解笔记</strong>
        <div class="muted">${shots.length} 个镜头 · ${beats.length} 个节拍</div>
      </div>
      <div class="toolbar">
        ${!isOffline() ? `<button type="button" onclick="breakdownMdMode=false;breakdownEditMode=!breakdownEditMode;renderScriptRoom()">${breakdownEditMode ? '取消行内编辑' : '行内编辑逐镜表'}</button>` : ''}
        ${!isOffline() && breakdownEditMode ? `<button type="button" class="btn-ok" onclick="saveBreakdownInlineEdits(selectedRefFile)">保存拉片修订</button>` : ''}
        ${!isOffline() ? `<button type="button" onclick="breakdownEditMode=false;breakdownMdMode=!breakdownMdMode;renderScriptRoom()">${breakdownMdMode ? '返回可视化视图' : '编辑 Markdown 原文'}</button>` : ''}
        <button type="button" onclick="copyText(getCachedAnalysis(selectedRefFile)?.report || '', '已复制完整 Markdown 拉片报告')">复制报告</button>
      </div>
    </div>`;

    if (breakdownMdMode) {
      rightMain = `${topTools}<div class="card" style="display:grid;gap:10px">
        <h3><span>编辑 Markdown 拉片报告</span></h3>
        <textarea id="bdMdEditor" class="script-editor" style="min-height:460px">${esc(analysis?.report || '')}</textarea>
        <div style="display:flex;justify-content:flex-end;gap:8px">
          <button type="button" onclick="breakdownMdMode=false;renderScriptRoom()">取消</button>
          <button type="button" class="btn-ok" onclick="saveBreakdownMarkdownEdit(selectedRefFile)">保存 Markdown</button>
        </div>
      </div>`;
    } else {
      const m1 = `<div class="card" style="display:grid;gap:8px">
        <h3><span>1. 一句话片核与爆款诊断</span><span class="pill info">${esc(tsLabel)}</span></h3>
        ${breakdownEditMode
          ? `<div class="ws-field"><label>一句话故事核</label><input id="bdEditOneLiner" value="${esc(core.one_liner || '')}"></div>
             <div class="ws-field"><label>黄金 3 秒双钩</label><input id="bdEditHook3s" value="${esc(core.hook_3s || '')}"></div>
             <div class="ws-field"><label>结尾收束 / 悬念</label><input id="bdEditEnding" value="${esc(core.ending_hook || '')}"></div>`
          : `<p><strong>一句话片核：</strong>${esc(core.one_liner || '—')}</p>
             <p><strong>情绪主线：</strong>${esc(core.emotion_arc || '—')}</p>
             <p><strong>黄金 3 秒双钩：</strong>${esc(core.hook_3s || '—')}</p>
             ${(core.twist_points || []).length ? `<div><strong>关键反转点：</strong><ul>${core.twist_points.map(t => `<li>${esc(t)}</li>`).join('')}</ul></div>` : ''}
             <p><strong>结尾机制：</strong>${esc(core.ending_hook || '—')}</p>`}
        <p class="muted" style="font-size:12px">证据边界：${esc(core.evidence_boundary || '严格区分画面证据与推测')}</p>
      </div>`;

      const m2 = `<div class="card" style="display:grid;gap:10px">
        <h3><span>2. 叙事节奏</span><span class="pill">${beats.length} 个节拍</span></h3>
        <div class="bd-beat-grid">${beats.map(b => `<div class="bd-beat-card">
          <div style="display:flex;justify-content:space-between;gap:6px;align-items:center">
            <strong>${esc(b.beat_id)} · ${esc(b.phase)}</strong>
            <span class="pill">${esc(b.time_range || (b.shot_ids || []).join('–'))}</span>
          </div>
          <div style="font-size:13px">${esc(b.function || '')}</div>
          ${b.pacing_note ? `<div class="muted" style="font-size:12px">节奏：${esc(b.pacing_note)}</div>` : ''}
          ${b.adaptable_slot ? `<div style="font-size:12px;color:#93c5fd">可替换槽位：${esc(b.adaptable_slot)}</div>` : ''}
        </div>`).join('') || '<p class="muted">暂无节拍数据</p>'}</div>
      </div>`;

      const m3 = `<div class="card" style="display:grid;gap:10px">
        <h3><span>3. 逐镜拉片工作表（点击缩略图放大 · 点击时间码跳播）</span><span class="pill">${shots.length} 镜</span></h3>
        <div class="bd-shot-table-wrap"><table class="bd-shot-table">
          <thead><tr><th>镜头与帧</th><th>时间码</th><th>景别 / 机位运镜</th><th>画面与动作（证据）</th><th>台词 / 字幕</th><th>叙事与情绪作用</th></tr></thead>
          <tbody>${shots.map((s, idx) => `<tr data-bd-shot-row="${idx}">
            <td>
              <div style="font-weight:600;margin-bottom:4px">${esc(s.shot_id)}</div>
              ${s.frame_file ? `<img class="bd-shot-thumb" loading="lazy" src="${esc(fileUrl(s.frame_file))}" alt="${esc(s.shot_id)}" data-zoom-src="${esc(fileUrl(s.frame_file))}" data-zoom-caption="${esc(s.shot_id)} (${Number(s.start_sec || 0).toFixed(2)}s–${Number(s.end_sec || 0).toFixed(2)}s)" onclick="openZoomEl(this)">` : '<span class="muted">无帧</span>'}
            </td>
            <td>
              <button type="button" class="bd-tc-btn" onclick="seekReferenceVideo(${Number(s.start_sec || 0)})">${Number(s.start_sec || 0).toFixed(1)}s–${Number(s.end_sec || 0).toFixed(1)}s</button>
              <div class="muted" style="font-size:11.5px;margin-top:4px">${Number(s.duration_sec || 0).toFixed(1)} 秒</div>
            </td>
            <td>${breakdownEditMode
              ? `<input class="bd-shot-input" style="min-height:30px;margin-bottom:4px" data-field="shot_size" value="${esc(s.shot_size || '')}"><input class="bd-shot-input" style="min-height:30px" data-field="camera_angle_move" value="${esc(s.camera_angle_move || '')}">`
              : `<strong>${esc(s.shot_size || '—')}</strong><div class="muted">${esc(s.camera_angle_move || '—')}</div>`}</td>
            <td>${breakdownEditMode ? `<textarea class="bd-shot-input" data-field="visual_action">${esc(s.visual_action || '')}</textarea>` : esc(s.visual_action || '—')}</td>
            <td>${breakdownEditMode ? `<textarea class="bd-shot-input" data-field="dialogue_or_caption">${esc(s.dialogue_or_caption || '')}</textarea>` : esc(s.dialogue_or_caption || '—')}</td>
            <td>${breakdownEditMode ? `<textarea class="bd-shot-input" data-field="narrative_role">${esc(s.narrative_role || '')}</textarea>` : esc(s.narrative_role || '—')}</td>
          </tr>`).join('')}</tbody>
        </table></div>
      </div>`;

      const m4 = `<div class="card" style="display:grid;gap:8px">
        <h3><span>4. 画面、声音与拍摄建议</span></h3>
        <div class="bd-kpi-grid">
          <div class="bd-kpi"><small>总镜头数</small><strong>${stats.shot_count ?? shots.length} 镜</strong></div>
          <div class="bd-kpi"><small>平均镜长</small><strong>${stats.avg_shot_sec ?? '—'}s</strong></div>
          <div class="bd-kpi"><small>最快切点</small><strong>${stats.fastest_shot_sec ?? '—'}s</strong></div>
          <div class="bd-kpi"><small>前 10 秒密度</small><strong>${stats.first_10s_shot_count ?? '—'} 镜</strong></div>
          <div class="bd-kpi"><small>原片角色 / 场景</small><strong>${dna.original_actor_count ?? '—'} 人 / ${dna.original_space_count ?? '—'} 景</strong></div>
        </div>
        <p><strong>光影与色彩：</strong>${esc(dna.lighting_and_color || '—')}</p>
        <p><strong>构图与质感：</strong>${esc(dna.composition_and_texture || '—')}</p>
        ${(dna.ai_subtraction_advice || []).length ? `<div><strong>AI 制片减法建议：</strong><ul>${dna.ai_subtraction_advice.map(a => `<li>${esc(a)}</li>`).join('')}</ul></div>` : ''}
      </div>`;

      rightMain = renderReplicaPanel(activeVid.file, bd) + topTools + m1 + m2 + m3 + m4;
    }
  } else if (evidence) {
    rightMain = `<div class="card" style="display:grid;gap:12px">
      <h3><span>镜头证据包已就绪 · 等待模型拉片</span><span class="pill ok">${evidence.shots?.length || 0} 个真实切镜</span></h3>
      <p class="muted">已提取镜头画面与声音线索，可以交给 AI 助手整理拆解笔记。</p>
      <div class="bd-frame-strip">${(evidence.shots || []).map(s => `<div class="bd-frame-chip">
        <img loading="lazy" src="${esc(fileUrl(s.frame_file))}" alt="${esc(s.shot_id)}" data-zoom-src="${esc(fileUrl(s.frame_file))}" data-zoom-caption="${esc(s.shot_id)} (${Number(s.start_sec).toFixed(2)}s–${Number(s.end_sec).toFixed(2)}s)" onclick="openZoomEl(this)">
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px">
          <strong>${esc(s.shot_id)}</strong>
          <button type="button" class="bd-tc-btn" onclick="seekReferenceVideo(${Number(s.start_sec || 0)})">${Number(s.start_sec).toFixed(1)}s</button>
        </div>
      </div>`).join('')}</div>
    </div>`;
  } else if (analysis?.legacy_report && analysis?.report) {
    rightMain = `<div class="card" style="display:grid;gap:10px">
      <h3><span>历史自由格式拉片报告（1.0 兼容视图）</span><span class="pill warn">点击左侧「重新结构化拆解」升级 2.0</span></h3>
      <div class="md-doc">${renderMarkdown(analysis.report)}</div>
    </div>`;
  } else {
    rightMain = `<div class="card" style="display:grid;gap:10px">
      <h3><span>尚未拆解这条对标原片</span></h3>
      <p class="muted">下载好的参考片可以在这里逐镜拆解。${state.capabilities?.ffmpeg ? '先抽取镜头画面，再交给 AI 助手整理。' : '本机暂时无法抽帧，可以通过顶部交接卡交给 AI 助手。'}</p>
      ${(state.contact_sheets || []).length ? `<div><strong>已有接触表参考：</strong><div class="mood-strip" style="margin-top:8px">${state.contact_sheets.map(x => `<div class="mood-item" style="min-width:140px"><img src="${fileUrl(x.file)}" alt="${esc(x.name)}" data-zoom-src="${esc(fileUrl(x.file))}" data-zoom-caption="接触表 · ${esc(x.name)}" onclick="openZoomEl(this)"><div class="muted">${esc(x.name)}</div></div>`).join('')}</div></div>` : ''}
    </div>`;
  }

  return `${selectorHtml}<div class="breakdown-grid">${leftRail}<div class="breakdown-main">${rightMain}</div></div>`;
}

function renderReferenceQuickDrawer() {
  const refVids = state.reference_videos || [];
  const ws = state.script_workshop || {};
  const refFile = ws.brief?.reference_file || selectedRefFile || refVids[0]?.file || '';
  if (!refFile) return '<aside class="ws-drawer"><div class="card"><p class="muted">本剧目暂未上传对标原片。</p></div></aside>';
  const cached = getCachedAnalysis(refFile);
  if (!cached && !isOffline()) fetchReferenceAnalysis(refFile);
  const bd = cached?.breakdown;
  if (!bd) {
    return `<aside class="ws-drawer"><div class="card">
      <h3><span>原片速查抽屉</span><button type="button" onclick="refDrawerOpen=false;renderScriptRoom()">收起</button></h3>
      <p class="muted">尚未完成 <code>${esc(refFile.split('/').pop())}</code> 的 2.0 结构化拉片。</p>
      <button type="button" data-reference="${esc(refFile)}" onclick="selectReferenceFile(this.dataset.reference)">前往对标拉片室</button>
    </div></aside>`;
  }
  return `<aside class="ws-drawer">
    <div class="card" style="display:grid;gap:10px">
      <h3><span>原片速查 · ${esc(refFile.split('/').pop())}</span><button type="button" onclick="refDrawerOpen=false;renderScriptRoom()">收起</button></h3>
      <div style="font-size:13px"><strong>片核：</strong>${esc(bd.core_diagnosis?.one_liner || '—')}</div>
      <div style="font-size:12.5px"><strong>3 秒钩子：</strong>${esc(bd.core_diagnosis?.hook_3s || '—')}</div>
      <div><strong style="font-size:12.5px">节拍骨架</strong>
        ${(bd.beats || []).map(b => `<div style="border-top:1px solid var(--line);padding:6px 0;font-size:12px">
          <b>${esc(b.beat_id)} ${esc(b.phase)}</b> <span class="muted">${esc(b.time_range || '')}</span>
          <div>${esc(b.function || '')}</div>
          ${b.adaptable_slot ? `<div style="color:#93c5fd">可换：${esc(b.adaptable_slot)}</div>` : ''}
        </div>`).join('')}
      </div>
      <div><strong style="font-size:12.5px">逐镜速览</strong>
        ${(bd.shots || []).slice(0, 16).map(s => `<div style="display:flex;gap:8px;align-items:center;padding:5px 0;border-top:1px solid rgba(255,255,255,.06);font-size:12px">
          ${s.frame_file ? `<img src="${esc(fileUrl(s.frame_file))}" style="width:52px;height:34px;object-fit:cover;border-radius:4px;cursor:zoom-in" data-zoom-src="${esc(fileUrl(s.frame_file))}" data-zoom-caption="${esc(s.shot_id)}" onclick="openZoomEl(this)">` : ''}
          <div><b>${esc(s.shot_id)}</b> <span class="muted">${Number(s.duration_sec || 0).toFixed(1)}s · ${esc(s.shot_size)}</span><div>${esc((s.visual_action || '').slice(0, 48))}</div></div>
        </div>`).join('')}
      </div>
    </div>
  </aside>`;
}

function renderWorkshopStep1(ws) {
  const brief = ws.brief || {};
  const locked = Boolean(ws.script_locked);
  const refVids = state.reference_videos || [];
  const refFile = brief.reference_file || '';
  const refAnalysis = refFile ? getCachedAnalysis(refFile) : null;
  if (refFile && !refAnalysis && !isOffline()) fetchReferenceAnalysis(refFile);
  const refBd = refAnalysis?.breakdown || null;
  const keepPool = [...new Set([
    ...((refBd?.adaptation_blueprint?.keep_skeleton) || []),
    ...(brief.keep_items || []),
  ])];
  const checkedSet = new Set(brief.keep_items || []);
  const swap = brief.swap_items || {};
  const isRunning = ws.active_job?.status === 'running';
  const isCodex = state.capabilities?.codex && ws.execution_mode === 'codex';

  return `<div class="card" style="display:grid;gap:14px">
    <h3><span>创作简报</span>${locked ? `<span class="pill">续写第 ${esc(ws.next_act_id)} 幕</span>` : ''}</h3>
    ${locked ? `<div class="ws-qa-box pass"><strong style="font-size:13px">已锁定前幕受只读保护</strong><div class="muted">新幕单独编写，前面已经锁定的内容会保留。</div></div>` : ''}
    <div class="ws-form-grid">
      ${locked ? '<input type="hidden" id="wsMode" value="append_act">' : ''}
      ${locked ? `<div class="ws-field"><label for="wsTargetAct">追加幕号</label><input id="wsTargetAct" value="${esc(brief.target_act || ws.next_act_id)}"></div>` : ''}
      <div class="ws-field">
        <label for="wsDuration">目标时长</label>
        <select id="wsDuration">
          ${['30-45秒', '45-60秒', '60-90秒', '90-120秒', '多幕连载（单幕60-90秒）'].map(d => `<option value="${d}" ${brief.target_duration === d ? 'selected' : ''}>${d}</option>`).join('')}
        </select>
      </div>
      <div class="ws-field">
        <label for="wsActCount">本次规划幕数</label>
        <input id="wsActCount" type="number" min="1" max="10" value="${Number(brief.act_count || 1)}" ${locked ? 'disabled' : ''}>
      </div>
      <div class="ws-field">
        <label for="wsEndingType">结尾收束类型</label>
        <select id="wsEndingType">
          <option value="aftertaste" ${brief.ending_type !== 'cliffhanger' ? 'selected' : ''}>单集留白余韵（1–2s 情绪呼吸）</option>
          <option value="cliffhanger" ${brief.ending_type === 'cliffhanger' ? 'selected' : ''}>连载集尾 3 秒悬念卡点</option>
        </select>
      </div>
    </div>
    <div class="ws-field">
      <label for="wsPremise">${locked ? '本幕承接剧情与核心反转想法' : '核心故事点子 / 改编前提'}</label>
      <textarea id="wsPremise" rows="3" placeholder="${locked ? '例如：第 2 幕紧接雨夜下车后，林晚走进便利店发现收银员戴着同款旧手表…' : '例如：全家福拍了三遍，过生日的母亲每次都被挤在取景框外，直到第四次她自己按下了快门…'}">${esc(brief.premise || '')}</textarea>
    </div>
    <div class="ws-form-grid">
      <div class="ws-field"><label for="wsTone">情绪基调</label><input id="wsTone" placeholder="例如：克制压抑 → 微释怀 / 冷峻悬疑" value="${esc(brief.tone || '')}"></div>
      <div class="ws-field"><label for="wsStyleHint">视觉与质感偏好</label><input id="wsStyleHint" placeholder="例如：35mm 实拍负片质感、冷青暗部配 2700K 暖钨丝灯" value="${esc(brief.style_hint || '')}"></div>
    </div>
    ${!activeReplica() && brief.mode === 'adaptation' ? `<div class="ws-adapt-box">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <strong>从参考片中保留什么</strong>
        <div class="toolbar">
          <select id="wsRefSelect" onchange="state.script_workshop.brief.reference_file=this.value;renderScriptRoom()">
            <option value="">不关联对标原片</option>
            ${refVids.map(v => `<option value="${esc(v.file)}" ${v.file === refFile ? 'selected' : ''}>${esc(v.name)}</option>`).join('')}
          </select>
          ${refFile ? `<button type="button" onclick="refDrawerOpen=!refDrawerOpen;renderScriptRoom()">${refDrawerOpen ? '收起原片速查' : '展开原片速查'}</button>` : ''}
        </div>
      </div>
      ${keepPool.length ? `<div class="ws-field"><label>勾选要保留的原片节奏/结构骨架</label>
        <div class="ws-check-grid">${keepPool.map(item => `<label class="ws-check-item"><input type="checkbox" data-ws-keep value="${esc(item)}" ${checkedSet.has(item) ? 'checked' : ''}><span>${esc(item)}</span></label>`).join('')}</div>
      </div>` : ''}
      <div class="ws-field"><label for="wsCustomKeep">额外指定保留项（可选，分号或换行分隔）</label><input id="wsCustomKeep" placeholder="例如：保留前 3 秒强反差开场节奏；保留中段静默 1 秒缓冲"></div>
      <div class="ws-form-grid">
        <div class="ws-field"><label for="wsSwapTheme">替换题材 / 冲突外壳</label><input id="wsSwapTheme" value="${esc(swap.theme || '')}" placeholder="例如：把职场冲突换成父女旧餐馆夜谈"></div>
        <div class="ws-field"><label for="wsSwapChars">替换人物关系（建议 1–2 主角）</label><input id="wsSwapChars" value="${esc(swap.characters || '')}" placeholder="例如：退休修表匠 + 返乡女儿"></div>
        <div class="ws-field"><label for="wsSwapSpace">主要场景（1–2 处）</label><input id="wsSwapSpace" value="${esc(swap.space || '')}" placeholder="例如：雨夜老巷 24 小时便利店"></div>
        <div class="ws-field"><label for="wsSwapProp">贯穿剧情的道具和变化</label><input id="wsSwapProp" value="${esc(swap.prop || '')}" placeholder="例如：旧怀表（停走 → 突然滴答走动）"></div>
      </div>
      <div class="ws-field"><label for="wsSwapHook">黄金 3 秒钩子构想</label><input id="wsSwapHook" value="${esc(swap.hook_idea || '')}" placeholder="例如：特写裂纹屏幕突然亮起一条来自三年前的语音"></div>
      <label class="ws-check-item" style="width:fit-content"><input type="checkbox" id="wsApplySub" ${brief.apply_subtraction !== false ? 'checked' : ''}><span>启用 AI 制片减法（强制收敛人物 ≤ 3、单空间 ≤ 2，提高跨镜一致性）</span></label>
    </div>` : ''}
    <div class="toolbar">
      <button type="button" onclick="postWorkshop({action:'save_brief',brief:collectBriefFromDom()},'创作简报已保存')">保存简报</button>
      ${isCodex
        ? `<button type="button" class="btn-accent" ${isRunning ? 'disabled' : ''} onclick="postWorkshop({action:'generate_outline',brief:collectBriefFromDom()},'正在构思故事蓝图与节拍大纲…')">${isRunning ? '正在生成蓝图…' : '起草故事蓝图'}</button>`
        : `<button type="button" class="btn-accent" onclick="(async()=>{const r=await postWorkshop({action:'save_brief',brief:collectBriefFromDom()});if(r)copyText(r.handoff_prompts.outline,'已保存简报并复制指令，粘贴给对话中的 AI 助手 即可生成大纲');})()">交给 AI 助手起草大纲</button>`}
      ${isCodex ? `<button type="button" class="quiet" onclick="(async()=>{const r=await postWorkshop({action:'save_brief',brief:collectBriefFromDom()});if(r)copyText(r.handoff_prompts.outline,'已复制大纲接力指令');})()">也可交给对话中的 AI 助手</button>` : ''}
      <button type="button" style="margin-left:auto" onclick="postWorkshop({action:'set_step',step:2})">查看故事蓝图</button>
    </div>
    ${ws.active_job?.message && ws.active_job.kind === 'outline' ? `<p class="muted" style="margin:0;font-size:12.5px" role="status">${esc(ws.active_job.message)}</p>` : ''}
  </div>`;
}

function createBlankOutline() {
  const ws = state.script_workshop;
  const act = ws.brief?.target_act || '01';
  ws.outline = {
    logline:'', fixed_style_sentence:'', asset_style_sentence:'', mood_and_anti_ai:'',
    actors:[{id:'ACT-01',name:'',baseline_look:'',voice_anchor:'',ref_audio_path:''}],
    spaces:[{id:'SPC-01',name:'',topology_and_lights:''}], props:[{id:'PRP-01',name:'',s0:'',s1:''}],
    acts:[{act_id:act,title:'第 '+act+' 幕',hook_3s:'',ending:'',
      beats:[{beat_id:'B01',phase:'起势',summary:'',visual_subtext:'',dialogue_hint:''}],
      handoff_4d:ws.script_locked ? {appearance:'',emotion_voice:'',blocking_gaze:'',space_prop:''} : null}],
    adaptation_table:[]
  };
  outlineDraftDirty = true;
  renderScriptRoom();
  byId('olLogline')?.focus({preventScroll:true});
}
function renderWorkshopStep2(ws) {
  const ol = ws.outline;
  const isRunning = ws.active_job?.status === 'running';
  const isCodex = state.capabilities?.codex && ws.execution_mode === 'codex';
  if (!ol) {
    return `<div class="card" style="display:grid;gap:12px">
      <h3><span>故事蓝图</span></h3>
      <p class="muted">还没有故事蓝图。可以手写人物、场景和每幕的转折，也可以把简报交给 AI 助手起草。</p>
      <div class="toolbar">
        <button type="button" onclick="postWorkshop({action:'set_step',step:1})">返回创作简报</button>
        <button type="button" onclick="createBlankOutline()">手动新建空白蓝图</button>
        <button type="button" class="btn-accent" onclick="copyText(state.script_workshop.handoff_prompts.outline,'已复制给对话中的 AI 助手 的大纲指令')">交给 AI 助手起草蓝图</button>
      </div>
    </div>`;
  }
  return `<div class="card" style="display:grid;gap:14px">
    <h3><span>故事蓝图</span></h3>
    <div class="ws-field"><label for="olLogline">用一句话讲故事</label><input id="olLogline" value="${esc(ol.logline || '')}"></div>
    <div class="ws-form-grid">
      <div class="ws-field"><label for="olFixedStyle">全片固定风格句（逐字复用）</label><textarea id="olFixedStyle" rows="2">${esc(ol.fixed_style_sentence || '')}</textarea></div>
      <div class="ws-field"><label for="olAssetStyle">角色和道具的底图风格</label><textarea id="olAssetStyle" rows="2">${esc(ol.asset_style_sentence || '')}</textarea></div>
    </div>
    <div class="ws-field"><label for="olMood">氛围与质感偏好</label><input id="olMood" value="${esc(ol.mood_and_anti_ai || '')}"></div>

    <div>
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>人物和说话特点</strong><button type="button" onclick="addOutlineRow('actor')">+ 添加人物</button></div>
      <div class="ws-outline-row column-labels"><span>编号</span><span>角色名</span><span>外形与服装</span><span>说话特点</span></div>
      ${(ol.actors || []).map((a, i) => `<div class="ws-outline-row" data-ol-actor="${i}" data-audio="${esc(a.ref_audio_path || '')}">
        <input data-f="id" value="${esc(a.id || '')}" placeholder="ACT-01">
        <input data-f="name" value="${esc(a.name || '')}" placeholder="角色名">
        <input data-f="baseline_look" value="${esc(a.baseline_look || '')}" placeholder="洁净中性常服与气质">
        <input data-f="voice_anchor" value="${esc(a.voice_anchor || '')}" placeholder="固定声线（音色/语速/停顿）">
        <button type="button" onclick="removeOutlineItem('actor',${i})">删</button>
      </div>`).join('')}
    </div>

    <div>
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>主要场景（建议 1–2 处）</strong><button type="button" onclick="addOutlineRow('space')">+ 添加空间</button></div>
      <div class="ws-outline-row space-row column-labels"><span>编号</span><span>场景名</span><span>空间与光线</span></div>
      ${(ol.spaces || []).map((s, i) => `<div class="ws-outline-row space-row" data-ol-space="${i}">
        <input data-f="id" value="${esc(s.id || '')}" placeholder="SPC-01">
        <input data-f="name" value="${esc(s.name || '')}" placeholder="单空间名">
        <input data-f="topology_and_lights" value="${esc(s.topology_and_lights || '')}" placeholder="墙体折角/门窗家具/实用光源/180°视线轴">
        <button type="button" onclick="removeOutlineItem('space',${i})">删</button>
      </div>`).join('')}
    </div>

    <div>
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>重要道具及变化</strong><button type="button" onclick="addOutlineRow('prop')">+ 添加道具</button></div>
      <div class="ws-outline-row prop-row column-labels"><span>编号</span><span>道具名</span><span>起初</span><span>后来</span></div>
      ${(ol.props || []).map((p, i) => `<div class="ws-outline-row prop-row" data-ol-prop="${i}">
        <input data-f="id" value="${esc(p.id || '')}" placeholder="PRP-01">
        <input data-f="name" value="${esc(p.name || '')}" placeholder="道具名">
        <input data-f="s0" value="${esc(p.s0 || '')}" placeholder="起初的状态">
        <input data-f="s1" value="${esc(p.s1 || '')}" placeholder="后来的状态">
        <button type="button" onclick="removeOutlineItem('prop',${i})">删</button>
      </div>`).join('')}
    </div>

    <div style="display:grid;gap:10px">
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>分幕节拍大纲</strong><button type="button" onclick="addOutlineRow('act')">+ 添加分幕</button></div>
      ${(ol.acts || []).map((act, aIdx) => `<div class="ws-act-card" data-ol-act="${aIdx}">
        <div class="ws-form-grid">
          <div class="ws-field"><label>幕号</label><input data-f="act_id" value="${esc(act.act_id || '')}"></div>
          <div class="ws-field"><label>幕名</label><input data-f="title" value="${esc(act.title || '')}"></div>
          <div class="ws-field"><label>黄金 3 秒钩子（视觉 + 听觉）</label><input data-f="hook_3s" value="${esc(act.hook_3s || '')}"></div>
        </div>
        ${act.handoff_4d ? `<div class="ws-adapt-box">
          <strong>第 ${esc(act.act_id)} 幕如何接上前一幕</strong>
          <div class="ws-form-grid">
            <div class="ws-field"><label>1. 妆容与生理余韵</label><input data-h4="appearance" value="${esc(act.handoff_4d.appearance || '')}"></div>
            <div class="ws-field"><label>2. 情绪与声线弧</label><input data-h4="emotion_voice" value="${esc(act.handoff_4d.emotion_voice || '')}"></div>
            <div class="ws-field"><label>3. 站坐位与视线朝向</label><input data-h4="blocking_gaze" value="${esc(act.handoff_4d.blocking_gaze || '')}"></div>
            <div class="ws-field"><label>4. 场景与道具的变化</label><input data-h4="space_prop" value="${esc(act.handoff_4d.space_prop || '')}"></div>
          </div>
        </div>` : ''}
        <div style="display:grid;gap:6px">
          <div style="display:flex;justify-content:space-between;align-items:center"><span class="muted" style="font-size:12.5px">节拍推进（动作事件 / 视觉潜台词 / 台词方向）</span><button type="button" onclick="addOutlineBeat(${aIdx})">+ 加节拍</button></div>
          ${(act.beats || []).map((b, bIdx) => `<div class="ws-beat-row" data-ol-beat="${bIdx}">
            <input data-f="beat_id" value="${esc(b.beat_id || '')}" placeholder="B01">
            <input data-f="phase" value="${esc(b.phase || '')}" placeholder="起势/反转">
            <input data-f="summary" value="${esc(b.summary || '')}" placeholder="具象事件与动作">
            <input data-f="visual_subtext" value="${esc(b.visual_subtext || '')}" placeholder="视觉潜台词">
            <input data-f="dialogue_hint" value="${esc(b.dialogue_hint || '')}" placeholder="精炼口语方向">
            <button type="button" onclick="removeOutlineItem('beat',${aIdx},${bIdx})">删</button>
          </div>`).join('')}
        </div>
        <div class="ws-field"><label>本幕结尾收束</label><input data-f="ending" value="${esc(act.ending || '')}"></div>
      </div>`).join('')}
    </div>

    <div class="ws-field">
      <label for="olFeedback">想让 AI 迭代蓝图？写一句调整方向（可选）</label>
      <input id="olFeedback" placeholder="例如：把配角合并掉，只留母女二人；把高潮反转提前 10 秒并改用旧饭盒做物证">
    </div>
    <div class="toolbar">
      <button type="button" onclick="postWorkshop({action:'save_outline',outline:collectOutlineFromDom()},'故事蓝图已保存')">保存蓝图修改</button>
      ${isCodex ? `<button type="button" ${isRunning ? 'disabled' : ''} onclick="postWorkshop({action:'generate_outline',outline:collectOutlineFromDom(),feedback:byId('olFeedback')?.value||''},'正在按意见迭代故事蓝图…')">按意见迭代蓝图</button>` : ''}
      ${isCodex
        ? `<button type="button" class="btn-accent" ${isRunning ? 'disabled' : ''} onclick="postWorkshop({action:'generate_script',outline:collectOutlineFromDom(),feedback:byId('olFeedback')?.value||''},'正在按确认蓝图展开完整拍摄剧本…')">${isRunning ? '正在生成剧本…' : '按确认蓝图生成拍摄剧本'}</button>`
        : `<button type="button" class="btn-accent" onclick="(async()=>{const r=await postWorkshop({action:'save_outline',outline:collectOutlineFromDom()});if(r)copyText(r.handoff_prompts.script,'已保存蓝图并复制指令，发给对话中的 AI 助手 即可生成完整拍摄剧本');})()">交给 AI 助手写剧本</button>`}
      <button type="button" style="margin-left:auto" onclick="postWorkshop({action:'set_step',step:3})">查看拍摄剧本</button>
    </div>
    ${ws.active_job?.message ? `<p class="muted" style="margin:0;font-size:12.5px" role="status">${esc(ws.active_job.message)}</p>` : ''}
  </div>`;
}

function renderWorkshopStep3(ws) {
  const sp = state.script_pack || { exists: false, content: '', has_body: false };
  const locked = Boolean(ws.script_locked);
  const job = ws.active_job || {};
  const hasCandidate = job.kind === 'script' && job.status === 'ready' && Boolean(job.content);
  const saved = ws.saved_draft;
  const draftContent = hasCandidate ? job.content : saved?.content;
  const isRunning = job.status === 'running';
  const isCodex = state.capabilities?.codex && ws.execution_mode === 'codex';
  const versions = ws.versions || [];
  const existingActs = ws.existing_acts || ['01'];

  const candidateCard = draftContent ? `<div class="card" id="generatedScript" style="display:grid;gap:12px;border-color:rgba(96,165,250,.5)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>已生成的剧本${saved ? ' · '+esc(saved.version_id) : ''}</strong>
      <div class="segmented">
        ${!locked && !isOffline() ? '<button type="button" onclick="toggleScriptEdit()" '+(isRunning || job.outdated ? 'disabled' : '')+'>修改这版剧本</button>' : ''}
        <button type="button" class="${workshopCandidateTab === 'preview' ? 'active' : ''}" onclick="workshopCandidateTab='preview';renderScriptRoom()">排版预览</button>
        ${hasCandidate && sp.has_body ? `<button type="button" class="${workshopCandidateTab === 'diff' ? 'active' : ''}" onclick="workshopCandidateTab='diff';renderScriptRoom()">与当前正文对比</button>` : ''}
      </div>
    </div>
    ${renderQaBanner(ws.candidate_validation, '候选稿制片体检')}
    ${job.outdated ? '<p class="warn" style="margin:0">提示：当前剧本在生成期间已被修改，建议对照 Diff 手动合并或基于最新剧本重新生成。</p>' : ''}
    ${hasCandidate && sp.has_body && workshopCandidateTab === 'diff'
      ? renderDiffHtml(ws.candidate_diff)
      : `<div class="md-doc" style="max-height:460px;overflow:auto;padding-right:6px">${renderMarkdown(draftContent)}</div>`}
    <div class="toolbar">
      ${hasCandidate && !isOffline() ? `<button type="button" class="btn-ok" ${(job.outdated || ws.candidate_validation?.p0?.length) ? 'disabled' : ''} onclick="postWorkshop({action:'accept_candidate',job_id:'${esc(job.job_id)}'},'已采用这版剧本，请审阅后锁本')">采用这版剧本</button>` : ''}
      <button type="button" onclick="copyText(state.script_workshop.active_job?.content || state.script_workshop.saved_draft?.content, '已复制剧本全文')">复制这版剧本</button>
    </div>
  </div>` : '';

  const localReviseCard = sp.has_body && !isOffline() && !scriptEditMode ? `<div class="card" style="display:grid;gap:10px">
    <h3><span>${locked ? `追加第 ${esc(ws.next_act_id)} 幕或交接续写` : '局部定向改稿（仅改选中范围，其余章节原样保护）'}</span></h3>
    ${locked
      ? `<div class="toolbar">
          <span class="muted">前面的正文已锁定，可以继续规划第 ${esc(ws.next_act_id)} 幕。</span>
          <button type="button" class="btn-accent" onclick="postWorkshop({action:'set_step',step:1})">开始规划追加第 ${esc(ws.next_act_id)} 幕 →</button>
        </div>`
      : `<div class="ws-form-grid">
          <div class="ws-field">
            <label for="wsReviseScope">修改范围</label>
            <select id="wsReviseScope">
              <option value="full">全篇润色 / 重构</option>
              <option value="style">仅改第 1 章（定调卡与两句风格句）</option>
              <option value="cast_space">仅改第 2 章（人物、声线、单空间与道具）</option>
              ${existingActs.map(a => `<option value="act:${esc(a)}">仅改第 ${esc(a)} 幕正文（保护其它幕与设定）</option>`).join('')}
              <option value="adaptation_table">仅改第 4 章（参考视频改编对照简表）</option>
            </select>
          </div>
          <div class="ws-field" style="grid-column:span 2">
            <label for="wsReviseNote">精准修改意见</label>
            <input id="wsReviseNote" placeholder="例如：把第 01 幕节拍 3 的解释性台词砍掉，改为把旧钥匙推回桌沿的无声动作">
          </div>
        </div>
        <div class="toolbar">
          ${isCodex
            ? `<button type="button" class="btn-accent" ${isRunning ? 'disabled' : ''} onclick="postWorkshop({action:'revise_script',scope:byId('wsReviseScope').value,feedback:byId('wsReviseNote').value},'正在按选定范围定向精修…')">${isRunning ? '定向改稿中…' : '定向生成修改稿'}</button>`
            : `<button type="button" class="btn-accent" onclick="copyText(state.script_workshop.handoff_prompts.script + '\\n本次局部修改范围：' + (byId('wsReviseScope')?.value||'full') + '\\n修改意见：' + (byId('wsReviseNote')?.value||''),'已复制定向改稿指令给对话中的 AI 助手')">复制定向改稿指令给对话中的 AI 助手</button>`}
          ${isCodex ? `<button type="button" class="quiet" onclick="copyText(state.script_workshop.handoff_prompts.script,'已复制剧本接力指令')">也可交给对话中的 AI 助手</button>` : ''}
        </div>
        ${job.message && job.kind === 'script' ? `<p class="muted" style="margin:0;font-size:12.5px" role="status">${esc(job.message)}</p>` : ''}`}
  </div>` : '';

  const versionCard = !isOffline() && versions.length ? `<div class="card" style="display:grid;gap:10px">
    <div class="ws-version-bar">
      <strong>版本历史与回退（${versions.length} 版）</strong>
      <select id="wsDiffLeft">
        ${versions.slice().reverse().map(v => `<option value="${esc(v.version_id)}">${esc(v.version_id)} · ${esc(v.summary || v.source)} (${esc((v.created_at || '').slice(5, 16).replace('T', ' '))})</option>`).join('')}
      </select>
      <button type="button" onclick="openVersionDiff()">对比与当前稿差异</button>
      <button type="button" onclick="readScriptVersion()">查看这版全文</button>
      ${!locked ? `<button type="button" onclick="postWorkshop({action:'restore_version',version_id:byId('wsDiffLeft').value},'已回退到所选历史版本')">一键回退到此版本</button>` : ''}
      ${workshopVersionDiff ? `<button type="button" onclick="workshopVersionDiff=null;renderScriptRoom()">关闭对比</button>` : ''}
    </div>
    ${workshopVersionDiff ? `<div><div class="muted" style="font-size:12px;margin-bottom:6px">对比：${esc(workshopVersionDiff.left)} → ${esc(workshopVersionDiff.right)}</div>${renderDiffHtml(workshopVersionDiff.diff)}</div>` : ''}
  </div>` : '';

  const mainDoc = scriptEditMode
    ? `<div class="card" style="display:grid;gap:10px">
        <h3><span>${scriptEditDraft?.source ? '修改生成的剧本' : '编辑剧本正文'}</span><span class="muted">保存后可在版本历史中查看</span></h3>
        <textarea id="scriptEditorBox" aria-label="剧本全文" class="script-editor">${esc(scriptEditDraft?.text ?? sp.content ?? '')}</textarea>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button type="button" onclick="toggleScriptEdit()">取消</button>
          <button type="button" class="btn-accent" onclick="saveProjectScript()">${scriptEditDraft?.source ? '保存修改稿' : '保存剧本修改'}</button>
        </div>
      </div>`
    : `<div class="card">
        ${sp.has_body
          ? `<div class="toolbar"><strong>当前剧本正文</strong>${!locked ? '<button type="button" onclick="toggleScriptEdit(true)">修改正文</button>' : ''}</div><div class="md-doc">${renderMarkdown(sp.content)}</div>`
          : `<div class="muted" style="padding:24px 0;text-align:center">还没有剧本正文。点击「编辑剧本」开始写，也可以先整理故事蓝图。</div>`}
      </div>`;

  if (scriptEditMode) return mainDoc;
  return `${candidateCard}${sp.has_body ? renderQaBanner(ws.validation, '剧本完整度') : ''}${sp.has_body || !draftContent ? mainDoc : ''}${localReviseCard}${versionCard}`;
}

function renderScriptWorkshop() {
  const ws = state.script_workshop || {
    step: 1, script_locked: Boolean(state.manifest?.project?.script_locked), next_act_id: '01',
    brief: {}, outline: null, versions: [], active_job: { status: 'idle' },
    validation: null, handoff_prompts: { outline: '', script: '' },
  };
  const step = showGeneratedScript || scriptEditMode ? 3 : Number(ws.step || 1);
  const hasRefs = (state.reference_videos || []).length > 0;
  const stepper = `<div class="ws-stepper" role="tablist" aria-label="剧本共创三步流程">
    <button type="button" class="ws-step-btn ${step === 1 ? 'active' : (ws.brief?.premise || ws.brief?.reference_file ? 'done' : '')}" onclick="postWorkshop({action:'set_step',step:1})">
      <strong>1 · 创作简报</strong><small>${ws.script_locked ? `滚动追加第 ${esc(ws.next_act_id)} 幕` : (ws.brief?.mode === 'adaptation' ? '对标留骨架 / 换血肉' : '原创点子、时长与基调')}</small>
    </button>
    <button type="button" class="ws-step-btn ${step === 2 ? 'active' : (ws.outline ? 'done' : '')}" onclick="postWorkshop({action:'set_step',step:2})">
      <strong>2 · 故事蓝图</strong><small>${ws.outline ? `已就绪 · ${(ws.outline.actors || []).length}人 / ${(ws.outline.spaces || []).length}景` : '安排人物、场景与转折'}</small>
    </button>
    <button type="button" class="ws-step-btn ${step === 3 ? 'active' : (state.script_pack?.has_body ? 'done' : '')}" onclick="postWorkshop({action:'set_step',step:3})">
      <strong>3 · 拍摄剧本</strong><small>${ws.script_locked ? '已锁本 · 可滚动追加新幕' : (state.script_pack?.has_body ? '检查正文、修改或查看旧稿' : '写正文并确认定稿')}</small>
    </button>
  </div>`;

  const bodyHtml = isOffline()
    ? renderWorkshopStep3(ws)
    : (step === 1 ? renderWorkshopStep1(ws) : step === 2 ? renderWorkshopStep2(ws) : renderWorkshopStep3(ws));

  const offlineNote = isOffline() ? `<div class="card">
    <h3><span>导演审阅批注</span><span class="pill">${ws.script_locked ? '已定本' : '改稿 / 确认'}</span></h3>
    <textarea id="scriptFeedbackNote" placeholder="写下你想调整的场景、角色或台词修改意见…"></textarea>
    <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px">
      <button onclick="copyScriptFeedback()">复制修改意见给 Agent</button>
      ${!ws.script_locked && state.script_pack?.has_body ? `<button class="btn-ok" onclick="lockProjectScript()">满意，立即锁本</button>` : ''}
    </div>
  </div>` : '';

  return `<div class="ws-shell ${refDrawerOpen && hasRefs ? 'with-drawer' : ''}">
    <div class="ws-main">${renderActiveReplicaBanner()}${!isOffline() ? stepper : ''}${bodyHtml}${offlineNote}</div>
    ${refDrawerOpen && hasRefs ? renderReferenceQuickDrawer() : ''}
  </div>`;
}

function renderScriptRoom() {
  byId("readingBoard").hidden = makingTools;
  byId("makingTools").hidden = !makingTools;
  if (!makingTools) { renderReadingBoard(); renderNextActionBar(); return; }
  referenceRenderPending = false;
  const m = state.manifest;
  const sp = state.script_pack || { exists: false, content: '', has_body: false };
  const locked = Boolean(m.project.script_locked);
  const refVids = state.reference_videos || [];
  if (!scriptSubView) {
    showGeneratedScript = Boolean(readableScript()) && (!locked || state.script_workshop?.step === 3);
    scriptSubView = (!locked && refVids.length && !sp.has_body && !activeReplica() &&
      !readableScript() && !state.script_workshop?.brief?.premise && !state.script_workshop?.outline &&
      !state.script_workshop?.brief?.direction_id && !state.script_workshop?.free_reference) ? 'breakdown' : 'workshop';
  }

  if (!refVids.length) scriptSubView = 'workshop';
  byId('scriptSubTabs').hidden = !refVids.length;
  const subB = byId('subTabBreakdown');
  const subW = byId('subTabWorkshop');
  if (subB && subW) {
    subB.classList.toggle('active', scriptSubView === 'breakdown');
    subB.setAttribute('aria-selected', String(scriptSubView === 'breakdown'));
    subW.classList.toggle('active', scriptSubView === 'workshop');
    subW.setAttribute('aria-selected', String(scriptSubView === 'workshop'));
  }

  const tb = [
    `<span class="pill ${locked ? 'ok' : 'warn'}">${locked ? '已锁本' + (m.project.script_locked_at ? ' · ' + esc(m.project.script_locked_at.slice(0, 16).replace('T', ' ')) : '') : (sp.has_body ? '待审阅锁本' : '草稿')}</span>`,
    !isOffline() ? `<button type="button" class="quiet" onclick="byId('refImportDialog').showModal()">+ 导入参考片</button>` : '',
    scriptSubView === 'workshop' && refVids.length ? `<button type="button" onclick="refDrawerOpen=!refDrawerOpen;renderScriptRoom()">${refDrawerOpen ? '收起原片速查' : '原片速查抽屉'}</button>` : '',
    !locked && !scriptEditMode && sp.has_body && state.script_workshop?.step !== 3 ? `<button id="lockScriptBtn" onclick="lockProjectScript()">确认定稿并锁本</button>` : '',
    !locked && scriptSubView === 'workshop' ? `<button onclick="toggleScriptEdit()">${scriptEditMode ? '取消本次修改' : '编辑剧本'}</button>` : '',
    sp.has_body ? `<button onclick="copyText(state.script_pack?.content || '', '已复制完整剧本原文')">复制剧本原文</button>` : '',
  ].filter(Boolean).join('');
  document.querySelector('#scriptToolbar').innerHTML = tb;

  document.querySelector('#scriptContainer').innerHTML =
    scriptSubView === 'breakdown' ? renderBreakdownRoom() : renderScriptWorkshop();
  const page = [currentSlug, scriptSubView, state.script_workshop?.step].join('/');
  if (page !== lastScriptPage) topOfWork();
  lastScriptPage = page;
  renderNextActionBar();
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
    makingTools ? lintPill : '',
    `<button type="button" class="safe-toggle-btn" onclick="toggleSafeZone()">安全区线框</button>`,
    makingTools && !isOffline() && scripts.length ? `<button id="runVideoLintBtn" onclick="runVideoLint()">检查视频提示词门禁 (${esc(scripts[0])})</button>` : '',
    makingTools && allItems.length ? `<button id="copyVideoSummary" class="btn-accent" onclick="copyVideoSummary()">复制视频审片/返工单给 Agent</button>` : '',
  ].filter(Boolean).join('');

  if (makingTools && vlint && (vlint.findings || []).length) {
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

  const rep = activeReplica();
  const repMonitor = rep && rep.source_file && hasPlayableVideo(rep.source_file)
    ? `<details class="card" style="margin-bottom:14px"><summary style="cursor:pointer;font-weight:600">原片对照 · ${esc(rep.source_file.split('/').pop())}（${rep.profile === 'reskin' ? '换设定复刻' : '高保真'} · ${rep.shot_map?.length || 0} 镜）</summary><div style="margin-top:10px"><video controls playsinline preload="metadata" style="width:100%;max-height:300px;background:#000;border-radius:8px" src="${esc(fileUrl(rep.source_file))}"></video></div></details>`
    : '';

  if (finals.length) {
    document.querySelector('#videosFinalBox').innerHTML = repMonitor + finals.map(f => {
      const st = f.review?.status || 'pending';
      const [stLabel, stCls] = videoStatusMeta(st);
      const cid = f.clip_id || f.name;
      const playable = hasPlayableVideo(f.file);
      return `
      <div class="video-theater" data-media-version="${esc(f.media_version)}" data-video-card="1" data-clip-id="${esc(cid)}">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
          <h3 style="margin:0;color:var(--text)">完整成片 · ${esc(f.filename)}</h3>
          <div class="pills">
            <span class="pill ${stCls}">${stLabel}</span>
            ${f.size_bytes ? `<span class="pill">${formatBytes(f.size_bytes)}</span>` : ''}
          </div>
        </div>
        <div class="video-stage">
          ${playable ? `<video controls playsinline preload="metadata" src="${fileUrl(f.file)}"></video>` : `<div class="muted" style="padding:36px 16px;text-align:center">独立文件未内嵌此视频。完整离线审片包可播放原片。</div>`}
          <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${safeStyle}"><span class="safe-label">${safeLbl}</span></div></div>
        </div>
        <div style="margin-top:10px;display:flex;flex-direction:column;gap:8px">
          <textarea class="vnote-input" placeholder="记录成片验收意见（如：00:25 字幕偏晚 0.2s、01:05 车铃切点很棒）…">${esc(f.review?.note || '')}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:8px">
            ${playable ? `<a class="btn-link-secondary" href="${esc(fileUrl(f.file))}" download="${esc(f.filename)}">下载视频</a>` : ''}
            <button class="btn-ok" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'approved')">确认成片定稿</button> ${deleteButton(f.file)}
            <button class="btn-warn" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'revise')">需后期微调</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" onclick="submitVideoReview(this, 'reshoot')">需返工重剪</button>
          </div>
        </div>
      </div>`;
    }).join('');
  } else {
    document.querySelector('#videosFinalBox').innerHTML = repMonitor + (clips.length
      ? '<div class="card" style="margin-bottom:14px"><div class="muted">已生成下方单镜视频，合成整片后完整放映厅会自动出现在这里。</div></div>'
      : '<div class="card" style="margin-bottom:14px"><h3>视频成片放映厅</h3><div class="muted">本幕画面定稿并通过检查后，就可以制作视频。在这里看整片、听每一镜，并记下修改意见。</div></div>');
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
        const refShot = findReplicaShot({ clipName: c.name, shotId: c.name });
        const mediaHtml = playable
          ? `<video controls playsinline preload="metadata" src="${fileUrl(c.file)}"></video>`
          : (poster
              ? `<img src="${fileUrl(poster)}" alt="${esc(c.name)}" style="width:100%;max-height:220px;object-fit:contain;display:block;cursor:zoom-in" data-zoom-src="${esc(fileUrl(poster))}" data-zoom-caption="${esc(cid)} · 首帧参考" onclick="openZoomEl(this)">`
              : `<div class="muted" style="padding:28px 12px;text-align:center">片头/片尾卡 · 请看上方完整成片</div>`);
        return `
        <article class="card video-card" data-media-version="${esc(c.media_version)}" data-video-card="1" data-clip-id="${esc(cid)}">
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
          ${refShot ? renderCompactReplicaCompare(refShot, '原片镜对照') : ''}
          ${c.dialogue && c.dialogue !== '无' ? `<div style="font-size:12.5px;color:var(--text)">${esc(c.dialogue)}</div>` : ''}
          ${c.camera_move ? `<div class="muted">运镜 · ${esc(workLabel(c.camera_move))}</div>` : ''}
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


function toggleScriptEdit(bodyOnly = false) {
  if (state.manifest.project.script_locked) return;
  scriptEditMode = !scriptEditMode;
  if (scriptEditMode) {
    const ws = state.script_workshop || {};
    const job = ws.active_job || {};
    const candidate = !bodyOnly && !isOffline() && job.kind === 'script' && job.status === 'ready' && job.content;
    const saved = !bodyOnly && !isOffline() && ws.saved_draft;
    const source = candidate ? {job_id:job.job_id} : saved ? {version_id:saved.version_id} : null;
    scriptEditDraft = {source, text:candidate || saved?.content || state.script_pack?.content || ''};
  } else {
    scriptEditDraft = null;
  }
  scriptPage('workshop',3);
  if (scriptEditMode) byId('scriptEditorBox')?.focus({preventScroll:true});
}

async function saveProjectScript() {
  const content = document.querySelector('#scriptEditorBox')?.value || '';
  if (!content.trim()) { toast('请先写下剧本正文，再保存。'); byId('scriptEditorBox')?.focus(); return; }
  if (scriptEditDraft?.source) {
    const draft = scriptEditDraft;
    const res = await postWorkshop({action:'save_candidate_edit', ...draft.source, content});
    if (!res || draft !== scriptEditDraft) return;
    if (draft.text !== content) {
      draft.source = {job_id:res.active_job.job_id};
      toast('上一份修改已保存，新输入的文字可以继续保存。');
      return;
    }
    scriptEditMode = false;
    scriptEditDraft = null;
    workshopCandidateTab = 'preview';
    scriptPage('workshop',3);
    toast('修改稿已保存，可继续修改或采用这版剧本。');
    return;
  }
  if (isOffline()) {
    if (state?.script_pack) {
      state.script_pack.content = content;
      state.script_pack.has_body = Boolean(content.trim());
    }
    scriptEditMode = false;
    scriptEditDraft = null;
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
  scriptEditDraft = null;
  toast(' 剧本包修改已保存');
  await load();
}

async function lockProjectScript(confirmed = false) {
  if (state.manifest.project.script_locked || !state.script_pack?.has_body) return;
  const missing = state.script_workshop?.validation?.p0 || [];
  if (missing.length && !confirmed) {
    byId('lockMissing').replaceChildren(...missing.map(item=>{
      const li = document.createElement('li'); li.textContent = scriptCheckMessage(item); return li;
    }));
    byId('lockConfirmDialog').showModal();
    return;
  }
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
  toast('剧本已锁定，现在可以挑选全片定调图');
  await load();
  activateTab('assets');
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
  const slug = currentSlug;
  toast('正在导入参考片…');
  const params = new URLSearchParams({ filename: file.name });
  if (currentSlug) params.set('project', currentSlug);
  const r = await fetch('/api/upload-reference?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '对标视频上传失败');
  const data = await r.json();
  if (currentSlug !== slug) return;
  byId('refImportDialog').close();
  selectedRefFile = data.file;
  replicaDraft = null;
  scriptSubView = 'breakdown';
  const frames = data.intake?.frames ? `，已自动拆出 ${data.intake.frames} 帧拉片接触表` : '';
  toast(`对标视频已上传：${data.name}${frames}`);
  await load();
  if (byId('readerDialog').open) readerReferences();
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
  const mediaVersion = card?.dataset.mediaVersion;
  if (status === 'approved' && !card?.querySelector('video')) return toast('请先打开可播放的视频');
  const note = card?.querySelector('.vnote-input')?.value || '';
  if (isOffline()) {
    const rec = { clip_id: clipId, media_version: mediaVersion, status, note, updated_at: new Date().toISOString() };
    if (!state.manifest.video_reviews) state.manifest.video_reviews = {};
    state.manifest.video_reviews[clipId] = rec;
    const v = state.videos || {};
    [...(v.finals || []), ...(v.clips || [])].forEach(item => {
      if ((item.clip_id || item.name) === clipId && item.media_version === mediaVersion) item.review = rec;
    });
    saveOfflineDraft();
    render();
    toast(`${clipId} 的离线审片意见已保存`);
    return;
  }
  const r = await fetch('/api/video-review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: currentSlug, clip_id: clipId, media_version: mediaVersion, status, note }),
  });
  if (!r.ok) return showResponseError(r, '保存视频审片失败');
  const result = await r.json();
  if (result.changed) {await load(); toast(result.message); return;}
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
  resetReader();
  makingTools = false;
  scriptEditDraft = null;
  showGeneratedScript = false;
  const notice = byId('toast');
  clearTimeout(notice._t);
  notice.style.display = 'none';
  lastManualToastAt = -Infinity;
  productionView = null;
  byId('roughResult').replaceChildren();
  byId('roughAct').value = byId('productionAct').value = 1;
  selectedAct = directorUnit = directorVersion = null;
  activeShots = [];
  scriptEditMode = false;
  scriptSubView = null;
  selectedRefFile = '';
  breakdownEditMode = false;
  breakdownMdMode = false;
  outlineDraftDirty = false;
  replicaDraft = null;
  routeSaving = false;
  lastScriptPage = '';
  refDrawerOpen = false;
  workshopCandidateTab = 'preview';
  workshopVersionDiff = null;
  directorReplicaCompare = true;
  directorReplicaRefId = '';
  refAnalysisCache.clear();
  clearTimeout(timer);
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
  if (!state?.manifest) return;
  document.querySelectorAll('.online-only').forEach(el => { el.hidden = isOffline(); });
  if (view === 'script' || !view) { if (makingTools) { renderAssetLibrary(); renderScreeningRoom(); } renderScriptRoom(); }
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
  const list = (unit?.versions || []).filter(v=>!state.available_version_files || state.available_version_files.includes(v.file));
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
  byId('workspaceShell').classList.add('inspector-open');
  document.getElementById('closeInspector').focus({preventScroll:true});
}

function closeUnitInspector(restoreFocus = true) {
  inspectedUnit = inspectorVersion = null;
  document.getElementById('unitInspector').hidden = true;
  byId('workspaceShell').classList.remove('inspector-open');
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

function unitReferenceShot(unit) {
  if (unit?.layer !== 'shot') return null;
  const manual = unit.id === directorUnit && activeReplica()?.shot_map?.find(s=>s.ref_shot_id === directorReplicaRefId);
  return manual || findReplicaShot({shotId:unit.shot_id, unitId:unit.id, shotOrder:unit.shot_order});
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
  const refShot = unitReferenceShot(unit);
  body.dataset.unit = unit.id;
  body.innerHTML = `
    <div class="inspector-overview"><div class="inspector-kicker">${esc(workLabel(unit.layer))}</div><h3>${esc(unitDisplayName(unit,state.manifest.entities))}</h3>
      <div class="pills"><span class="pill ${statusPillClass(unit.review_status)}">${esc(workLabel(unit.review_status))}</span>
      ${unit.dirty ? '<span class="pill warn">上游改版 · 待重审</span>' : ''}
      ${unit.model ? `<span class="pill">${esc(unit.model)}</span>` : ''}
      ${unit.aspect_ratio ? `<span class="pill">${esc(unit.aspect_ratio)}</span>` : ''}</div></div>
    <div class="inspector-preview">${stageFrame(version, unit.title || unit.id, '待上传候选图')}</div>
    ${refShot ? `<div class="inspector-block"><h3>原片画面对照</h3>${renderCompactReplicaCompare(refShot, '原片对应镜')}</div>` : ''}
    <div class="inspector-block"><div class="asset-heading"><h3>画面版本</h3><span class="muted">${versions.length} 版</span></div>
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
  if (!selectedAct) selectedAct = acts[0] || '01';
  if (!acts.includes(selectedAct)) acts.push(selectedAct);
  byId('productionAct').value = Number(selectedAct);
  const actPicker = document.getElementById('actSelect');
  actPicker.innerHTML = acts.map(a => `<option value="${esc(a)}">第 ${esc(a)} 幕</option>`).join('');
  actPicker.value = selectedAct;
  actPicker.disabled = !acts.length;
  activeShots = shots.filter(u => workAct(u.act || '01') === selectedAct);
  if (!activeShots.some(s => s.id === directorUnit)) {
    directorReplicaRefId = '';
    directorUnit = activeShots[0]?.id;
    directorVersion = null;
  }
  const unit = activeShots.find(s => s.id === directorUnit);
  const version = chooseVersion(unit, directorVersion);
  directorVersion = version?.version || null;
  const duration = activeShots.reduce((n,s) => n + Number(s.est_duration_sec || 0), 0);
  const repObj = activeReplica();
  const repShots = repObj?.shot_map || [];
  const refShot = unitReferenceShot(unit);
  document.getElementById('storyStats').textContent = `${activeShots.length} 个关键帧 · ${duration.toFixed(1)} 秒${repObj ? ' · 原片复刻对照' : ''}`;
  document.getElementById('playAnimatic').disabled = !activeShots.length;
  document.getElementById('directorStage').innerHTML = refShot && directorReplicaCompare
    ? `<div class="replica-split">
        <div class="replica-pane">
          <div class="replica-pane-head">
            <label style="display:inline-flex;align-items:center;gap:6px"><strong>原片对照</strong>
              <select style="padding:2px 6px;font-size:12px" onchange="directorReplicaRefId=this.value;renderDirector();if(inspectedUnit)renderInspector()">
                ${repShots.map(s => `<option value="${esc(s.ref_shot_id)}" ${s.ref_shot_id === refShot.ref_shot_id ? 'selected' : ''}>${esc(s.ref_shot_id)} (${Number(s.start_sec || 0).toFixed(1)}s–${Number(s.end_sec || 0).toFixed(1)}s)</option>`).join('')}
              </select>
            </label>
            <span class="pill">${Number(refShot.duration_sec || 0).toFixed(1)}s</span>
          </div>
          ${refShot.frame_file
            ? `<img src="${esc(fileUrl(refShot.frame_file))}" alt="${esc(refShot.ref_shot_id)}" data-zoom-src="${esc(fileUrl(refShot.frame_file))}" data-zoom-caption="原片 ${esc(refShot.ref_shot_id)}" onclick="openZoomEl(this)">`
            : '<span class="stage-empty">原片该镜无抽帧</span>'}
          <div class="muted" style="font-size:12px">${esc(refShot.shot_size)} · ${esc(refShot.camera_angle_move)}</div>
          <div style="font-size:12.5px">${esc(refShot.visual_action || '')}</div>
        </div>
        <div class="replica-pane">
          <div class="replica-pane-head"><strong>本剧画面 · ${esc(unitDisplayName(unit,state.manifest.entities))}</strong><span class="pill ${statusPillClass(unit.review_status)}">${esc(workLabel(unit.review_status))}</span></div>
          ${stageFrame(version, unit?.title || directorUnit, '此关键帧待出图')}
        </div>
      </div>`
    : stageFrame(version, unit?.title || directorUnit, unit ? '此关键帧待出图' : '本幕尚无分镜');
  document.getElementById('stageControls').innerHTML = unit ? `
    <div><strong>${esc(unitDisplayName(unit,state.manifest.entities))}</strong><p class="muted">${esc(workLabel(unit.keyframe_slot || 'start'))} · ${esc(workLabel(unit.planned_camera_move || 'locked'))} · ${esc(unit.est_duration_sec || 0)} 秒</p>
    ${unit.dialogue_excerpt ? `<p>「${esc(unit.dialogue_excerpt)}」</p>` : ''}${unit.cut_note ? `<p class="muted">${esc(unit.cut_note)}</p>` : ''}</div>
    <div class="toolbar"><div class="version-rail">${(unit.versions || []).map(v => `<button aria-pressed="${v.version === directorVersion}" data-version="${esc(v.version)}" onclick="selectDirectorVersion(this.dataset.version)">${esc(v.version)}</button>`).join('')}</div>
      ${refShot ? `<button type="button" class="${directorReplicaCompare ? 'btn-accent' : ''}" onclick="directorReplicaCompare=!directorReplicaCompare;renderDirector()">${directorReplicaCompare ? '隐藏原片对照' : '并排原片对照'}</button>` : ''}
      <button onclick="openUnitInspector(directorUnit)">检查器</button><button onclick="openScribble(directorUnit,chooseVersion(state.manifest.units[directorUnit], directorVersion)?.file)">涂鸦</button>
      <button onclick="openCompareModal(directorUnit)" ${(unit.versions || []).length < 2 ? 'disabled' : ''}>对比</button><button onclick="openFastReview(directorUnit)">键盘快审</button>
    </div>` : '';
  document.getElementById('storyboard').innerHTML = activeShots.map(s => {
    const path = latestFile(s);
    return `<button class="film-frame" data-shot="${esc(s.id)}" aria-pressed="${s.id === directorUnit}" onclick="selectDirectorUnit(this.dataset.shot)">
      <span class="film-image">${path ? `<img src="${esc(fileUrl(path))}" alt="" loading="lazy">` : '<span>待出图</span>'}<small>${esc(s.est_duration_sec || 0)}s</small></span>
      <b>${esc(unitDisplayName(s,state.manifest.entities))}</b><span class="muted">${esc(workLabel(s.keyframe_slot || 'start'))} · ${esc(workLabel(s.planned_camera_move || 'locked'))}</span>
    </button>`;
  }).join('');
  const warnings = Object.entries(state.breathing_warnings || {}).filter(([key]) => workAct(key) === selectedAct).flatMap(([,items]) => items);
  document.getElementById('breathingBox').innerHTML = warnings.map(w => `<p class="warning-banner">呼吸节奏 · ${esc(w.message)}</p>`).join('');
  const arc = actEntries.find(([key]) => workAct(key) === selectedAct)?.[1]?.visual_arc || [];
  document.getElementById('arcBox').innerHTML = arc.length ? `<details open><summary>全幕画面变化</summary>${arc.map(line => `<p>${esc(line)}</p>`).join('')}</details>` : '';
}

function selectDirectorUnit(id) {
  directorUnit = id;
  directorReplicaRefId = '';
  directorVersion = null;
  renderDirector();
  if (inspectedUnit) openUnitInspector(id);
}
function selectDirectorVersion(version) {
  directorVersion = version;
  renderDirector();
  if (inspectedUnit === directorUnit) { inspectorVersion = version; renderInspector(); }
}
function changeAct(act) {
  selectedAct = workAct(act);
  directorUnit = directorVersion = null;
  directorReplicaRefId = '';
  productionView = null;
  renderDirector();
  if (inspectedUnit) {
    if (directorUnit) openUnitInspector(directorUnit);
    else closeUnitInspector(false);
  }
  renderNextActionBar();
  renderProductionDesk();
}
byId('actSelect').onchange = event => changeAct(event.target.value);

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
  const hero = state.manifest.units?.['HERO-LOOKDEV'];
  const bases = Object.values(state.manifest.units || {}).filter(u=>u.layer === 'entity');
  const heroFile = latestFile(hero);
  byId('heroCard').innerHTML = `<div class="hero-image">${heroFile ? `<img src="${esc(fileUrl(heroFile))}" alt="全片定调图">` : icon('image',36)}</div>
    <div><h3>全片定调图</h3><p>${approvedStill(hero) ? '已定稿，后续分镜沿用这版画面风格。' :
      heroFile ? '候选画面已就绪，挑一版作为全片的视觉基准。' : '在这里确认全片的光线、色彩和质感。'}</p>
    ${hero ? `<button onclick="openUnitInspector('HERO-LOOKDEV')">${heroFile ? '查看与挑片' : '查看定调要求'}</button>` : '<span class="muted">等待定调图</span>'}</div>`;
  const audio = state.audio_assets || [];
  document.getElementById('assetCount').textContent = `${stills.length + bases.length + (hero ? 1 : 0)} 项视觉资产 · ${audio.length} 条干声`;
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
      <strong>${esc(unitDisplayName(u,state.manifest.entities))}</strong><small>${esc(workLabel(u.layer))} · ${esc(workLabel(u.review_status))}</small></button>`;
  }).join('') || '<p class="muted">登记角色、场景和道具后，可以在这里逐项挑选底图。</p>';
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
  updateRoughControls();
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
  if (!state.capabilities?.codex || (kind === 'video' && !state.capabilities.ffmpeg)) return '';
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
  return productionView === p && currentSlug === p.slug && byId('autoProductionDialog').open && !isOffline();
}
function renderProductionDesk() {
  if (isOffline() || !byId('autoProductionDialog').open || !currentSlug) return;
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
  return items.map(u=>({kind:'image',id:u.id,label:unitDisplayName(u,state.manifest.entities) + (u.review_status === 'approved' ? ' · 已定稿' : ''),unit:u}))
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
  const rep = activeReplica();
  if (rep) {
    say(row(), `原片复刻基准已启用（${rep.profile === 'reskin' ? '换设定复刻' : '原味高保真'} · 参考原片 ${rep.shot_map?.length || 0} 个拉片切点 · 有机归并 · 纯文本护栏）`);
  }
  const nextStage=p.prep?.steps.find(step=>!step.done);
  if (nextStage?.reason && !nextStage.enabled) say(row(),nextStage.reason);
  const planning=row();
  for (const step of p.prep?.steps || []) {
    const label=prepLabels[step.stage] || step.stage;
    const b=button(planning,step.done ? label+' ✓' : label,()=>run('production-prepare',{stage:step.stage,act:p.act}),!state.capabilities?.codex || !step.enabled || p.prep.status==='running');
    if (!state.capabilities?.codex) b.title='可用顶部 AI 助手交接继续制作';
    if (step.reason) b.title=step.reason;
  }
  if (!state.capabilities?.codex) say(row(),'本机暂未连接写作助手，可用顶部交接卡继续。');
  if (!state.capabilities?.jimeng_cli) say(row(),'本机暂未连接即梦，仍可手动上传素材。');
  if (p.prep?.message) say(row(),p.prep.message);
  if (state.capabilities?.jimeng_cli && p.episode?.canvas?.status === 'unbound') {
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
    if (state.capabilities?.jimeng_cli && p.episode?.canvas?.status==='bound') {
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
    if (t.kind==='image' && t.unit.versions?.length) button(media,'查看并挑片',()=>{byId('autoProductionDialog').close(); activateTab(t.unit.layer==='shot'?'create':'assets'); openUnitInspector(t.id);});
    if (t.kind==='video') button(media,'到放映厅听审',()=>{byId('autoProductionDialog').close(); activateTab('videos');});
  }
  if (p.episode?.segments?.length) button(row(),'前往放映厅合成粗剪',()=>{ byId('autoProductionDialog').close(); byId('roughAct').value=Number(p.act); activateTab('videos'); });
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
function updateRoughControls() {
  const clips = state.videos?.clips || [];
  byId('roughCutBox').hidden = isOffline() || !clips.length;
  const act = productionAct('roughAct');
  const ready = (state.rough_cut_ready_acts || []).includes(act);
  const available = state.capabilities?.jimeng_cli && state.capabilities?.ffmpeg;
  byId('composeRough').disabled = !ready || !available;
  byId('composeRough').title = !available ? '本机合成需要即梦与 FFmpeg' : !ready ? '先完成本幕片段听审' : '';
}
async function composeCurrentAct() {
  const slug=currentSlug, act=productionAct('roughAct'), b=byId('composeRough'), result=byId('roughResult');
  if (!act) {result.textContent='请输入 1 至 99999 的幕号。'; return;}
  b.disabled=true; result.textContent='正在检查已通过的片段并拼接…';
  try {
    const data=await productionPost('rough-cut',{project:slug,act});
    if (currentSlug!==slug || productionAct('roughAct')!==act) return;
    await load(slug);
    if (currentSlug!==slug || productionAct('roughAct')!==act) return;
    const link=document.createElement('a'); link.className='btn-link-secondary'; link.href=fileUrl(data.file); link.download=data.file.split('/').pop(); link.textContent='下载本幕粗剪';
    result.replaceChildren(link);
  } catch(e) { if (currentSlug===slug && productionAct('roughAct')===act) result.textContent=e.message; }
  finally {if (currentSlug === slug) updateRoughControls();}
}
bindShell();
