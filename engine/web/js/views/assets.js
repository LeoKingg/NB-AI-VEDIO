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

export async function selectTreatmentProposal(proposalId) {
  const project = session.currentSlug;
  const mixNote = document.getElementById('treatmentMixNote')?.value || '';
  const r = await fetch('/api/treatments/select', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project, selected_id: proposalId, mix_note: mixNote }),
  });
  if (!r.ok) return showResponseError(r, '视听定调保存失败');
  toast(`已选定导演视听方案 ${proposalId}（第 1 步完成，接下来审核 A 级底座与真 HERO）`);
  await load();
}

export async function requestTreatmentRematchUi() {
  const project = session.currentSlug;
  const mixNote = (document.getElementById('treatmentMixNote')?.value || '').trim();
  if (!mixNote) return toast('请先填写混搭意见，再发起第 2 轮混搭样片');
  const r = await fetch('/api/treatments/rematch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project, mix_note: mixNote }),
  });
  if (!r.ok) return showResponseError(r, '混搭重出请求失败');
  const data = await r.json();
  toast(`已记录第 ${data.round || 2} 轮混搭意见，可复制指令让 AI 补出混搭样片`);
  await load();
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
  const units = session.projectData.manifest.units || {};
  const treatments = session.projectData.manifest.treatments || {};
  const proposals = treatments.proposals || [];
  const blindBox = byId('treatmentBlindBox');
  if (blindBox) {
    const heroUnit = units['HERO-LOOKDEV'];
    const heroOk = approvedStill(heroUnit);
    if (proposals.length) {
      const avail = session.projectData.available_version_files;
      blindBox.innerHTML = `
        <section class="treatment-panel">
          <div class="bd-info-bar" style="margin-bottom:10px">
            <strong>闸 2 两步走：</strong>
            <span class="pill ${treatments.selected_id ? 'ok' : 'warn'}">第 1 步 · 盲选定调${treatments.selected_id ? '（已选 ' + esc(treatments.selected_id) + '）' : '（待选）'}</span>
            <span> → </span>
            <span class="pill ${heroOk ? 'ok' : ''}">第 2 步 · A 级底座 + 真实 HERO-LOOKDEV 验光${heroOk ? '（已过审）' : '（待验光）'}</span>
            ${treatments.rematch_requested ? `<span class="pill warn">第 ${Number(treatments.round || 2)} 轮混搭重出已发起</span>` : ''}
          </div>
          <div class="asset-heading">
            <h3>导演视听样片盲选（Show, Don't Ask）</h3>
            <span class="pill ${treatments.selected_id ? 'ok' : ''}">${treatments.selected_id ? '已锁风格与镜头基线：' + esc(treatments.selected_id) : '点击你最有感觉的一版（点图放大看全部候选）'}</span>
          </div>
          <div class="treatment-grid">
            ${proposals.map(p => {
              const sampleUnit = units[p.sample_unit_id];
              const allVers = (sampleUnit?.versions || []).filter(v => v.file && (!avail || avail.includes(v.file)));
              const sampleImg = latestFile(sampleUnit);
              const active = treatments.selected_id === p.id;
              const kws = (p.jianying_music?.search_keywords_cn || []).slice(0, 2).join(' / ');
              return `<article class="treatment-card ${active ? 'selected' : ''}">
                <div class="treatment-thumb">${sampleImg ? `<img src="${esc(fileUrl(sampleImg))}" alt="${esc(p.title)}" data-zoom-src="${esc(fileUrl(sampleImg))}" data-zoom-caption="${esc(p.id + ' · ' + p.title)}" data-action="openZoomEl">` : icon('image', 30)}</div>
                ${allVers.length > 1 ? `<div class="treatment-thumbs" aria-label="${esc(p.id)} 全部候选样片 (${allVers.length}张)">
                  ${allVers.map((v, i) => `<button type="button" class="treatment-mini" data-zoom-src="${esc(fileUrl(v.file))}" data-zoom-caption="${esc(p.id + ' 候选 ' + v.version)}" data-action="openZoomEl" title="放大查看 ${esc(v.version)}"><img src="${esc(fileUrl(v.file))}" alt="${esc(v.version)}"><span>${i + 1}</span></button>`).join('')}
                </div>` : ''}
                <strong>${esc(p.id)} · ${esc(p.title)}${allVers.length ? ` <small class="muted">(${allVers.length} 张候选)</small>` : ''}</strong>
                <div class="muted" style="font-size:12.5px">${esc(p.feeling_summary)}</div>
                ${p.camera_plan_summary ? `<div class="muted" style="font-size:11.5px">镜头语言：${esc(p.camera_plan_summary)}</div>` : ''}
                ${kws ? `<div class="muted" style="font-size:11.5px">剪映配乐词：${esc(kws)}</div>` : ''}
                <button type="button" class="${active ? 'btn-ok' : 'btn-accent'}" data-action="selectTreatment" data-proposal-id="${esc(p.id)}">${active ? '当前已选定（第 1 步完成）' : '就按这个感觉拍'}</button>
              </article>`;
            }).join('')}
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <input id="treatmentMixNote" type="text" style="flex:1;min-width:260px" placeholder="想混搭两版感觉？写下意见（如：要 T1 的冷峻构图 + T2 的暖肤色），再出 1 轮混搭样片确认" value="${esc(treatments.mix_note || '')}">
            <button type="button" data-action="requestTreatmentRematch">提交混搭并再出 1 轮样片</button>
            ${treatments.rematch_handoff_prompt ? `<button type="button" class="btn-accent" data-action="copyTreatmentRematchHandoff">复制混搭重出指令</button>` : ''}
          </div>
        </section>`;
    } else {
      blindBox.innerHTML = '';
    }
  }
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
