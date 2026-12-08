import { load, postReplica, requestWorkshop } from '../api.js';
import { views } from '../bindings.js';
import { showHandoff } from '../modals.js';
import { activeReplica, byId, esc, fileUrl, getCachedAnalysis, session, toast } from '../store.js';
import { renderScriptRoom } from './workshop.js';
import { dialogueHelp } from './workshop-editor.js';

function splitMultilineItems(text) {
  return String(text || '').split(/\n|；|;/).map(s => s.trim()).filter(Boolean);
}

function referenceDraft(file) {
  if (session.replicaDraft?.file !== file || !session.replicaDraft?.dirty) {
    const previous = session.projectData.reference_replica?.source_file === file ? session.projectData.reference_replica : null;
    const free = session.projectData.script_workshop?.free_reference === file;
    session.replicaDraft = {
      file,
      profile: previous?.enabled ? previous.profile : free ? 'free' : 'faithful',
      note: previous?.note || '',
      overrides: { ...(previous?.overrides || {}) },
      selected_direction_id: previous?.selected_direction_id || '',
      decision_selections: JSON.parse(JSON.stringify(previous?.decision_selections || {})),
      retained_functions: [...(previous?.retained_functions || [])],
      dropped_functions: [...(previous?.dropped_functions || [])],
      linkage_adjustments: [...(previous?.linkage_adjustments || [])],
      dirty: false,
    };
  }
  return session.replicaDraft;
}

const replicaFields = {
  repStyleOverride: 'style_override',
  repActorSwap: 'actor_swap',
  repSpaceSwap: 'space_swap',
  repPropSwap: 'prop_swap',
  repDialoguePolicy: 'dialogue_policy',
};

export function captureReplicaDraft() {
  if (!session.replicaDraft || !byId('replicaPanel')) return;
  if (byId('repDirectorNote')) session.replicaDraft.note = byId('repDirectorNote').value;
  for (const [id, key] of Object.entries(replicaFields)) {
    const field = byId(id);
    if (field) session.replicaDraft.overrides[key] = field.value;
  }
  if (byId('repRetainedFunctions')) session.replicaDraft.retained_functions = splitMultilineItems(byId('repRetainedFunctions').value);
  if (byId('repDroppedFunctions')) session.replicaDraft.dropped_functions = splitMultilineItems(byId('repDroppedFunctions').value);
  if (byId('repLinkageAdjustments')) session.replicaDraft.linkage_adjustments = splitMultilineItems(byId('repLinkageAdjustments').value);
  document.querySelectorAll('[data-decision-card]').forEach(card => {
    const did = card.dataset.decisionCard;
    if (!did) return;
    const cur = session.replicaDraft.decision_selections[did] || {};
    const actEl = card.querySelector('[data-dec-field="action"]');
    const optEl = card.querySelector('[data-dec-field="option_id"]');
    const customEl = card.querySelector('[data-dec-field="custom_value"]');
    const noteEl = card.querySelector('[data-dec-field="note"]');
    session.replicaDraft.decision_selections[did] = {
      action: actEl ? actEl.value : (cur.action || 'unconfirmed'),
      option_id: optEl ? optEl.value : (cur.option_id || cur.selected_option_id || ''),
      custom_value: customEl ? customEl.value : (cur.custom_value || ''),
      note: noteEl ? noteEl.value : (cur.note || ''),
    };
  });
  session.replicaDraft.dirty = true;
}

export function updateDecisionField(decisionId, field, value, rerender = false) {
  const draft = referenceDraft(session.selectedRefFile);
  captureReplicaDraft();
  const normalizedField = field === 'selected_option_id' ? 'option_id' : field;
  const cur = draft.decision_selections[decisionId] || { action: 'unconfirmed', option_id: '', custom_value: '', note: '' };
  cur[normalizedField] = value;
  if (normalizedField === 'action' && value === 'option' && !cur.option_id && !cur.selected_option_id) {
    const menu = getCachedAnalysis(session.selectedRefFile)?.breakdown?.adaptation_blueprint?.decision_menu || [];
    const item = menu.find(m => m.decision_id === decisionId);
    cur.option_id = item?.options?.[0]?.option_id || '';
  }
  draft.decision_selections[decisionId] = cur;
  draft.dirty = true;
  if (rerender) renderScriptRoom();
}

export function selectReferenceFile(file) {
  if (session.selectedRefFile !== file) {
    session.replicaDraft = null;
    session.preservedCustomNotice = null;
    session.bdFactDirty = false;
    session.bdFactFormOpen = false;
  }
  session.selectedRefFile = file;
  session.breakdownEditMode = session.breakdownMdMode = false;
  views.scriptPage('breakdown');
}

export async function chooseReferenceRoute(profile) {
  if (session.routeSaving || session.projectData.manifest.project.script_locked) return;
  const file = session.selectedRefFile || activeReplica()?.source_file, slug = session.currentSlug;
  const draft = referenceDraft(file);
  captureReplicaDraft();
  if (profile !== 'free') {
    draft.dirty = true;
    draft.profile = profile;
    renderScriptRoom();
    return;
  }
  session.routeSaving = true;
  try {
    const brief = {...session.projectData.script_workshop.brief, mode:'original', reference_file:'', direction_id:'', keep_items:[], swap_items:{}};
    const ws = await requestWorkshop({project:slug,action:'save_brief',brief,step:1,reference:file,disable_replica:true});
    if (session.currentSlug !== slug) return;
    session.projectData.script_workshop = ws;
    if (session.projectData.reference_replica) session.projectData.reference_replica.enabled = false;
    session.replicaDraft = null;
    session.preservedCustomNotice = null;
    session.refDrawerOpen = false;
    views.scriptPage('workshop',1);
    toast('已进入自由原创，原片可随时打开速查');
  } catch (err) { toast(err.message || '切换创作方式失败'); }
  finally { if (session.currentSlug === slug) session.routeSaving = false; }
}

export async function applyReferenceDirection(indexOrId, overwriteCustom = false) {
  const dirs = getCachedAnalysis(session.selectedRefFile)?.breakdown?.adaptation_blueprint?.directions || [];
  const direction = typeof indexOrId === 'number' ? dirs[indexOrId] : dirs.find(d => d.id === indexOrId);
  if (!direction || !session.currentSlug) return;
  captureReplicaDraft();
  const draft = referenceDraft(session.selectedRefFile);
  try {
    const res = await postReplica({
      action: 'apply_direction',
      reference: session.selectedRefFile,
      direction_id: direction.id,
      decision_selections: draft.decision_selections,
      overwrite_custom: Boolean(overwriteCustom),
    });
    draft.selected_direction_id = direction.id;
    draft.decision_selections = res.decision_selections || draft.decision_selections;
    if (direction.target_space && (overwriteCustom || !draft.overrides.space_swap)) draft.overrides.space_swap = direction.target_space;
    if (direction.core_prop && (overwriteCustom || !draft.overrides.prop_swap)) draft.overrides.prop_swap = direction.core_prop;
    if (direction.core_characters_relations && direction.core_characters_relations !== '未确认' && (overwriteCustom || !draft.overrides.actor_swap)) {
      draft.overrides.actor_swap = direction.core_characters_relations;
    }
    if ((direction.inherited_mechanisms || []).length && (overwriteCustom || !draft.retained_functions.length)) {
      draft.retained_functions = [...direction.inherited_mechanisms];
    }
    if ((direction.required_linkages || []).length && (overwriteCustom || !draft.linkage_adjustments.length)) {
      draft.linkage_adjustments = [...direction.required_linkages];
    }
    draft.dirty = true;
    const preserved = res.preserved_custom_ids || [];
    if (preserved.length && !overwriteCustom) {
      session.preservedCustomNotice = { directionId: direction.id, title: direction.title, ids: preserved };
      toast(`已应用「${direction.title}」，并保护了 ${preserved.length} 项你的自定义内容`);
    } else {
      session.preservedCustomNotice = null;
      toast(`已应用整体方向「${direction.title}」（待你审阅后显式确认）`);
    }
    renderScriptRoom();
  } catch (err) {
    toast(err.message || '应用整体方向失败');
  }
}

export async function saveReplicaConfig(file, { confirm = false, goWorkshop = false } = {}) {
  if (!session.currentSlug || !file) return null;
  if (session.routeSaving) return null;
  const slug = session.currentSlug;
  captureReplicaDraft();
  const draft = referenceDraft(file);
  const { profile, note, overrides, selected_direction_id, decision_selections, retained_functions, dropped_functions, linkage_adjustments } = draft;
  session.routeSaving = true;
  try {
    const action = confirm ? (goWorkshop ? 'generate' : 'confirm') : 'save_config';
    const res = await postReplica({
      action,
      confirm,
      reference: file,
      profile,
      note,
      selected_direction_id: profile === 'reskin' ? selected_direction_id : '',
      decision_selections: profile === 'reskin' ? decision_selections : {},
      retained_functions: profile === 'reskin' ? retained_functions : [],
      dropped_functions: profile === 'reskin' ? dropped_functions : [],
      linkage_adjustments: profile === 'reskin' ? linkage_adjustments : [],
      overrides: profile === 'reskin' ? overrides : { dialogue_policy: overrides.dialogue_policy || 'keep' },
    });
    if (session.currentSlug !== slug) return null;
    session.projectData.reference_replica = res.replica;
    session.replicaDraft = null;
    session.preservedCustomNotice = null;
    if (confirm && profile === 'reskin' && goWorkshop) {
      session.scriptSubView = 'workshop';
      if (session.projectData.script_workshop) session.projectData.script_workshop.step = 2;
      toast(res.message || '改编配置已确认，已进入 Step 2 故事蓝图');
      await load(slug);
      if (res.handoff_prompt) showHandoff(res.handoff_prompt);
    } else if (res.needs_agent_handoff) {
      toast(res.message || '复刻要求已保存');
      await load(slug);
      showHandoff(res.handoff_prompt);
    } else {
      toast(res.message || (confirm ? '改编配置已确认' : '改编配置已保存（尚未确认）'));
      await load(slug);
    }
    return res;
  } catch (err) {
    toast(err.message || '保存改编配置失败');
    return null;
  } finally {
    if (session.currentSlug === slug) session.routeSaving = false;
  }
}

export async function createReplicaFromBreakdown(file) {
  return saveReplicaConfig(file, { confirm: true, goWorkshop: true });
}

export function renderActiveReplicaBanner() {
  const rep = activeReplica();
  if (!rep) return '';
  const locked = Boolean(session.projectData?.manifest?.project?.script_locked);
  const label = rep.profile === 'reskin' ? '换设定与原创二创' : '原味高保真复刻';
  const confirmedText = rep.is_confirmed_current ? '已确认生效' : '待创作者确认';
  const dirText = rep.selected_direction_title ? ` · 方向：${rep.selected_direction_title}` : '';
  return `<div class="replica-banner">
    <div>
      <strong>${esc(label)} · 参考原片 ${rep.shot_map?.length || 0} 镜${esc(dirText)}</strong>
      <span class="pill ${rep.is_confirmed_current ? 'ok' : 'warn'}" style="margin-left:6px">${esc(confirmedText)}</span>
      ${rep.is_report_stale ? '<span class="pill bad" style="margin-left:6px">拆解报告已更新 · 需复核</span>' : ''}
      <div class="muted" style="font-size:12px">${rep.profile === 'reskin' ? '原创二创必经 Step 2 故事蓝图确认后再生成 Step 3 完整剧本。' : '原味复刻可直进 Step 3 撰写剧本，原片画面可在导演台并排对照。'}</div>
    </div>
    <div class="toolbar">
      ${!locked ? `<button type="button" data-action="openBreakdown">回到改编工作台</button>` : ''}
      ${!locked ? `<button type="button" data-action="copyReplicaHandoff">复制 AI 交接指令</button>` : ''}
      ${!locked ? `<button type="button" data-action="chooseReferenceRoute">退出复刻模式</button>` : ''}
    </div>
  </div>`;
}

export function renderCompactReplicaCompare(shot, label = '原片对照') {
  if (!shot) return '';
  const thumb = shot.frame_file
    ? `<img loading="lazy" src="${esc(fileUrl(shot.frame_file))}" alt="${esc(shot.ref_shot_id)}" data-zoom-src="${esc(fileUrl(shot.frame_file))}" data-zoom-caption="原片 ${esc(shot.ref_shot_id)} (${Number(shot.start_sec || 0).toFixed(2)}s–${Number(shot.end_sec || 0).toFixed(2)}s)" data-action="openZoomEl">`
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

function renderLinkageCheckPanel(rep) {
  if (!rep?.linkage_check) return '';
  const mech = rep.linkage_check.mechanical || {};
  const sem = rep.linkage_check.semantic_review || {};
  const conflicts = mech.conflicts || [];
  const warnings = mech.warnings || [];
  const semConflicts = sem.conflicts || [];
  const semDims = sem.dimensions || [];
  return `<div class="bd-evidence-card" id="replicaLinkageBox">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>改编联动检查（机械确定性校验 + AI 9 维语义联动审核）</strong>
      <span class="pills">
        <span class="pill ${conflicts.length ? 'bad' : 'ok'}">硬冲突 ${conflicts.length}</span>
        <span class="pill ${warnings.length ? 'warn' : 'ok'}">机械提醒 ${warnings.length}</span>
        <span class="pill ${sem.status === 'conflicts_found' ? 'bad' : sem.status === 'passed' ? 'ok' : 'info'}">语义联动：${esc(sem.status === 'pending' ? '待审核' : sem.status === 'passed' ? '已通过' : sem.status === 'conflicts_found' ? '发现冲突' : '已审阅')}${sem.stale ? '（已过期）' : ''}</span>
      </span>
    </div>
    ${conflicts.length ? `<div class="bd-warning-bar danger"><strong>以下硬性联动冲突将阻断确认：</strong>${conflicts.map(c => `<div>• [${esc(c.decision_id || c.code)}] ${esc(c.message)}</div>`).join('')}</div>` : ''}
    ${warnings.length ? `<div class="bd-warning-bar"><strong>机械校验提醒：</strong>${warnings.map(w => `<div>• [${esc(w.decision_id || w.code)}] ${esc(w.message)}</div>`).join('')}</div>` : ''}
    ${sem.status && sem.status !== 'pending' ? `<div style="display:grid;gap:6px;font-size:12.5px">
      <div><strong>AI 9 维语义联动摘要：</strong>${esc(sem.summary || '已记录逐项语义检查')}</div>
      <div class="muted">${esc(sem.context_disclosure || '')}${sem.stale ? ' · 当前配置或报告已变更，建议重新执行语义联动审核。' : ''}</div>
      ${semConflicts.length ? `<div class="bd-warning-bar">${semConflicts.map(c => `<div>• <b>${esc(c.decision_id || c.dimension)}</b>：${esc(c.issue)}${c.minimal_fix ? ` → 建议：${esc(c.minimal_fix)}` : ''}</div>`).join('')}</div>` : ''}
      ${semDims.length ? `<details><summary class="muted" style="cursor:pointer">查看 9 维语义联动明细（${semDims.length} 项）</summary>
        <div class="ws-semantic-grid" style="margin-top:8px">${semDims.map(d => `<div class="ws-semantic-card ${esc(d.verdict || 'warn')}">
          <div style="display:flex;justify-content:space-between;gap:6px"><strong>${esc(d.label || d.id)}</strong><span class="pill ${d.verdict === 'pass' ? 'ok' : d.verdict === 'fail' ? 'bad' : 'warn'}">${esc(d.verdict)}</span></div>
          <div>${esc(d.analysis || '')}</div>
          ${d.minimal_fix ? `<div class="muted">最小修正：${esc(d.minimal_fix)}</div>` : ''}
        </div>`).join('')}</div>
      </details>` : ''}
    </div>` : `<div class="muted" style="font-size:12px">机械校验已实时运行；如需 AI 对人物动机、道具闭环与情绪逻辑做 9 维深度联动审核，可在对话中保存联动检查记录（不会覆盖你的选项）。</div>`}
    <div class="ws-disclaimer">${esc(mech.disclaimer || '程序机械联动校验仅能发现结构冲突与缺失，无法替代剧作语义审核。')}</div>
  </div>`;
}

export function renderReplicaPanel(file, bd) {
  const locked = Boolean(session.projectData.manifest.project.script_locked);
  const savedRep = session.projectData.reference_replica?.source_file === file ? session.projectData.reference_replica : null;
  if (locked) {
    if (!savedRep) return '';
    return `<section class="card" id="replicaPanel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <h3>改编与复刻配置（已锁本只读）</h3>
        <span class="pill ok">${savedRep.profile === 'reskin' ? '原创二创' : '原味复刻'} · 已锁本保护</span>
      </div>
      <p class="muted" style="margin:0;font-size:12.5px">当前剧目已锁本，原片复刻/改编配置为只读留档，不会覆盖已锁定的剧本正文。</p>
      ${savedRep.selected_direction_title ? `<div style="font-size:13px"><strong>已选方向：</strong>${esc(savedRep.selected_direction_title)}</div>` : ''}
      ${savedRep.note ? `<div style="font-size:13px"><strong>导演说明：</strong>${esc(savedRep.note)}</div>` : ''}
    </section>`;
  }
  const draft = referenceDraft(file);
  const choices = [
    ['faithful', '原味高保真复刻', '沿用原片人物气质、场面与节奏，确认后直进 Step 3 写剧本'],
    ['reskin', '换设定与原创二创', '保留爆款骨架、逐项改编，必须显式确认并经 Step 2 故事蓝图审核'],
    ['free', '自由原创', '仅把原片留作速查参考，从自己的原创点子开始'],
  ];
  const reskin = draft.profile === 'reskin';
  const dirs = bd.adaptation_blueprint?.directions || [];
  const menu = bd.adaptation_blueprint?.decision_menu || [];
  const names = { repStyleOverride: '新画风', repActorSwap: '替换角色', repSpaceSwap: '替换场景', repPropSwap: '替换道具' };
  const compLabels = [
    ['emotional_resonance', '情绪共鸣强度'],
    ['mechanism_inheritance', '爆款机制继承'],
    ['originality_space', '原创差异空间'],
    ['plot_coherence', '剧情逻辑自洽'],
    ['ai_production_difficulty', 'AI 制片难度'],
    ['recommendation_summary', '综合推荐说明'],
  ];
  const attrClass = t => t === 'core_narrative_function' ? 'core' : t === 'replaceable_surface' ? 'swap' : t === 'enhanceable_amplifiable' ? 'enhance' : '';
  const hasMechConflicts = Boolean(savedRep?.linkage_check?.mechanical?.conflicts?.length) && !draft.dirty;

  const directionsHtml = reskin && dirs.length ? `<div style="display:grid;gap:8px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>整体改编方向（${dirs.length} 套 · 6 维定性比较）</strong>
      <span class="muted" style="font-size:12px">一键应用默认保护你已手写的自定义项，不会静默覆盖</span>
    </div>
    ${session.preservedCustomNotice ? `<div class="bd-info-bar">
      <div>已应用方向「${esc(session.preservedCustomNotice.title)}」，并保留了你的 ${session.preservedCustomNotice.ids.length} 项自定义修改（${esc(session.preservedCustomNotice.ids.join('、'))}）。</div>
      <div class="toolbar">
        <button type="button" data-action="applyReferenceDirection" data-overwrite="true" data-direction-id="${esc(session.preservedCustomNotice.directionId)}">确认用方向预设覆盖这些自定义项</button>
        <button type="button" data-action="dismissDirectionNotice">保持我的自定义项</button>
      </div>
    </div>` : ''}
    <div class="adapt-dir-grid">${dirs.map((d, i) => {
      const comp = d.comparison || {};
      const selected = draft.selected_direction_id === d.id;
      return `<div class="adapt-dir-card ${selected ? 'selected' : ''}">
        <div style="display:flex;justify-content:space-between;align-items:start;gap:8px">
          <strong>${esc(d.id || 'DIR-' + (i + 1))} · ${esc(d.title || '方案 ' + (i + 1))}</strong>
          ${selected ? '<span class="pill info">当前方向</span>' : ''}
        </div>
        <div style="font-size:12.5px">${esc(d.one_line_new_story || d.premise || '—')}</div>
        ${d.core_characters_relations && d.core_characters_relations !== '未确认' ? `<div class="muted" style="font-size:12px">人物关系：${esc(d.core_characters_relations)}</div>` : ''}
        ${d.emotional_outlet && d.emotional_outlet !== '未确认' ? `<div class="muted" style="font-size:12px">情绪出口：${esc(d.emotional_outlet)}</div>` : ''}
        <div class="adapt-comp-grid">${compLabels.map(([k, lbl]) => `<div class="adapt-comp-row"><b>${lbl}</b><span>${esc(comp[k] || '未确认')}</span></div>`).join('')}</div>
        <div class="toolbar" style="margin-top:auto">
          <button type="button" data-direction="${i}" data-action="applyReferenceDirection" data-direction-id="${esc(d.id)}">${selected ? '重新应用此方向（保护自定义）' : '一键应用此方向'}</button>
        </div>
      </div>`;
    }).join('')}</div>
  </div>` : '';

  const decisionMenuHtml = reskin && menu.length ? `<div style="display:grid;gap:8px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>逐项二创改编决策（${menu.length} 项）</strong>
      <span class="muted" style="font-size:12px">AI 推荐仅供决策参考，绝不自动确认；每项可保留、采纳备选、自定义或按权限删除</span>
    </div>
    <div class="adapt-decision-list">${menu.map(item => {
      const sel = draft.decision_selections[item.decision_id] || { action: 'unconfirmed', option_id: '', custom_value: '', note: '' };
      const chosenOptId = sel.option_id || sel.selected_option_id || '';
      const opts = item.options || [];
      const recOpt = opts.find(o => o.option_id === item.ai_recommended_option);
      const canDel = item.can_delete !== false && item.attribute_type !== 'core_narrative_function';
      return `<div class="adapt-decision-card" data-decision-card="${esc(item.decision_id)}">
        <div class="adapt-decision-head">
          <div>
            <strong>${esc(item.decision_id)} · ${esc(item.dimension)}${item.sub_dimension ? ' / ' + esc(item.sub_dimension) : ''}</strong>
            <span class="adapt-attr-pill ${attrClass(item.attribute_type)}" style="margin-left:6px">${esc(item.attribute_label || item.attribute_type || '可调整')}</span>
          </div>
          <span class="muted" style="font-size:11.5px">
            ${(item.linked_elements || []).length ? '关联要素：' + esc(item.linked_elements.join('、')) : ''}
            ${(item.linked_beats || []).length ? ' · 关联节拍：' + esc(item.linked_beats.join('、')) : ''}
          </span>
        </div>
        <div style="font-size:12.5px"><span class="muted">原片设定：</span>${esc(item.original_setting || '未确认')}</div>
        ${item.ai_recommended_option ? `<div class="adapt-ai-rec"><strong>AI 推荐（未自动确认）：</strong>${esc(item.ai_recommended_option)}${recOpt ? ' · ' + esc(recOpt.label) : ''}${item.ai_recommendation_reason ? ' — ' + esc(item.ai_recommendation_reason) : ''}</div>` : ''}
        ${(item.linkage_rules || []).length ? `<div class="muted" style="font-size:11.5px">联动提醒：${esc(item.linkage_rules.join('；'))}</div>` : ''}
        <div class="adapt-decision-controls">
          <select data-dec-field="action" aria-label="${esc(item.decision_id)} 决策方式" data-change-action="editDecision" data-field="action" data-decision-id="${esc(item.decision_id)}">
            <option value="unconfirmed" ${sel.action === 'unconfirmed' ? 'selected' : ''}>待创作者确认</option>
            <option value="keep" ${sel.action === 'keep' ? 'selected' : ''}>保留原片设定</option>
            ${opts.length ? `<option value="option" ${sel.action === 'option' ? 'selected' : ''}>采纳 AI 备选方案</option>` : ''}
            <option value="custom" ${sel.action === 'custom' ? 'selected' : ''}>创作者自定义输入</option>
            <option value="delete" ${sel.action === 'delete' ? 'selected' : ''} ${canDel ? '' : 'disabled'}>${canDel ? '删除该设定' : '不可删除（核心叙事功能）'}</option>
          </select>
          <div style="display:grid;gap:6px">
            ${sel.action === 'option' && opts.length ? `<select data-dec-field="option_id" data-change-action="editDecision" data-field="option_id" data-decision-id="${esc(item.decision_id)}">
              ${opts.map(o => `<option value="${esc(o.option_id)}" ${chosenOptId === o.option_id ? 'selected' : ''}>${esc(o.option_id)} · ${esc(o.label)}${o.detail ? ' — ' + esc(o.detail) : ''}</option>`).join('')}
            </select>` : ''}
            ${sel.action === 'custom' ? `<input data-dec-field="custom_value" value="${esc(sel.custom_value || '')}" placeholder="输入你的原创设定（将完整继承到蓝图与剧本）" data-input-action="editDecision" data-field="custom_value" data-decision-id="${esc(item.decision_id)}">` : ''}
            <input data-dec-field="note" value="${esc(sel.note || '')}" placeholder="该项补充备注或联动说明（可选）" data-input-action="editDecision" data-field="note" data-decision-id="${esc(item.decision_id)}">
          </div>
        </div>
      </div>`;
    }).join('')}</div>
  </div>` : '';

  return `<section class="card" id="replicaPanel" style="display:grid;gap:12px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <h3>改编决策工作台 · 这部片子怎么写？</h3>
      <span class="pills">
        ${savedRep ? `<span class="pill ${savedRep.is_confirmed_current ? 'ok' : 'warn'}">${savedRep.is_confirmed_current ? '当前配置已确认' : '已保存 · 待显式确认'}</span>` : '<span class="pill">未配置</span>'}
        ${savedRep?.config_version ? `<span class="pill">配置 ${esc(savedRep.config_version)}</span>` : ''}
        ${draft.dirty ? '<span class="pill warn">有未保存修改</span>' : ''}
      </span>
    </div>
    ${savedRep?.is_report_stale ? `<div class="bd-warning-bar danger"><strong>下游过期提醒：</strong>原片拆解报告已更新（最新 ${esc(savedRep.current_report_version || '')}，配置基于旧版 ${esc(savedRep.report_version || '')}），请复核各项设置后重新保存并确认。</div>` : ''}
    <div class="route-choice-grid" role="group" aria-label="创作方式">${choices.map(([profile, label, hint]) =>
      `<button type="button" data-route="${profile}" aria-pressed="${draft.profile === profile}" data-action="selectReferenceRoute">
        <strong>${label}</strong><small>${hint}</small></button>`).join('')}</div>
    ${draft.profile === 'free' ? `<div class="toolbar"><button type="button" data-action="chooseReferenceRoute">进入自由原创简报</button></div>` : `
    ${directionsHtml}
    ${decisionMenuHtml}
    ${reskin ? `<div class="ws-form-grid">
      <label class="ws-field">明确保留的功能/机制（换行或分号分隔）<textarea id="repRetainedFunctions" rows="2" placeholder="例如：保留前3秒视觉反差；保留沉默留白余韵" data-input-action="captureReplicaDraft">${esc((draft.retained_functions || []).join('\n'))}</textarea></label>
      <label class="ws-field">主动放弃的功能/元素（可选）<textarea id="repDroppedFunctions" rows="2" placeholder="例如：去掉多余围观群演" data-input-action="captureReplicaDraft">${esc((draft.dropped_functions || []).join('\n'))}</textarea></label>
      <label class="ws-field">联动调整说明（改一项后的同步调整）<textarea id="repLinkageAdjustments" rows="2" placeholder="例如：将核心道具换成旧饭盒后，同步调整第2幕触碰动作与台词" data-input-action="captureReplicaDraft">${esc((draft.linkage_adjustments || []).join('\n'))}</textarea></label>
    </div>
    <div class="ws-form-grid">${Object.entries(names).map(([id, label]) =>
      `<label class="ws-field">${label}<input id="${id}" value="${esc(draft.overrides[replicaFields[id]] || '')}" data-input-action="captureReplicaDraft"></label>`).join('')}</div>` : ''}
    <label class="ws-field">导演补充说明<textarea id="repDirectorNote" rows="2" placeholder="写下你想保留或调整的整体要求" data-input-action="captureReplicaDraft">${esc(draft.note)}</textarea></label>
    <label class="ws-field">新剧本里的角色怎么说话？<select id="repDialoguePolicy" aria-describedby="repDialogueHelp" data-change-action="updateDialogueHelp">
      ${[['keep', '保留原意和停顿'], ['rewrite_same_beat', '按新人物重写对白'], ['silent', '全片无人物对白']].map(([v, label]) =>
        `<option value="${v}" ${(draft.overrides.dialogue_policy || 'keep') === v ? 'selected' : ''}>${label}</option>`).join('')}
    </select></label><small id="repDialogueHelp" class="muted">${esc(dialogueHelp[draft.overrides.dialogue_policy || 'keep'])}</small>
    ${savedRep ? renderLinkageCheckPanel(savedRep) : ''}
    <div class="toolbar">
      ${reskin ? `
        <button type="button" id="saveReplicaDraftBtn" data-action="saveReplicaConfig" >保存改编配置（暂不确认）</button>
        <button type="button" id="confirmReplicaBtn" class="primary" data-action="confirmReplicaConfig" ${hasMechConflicts ? 'disabled' : ''}>确认改编配置并进入 Step 2 故事蓝图</button>
      ` : `
        <button type="button" class="primary" data-action="createReplicaFromBreakdown" >确认原味复刻并交给 AI 助手（直进 Step 3）</button>
      `}
    </div>`}
  </section>`;
}
