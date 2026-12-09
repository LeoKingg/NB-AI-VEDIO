import { hasEditedField, postWorkshop } from '../api.js';
import { views } from '../bindings.js';
import { activeReplica, byId, esc, getCachedAnalysis, session } from '../store.js';
import { fetchReferenceBreakdown } from './breakdown-editor.js';

export function renderWorkshopStep1(ws) {
  const brief = ws.brief || {};
  const locked = Boolean(ws.script_locked);
  const refVids = session.projectData.reference_videos || [];
  const refFile = brief.reference_file || '';
  const refAnalysis = refFile ? getCachedAnalysis(refFile) : null;
  if (refFile && !refAnalysis) fetchReferenceBreakdown(refFile);
  const refBd = refAnalysis?.breakdown || null;
  const keepPool = [...new Set([
    ...((refBd?.adaptation_blueprint?.keep_skeleton) || []),
    ...(brief.keep_items || []),
  ])];
  const checkedSet = new Set(brief.keep_items || []);
  const swap = brief.swap_items || {};


  return `<div class="card" style="display:grid;gap:14px">
    <h3><span>创作简报</span>${locked ? `<span class="pill">续写第 ${esc(ws.next_act_id)} 幕</span>` : ''}</h3>
    ${locked ? `<div class="ws-qa-box pass"><strong style="font-size:13px">已锁定前幕受只读保护</strong><div class="muted">新幕单独编写，前面已经锁定的内容会保留。</div></div>` : ''}
    <div class="ws-form-grid">
      ${locked ? '<input type="hidden" id="wsMode" value="append_act">' : ''}
      ${locked ? `<div class="ws-field"><label for="wsTargetAct">追加幕号</label><input id="wsTargetAct" value="${esc(brief.target_act || ws.next_act_id)}"></div>` : ''}
      <div class="ws-field">
        <label for="wsDuration">目标时长</label>
        <select id="wsDuration">
          ${['30-45秒', '45-60秒', '60-90秒', '90-120秒', '多幕连载（单幕60-90秒）'].map(d => `<option value="${d}" ${brief.target_duration === d ? 'selected' : ''}>${d}</option>`).join('')}
        </select>
      </div>
      <div class="ws-field">
        <label for="wsActCount">本次规划幕数</label>
        <input id="wsActCount" type="number" min="1" max="10" value="${Number(brief.act_count || 1)}" ${locked ? 'disabled' : ''}>
      </div>
      <div class="ws-field">
        <label for="wsEndingType">结尾收束类型</label>
        <select id="wsEndingType">
          <option value="aftertaste" ${brief.ending_type !== 'cliffhanger' ? 'selected' : ''}>单集留白余韵（1–2s 情绪呼吸）</option>
          <option value="cliffhanger" ${brief.ending_type === 'cliffhanger' ? 'selected' : ''}>连载集尾 3 秒悬念卡点</option>
        </select>
      </div>
    </div>
    <div class="ws-field">
      <label for="wsPremise">${locked ? '本幕承接剧情与核心反转想法' : '核心故事点子 / 改编前提'}</label>
      <textarea id="wsPremise" rows="3" placeholder="${locked ? '例如：第 2 幕紧接雨夜下车后，林晚走进便利店发现收银员戴着同款旧手表…' : '例如：全家福拍了三遍，过生日的母亲每次都被挤在取景框外，直到第四次她自己按下了快门…'}">${esc(brief.premise || '')}</textarea>
    </div>
    <div class="ws-form-grid">
      <div class="ws-field"><label for="wsTone">情绪基调</label><input id="wsTone" placeholder="例如：克制压抑 → 微释怀 / 冷峻悬疑" value="${esc(brief.tone || '')}"></div>
      <div class="ws-field"><label for="wsStyleHint">视觉与质感偏好</label><input id="wsStyleHint" placeholder="例如：35mm 实拍负片质感、冷青暗部配 2700K 暖钨丝灯" value="${esc(brief.style_hint || '')}"></div>
    </div>
    ${(brief.mode === 'adaptation' || ws.adaptation_config || refVids.length) ? `<div class="ws-adapt-box" id="wsAdaptRedirectBox">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <div>
          <strong>对标改编配置唯一入口：改编工作台</strong>
          <div class="muted" style="font-size:12px">${ws.adaptation_config?.is_confirmed_current
            ? `已确认改编配置（${esc(ws.adaptation_config.selected_direction_title || (ws.adaptation_config.profile === 'reskin' ? '换设定二创' : '原味复刻'))}），创作简报不再重复填写留/换项。`
            : '保留骨架与替换血肉统一在「拆片与改编」工作台配置并核验原片证据，避免两套表单互相覆盖。'}</div>
        </div>
        <div class="toolbar">
          <button type="button" class="btn-accent" data-action="openBreakdown">前往改编工作台</button>
          ${refFile ? `<button type="button" data-action="toggleReferenceDrawer">${session.refDrawerOpen ? '收起原片速查' : '展开原片速查'}</button>` : ''}
        </div>
      </div>
    </div>` : ''}
    <div class="toolbar">
      <button type="button" data-action="save_brief">保存简报</button>
      <button type="button" class="btn-accent" data-action="handoffBrief">交给 AI 助手起草大纲</button>
      <button type="button" style="margin-left:auto" data-action="setWorkshopStep" data-step="2">查看故事蓝图</button>
    </div>
  </div>`;
}

export function createBlankOutline() {
  const ws = session.projectData.script_workshop;
  const act = ws.brief?.target_act || '01';
  ws.outline = {
    logline:'', fixed_style_sentence:'', asset_style_sentence:'', mood_and_anti_ai:'',
    actors:[{id:'ACT-01',name:'',baseline_look:'',voice_anchor:'',ref_audio_path:''}],
    spaces:[{id:'SPC-01',name:'',topology_and_lights:''}], props:[{id:'PRP-01',name:'',s0:'',s1:''}],
    acts:[{act_id:act,title:'第 '+act+' 幕',hook_3s:'',ending:'',
      beats:[{beat_id:'B01',phase:'起势',summary:'',visual_subtext:'',dialogue_hint:''}],
      handoff_4d:ws.script_locked ? {appearance:'',emotion_voice:'',blocking_gaze:'',space_prop:''} : null}],
    adaptation_table:[]
  };
  session.outlineDraftDirty = true;
  views.renderScriptRoom();
  byId('olLogline')?.focus({preventScroll:true});
}

export function renderStalenessBanner(ws) {
  const st = ws?.staleness;
  if (!st || !st.has_stale) return '';
  return `<div class="bd-warning-bar ${st.locked_protected ? '' : 'danger'}" id="wsStalenessBanner">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>上游变更 / 下游过期提示</strong>
      ${st.locked_protected ? '<span class="pill ok">已锁本保护 · 不会覆盖或自动解锁</span>' : '<span class="pill warn">绝不静默覆盖 · 请创作者审阅后手动同步</span>'}
    </div>
    ${(st.reasons || []).map(r => `<div>• ${esc(r)}</div>`).join('')}
  </div>`;
}

export async function confirmOutlineUi() {
  if (!session.currentSlug) return;
  if (session.outlineDraftDirty || [...(byId('scriptContainer')?.querySelectorAll('input,select,textarea') || [])].some(hasEditedField)) {
    const saved = await postWorkshop({ action: 'save_outline', outline: views.collectOutlineFromDom() });
    if (!saved) return;
  }
  await postWorkshop({ action: 'confirm_outline' }, '故事蓝图已显式确认，已解锁 Step 3 剧本撰写');
}

export function renderSemanticReviewPanel(ws) {
  const sem = ws?.semantic_review;
  const isEntryA = Boolean(ws?.requires_blueprint_gate || ws?.adaptation_config || ws?.brief?.reference_file);
  if (!sem) {
    if (!isEntryA) return '';
    return `<div class="card" id="wsSemanticReviewBox" style="display:grid;gap:6px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <strong>入口 A 9 维语义质量验收</strong>
        <span class="pill">尚未落盘</span>
      </div>
      <div class="muted" style="font-size:12.5px">机械体检已自动运行。如需对故事完整性、情绪曲线、爆款机制继承与去套壳原创度执行 9 维 AI 语义验收，请在对话中让 AI 执行后调用 <code>save-script-review</code> 落盘（仅供参考，不自动锁本）。</div>
    </div>`;
  }
  const verdictLabel = { pass: '语义验收通过', revise: '建议局部修订', fail: '存在核心语义缺陷' }[sem.overall_verdict] || sem.overall_verdict;
  const verdictPill = sem.overall_verdict === 'pass' ? 'ok' : sem.overall_verdict === 'fail' ? 'bad' : 'warn';
  return `<div class="card" id="wsSemanticReviewBox" style="display:grid;gap:10px">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>入口 A 9 维语义质量验收</strong>
      <span class="pills">
        <span class="pill ${verdictPill}">${esc(verdictLabel)}</span>
        ${sem.stale ? `<span class="pill bad">已过期：${esc((sem.stale_reasons || []).join('、') || '上游已变更')}</span>` : '<span class="pill ok">与当前稿一致</span>'}
        <span class="pill">${sem.independent_context ? '独立只读上下文' : '同上下文审查'}</span>
      </span>
    </div>
    ${sem.summary ? `<div style="font-size:13px">${esc(sem.summary)}</div>` : ''}
    <div class="muted" style="font-size:12px">${esc(sem.context_disclosure || '')}${sem.reviewed_at ? ` · ${esc(sem.reviewed_at.slice(0, 16).replace('T', ' '))}` : ''}</div>
    ${(sem.missing_dimensions || []).length ? `<div class="bd-warning-bar">本次验收未覆盖维度：${esc(sem.missing_dimensions.join('、'))}</div>` : ''}
    <div class="ws-semantic-grid">${(sem.dimensions || []).map(d => `<div class="ws-semantic-card ${esc(d.verdict || 'warn')}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
        <strong>${esc(d.label || d.id)}</strong>
        <span class="pill ${d.verdict === 'pass' ? 'ok' : d.verdict === 'fail' ? 'bad' : 'warn'}">${esc(d.verdict)}</span>
      </div>
      <div>${esc(d.analysis || '')}</div>
      ${(d.evidence_refs || []).length ? `<div class="muted" style="font-size:11.5px">依据：${esc(d.evidence_refs.join('、'))}</div>` : ''}
      ${d.minimal_fix ? `<div style="font-size:12px;color:#93c5fd">最小修改建议：${esc(d.minimal_fix)}</div>` : ''}
    </div>`).join('')}</div>
    <div class="ws-disclaimer">${esc(sem.disclaimer || '语义质量验收为 AI 辅助参考，不替代创作者裁决，也不自动触发锁本。')}</div>
  </div>`;
}
