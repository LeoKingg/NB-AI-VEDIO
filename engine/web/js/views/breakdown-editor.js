import { busyForRefresh, load, readApi } from '../api.js';
import { views } from '../bindings.js';
import {
  analysisCacheKey,
  byId,
  getCachedAnalysis,
  refAnalysisBusy,
  refAnalysisCache,
  session,
  toast,
} from '../store.js';

export const transcriptSourceLabels = {
  user_srt: '已导入 SRT 字幕',
  user_transcript: '已补充逐字稿',
  embedded_subtitle: '视频内嵌字幕',
  local_asr: '本机语音转写',
  none: '仅画面与音轨静音节拍（无语音转写）',
};

export function seekReferenceVideo(seconds) {
  const player = byId('refMainPlayer');
  if (!player) return;
  const target = Math.max(0, Number(seconds) || 0);
  player.currentTime = target;
  player.play().catch(() => {});
}

export async function fetchReferenceBreakdown(file, { forceRefresh = false } = {}) {
  if (!session.currentSlug || !file) return null;
  const key = analysisCacheKey(session.currentSlug, file);
  if (refAnalysisBusy.has(key) && !forceRefresh) return getCachedAnalysis(file);
  refAnalysisBusy.add(key);
  const slug = session.currentSlug;
  try {
    const query = new URLSearchParams({ project: slug, file });
    const data = await readApi('/api/reference-breakdown?' + query, { cache: 'no-store' });
    if (session.currentSlug !== slug) return null;
    refAnalysisCache.set(key, data);
    if (session.currentSlug === slug && session.view === 'script') {
      if (busyForRefresh()) session.referenceRenderPending = true;
      else views.renderScriptRoom();
    }
    return data;
  } catch (err) {
    const fallback = { status: 'disconnected', message: err.message || '暂时无法读取拆解记录。' };
    refAnalysisCache.set(key, fallback);
    if (session.currentSlug === slug && session.view === 'script') {
      if (busyForRefresh()) session.referenceRenderPending = true;
      else views.renderScriptRoom();
    }
    return fallback;
  } finally {
    refAnalysisBusy.delete(key);
  }
}

export function toggleBdSection(key, open) {
  session.bdSectionOpen[key] = Boolean(open);
}

export function jumpToShotInBreakdown(shotId) {
  const sid = String(shotId || '').trim().toUpperCase();
  if (!sid) return;
  session.bdSectionOpen.t2 = true;
  const sec = document.querySelector('[data-bd-sec="t2"]');
  if (sec && !sec.open) sec.open = true;
  const cached = getCachedAnalysis(session.selectedRefFile);
  const shot = (cached?.breakdown?.shots || []).find(s => String(s.shot_id || '').toUpperCase() === sid);
  if (shot && shot.start_sec != null) seekReferenceVideo(Number(shot.start_sec) || 0);
  const row = [...document.querySelectorAll('[data-bd-shot-id]')].find(el => String(el.dataset.bdShotId || '').toUpperCase() === sid);
  if (row) {
    document.querySelectorAll('.bd-shot-highlight').forEach(el => el.classList.remove('bd-shot-highlight'));
    row.classList.add('bd-shot-highlight');
    row.scrollIntoView({ behavior: 'smooth', block: 'center' });
  } else {
    toast(`已定位镜号 ${sid}`);
  }
}

export async function confirmBreakdownFactsUi(file) {
  if (!session.currentSlug || !file) return;
  const note = byId('bdFactSupplementNote')?.value?.trim() || '';
  if (!note) return toast('人工确认原片事实时必须填写具体补充事实说明');
  const resolveConflict = Boolean(byId('bdFactResolveConflict')?.checked);
  const markConfirmed = byId('bdFactMarkConfirmed') ? Boolean(byId('bdFactMarkConfirmed').checked) : true;
  try {
    const res = await readApi('/api/reference-breakdown-save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        project: session.currentSlug,
        file,
        action: 'confirm_facts',
        supplement_note: note,
        resolve_plot_conflict: resolveConflict,
        mark_confirmed: markConfirmed,
      }),
    });
    const cached = getCachedAnalysis(file) || {};
    refAnalysisCache.set(analysisCacheKey(session.currentSlug, file), {
      ...cached,
      status: 'done',
      breakdown: res.breakdown,
      report: res.markdown,
      markdown_diverged: false,
      warning: '',
      files: res.files,
    });
    session.bdFactDirty = false;
    session.bdFactFormOpen = false;
    toast('已记录人工补充事实并重新审计拆解报告');
    await load(session.currentSlug);
  } catch (err) {
    toast(err.message || '人工事实确认失败');
  }
}

export async function saveBreakdownInlineEdits(file) {
  const cached = getCachedAnalysis(file);
  if (!cached?.breakdown) return;
  const next = JSON.parse(JSON.stringify(cached.breakdown));
  const coreFieldMap = {
    bdEditOneLiner: 'one_liner',
    bdEditDesire: 'protagonist_desire_obstacle',
    bdEditPain: 'core_pain_point',
    bdEditEmotionArc: 'emotion_arc',
    bdEditConflict: 'core_conflict_mechanism',
    bdEditHook3s: 'hook_3s',
    bdEditClimax: 'climax_release_mechanism',
    bdEditEnding: 'ending_hook',
    bdEditAvStyle: 'overall_av_style',
  };
  for (const [id, key] of Object.entries(coreFieldMap)) {
    const el = byId(id);
    if (el) next.core_diagnosis[key] = el.value.trim();
  }
  document.querySelectorAll('[data-bd-shot-row]').forEach(row => {
    const idx = Number(row.dataset.bdShotRow);
    if (!next.shots[idx]) return;
    for (const field of [
      'shot_size', 'camera_angle', 'composition', 'camera_movement', 'camera_angle_move',
      'characters_in_frame', 'scene', 'visual_action', 'expression_micro_acting',
      'dialogue', 'dialogue_or_caption', 'sound_evidence_source', 'narrative_role', 'emotional_effect',
    ]) {
      const input = row.querySelector(`[data-field="${field}"]`);
      if (input && input.value.trim()) next.shots[idx][field] = input.value.trim();
    }
  });
  try {
    const res = await readApi('/api/reference-breakdown-save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: session.currentSlug, file, breakdown: next }),
    });
    refAnalysisCache.set(analysisCacheKey(session.currentSlug, file), {
      ...cached,
      status: 'done',
      breakdown: res.breakdown,
      report: res.markdown,
      markdown_diverged: false,
      warning: '',
      files: res.files,
    });
    session.breakdownEditMode = false;
    toast('结构化拉片修订已双格式落盘');
    await load(session.currentSlug);
  } catch (err) {
    toast(err.message || '保存拉片失败');
  }
}

export async function saveBreakdownMarkdownEdit(file) {
  const md = byId('bdMdEditor')?.value || '';
  if (!md.trim()) return toast('拉片报告不能为空');
  try {
    const res = await readApi('/api/reference-breakdown-save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: session.currentSlug, file, markdown: md }),
    });
    const cached = getCachedAnalysis(file) || {};
    refAnalysisCache.set(analysisCacheKey(session.currentSlug, file), {
      ...cached,
      report: res.markdown,
      markdown_diverged: Boolean(res.markdown_diverged),
      warning: res.warning || '',
      files: res.files,
    });
    session.breakdownMdMode = false;
    toast(res.markdown_diverged ? 'Markdown 已保存（注意：不会自动反向同步回结构化 JSON）' : 'Markdown 拉片报告已保存');
    await load(session.currentSlug);
  } catch (err) {
    toast(err.message || '保存失败');
  }
}
