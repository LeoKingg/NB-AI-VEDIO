import { saveUnitReview } from './api.js';
import { openScribble } from './scribble.js';
import {
  byId,
  copyText,
  esc,
  fileUrl,
  isTypingTarget,
  latestFile,
  reviewTitle,
  safeMarginStyle,
  session,
  statusPillClass,
  toast,
  workLabel,
} from './store.js';
import { submitReview } from './views/assets.js';
import { buildAgentSummary, filteredLedgerUnits, runLint } from './views/ledger.js';

export function showHandoff(prompt) {
  byId('agentText').textContent = prompt;
  byId('syncHint').textContent = '助手保存作品后，回到暗房即可自动同步。';
  if (!byId('handoffDialog').open) byId('handoffDialog').showModal();
}

export function syncSafeButtons() {
  const on = document.body.classList.contains('show-safe');
  document.querySelectorAll('.safe-toggle-btn').forEach(btn => {
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-pressed', String(on));
  });
}

export function toggleSafeZone() {
  document.body.classList.toggle('show-safe');
  syncSafeButtons();
}

function applyCompareSplit(pct) {
  session.cmpSplit = Math.max(0, Math.min(100, Number(pct)));
  const leftImg = document.querySelector('#cmpImgLeft');
  const div = document.querySelector('#cmpDivider');
  const hdl = document.querySelector('#cmpHandle');
  const rng = document.querySelector('#cmpRange');
  if (leftImg) leftImg.style.clipPath = `inset(0 ${100 - session.cmpSplit}% 0 0)`;
  if (div) div.style.left = `${session.cmpSplit}%`;
  if (hdl) hdl.style.left = `${session.cmpSplit}%`;
  if (rng && Number(rng.value) !== Math.round(session.cmpSplit)) rng.value = String(Math.round(session.cmpSplit));
}

function renderComparePair() {
  const u = session.projectData?.manifest?.units?.[session.cmpUnitId];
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
  applyCompareSplit(session.cmpSplit);
}

export function openCompareModal(unitId) {
  const u = session.projectData?.manifest?.units?.[unitId];
  if (!u || (u.versions || []).length < 2) return toast('至少需要 2 个版本才能使用滑块对比');
  session.cmpUnitId = unitId;
  session.cmpSplit = 50;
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
  if (!session.frUnits.length) return;
  session.frIdx = (session.frIdx + session.frUnits.length) % session.frUnits.length;
  const id = session.frUnits[session.frIdx];
  const u = session.projectData?.manifest?.units?.[id];
  if (!u) return;
  const vers = u.versions || [];
  if (!session.frSelectedVer || !vers.some(v => v.version === session.frSelectedVer)) {
    const preferred = vers.find(v => v.version === u.approved_version) || vers[vers.length - 1];
    session.frSelectedVer = preferred ? preferred.version : null;
  }
  const curVerObj = vers.find(v => v.version === session.frSelectedVer) || null;
  document.querySelector('#frTitle').textContent = `[${session.frIdx + 1}/${session.frUnits.length}] ${reviewTitle(u)}`;
  const pill = document.querySelector('#frStatusPill');
  pill.className = 'pill ' + statusPillClass(u.review_status);
  pill.textContent = workLabel(u.review_status) + (u.approved_version ? ' · ' + u.approved_version : '');

  const quad = document.querySelector('#frQuadGrid');
  const img = document.querySelector('#frImage');
  const emp = document.querySelector('#frEmpty');
  const quadVers = vers.slice(-4);
  if (quad && quadVers.length >= 2) {
    quad.hidden = false;
    quad.innerHTML = quadVers.map((v, idx) => {
      const isSel = v.version === session.frSelectedVer;
      const isApp = u.approved_version === v.version && u.review_status === 'approved';
      const qv = String(v.qa_verdict || '').toLowerCase();
      const qCls = qv === 'pass' ? 'ok' : qv === 'fail' ? 'err' : 'warn';
      const qTxt = qv === 'pass' ? 'QA绿' : qv === 'fail' ? 'QA红' : qv === 'warn' ? 'QA提示' : '';
      const qTags = (v.qa_tags || []).slice(0, 2).map(t => `<span class="pill">${esc(t)}</span>`).join('');
      return `<div class="quad-cell ${isSel ? 'active' : ''} ${isApp ? 'approved' : ''}">
        <img src="${esc(fileUrl(v.file))}" alt="${esc(v.version)}" data-zoom-src="${esc(fileUrl(v.file))}" data-zoom-caption="${esc(u.id + ' · ' + v.version)}" data-action="openZoomEl" title="点击放大预览细节">
        <span class="quad-badge">${idx + 1} · ${esc(v.version)}</span>
        <button type="button" class="quad-pick" data-action="quickApproveCandidate" data-unit="${esc(u.id)}" data-version="${esc(v.version)}">${isApp ? '已定稿' : '按 ' + (idx + 1) + ' 定稿'}</button>
        ${(qTxt || qTags) ? `<div class="quad-qa-tags">${qTxt ? `<span class="pill ${qCls}">${qTxt}</span>` : ''}${qTags}</div>` : ''}
      </div>`;
    }).join('');
    img.style.display = 'none';
    emp.style.display = 'none';
  } else {
    if (quad) { quad.hidden = true; quad.innerHTML = ''; }
    if (curVerObj) {
      img.src = fileUrl(curVerObj.file);
      img.style.display = 'block';
      emp.style.display = 'none';
    } else {
      img.style.display = 'none';
      emp.style.display = 'block';
    }
  }
  document.querySelector('#frSafeInner').style.cssText = safeMarginStyle();
  document.querySelector('#frCompareBtn').style.display = vers.length >= 2 ? 'inline-block' : 'none';
  document.querySelector('#frScribbleBtn').style.display = 'inline-block';
  document.querySelector('#frVerStrip').innerHTML = vers.length
    ? `<span class="muted">版本切换：</span>` + vers.map(v => {
        const active = v.version === session.frSelectedVer ? 'active' : '';
        const mark = u.approved_version === v.version && u.review_status === 'approved' ? ' · 定稿' : '';
        return `<button type="button" class="${active}" data-action="selectFastReviewVer" data-version="${esc(v.version)}">${esc(v.version)}${mark}</button>`;
      }).join('')
    : '<span class="muted">暂无候选版本</span>';

  document.querySelector('#frLiveControls').style.display = 'flex';
  document.querySelector('#frNote').value = u.review_note || '';
  document.querySelector('#frFallback').value = u.fallback_route || 'scribble';
  const appBtn = document.querySelector('#frApproveBtn');
  appBtn.disabled = !curVerObj;
  appBtn.textContent = curVerObj ? `锁定 ${curVerObj.version} (A)` : '暂无版本可锁';
  syncSafeButtons();
}

export function selectFastReviewVer(ver) {
  session.frSelectedVer = ver;
  renderFastReviewCurrent();
}

export function refreshFastReviewIfOpen() {
  if (document.querySelector('#fastReviewModal')?.open) renderFastReviewCurrent();
}

export function openFastReview(startUnitId) {
  let list = Object.values(session.projectData?.manifest?.units || {});
  if (session.view === 'ledger') list = filteredLedgerUnits(list);
  else if (session.view === 'create' && session.creationMode === 'director' && session.activeShots.some(s => s.id === startUnitId)) list = session.activeShots;
  if (!list.length) return toast('当前筛选下没有可审镜头');
  session.frUnits = list.map(u => u.id);
  const pos = startUnitId ? session.frUnits.indexOf(startUnitId) : 0;
  session.frIdx = pos >= 0 ? pos : 0;
  session.frSelectedVer = null;
  renderFastReviewCurrent();
  document.querySelector('#fastReviewModal').showModal();
}

async function fastReviewAction(status) {
  if (!session.frUnits.length) return;
  const id = session.frUnits[session.frIdx];
  const note = document.querySelector('#frNote')?.value || '';
  const fallbackRoute = status === 'fallback' ? (document.querySelector('#frFallback')?.value || 'scribble') : null;
  const version = status === 'approved' ? session.frSelectedVer : null;
  if (status === 'approved' && !version) return toast('该镜头尚无候选图版本');
  if (!await saveUnitReview(id, status, version, note, fallbackRoute)) return;
  if (status === 'approved' && session.frIdx + 1 < session.frUnits.length) {
    session.frIdx += 1;
    session.frSelectedVer = null;
  }
  renderFastReviewCurrent();
}

function openZoom(url, caption) {
  document.querySelector('#lightboxImg').src = url;
  document.querySelector('#lightboxCaption').textContent = caption;
  document.querySelector('#lightbox').showModal();
  syncSafeButtons();
}

export function openZoomEl(el) {
  openZoom(el.dataset.zoomSrc || '', el.dataset.zoomCaption || '');
}

function showShot(i) {
  if (!session.activeShots.length) return;
  session.cursor = (i + session.activeShots.length) % session.activeShots.length;
  const u = session.activeShots[session.cursor];
  const src = latestFile(u);
  document.querySelector('#playerImage').src = src ? fileUrl(src) : '';
  document.querySelector('#playerTitle').textContent = `[${session.cursor + 1}/${session.activeShots.length}] ${u.id} · ${u.title || ''}`;
  document.querySelector('#playerHud').textContent = `${u.est_duration_sec || 2} 秒 · ${workLabel(u.shot_function || 'shot')} · 运镜 ${workLabel(u.planned_camera_move || 'locked')} · 声桥 ${workLabel(u.audio_bridge || 'none')}${u.cut_note ? ' · ' + u.cut_note : ''}`;
  const dlg = document.querySelector('#playerDialogue');
  dlg.textContent = u.dialogue_excerpt || '';
  dlg.style.display = u.dialogue_excerpt ? 'block' : 'none';
  document.querySelector('#playerProgress').style.width = `${((session.cursor + 1) / session.activeShots.length) * 100}%`;
  clearTimeout(session.timer);
  const ms = Math.max(250, (Number(u.est_duration_sec || 2) * 1000) / session.speed);
  if (!session.paused) session.timer = setTimeout(() => showShot(session.cursor + 1), ms);
}

const cmpStageEl = document.querySelector('#compareStage');

function updateSplitFromPointer(e) {
  const rect = cmpStageEl.getBoundingClientRect();
  if (!rect.width) return;
  applyCompareSplit(((e.clientX - rect.left) / rect.width) * 100);
}

export function bindModalsControls() {
  document.querySelector('#playerSafeBtn').onclick = toggleSafeZone;
  document.querySelector('#copyAgentSummary').onclick = () => copyText(buildAgentSummary(), '已复制挑片/返工摘要，可直接粘贴给 Agent');
  document.querySelector('#runLintReady').onclick = () => runLint('ready');
  document.querySelector('#runLintPlan').onclick = () => runLint('plan');
  document.querySelector('#playAnimatic').onclick = () => {
    if (!session.activeShots.length) return toast('本幕尚无可预演镜头');
    session.paused = false;
    document.querySelector('#pause').textContent = '暂停';
    document.querySelector('#player').showModal();
    showShot(0);
  };
  document.querySelector('#pause').onclick = () => {
    session.paused = !session.paused;
    document.querySelector('#pause').textContent = session.paused ? '继续' : '暂停';
    if (session.paused) clearTimeout(session.timer); else showShot(session.cursor);
  };
  document.querySelector('#prev').onclick = () => showShot(session.cursor - 1);
  document.querySelector('#next').onclick = () => showShot(session.cursor + 1);
  document.querySelector('#speedSelect').onchange = e => { session.speed = Number(e.target.value) || 1; if (!session.paused) showShot(session.cursor); };
  document.querySelector('#closePlayer').onclick = () => { clearTimeout(session.timer); document.querySelector('#player').close(); };
  cmpStageEl.addEventListener('pointerdown', e => {
    session.cmpDragging = true;
    cmpStageEl.setPointerCapture(e.pointerId);
    updateSplitFromPointer(e);
  });
  cmpStageEl.addEventListener('pointermove', e => {
    if (session.cmpDragging) updateSplitFromPointer(e);
  });
  cmpStageEl.addEventListener('pointerup', () => { session.cmpDragging = false; });
  document.querySelector('#cmpRange').oninput = e => applyCompareSplit(e.target.value);
  document.querySelector('#cmpLeftSel').onchange = renderComparePair;
  document.querySelector('#cmpRightSel').onchange = renderComparePair;
  document.querySelector('#cmpApproveLeft').onclick = async () => {
    const v = document.querySelector('#cmpLeftSel').value;
    if (!session.cmpUnitId || !v) return;
    if (!await submitReview(session.cmpUnitId, 'approved', v)) return;
    document.querySelector('#compareModal').close();
    if (document.querySelector('#fastReviewModal').open) renderFastReviewCurrent();
  };
  document.querySelector('#cmpApproveRight').onclick = async () => {
    const v = document.querySelector('#cmpRightSel').value;
    if (!session.cmpUnitId || !v) return;
    if (!await submitReview(session.cmpUnitId, 'approved', v)) return;
    document.querySelector('#compareModal').close();
    if (document.querySelector('#fastReviewModal').open) renderFastReviewCurrent();
  };
  document.querySelector('#frPrev').onclick = () => { session.frIdx -= 1; session.frSelectedVer = null; renderFastReviewCurrent(); };
  document.querySelector('#frNext').onclick = () => { session.frIdx += 1; session.frSelectedVer = null; renderFastReviewCurrent(); };
  document.querySelector('#frApproveBtn').onclick = () => fastReviewAction('approved');
  document.querySelector('#frReviseBtn').onclick = () => fastReviewAction('revise');
  document.querySelector('#frFallbackBtn').onclick = () => fastReviewAction('fallback');
  document.querySelector('#frCompareBtn').onclick = () => {
    if (session.frUnits.length) openCompareModal(session.frUnits[session.frIdx]);
  };
  document.querySelector('#frScribbleBtn').onclick = () => {
    if (!session.frUnits.length) return;
    const id = session.frUnits[session.frIdx];
    const u = session.projectData?.manifest?.units?.[id];
    const vObj = (u?.versions || []).find(v => v.version === session.frSelectedVer);
    openScribble(id, vObj?.file || '');
  };
  window.addEventListener('keydown', e => {
    const playerDlg = document.querySelector('#player');
    if (playerDlg.open) {
      if (e.code === 'Space') { e.preventDefault(); document.querySelector('#pause').click(); }
      else if (e.code === 'ArrowLeft') { e.preventDefault(); showShot(session.cursor - 1); }
      else if (e.code === 'ArrowRight') { e.preventDefault(); showShot(session.cursor + 1); }
      else if (e.code === 'KeyS') { e.preventDefault(); toggleSafeZone(); }
      else if (e.code === 'Escape') { clearTimeout(session.timer); }
      return;
    }
    const cmpDlg = document.querySelector('#compareModal');
    if (cmpDlg.open && !isTypingTarget(e.target)) {
      if (e.code === 'ArrowLeft') { e.preventDefault(); applyCompareSplit(session.cmpSplit - 5); }
      else if (e.code === 'ArrowRight') { e.preventDefault(); applyCompareSplit(session.cmpSplit + 5); }
      else if (e.code === 'KeyS') { e.preventDefault(); toggleSafeZone(); }
      return;
    }
    const frDlg = document.querySelector('#fastReviewModal');
    if (frDlg.open && !isTypingTarget(e.target)) {
      if (['Digit1', 'Digit2', 'Digit3', 'Digit4'].includes(e.code) && session.frUnits.length) {
        const id = session.frUnits[session.frIdx];
        const u = session.projectData?.manifest?.units?.[id];
        const quadVers = (u?.versions || []).slice(-4);
        const pickIdx = Number(e.code.replace('Digit', '')) - 1;
        if (quadVers[pickIdx]) {
          e.preventDefault();
          session.frSelectedVer = quadVers[pickIdx].version;
          fastReviewAction('approved');
        }
      } else if (e.code === 'ArrowLeft' || e.code === 'KeyK') { e.preventDefault(); session.frIdx -= 1; session.frSelectedVer = null; renderFastReviewCurrent(); }
      else if (e.code === 'ArrowRight' || e.code === 'KeyJ') { e.preventDefault(); session.frIdx += 1; session.frSelectedVer = null; renderFastReviewCurrent(); }
      else if (e.code === 'KeyA') { e.preventDefault(); fastReviewAction('approved'); }
      else if (e.code === 'KeyR') { e.preventDefault(); document.querySelector('#frNote')?.focus(); }
      else if (e.code === 'KeyC' && session.frUnits.length) { e.preventDefault(); openCompareModal(session.frUnits[session.frIdx]); }
      else if (e.code === 'KeyS') { e.preventDefault(); toggleSafeZone(); }
    }
  });
}
