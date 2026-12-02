import { load, postWorkshop, showResponseError } from '../api.js';
import { views } from '../bindings.js';
import { renderMarkdown } from '../markdown.js';
import { byId, esc, session, toast } from '../store.js';
import { renderScriptRoom } from './workshop.js';

export const dialogueHelp = {
  keep:'写新剧本时，保留原片每句话的意思和停顿。有逐字稿时可参照原话。',
  rewrite_same_beat:'保留原片情绪转折的时机，让新人物用自己的话表达。',
  silent:'角色全程不说话，用动作、眼神和现场声音讲故事。'
};

export function collectBriefFromDom() {
  const ws = session.projectData?.script_workshop || {};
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

export function collectOutlineFromDom() {
  const base = JSON.parse(JSON.stringify(session.projectData?.script_workshop?.outline || {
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

export function addOutlineRow(kind) {
  const ws = session.projectData?.script_workshop;
  if (!ws) return;
  const ol = collectOutlineFromDom();
  if (kind === 'actor') ol.actors.push({ id: `ACT-${String(ol.actors.length + 1).padStart(2, '0')}`, name: '', baseline_look: '', voice_anchor: '', ref_audio_path: '' });
  else if (kind === 'space') ol.spaces.push({ id: `SPC-${String(ol.spaces.length + 1).padStart(2, '0')}`, name: '', topology_and_lights: '' });
  else if (kind === 'prop') ol.props.push({ id: `PRP-${String(ol.props.length + 1).padStart(2, '0')}`, name: '', s0: '', s1: '' });
  else if (kind === 'act') ol.acts.push({ act_id: String(ol.acts.length + 1).padStart(2, '0'), title: `第 ${String(ol.acts.length + 1).padStart(2, '0')} 幕`, hook_3s: '', beats: [{ beat_id: 'B01', phase: '起势', summary: '', visual_subtext: '', dialogue_hint: '' }], ending: '', handoff_4d: ws.script_locked ? { appearance: '', emotion_voice: '', blocking_gaze: '', space_prop: '' } : null });
  ws.outline = ol;
  session.outlineDraftDirty = true;
  renderScriptRoom();
}

export function addOutlineBeat(actIdx) {
  const ws = session.projectData?.script_workshop;
  if (!ws) return;
  const ol = collectOutlineFromDom();
  const act = ol.acts[actIdx];
  if (!act) return;
  act.beats.push({ beat_id: `B${String(act.beats.length + 1).padStart(2, '0')}`, phase: '推进', summary: '', visual_subtext: '', dialogue_hint: '' });
  ws.outline = ol;
  session.outlineDraftDirty = true;
  renderScriptRoom();
}

export function removeOutlineItem(kind, idx, subIdx = -1) {
  const ws = session.projectData?.script_workshop;
  if (!ws) return;
  const ol = collectOutlineFromDom();
  if (kind === 'actor') ol.actors.splice(idx, 1);
  else if (kind === 'space') ol.spaces.splice(idx, 1);
  else if (kind === 'prop') ol.props.splice(idx, 1);
  else if (kind === 'beat' && ol.acts[idx]) ol.acts[idx].beats.splice(subIdx, 1);
  ws.outline = ol;
  session.outlineDraftDirty = true;
  renderScriptRoom();
}

export async function openVersionDiff() {
  const left = byId('wsDiffLeft')?.value;
  if (!left) return toast('请先选择一个历史版本');
  const res = await postWorkshop({ action: 'diff_versions', left_version: left, right_version: 'current' });
  if (res) {
    session.workshopVersionDiff = res;
    renderScriptRoom();
  }
}

export async function readScriptVersion() {
  const version = await postWorkshop({action:'read_version',version_id:byId('wsDiffLeft').value});
  if (!version || session.view !== 'script' || session.scriptSubView !== 'workshop') return;
  byId('historyTitle').textContent = '历史剧本 · '+version.version_id;
  byId('historyBody').innerHTML = renderMarkdown(version.content);
  byId('scriptHistoryDialog').showModal();
}

const scriptChecks = {
  MISSING_FIXED_STYLE: '用一句话写清全片的画面风格。',
  MISSING_ASSET_STYLE: '补充角色和道具底图的风格。',
  MISSING_CAST: '写下主要人物和他们说话的特点。',
  MISSING_SPACE: '写明故事发生的主要场景。',
  MISSING_SCRIPT_BEATS: '补充本幕的开场、转折与收尾。',
  MISSING_ADAPTATION_TABLE: '补充第 4 章参考视频改编对照与确认记录。',
  DUPLICATE_ENTITY_ID: '第 2 章存在重复的人物、空间或道具编号，请去重。',
  PRELOCK_STORYBOARD_LEAK: '锁本前严禁在剧本中提前编写新片逐镜分镜编号或镜组时长。',
  PRELOCK_PROMPT_LEAK: '锁本前严禁在剧本中提前生成生图或视频提示词及模型参考指令。',
  ADAPTATION_CONFIG_UNCONFIRMED: '入口 A 原创二创的改编配置尚未由创作者显式确认。',
  REPORT_VERSION_MISMATCH: '原片拆解报告已更新，请先核对并重新确认改编配置。',
  LINKAGE_CONFLICT_UNRESOLVED: '改编配置存在未解决的硬性联动冲突，请先修正。',
  BLUEPRINT_UNCONFIRMED: '入口 A 原创二创必须先确认 Step 2 故事蓝图，严禁绕过蓝图锁本。',
};

export function scriptCheckMessage(item) { return item.message || scriptChecks[item.code] || item.code; }

export function renderQaBanner(qa, title = '剧本机械体检') {
  if (!qa) return '';
  const p0 = qa.p0 || [];
  const p1 = qa.p1 || [];
  const cls = qa.ok ? 'pass' : 'fail';
  const stats = qa.stats || {};
  return `<div class="ws-qa-box ${cls}">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>${esc(title)} · ${qa.ok ? '机械必检通过' : `存在 ${p0.length} 项 P0 阻断`}</strong>
      <span class="pills">
        <span class="pill ${qa.ok ? 'ok' : 'bad'}">P0 阻断 ${p0.length}</span>
        <span class="pill ${p1.length ? 'warn' : 'ok'}">P1 建议 ${p1.length}</span>
        ${stats.actors ? `<span class="pill">角色 ${stats.actors}</span>` : ''}
        ${stats.spaces ? `<span class="pill">空间 ${stats.spaces}</span>` : ''}
        ${stats.props ? `<span class="pill">道具 ${stats.props}</span>` : ''}
      </span>
    </div>
    ${p0.map(item => `<div class="bad" style="font-size:13px">• [${esc(item.code || 'P0')}] ${esc(scriptCheckMessage(item))}</div>`).join('')}
    ${p1.map(item => `<div class="muted" style="font-size:12.5px">• [制片建议] ${esc(item.message)}</div>`).join('')}
    ${qa.mechanical_disclaimer ? `<div class="ws-disclaimer">${esc(qa.mechanical_disclaimer)}</div>` : ''}
  </div>`;
}

export function toggleScriptEdit(bodyOnly = false) {
  if (session.projectData.manifest.project.script_locked) return;
  session.scriptEditMode = !session.scriptEditMode;
  if (session.scriptEditMode) {
    const ws = session.projectData.script_workshop || {};
    const pending = ws.pending_draft || {};
    const candidate = !bodyOnly && pending.content;
    const saved = !bodyOnly && ws.saved_draft;
    const source = candidate ? {draft_id:pending.draft_id} : saved ? {version_id:saved.version_id} : null;
    session.scriptEditDraft = {source, text:candidate || saved?.content || session.projectData.script_pack?.content || ''};
  } else {
    session.scriptEditDraft = null;
  }
  views.scriptPage('workshop',3);
  if (session.scriptEditMode) byId('scriptEditorBox')?.focus({preventScroll:true});
}

export async function saveProjectScript() {
  const content = document.querySelector('#scriptEditorBox')?.value || '';
  if (!content.trim()) { toast('请先写下剧本正文，再保存。'); byId('scriptEditorBox')?.focus(); return; }
  if (session.scriptEditDraft?.source) {
    const draft = session.scriptEditDraft;
    const res = await postWorkshop({action:'save_candidate_edit', ...draft.source, content});
    if (!res || draft !== session.scriptEditDraft) return;
    if (draft.text !== content) {
      draft.source = {draft_id:res.pending_draft.draft_id};
      toast('上一份修改已保存，新输入的文字可以继续保存。');
      return;
    }
    session.scriptEditMode = false;
    session.scriptEditDraft = null;
    session.workshopCandidateTab = 'preview';
    views.scriptPage('workshop',3);
    toast('修改稿已保存，可继续修改或采用这版剧本。');
    return;
  }
  const r = await fetch('/api/script', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, content }),
  });
  if (!r.ok) return showResponseError(r, '保存失败');
  session.scriptEditMode = false;
  session.scriptEditDraft = null;
  toast(' 剧本包修改已保存');
  await load();
}

export async function lockProjectScript(confirmed = false) {
  if (session.projectData.manifest.project.script_locked || !session.projectData.script_pack?.has_body) return;
  const missing = session.projectData.script_workshop?.validation?.p0 || [];
  if (missing.length && !confirmed) {
    byId('lockMissing').replaceChildren(...missing.map(item=>{
      const li = document.createElement('li'); li.textContent = scriptCheckMessage(item); return li;
    }));
    byId('lockConfirmDialog').showModal();
    return;
  }
  const r = await fetch('/api/lock-script', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug }),
  });
  if (!r.ok) return showResponseError(r, '锁本失败');
  toast('剧本已锁定，现在可以挑选全片定调图');
  await load();
  views.activateTab('assets');
}
