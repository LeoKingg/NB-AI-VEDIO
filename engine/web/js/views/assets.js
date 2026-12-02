import { load, saveUnitReview, showResponseError, uploadMedia } from '../api.js';
import { icon } from '../icons.js';
import { approvedStill, byId, esc, fileUrl, latestFile, session, toast, workLabel } from '../store.js';
import { unitDisplayName } from './canvas.js';
import { readerReferences } from './reader.js';

export function dragOver(e, el) { e.preventDefault(); el.classList.add('dragover'); }

export function dragLeave(el) { el.classList.remove('dragover'); }

export function dropImage(e, unitId, el) {
  e.preventDefault();
  el.classList.remove('dragover');
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadImage(unitId, file);
}

export async function uploadImage(id, file) {
  if (!file) return;
  const pv = document.querySelector(`#pv-${CSS.escape(id)}`)?.value || '';
  const mk = document.querySelector(`#mk-${CSS.escape(id)}`)?.value || '';
  const params = new URLSearchParams({ unit_id: id, filename: file.name });
  if (session.currentSlug) params.set('project', session.currentSlug);
  if (pv) params.set('parent_version', pv);
  if (mk) params.set('markup_file', mk);
  const r = await fetch('/api/upload?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '上传失败');
  const data = await r.json();
  toast(data.duplicate ? `${id} 已有相同内容图片（已跳过重复）` : `${id} 已归档为 ${data.record.version}`);
  await load();
}

export async function uploadMarkup(id, file) {
  if (!file) return;
  const params = new URLSearchParams({ unit_id: id, filename: file.name });
  if (session.currentSlug) params.set('project', session.currentSlug);
  const r = await fetch('/api/upload-markup?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '涂鸦上传失败');
  toast(`${id} 已挂载 30s 涂鸦图`);
  await load();
}

export function dropReferenceVideo(e, el) {
  e.preventDefault();
  el.classList.remove('dragover');
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadReferenceVideo(file);
}

export async function uploadReferenceVideo(file) {
  if (!file) return;
  const slug = session.currentSlug;
  toast('正在导入参考片…');
  const params = new URLSearchParams({ filename: file.name });
  if (session.currentSlug) params.set('project', session.currentSlug);
  const r = await fetch('/api/upload-reference?' + params.toString(), { method: 'POST', body: file });
  if (!r.ok) return showResponseError(r, '对标视频上传失败');
  const data = await r.json();
  if (session.currentSlug !== slug) return;
  byId('refImportDialog').close();
  session.selectedRefFile = data.file;
  session.replicaDraft = null;
  session.scriptSubView = 'breakdown';
  toast(`对标视频已上传：${data.name}`);
  await load();
  if (byId('readerDialog').open) readerReferences();
}

export async function submitReview(id, status, version) {
  const u = session.projectData?.manifest?.units?.[id];
  if (!u) return false;
  const note = (session.inspectedUnit === id ? document.getElementById('note-' + id)?.value : null) ?? u.review_note ?? '';
  const route = status === 'fallback' ? document.getElementById('fb-' + id)?.value || 'scribble' : null;
  return saveUnitReview(id, status, version, note, route);
}

export function deleteButton(file) {
  return `<button class="media-delete" data-file="${esc(file)}" aria-label="删除 ${esc(file.split('/').pop())}" title="删除文件" data-action="confirmMediaDelete">${icon('trash')}</button>`;
}

export function confirmMediaDelete(file) {
  session.assetToDelete = file;
  document.getElementById('deleteMediaName').textContent = file;
  document.getElementById('deleteMediaDialog').showModal();
}

export function renderAssetLibrary() {
  const actors = session.projectData.manifest.entities?.actors || {};
  const picker = document.getElementById('audioActor');
  const selected = picker.value;
  picker.innerHTML = '<option value="">仅存入资产库</option>' + Object.entries(actors).map(([id,actor]) =>
    `<option value="${esc(id)}">${esc(actor.name || id)}</option>`).join('');
  picker.value = Object.hasOwn(actors, selected) ? selected : '';
  const stills = [
    ...(session.projectData.moodboard || []).map(item => [item, '情绪板']),
    ...(session.projectData.contact_sheets || []).map(item => [item, '拆片接触表']),
  ];
  const hero = session.projectData.manifest.units?.['HERO-LOOKDEV'];
  const bases = Object.values(session.projectData.manifest.units || {}).filter(u=>u.layer === 'entity');
  const heroFile = latestFile(hero);
  byId('heroCard').innerHTML = `<div class="hero-image">${heroFile ? `<img src="${esc(fileUrl(heroFile))}" alt="全片定调图">` : icon('image',36)}</div>
    <div><h3>全片定调图</h3><p>${approvedStill(hero) ? '已定稿，后续分镜沿用这版画面风格。' :
      heroFile ? '候选画面已就绪，挑一版作为全片的视觉基准。' : '在这里确认全片的光线、色彩和质感。'}</p>
    ${hero ? `<button data-action="inspectHero">${heroFile ? '查看与挑片' : '查看定调要求'}</button>` : '<span class="muted">等待定调图</span>'}</div>`;
  const audio = session.projectData.audio_assets || [];
  document.getElementById('assetCount').textContent = `${stills.length + bases.length + (hero ? 1 : 0)} 项视觉资产 · ${audio.length} 条干声`;
  document.getElementById('moodboardBox').innerHTML = stills.map(([item,kind]) => `<figure class="asset-thumb">
    <button class="asset-preview" data-zoom-src="${esc(fileUrl(item.file))}" data-zoom-caption="${esc(item.name)}" data-action="openZoomEl"><img loading="lazy" src="${esc(fileUrl(item.file))}" alt="${esc(item.name)}"></button>
    <figcaption><div><strong>${esc(item.name)}</strong><small>${kind}</small></div>${deleteButton(item.file)}</figcaption></figure>`).join('')
    || '<p class="muted">上传情绪板图片，用于定调参考。</p>';
  document.getElementById('audioLibrary').innerHTML = audio.map(item => {
    const names = Object.entries(actors).filter(([,a]) => a.voice_profile?.ref_audio_path === item.file).map(([id,a]) => a.name || id);
    return `<div class="audio-row"><div><strong>${esc(item.name || item.file.split('/').pop())}</strong><small>${esc(names.join('、') || '未绑定角色')}</small></div>
      <audio controls preload="none" src="${esc(fileUrl(item.file))}"></audio>${deleteButton(item.file)}</div>`;
  }).join('') || '<p class="muted">可上传 WAV、MP3、M4A、AAC、FLAC 或 OGG 干声。</p>';
  document.getElementById('baseLibrary').innerHTML = bases.map(u => {
    const file = latestFile(u);
    return `<button class="asset-thumb unit-thumb" data-unit="${esc(u.id)}" data-action="openUnitInspector">
      <span class="asset-preview">${file ? `<img loading="lazy" src="${esc(fileUrl(file))}" alt="">` : icon('image')}</span>
      <strong>${esc(unitDisplayName(u,session.projectData.manifest.entities))}</strong><small>${esc(workLabel(u.layer))} · ${esc(workLabel(u.review_status))}</small></button>`;
  }).join('') || '<p class="muted">登记角色、场景和道具后，可以在这里逐项挑选底图。</p>';
}

export function bindAssetsControls() {
  document.getElementById('deleteMediaConfirm').onclick = async () => {
    const project = session.currentSlug;
    const button = document.getElementById('deleteMediaConfirm');
    button.disabled = true;
    try {
      const r = await fetch('/api/delete-asset', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({project, file:session.assetToDelete})});
      if (!r.ok) return showResponseError(r, '删除失败');
      document.getElementById('deleteMediaDialog').close();
      if (session.currentSlug === project) { await load(); toast('文件已删除'); }
    } catch { toast('未能连接本地暗房'); }
    finally { button.disabled = false; }
  };
  document.getElementById('moodUpload').onchange = e => { uploadMedia('moodboard', e.target.files[0]); e.target.value = ''; };
  document.getElementById('audioUpload').onchange = e => {
    uploadMedia('audio', e.target.files[0], {actor_id:document.getElementById('audioActor').value});
    e.target.value = '';
  };
}
