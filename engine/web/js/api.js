import { views } from './bindings.js';
import { analysisCacheKey, isTypingTarget, refAnalysisCache, session, toast, workLabel } from './store.js';
import { StudioCanvas } from './views/canvas.js';

export async function readApi(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    const message = typeof data.error === 'string' && /[\u3400-\u9fff]/.test(data.error)
      ? data.error : '操作未完成，请检查剧目和文件后重试';
    throw new Error(message);
  }
  return data;
}

function postJson(path, payload) {
  return readApi(path, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
  });
}

export function postProject(action, payload) {
  return postJson('/api/projects' + action, payload);
}

export function requestWorkshop(payload) {
  return postJson('/api/script-workshop', {project: session.currentSlug, ...payload});
}

export function postReplica(payload) {
  return postJson('/api/reference-replica', {project: session.currentSlug, ...payload});
}

export function hasEditedField(el) {
  if (!el.getClientRects().length) return false;
  if (el.tagName === 'SELECT') {
    if (el.matches('#actSelect,#ledgerScope,#ledgerStatus')) return false;
    const initial = [...el.options].find(option=>option.defaultSelected) || el.options[0];
    return el.dataset.edited === 'true' && el.value !== (el.dataset.initialValue ?? initial?.value ?? '');
  }
  if (['checkbox','radio'].includes(el.type)) return el.checked !== el.defaultChecked;
  return el.value !== el.defaultValue;
}

export function busyForRefresh() {
  return document.hidden || session.pointerBusy || session.dropping || session.projectSaving || StudioCanvas.busy() ||
    document.querySelector('dialog[open], .card-menu:not([hidden])') ||
    isTypingTarget(document.activeElement) || (session.view === 'script' && (session.scriptEditMode || session.breakdownEditMode ||
      session.breakdownMdMode || session.bdFactDirty || session.outlineDraftDirty || session.replicaDraft?.dirty || session.routeSaving)) ||
    [...document.querySelectorAll('#workContent input, #workContent select, #workContent textarea')].some(hasEditedField) ||
    [...document.querySelectorAll('video, audio')].some(el=>!el.paused && !el.ended);
}

export async function load(slug = session.currentSlug, background = false, initialView = undefined) {
  const request = ++session.loadSerial;
  if (!background) session.foregroundLoads++;
  try {
    const data = await readApi(slug ? '/api/state?project=' + encodeURIComponent(slug) : '/api/projects');
    if (request !== session.loadSerial || (background && busyForRefresh())) return;
    if (session.currentSlug === slug && data.revision !== session.projectData?.revision) {
      for (const [file,summary] of Object.entries(data.reference_breakdowns || {})) {
        if (JSON.stringify(session.projectData?.reference_breakdowns?.[file]) !== JSON.stringify(summary))
          refAnalysisCache.delete(analysisCacheKey(slug,file));
      }
    }
    session.currentSlug = slug;
    session.projectData = data;
    if (slug && initialView !== undefined) session.view = initialView || 'script';
    views.render();
    if (background) toast('已同步后台更新', true);
  } finally {
    if (!background) session.foregroundLoads--;
  }
}

export async function pollRevision() {
  if (session.polling || session.foregroundLoads || !session.projectData || busyForRefresh()) return;
  session.polling = true;
  const slug = session.currentSlug;
  const serial = session.loadSerial;
  try {
    const result = await readApi('/api/revision' + (slug ? '?project=' + encodeURIComponent(slug) : ''));
    if (serial !== session.loadSerial || busyForRefresh()) return;
    if (slug && result.project_exists === false) {
      await views.returnHome();
      toast('此剧目已移除，已返回大厅');
    } else if (result.revision !== session.projectData.revision) await load(slug,true);
  } catch {
    // An open project may have been removed from another window.
    if (slug && serial === session.loadSerial && !busyForRefresh()) {
      try {
        const catalog = await readApi('/api/projects');
        if (serial === session.loadSerial && !busyForRefresh() && !catalog.projects.some(p=>p.slug === slug)) {
          await views.returnHome();
          toast('此剧目已移除，已返回大厅');
        }
      } catch { /* Try the next poll when the local server returns. */ }
    }
  } finally { session.polling = false; }
}

export async function postWorkshop(payload, successToast = '') {
  if (!session.currentSlug) return null;
  const slug = session.currentSlug;
  try {
    const res = await requestWorkshop(payload);
    if (session.currentSlug !== slug) return null;
    if (payload.action === 'diff_versions' || payload.action === 'read_version') return res;
    session.projectData.script_workshop = res;
    if (payload.action === 'save_outline' || payload.outline || payload.action === 'set_step') session.outlineDraftDirty = false;
    if (payload.action === 'set_step') {
      session.showGeneratedScript = res.step === 3;
      session.scriptEditMode = res.step === 3 && Boolean(session.scriptEditDraft);
    }
    if (payload.action === 'accept_candidate' || payload.action === 'restore_version') {
      await load(session.currentSlug);
    } else {
      views.renderScriptRoom();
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

export async function saveUnitReview(id, status, version, note, fallbackRoute) {
  const project = session.currentSlug;
  const prevUnit = session.projectData?.manifest?.units?.[id];
  const prevApproved = prevUnit?.approved_version || null;
  const r = await fetch('/api/review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project, unit_id: id, status, version, note, fallback_route: fallbackRoute }),
  });
  if (!r.ok) { await showResponseError(r, '保存失败'); return false; }
  const res = await r.json().catch(() => null);
  if (session.currentSlug !== project) return false;
  toast(`${id} · ${workLabel(status)}${status === 'approved' ? ' ' + version : ''}`);
  const dirtyPropagated = res?.unit && res.unit.layer !== 'shot' && prevApproved && prevApproved !== res.unit.approved_version;
  if (res?.unit && session.projectData?.manifest?.units && !dirtyPropagated) {
    session.projectData.manifest.units[id] = res.unit;
    if (Array.isArray(session.projectData.storyboard)) {
      const idx = session.projectData.storyboard.findIndex(s => s.id === id);
      if (idx !== -1) session.projectData.storyboard[idx] = res.unit;
    }
    if ('phase4_ready' in res) session.projectData.phase4_ready = res.phase4_ready;
    if ('phase4_blockers' in res) session.projectData.phase4_blockers = res.phase4_blockers;
    if ('phase4_by_act' in res) session.projectData.phase4_by_act = res.phase4_by_act;
    views.render();
  } else {
    await load();
  }
  return session.currentSlug === project;
}

export async function showResponseError(response, label) {
  const data = await response.json().catch(() => ({}));
  const message = typeof data.error === 'string' ? data.error.trim() : '';
  toast(message && /[\u3400-\u9fff]/.test(message) ? label + ' · ' + message : label + '，请检查文件类型、大小和关联项目后重试。');
}

export async function uploadMedia(kind, file, extra = {}) {
  if (!file) return;
  const labels = {audio: '参考干声', moodboard: '情绪板', video: '视频'};
  if (!Object.hasOwn(labels, kind)) return;
  if (kind === 'video' && file.size > 256 * 1024 * 1024) return toast('视频超过 256 MiB 上传上限');
  const project = session.currentSlug;
  const query = new URLSearchParams({project, filename:file.name});
  for (const [key, value] of Object.entries(extra)) if (value) query.set(key, value);
  try {
    const response = await fetch('/api/upload-' + kind + '?' + query, {method:'POST', body:file});
    if (!response.ok) return showResponseError(response, labels[kind] + '上传失败');
    if (session.currentSlug === project) { await load(); toast(labels[kind] + '已入库'); }
  } catch { toast('上传未完成，请检查本地暗房连接'); }
}
