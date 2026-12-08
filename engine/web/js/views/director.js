import { views } from '../bindings.js';
import { openCompareModal, openFastReview } from '../modals.js';
import { openScribble } from '../scribble.js';
import {
  activeReplica,
  byId,
  chooseVersion,
  esc,
  fileUrl,
  findReplicaShot,
  latestFile,
  safeMarginStyle,
  session,
  statusPillClass,
  versionOptions,
  workAct,
  workLabel,
} from '../store.js';
import { renderCompactReplicaCompare } from './adaptation.js';
import { submitReview } from './assets.js';
import { unitDisplayName } from './canvas.js';
import { copyUnitPrompt } from './ledger.js';

function renderRefStrip(u) {
  const units = session.projectData.manifest.units || {};
  const refs = u.refs || [];
  const aux = u.aux_inputs || [];
  if (!refs.length && !aux.length) return '';
  let html = '<div class="ref-strip">';
  refs.forEach((refId, idx) => {
    const target = units[refId];
    const img = latestFile(target);
    const fname = img ? img.split('/').pop() : '待出图';
    html += `<div class="ref-chip">${img ? `<img src="${fileUrl(img)}" alt="${esc(refId)}" data-zoom-src="${esc(fileUrl(img))}" data-zoom-caption="图${idx+1} · ${esc(refId)}" data-action="openZoomEl">` : ''}<div><b>图${idx + 1} · ${esc(refId)}</b><div class="muted">${esc(fname)}</div></div></div>`;
  });
  aux.forEach((rel, idx) => {
    html += `<div class="ref-chip" style="border-color:#8a6220"><img src="${fileUrl(rel)}" alt="markup" data-zoom-src="${esc(fileUrl(rel))}" data-zoom-caption="涂鸦${idx+1} · ${esc(u.id)}" data-action="openZoomEl"><div><b>涂鸦${idx + 1}</b><div class="muted">${esc(rel.split('/').pop())}</div></div></div>`;
  });
  html += '</div>';
  return html;
}

export function openUnitInspector(id) {
  const unit = session.projectData?.manifest?.units?.[id];
  if (!unit) return;
  if (!session.inspectedUnit) session.returnFocus = document.activeElement;
  session.inspectedUnit = id;
  session.inspectorVersion = session.directorUnit === id ? session.directorVersion : null;
  renderInspector();
  document.getElementById('unitInspector').hidden = false;
  byId('workspaceShell').classList.add('inspector-open');
  document.getElementById('closeInspector').focus({preventScroll:true});
}

export function closeUnitInspector(restoreFocus = true) {
  session.inspectedUnit = session.inspectorVersion = null;
  document.getElementById('unitInspector').hidden = true;
  byId('workspaceShell').classList.remove('inspector-open');
  if (restoreFocus && session.returnFocus?.isConnected) session.returnFocus.focus({preventScroll:true});
  session.returnFocus = null;
}

function stageFrame(record, caption, emptyText) {
  if (!record?.file) return `<span class="stage-empty">${esc(emptyText)}</span>`;
  const url = esc(fileUrl(record.file));
  return `<button class="stage-frame" type="button" data-zoom-src="${url}" data-zoom-caption="${esc(caption)}" data-action="openZoomEl" aria-label="放大 ${esc(caption)}">
    <img src="${url}" alt="${esc(caption)}">
    <span class="safe-overlay"><span class="safe-inner" style="${safeMarginStyle()}"><span class="safe-label">安全区</span></span></span>
  </button>`;
}

function unitReferenceShot(unit) {
  if (unit?.layer !== 'shot') return null;
  const manual = unit.id === session.directorUnit && activeReplica()?.shot_map?.find(s=>s.ref_shot_id === session.directorReplicaRefId);
  return manual || findReplicaShot({shotId:unit.shot_id, unitId:unit.id, shotOrder:unit.shot_order});
}

export function renderInspector() {
  const unit = session.projectData?.manifest?.units?.[session.inspectedUnit];
  if (!unit) return closeUnitInspector(false);
  const versions = unit.versions || [];
  const version = chooseVersion(unit, session.inspectorVersion);
  session.inspectorVersion = version?.version || null;
  const uid = esc(unit.id);
  const aux = unit.aux_inputs || [];
  const body = document.getElementById('inspectorBody');
  const sameUnit = body.dataset.unit === unit.id;
  const prevNote = sameUnit ? body.querySelector('textarea') : null;
  const unsavedNote = prevNote && prevNote.value !== prevNote.defaultValue ? prevNote.value : null;
  const parent = sameUnit ? document.getElementById('pv-' + unit.id)?.value : '';
  const markup = sameUnit ? document.getElementById('mk-' + unit.id)?.value : '';
  const scrollTop = sameUnit ? body.scrollTop : 0;
  const lang = unit.prompt_cn ? `<details class="prompt-copy"><summary>中文对照</summary><pre>${esc(unit.prompt_cn)}</pre><button data-action="copyUnitPromptCn">复制中文对照</button></details>` : '';
  const refShot = unitReferenceShot(unit);
  const quadHtml = versions.length >= 2
    ? `<div class="inspector-block"><div class="asset-heading"><h3>四宫格多候选秒选</h3><span class="muted">点击直接定稿</span></div>
        <div class="quad-grid">${versions.slice(-4).map((v, idx) => {
          const isCur = v.version === session.inspectorVersion;
          const isApp = v.version === unit.approved_version && unit.review_status === 'approved';
          return `<button type="button" class="quad-cell ${isCur ? 'active' : ''} ${isApp ? 'approved' : ''}" data-action="quickApproveCandidate" data-unit="${uid}" data-version="${esc(v.version)}">
            <img src="${esc(fileUrl(v.file))}" alt="${esc(v.version)}">
            <span class="quad-badge">${idx + 1} · ${esc(v.version)}</span>
            <span class="quad-pick">${isApp ? '已定稿' : '秒选定稿'}</span>
          </button>`;
        }).join('')}</div></div>`
    : '';
  body.dataset.unit = unit.id;
  body.innerHTML = `
    <div class="inspector-overview"><div class="inspector-kicker">${esc(workLabel(unit.layer))}</div><h3>${esc(unitDisplayName(unit,session.projectData.manifest.entities))}</h3>
      <div class="pills"><span class="pill ${statusPillClass(unit.review_status)}">${esc(workLabel(unit.review_status))}</span>
      ${unit.dirty ? '<span class="pill warn">上游改版 · 待重审</span>' : ''}
      ${unit.model ? `<span class="pill">${esc(unit.model)}</span>` : ''}
      ${unit.aspect_ratio ? `<span class="pill">${esc(unit.aspect_ratio)}</span>` : ''}</div></div>
    <div class="inspector-preview">${stageFrame(version, unit.title || unit.id, '待上传候选图')}</div>
    ${quadHtml}
    ${refShot ? `<div class="inspector-block"><h3>原片画面对照</h3>${renderCompactReplicaCompare(refShot, '原片对应镜')}</div>` : ''}
    <div class="inspector-block"><div class="asset-heading"><h3>画面版本</h3><span class="muted">${versions.length} 版</span></div>
      <div class="version-rail">${versions.map(v => `<button data-version="${esc(v.version)}" aria-pressed="${v.version === session.inspectorVersion}" title="${esc(v.original_filename || '')}" data-action="selectInspectorVersion">${esc(v.version)}${v.version === unit.approved_version ? ' · 定稿' : ''}</button>`).join('') || '<span class="muted">尚无版本</span>'}</div>
      ${version ? `<p class="muted">${esc(version.version)} · ${version.parent_version ? '源自 ' + esc(version.parent_version) : '初始版本'}${version.markup_file ? ' · 已关联涂鸦' : ''} · ${esc(version.original_filename || '')}</p>` : ''}
      <div class="toolbar">
        <button data-review-action="compare" ${versions.length < 2 ? 'disabled' : ''}>滑块对比</button>
        <button data-review-action="scribble">30 秒涂鸦</button><button data-review-action="fast">逐镜快审</button>
      </div></div>
    <div class="inspector-block"><h3>参考图与提示词</h3>${renderRefStrip(unit)}
      <pre>${esc(unit.prompt || '尚无提示词')}</pre>
      ${unit.prompt ? '<button data-review-action="copy">复制纯净提示词</button>' : ''}${lang}
    </div>
    <div class="inspector-block"><h3>上传下一版</h3>
      <div class="upload-options"><label>父版本<select id="pv-${uid}"><option value="">接续最新版</option>${versionOptions(versions)}</select></label>
      <label>参考涂鸦<select id="mk-${uid}"><option value="">不关联涂鸦</option>${aux.map((path,i) => `<option value="${esc(path)}">涂鸦 ${i+1} · ${esc(path.split('/').pop())}</option>`).join('')}</select></label></div>
      <div class="dropzone" data-dragover-action="dragOver" data-dragleave-action="dragLeave" data-drop-action="dropImage">
        <label class="drop-file">拖入候选图或选择文件<input type="file" accept=".png,.jpg,.jpeg,.webp" data-change-action="uploadImage"></label>
      </div><label class="file-button">挂载本地涂鸦<input type="file" accept=".png,.jpg,.jpeg,.webp" data-change-action="uploadMarkup"></label>
    </div>
    <div class="inspector-block"><h3>挑片意见</h3>
      <textarea id="note-${uid}" aria-label="挑片意见" placeholder="写下需要调整的画面和位置">${esc(unit.review_note || '')}</textarea>
      <div class="toolbar"><button class="btn-accent" data-review-action="approve" ${version ? '' : 'disabled'}>锁定 ${esc(version?.version || '当前版')}</button><button data-review-action="revise">退回微调</button></div>
      <div class="toolbar"><select id="fb-${uid}" aria-label="换法路线"><option value="scribble">涂鸦定框</option><option value="nano-banana-2.1">Nano Banana 2.1</option><option value="chatgpt-image">ChatGPT Image</option><option value="bridge-to-seedream">跨模桥接回 Seedream</option></select><button data-review-action="fallback">提交换法</button></div>
    </div>`;
  document.getElementById('fb-' + unit.id).value = unit.fallback_route || 'scribble';
  if (unsavedNote !== null) document.getElementById('note-' + unit.id).value = unsavedNote;
  if (parent) document.getElementById('pv-' + unit.id).value = parent;
  if (markup) document.getElementById('mk-' + unit.id).value = markup;
  body.scrollTop = scrollTop;
}

export function selectInspectorVersion(version) {
  session.inspectorVersion = version;
  if (session.directorUnit === session.inspectedUnit) { session.directorVersion = version; renderDirector(); }
  renderInspector();
}

export function renderDirector() {
  const shots = (session.projectData.storyboard || []).map(s => session.projectData.manifest.units[s.id] || s);
  const actEntries = Object.entries(session.projectData.manifest.acts || {});
  const acts = [...new Set([...actEntries.map(([key]) => workAct(key)), ...shots.map(s => workAct(s.act || '01'))])].sort();
  if (!session.selectedAct) session.selectedAct = acts[0] || '01';
  if (!acts.includes(session.selectedAct)) acts.push(session.selectedAct);
  const actPicker = document.getElementById('actSelect');
  actPicker.innerHTML = acts.map(a => `<option value="${esc(a)}">第 ${esc(a)} 幕</option>`).join('');
  actPicker.value = session.selectedAct;
  actPicker.disabled = !acts.length;
  session.activeShots = shots.filter(u => workAct(u.act || '01') === session.selectedAct);
  if (!session.activeShots.some(s => s.id === session.directorUnit)) {
    session.directorReplicaRefId = '';
    session.directorUnit = session.activeShots[0]?.id;
    session.directorVersion = null;
  }
  const unit = session.activeShots.find(s => s.id === session.directorUnit);
  const version = chooseVersion(unit, session.directorVersion);
  session.directorVersion = version?.version || null;
  const duration = session.activeShots.reduce((n,s) => n + Number(s.est_duration_sec || 0), 0);
  const repObj = activeReplica();
  const repShots = repObj?.shot_map || [];
  const refShot = unitReferenceShot(unit);
  document.getElementById('storyStats').textContent = `${session.activeShots.length} 个关键帧 · ${duration.toFixed(1)} 秒${repObj ? ' · 原片复刻对照' : ''}`;
  document.getElementById('playAnimatic').disabled = !session.activeShots.length;
  document.getElementById('directorStage').innerHTML = refShot && session.directorReplicaCompare
    ? `<div class="replica-split">
        <div class="replica-pane">
          <div class="replica-pane-head">
            <label style="display:inline-flex;align-items:center;gap:6px"><strong>原片对照</strong>
              <select style="padding:2px 6px;font-size:12px" data-change-action="selectComparisonShot">
                ${repShots.map(s => `<option value="${esc(s.ref_shot_id)}" ${s.ref_shot_id === refShot.ref_shot_id ? 'selected' : ''}>${esc(s.ref_shot_id)} (${Number(s.start_sec || 0).toFixed(1)}s–${Number(s.end_sec || 0).toFixed(1)}s)</option>`).join('')}
              </select>
            </label>
            <span class="pill">${Number(refShot.duration_sec || 0).toFixed(1)}s</span>
          </div>
          ${refShot.frame_file
            ? `<img src="${esc(fileUrl(refShot.frame_file))}" alt="${esc(refShot.ref_shot_id)}" data-zoom-src="${esc(fileUrl(refShot.frame_file))}" data-zoom-caption="原片 ${esc(refShot.ref_shot_id)}" data-action="openZoomEl">`
            : '<span class="stage-empty">原片该镜无抽帧</span>'}
          <div class="muted" style="font-size:12px">${esc(refShot.shot_size)} · ${esc(refShot.camera_angle_move)}</div>
          <div style="font-size:12.5px">${esc(refShot.visual_action || '')}</div>
        </div>
        <div class="replica-pane">
          <div class="replica-pane-head"><strong>本剧画面 · ${esc(unitDisplayName(unit,session.projectData.manifest.entities))}</strong><span class="pill ${statusPillClass(unit.review_status)}">${esc(workLabel(unit.review_status))}</span></div>
          ${stageFrame(version, unit?.title || session.directorUnit, '此关键帧待出图')}
        </div>
      </div>`
    : stageFrame(version, unit?.title || session.directorUnit, unit ? '此关键帧待出图' : '本幕尚无分镜');
  document.getElementById('stageControls').innerHTML = unit ? `
    <div><strong>${esc(unitDisplayName(unit,session.projectData.manifest.entities))}</strong><p class="muted">${esc(workLabel(unit.keyframe_slot || 'start'))} · ${esc(workLabel(unit.planned_camera_move || 'locked'))} · ${esc(unit.est_duration_sec || 0)} 秒</p>
    ${unit.dialogue_excerpt ? `<p>「${esc(unit.dialogue_excerpt)}」</p>` : ''}${unit.cut_note ? `<p class="muted">${esc(unit.cut_note)}</p>` : ''}</div>
    <div class="toolbar"><div class="version-rail">${(unit.versions || []).map(v => `<button aria-pressed="${v.version === session.directorVersion}" data-version="${esc(v.version)}" data-action="selectDirectorVersion">${esc(v.version)}</button>`).join('')}</div>
      ${refShot ? `<button type="button" class="${session.directorReplicaCompare ? 'btn-accent' : ''}" data-action="toggleDirectorComparison">${session.directorReplicaCompare ? '隐藏原片对照' : '并排原片对照'}</button>` : ''}
      <button data-action="openUnitInspectorCurrent">检查器</button><button data-action="openScribble">涂鸦</button>
      <button data-action="openCompareModal" ${(unit.versions || []).length < 2 ? 'disabled' : ''}>对比</button><button data-action="openFastReview">键盘快审</button>
    </div>` : '';
  document.getElementById('storyboard').innerHTML = session.activeShots.map(s => {
    const path = latestFile(s);
    return `<button class="film-frame" data-shot="${esc(s.id)}" aria-pressed="${s.id === session.directorUnit}" data-action="selectDirectorUnit">
      <span class="film-image">${path ? `<img src="${esc(fileUrl(path))}" alt="" loading="lazy">` : '<span>待出图</span>'}<small>${esc(s.est_duration_sec || 0)}s</small></span>
      <b>${esc(unitDisplayName(s,session.projectData.manifest.entities))}</b><span class="muted">${esc(workLabel(s.keyframe_slot || 'start'))} · ${esc(workLabel(s.planned_camera_move || 'locked'))}</span>
    </button>`;
  }).join('');
  const warnings = Object.entries(session.projectData.breathing_warnings || {}).filter(([key]) => workAct(key) === session.selectedAct).flatMap(([,items]) => items);
  document.getElementById('breathingBox').innerHTML = warnings.map(w => `<p class="warning-banner">呼吸节奏 · ${esc(w.message)}</p>`).join('');
  const arc = actEntries.find(([key]) => workAct(key) === session.selectedAct)?.[1]?.visual_arc || [];
  document.getElementById('arcBox').innerHTML = arc.length ? `<details open><summary>全幕画面变化</summary>${arc.map(line => `<p>${esc(line)}</p>`).join('')}</details>` : '';
}

export function selectDirectorUnit(id) {
  session.directorUnit = id;
  session.directorReplicaRefId = '';
  session.directorVersion = null;
  renderDirector();
  if (session.inspectedUnit) openUnitInspector(id);
}

export function selectDirectorVersion(version) {
  session.directorVersion = version;
  renderDirector();
  if (session.inspectedUnit === session.directorUnit) { session.inspectorVersion = version; renderInspector(); }
}

function changeAct(act) {
  session.selectedAct = workAct(act);
  session.directorUnit = session.directorVersion = null;
  session.directorReplicaRefId = '';
  renderDirector();
  if (session.inspectedUnit) {
    if (session.directorUnit) openUnitInspector(session.directorUnit);
    else closeUnitInspector(false);
  }
  views.renderNextActionBar();
}

export function bindDirectorControls() {
  document.getElementById('inspectorBody').addEventListener('click', event => {
    const action = event.target.closest('[data-review-action]')?.dataset.reviewAction;
    if (!action) return;
    const unit = session.projectData.manifest.units[session.inspectedUnit];
    const record = chooseVersion(unit, session.inspectorVersion);
    if (action === 'compare') openCompareModal(unit.id);
    else if (action === 'scribble') openScribble(unit.id, record?.file);
    else if (action === 'fast') openFastReview(unit.id);
    else if (action === 'copy') copyUnitPrompt(unit.id);
    else submitReview(unit.id, action === 'approve' ? 'approved' : action, record?.version);
  });
  document.getElementById('closeInspector').onclick = () => closeUnitInspector();
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && session.inspectedUnit && !document.querySelector('dialog[open]')) closeUnitInspector();
  });
  byId('actSelect').onchange = event => changeAct(event.target.value);
}
