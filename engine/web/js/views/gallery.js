import { load, postProject, readApi } from '../api.js';
import { views } from '../bindings.js';
import { icon } from '../icons.js';
import { byId, esc, projectAssetUrl, session, toast } from '../store.js';

const galleryRatio = project =>
  (session.projectData?.platforms || []).find(p => p.id === project.platform)?.aspect_ratio || project.platform;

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

export function filterProjects() {
  const query = byId('projectSearch').value.trim().toLocaleLowerCase();
  const ratio = byId('aspectFilter').value;
  const projects = session.projectData?.projects || [];
  const items = projects.filter(p => (!ratio || galleryRatio(p) === ratio) &&
    (p.title + ' ' + p.slug).toLocaleLowerCase().includes(query));
  byId('projectCount').textContent = String(items.length);
  byId('projectGrid').innerHTML = items.length ? items.map(projectCard).join('') :
    '<div class="gallery-empty">' + icon(projects.length ? 'search':'folder',28) +
    '<span>' + (projects.length ? '没有符合条件的剧目' : '还没有剧目，选择上方任一入口开始创作') + '</span></div>';
}

export function renderGallery() {
  const filter = byId('aspectFilter');
  const selected = filter.value;
  filter.replaceChildren(new Option('全部画幅',''));
  const ratios = new Set((session.projectData?.platforms || []).map(p=>p.aspect_ratio).filter(Boolean));
  for (const r of ratios) filter.add(new Option(r,r));
  if (ratios.has(selected)) filter.value = selected;
  filterProjects();
}

export function closeMenus() {
  for (const el of document.querySelectorAll('.card-menu:not([hidden])')) {
    el.hidden = true;
    el.previousElementSibling.setAttribute('aria-expanded','false');
  }
}

export function showProjectDialog(action, slug, mode='original') {
  session.dialogAction = action;
  session.dialogSlug = slug;
  const form = byId('projectForm');
  form.reset();
  for (const el of form.elements) el.disabled = false;
  const project = session.projectData.projects.find(p=>p.slug === slug);
  const names = {create:'创建剧目',rename:'重命名剧目',delete:'删除剧目'};
  byId('projectDialogTitle').textContent = names[action];
  byId('projectSubmit').textContent = action === 'rename' ? '保存名称' : names[action];
  byId('projectSubmit').classList.toggle('danger',action === 'delete');
  byId('projectSubmit').classList.toggle('primary',action !== 'delete');
  byId('titleLabel').hidden = action === 'delete';
  byId('npTitle').disabled = action === 'delete';
  byId('creationFields').hidden = action !== 'create';
  byId('npPlatform').replaceChildren(...session.projectData.platforms.map(p=>new Option(p.name,p.id)));
  byId('npModel').replaceChildren(...session.projectData.image_models.map(m=>new Option(m.name,m.id)));
  if (session.projectData.platforms.some(p=>p.id==='douyin-9x16')) byId('npPlatform').value='douyin-9x16';
  const syncBudgetModel = () => {
    const bt = byId('npBudgetTrack')?.value || 'free_preview';
    const want = bt === 'free_preview' ? 'nano-banana-2.1' : 'seedream-5.5';
    if (session.projectData.image_models.some(m=>m.id===want)) byId('npModel').value = want;
  };
  if (byId('npBudgetTrack')) {
    byId('npBudgetTrack').value = 'free_preview';
    byId('npBudgetTrack').onchange = syncBudgetModel;
  }
  if (byId('npGenreTrack')) byId('npGenreTrack').value = 'boutique_short';
  if (byId('npStyleMode')) byId('npStyleMode').value = 'realistic';
  syncBudgetModel();
  byId('npTitle').value = action === 'rename' ? project.title : '';
  byId('npMode').value = mode;
  configureReferenceField();
  byId('deleteNotice').hidden = action !== 'delete';
  byId('deleteNotice').textContent = project ? '将永久删除《' + project.title + '》的剧本、素材、成片与审片记录。' : '';
  byId('projectError').hidden = true;
  byId('projectDialog').showModal();
  if (action !== 'delete') byId('npTitle').focus();
}

export function configureReferenceField() {
  const needed = session.dialogAction === 'create' && byId('npMode').value === 'reference';
  byId('videoLabel').hidden = !needed;
  byId('npVideo').required = needed;
}

export async function saveProjectForm(event) {
  event.preventDefault();
  if (session.projectSaving) return;
  const form = byId('projectForm');
  const submit = byId('projectSubmit');
  const label = submit.textContent;
  const title = byId('npTitle').value.trim();
  const video = byId('npVideo').files[0];
  session.projectSaving = true;
  for (const el of form.elements) el.disabled = true;
  try {
    if (session.dialogAction === 'delete' || session.dialogAction === 'rename') {
      await postProject('/' + session.dialogAction,{project:session.dialogSlug,title});
      byId('projectDialog').close();
      await load();
    } else {
      // Keep the new slug if the second step fails: retrying only resends the video.
      if (!session.dialogSlug) {
        const result = await postProject('',{title,platform:byId('npPlatform').value,image_model:byId('npModel').value,budget_track:byId('npBudgetTrack')?.value||'free_preview',genre_track:byId('npGenreTrack')?.value||'boutique_short',style_mode:byId('npStyleMode')?.value||'realistic'});
        session.dialogSlug = result.slug;
      }
      let uploadedRef = false;
      if (byId('npMode').value === 'reference' && video) {
        submit.textContent = '正在上传对标片…';
        const params = new URLSearchParams({project:session.dialogSlug,filename:video.name});
        await readApi('/api/upload-reference?' + params, {method:'POST',body:video});
        uploadedRef = true;
      }
      const createdMode = byId('npMode').value;
      byId('projectDialog').close();
      await views.openProject(session.dialogSlug,'script',createdMode === 'reference' ? 'breakdown' : 'workshop');
      if (uploadedRef) toast('对标片已入库，可在对话中让 AI 直接观看拆解');
    }
  } catch (err) {
    byId('projectError').textContent = (session.dialogAction === 'create' && session.dialogSlug ? '剧目已建档。' : '') + err.message;
    byId('projectError').hidden = false;
  } finally {
    session.projectSaving = false;
    for (const el of form.elements) el.disabled = false;
    if (byId('projectDialog').open && session.dialogAction === 'create' && session.dialogSlug) {
      for (const id of ['npTitle','npPlatform','npModel','npMode','npBudgetTrack','npGenreTrack','npStyleMode']) if (byId(id)) byId(id).disabled = true;
    }
    submit.textContent = label;
  }
}

export function projectStage(progress) {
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
