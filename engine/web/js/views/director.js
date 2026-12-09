import { load, showResponseError } from '../api.js';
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
  toast,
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
  const disabledAux = new Set(u.disabled_aux_inputs || []);
  aux.forEach((rel, idx) => {
    const enabled = !disabledAux.has(rel);
    html += `<div class="ref-chip markup-chip ${enabled ? '' : 'markup-disabled'}" style="border-color:${enabled ? '#8a6220' : '#4b5563'}">
      <img src="${fileUrl(rel)}" alt="markup" data-zoom-src="${esc(fileUrl(rel))}" data-zoom-caption="涂鸦${idx+1} · ${esc(u.id)}" data-action="openZoomEl">
      <div><b>涂鸦${idx + 1}</b><div class="muted">${esc(rel.split('/').pop())}</div>
        <div class="markup-controls">
          <label><input type="checkbox" ${enabled ? 'checked' : ''} data-change-action="toggleUnitMarkup" data-unit="${esc(u.id)}" data-file="${esc(rel)}">启用</label>
          <button type="button" class="quiet" data-action="deleteUnitMarkup" data-unit="${esc(u.id)}" data-file="${esc(rel)}">删</button>
        </div>
      </div></div>`;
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
  const renderQaBadges = (v) => {
    const verdict = String(v?.qa_verdict || '').toLowerCase();
    const tags = Array.isArray(v?.qa_tags) ? v.qa_tags : [];
    const note = String(v?.qa_note || '').trim();
    if (!verdict && !tags.length && !note) return '';
    const vCls = verdict === 'pass' ? 'ok' : verdict === 'fail' ? 'err' : 'warn';
    const vTxt = verdict === 'pass' ? 'QA 绿灯' : verdict === 'fail' ? 'QA 红灯' : verdict === 'warn' ? 'QA 提示' : '';
    return `<div class="quad-qa-tags">${vTxt ? `<span class="pill ${vCls}">${vTxt}</span>` : ''}${tags.slice(0, 3).map(t => `<span class="pill">${esc(t)}</span>`).join('')}${note ? `<span class="muted" title="${esc(note)}">${esc(note.slice(0, 26))}</span>` : ''}</div>`;
  };
  const quadHtml = versions.length >= 2
    ? `<div class="inspector-block"><div class="asset-heading"><h3>四宫格多候选挑片</h3><span class="muted">点图放大看细节 · 点角标或按 1-4 定稿（保留备注）</span></div>
        <div class="quad-grid">${versions.slice(-4).map((v, idx) => {
          const isCur = v.version === session.inspectorVersion;
          const isApp = v.version === unit.approved_version && unit.review_status === 'approved';
          return `<div class="quad-cell ${isCur ? 'active' : ''} ${isApp ? 'approved' : ''}">
            <img src="${esc(fileUrl(v.file))}" alt="${esc(v.version)}" data-zoom-src="${esc(fileUrl(v.file))}" data-zoom-caption="${esc(unit.id + ' · ' + v.version)}" data-action="openZoomEl" title="点击放大预览细节">
            <span class="quad-badge">${idx + 1} · ${esc(v.version)}</span>
            <button type="button" class="quad-pick" data-action="quickApproveCandidate" data-unit="${uid}" data-version="${esc(v.version)}">${isApp ? '已定稿' : '定稿 (' + (idx + 1) + ')'}</button>
            ${renderQaBadges(v)}
          </div>`;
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
      <div class="toolbar"><select id="fb-${uid}" aria-label="换法路线"><option value="scribble">30s 涂鸦定框</option><option value="gflow-nano-banana">Google Flow / Nano Banana 3（免费主力 · High 思考）</option><option value="seedream-5.5">Seedream 5.5（付费高清主力）</option><option value="bridge-to-seedream">跨模桥接回 Seedream 5.5</option></select><button data-review-action="fallback">提交换法</button></div>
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
  const greenLowRiskCount = session.activeShots.filter(s => {
    if (s.review_status === 'approved' && !s.dirty) return false;
    if (['key', 'hero', 'a'].includes(String(s.shot_tier || '').toLowerCase())) return false;
    return String((s.versions || []).slice(-1)[0]?.qa_verdict || '').toLowerCase() === 'pass';
  }).length;
  const lensSummary = (u) => [u?.lens_mm ? `${u.lens_mm}mm` : '', u?.shot_size ? String(u.shot_size) : ''].filter(Boolean).join(' · ');
  document.getElementById('stageControls').innerHTML = unit ? `
    <div>
      <strong>${esc(unitDisplayName(unit,session.projectData.manifest.entities))}</strong>
      ${['key', 'hero', 'a'].includes(String(unit.shot_tier || '').toLowerCase()) ? ' <span class="pill warn">二八重点镜</span>' : ''}
      ${lensSummary(unit) ? ` <span class="pill">${esc(lensSummary(unit))}</span>` : ''}
      <p class="muted">${esc(workLabel(unit.keyframe_slot || 'start'))} · ${esc(workLabel(unit.planned_camera_move || 'locked'))} · ${esc(unit.est_duration_sec || 0)} 秒</p>
      ${unit.dialogue_excerpt ? `<p>「${esc(unit.dialogue_excerpt)}」</p>` : ''}${unit.cut_note ? `<p class="muted">${esc(unit.cut_note)}</p>` : ''}
    </div>
    <div class="toolbar"><div class="version-rail">${(unit.versions || []).map(v => `<button aria-pressed="${v.version === session.directorVersion}" data-version="${esc(v.version)}" data-action="selectDirectorVersion">${esc(v.version)}</button>`).join('')}</div>
      ${refShot ? `<button type="button" class="${session.directorReplicaCompare ? 'btn-accent' : ''}" data-action="toggleDirectorComparison">${session.directorReplicaCompare ? '隐藏原片对照' : '并排原片对照'}</button>` : ''}
      ${greenLowRiskCount ? `<button type="button" class="btn-ok" data-action="batchApproveGreenShots">一键批量确认绿灯常规镜 (${greenLowRiskCount})</button>` : ''}
      <button data-action="openUnitInspectorCurrent">检查器</button><button data-action="openScribble">涂鸦</button>
      <button data-action="openCompareModal" ${(unit.versions || []).length < 2 ? 'disabled' : ''}>对比</button><button data-action="openFastReview">键盘快审</button>
    </div>` : '';
  document.getElementById('storyboard').innerHTML = session.activeShots.map(s => {
    const path = latestFile(s);
    const isKey = ['key', 'hero', 'a'].includes(String(s.shot_tier || '').toLowerCase());
    const ls = lensSummary(s);
    const qaV = String((s.versions || []).slice(-1)[0]?.qa_verdict || '').toLowerCase();
    return `<button class="film-frame" data-shot="${esc(s.id)}" aria-pressed="${s.id === session.directorUnit}" data-action="selectDirectorUnit">
      <span class="film-image">${path ? `<img src="${esc(fileUrl(path))}" alt="" loading="lazy">` : '<span>待出图</span>'}${isKey ? '<em class="key-badge">重点</em>' : ''}<small>${esc(s.est_duration_sec || 0)}s</small></span>
      <b>${esc(unitDisplayName(s,session.projectData.manifest.entities))}</b>
      <span class="muted">${esc(ls || workLabel(s.keyframe_slot || 'start'))} · ${esc(workLabel(s.planned_camera_move || 'locked'))}${qaV === 'pass' ? ' · QA绿' : qaV === 'fail' ? ' · QA红' : ''}</span>
    </button>`;
  }).join('');
  const warnings = Object.entries(session.projectData.breathing_warnings || {}).filter(([key]) => workAct(key) === session.selectedAct).flatMap(([,items]) => items);
  const actLint = session.projectData.lint_summary_by_act?.[session.selectedAct];
  const lintFindings = (session.projectData.manifest?.last_lint?.findings || []).filter(f => {
    const uid = String(f.unit_id || '');
    return !uid || uid === 'GLOBAL' || session.activeShots.some(s => s.id === uid) || String(f.rule_id || '').includes('MONOTONY');
  }).slice(0, 4);
  document.getElementById('breathingBox').innerHTML = [
    ...warnings.map(w => `<p class="warning-banner">呼吸节奏 · ${esc(w.message)}</p>`),
    ...(actLint && actLint.status !== 'PASS' ? [`<p class="warning-banner">规划预检 · 第 ${esc(session.selectedAct)} 幕门禁状态 ${esc(actLint.status)}（通过 ${actLint.passed}/${actLint.total}，失败 ${actLint.failed}，待检 ${actLint.unlinted}）</p>`] : []),
    ...lintFindings.map(f => `<p class="warning-banner">预检 [${esc(f.rule_id || f.level)}] · ${esc(f.message)}</p>`),
  ].join('');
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


export async function toggleUnitMarkupUi(unitId, relFile) {
  const r = await fetch('/api/unit-markup', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, unit_id: unitId, file: relFile, action: 'toggle' }),
  });
  if (!r.ok) return showResponseError(r, '切换涂鸦状态失败');
  toast('已更新涂鸦启用状态');
  await load();
}

export async function deleteUnitMarkupUi(unitId, relFile) {
  const r = await fetch('/api/unit-markup', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, unit_id: unitId, file: relFile, action: 'delete' }),
  });
  if (!r.ok) return showResponseError(r, '删除涂鸦失败');
  toast('已删除旧涂鸦');
  await load();
}

export async function batchApproveGreenShotsUi() {
  const act = session.selectedAct || '01';
  const r = await fetch('/api/review/batch-approve', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, act }),
  });
  if (!r.ok) return showResponseError(r, '批量确认失败');
  const data = await r.json();
  toast(data.count ? `已一键批量确认 ${data.count} 个绿灯常规镜（保留 ${data.skipped_key_ids?.length || 0} 个重点镜人工精挑）` : '当前幕没有符合条件的绿灯常规镜');
  await load();
}
