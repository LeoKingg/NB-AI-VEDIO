import { views } from '../bindings.js';
import { renderDiffHtml, renderMarkdown } from '../markdown.js';
import { activeReplica, byId, esc, readableScript, session } from '../store.js';
import { renderSemanticReviewPanel, renderStalenessBanner, renderWorkshopStep1 } from './blueprint.js';
import { renderBreakdownRoom, renderReferenceQuickDrawer } from './breakdown.js';
import { renderReadingBoard } from './reader.js';

function renderWorkshopStep2(ws) {
  const ol = ws.outline;
  const requiresBp = Boolean(ws.requires_blueprint_gate);
  const bpConfirmed = Boolean(ws.outline_confirmation?.is_current);
  const adaptCfg = ws.adaptation_config;
  const adaptSummary = adaptCfg ? `<div class="bd-info-bar">
    <strong>已继承入口 A 改编配置：</strong>${esc(adaptCfg.selected_direction_title || (adaptCfg.profile === 'reskin' ? '换设定原创二创' : '原味复刻'))}
    · 配置状态：${adaptCfg.is_confirmed_current ? '已确认生效' : '待回到改编工作台确认'}
    ${Object.keys(adaptCfg.decision_selections || {}).length ? ` · 已配置 ${Object.keys(adaptCfg.decision_selections).length} 项决策` : ''}
  </div>` : '';

  if (!ol) {
    return `<div class="card" style="display:grid;gap:12px">
      <h3><span>Step 2 · 故事蓝图</span>${requiresBp ? '<span class="pill warn">原创二创必经审核关</span>' : ''}</h3>
      ${adaptSummary}
      <p class="muted">还没有故事蓝图。原创二创请先由 AI 助手起草或手动填写人物、单空间、道具变化与分幕节拍，经你显式确认后再进入 Step 3 写完整剧本。</p>
      <div class="toolbar">
        <button type="button" data-action="setWorkshopStep" data-step="1">返回创作简报</button>
        ${adaptCfg ? `<button type="button" data-action="openBreakdown">回到改编决策工作台</button>` : ''}
        <button type="button" data-action="createBlankOutline">手动新建空白蓝图</button>
        <button type="button" class="btn-accent" data-action="copyOutlineHandoff">交给 AI 助手起草蓝图</button>
      </div>
    </div>`;
  }
  const bpGateBar = `<div class="ws-bp-gate ${bpConfirmed ? 'confirmed' : ''}" id="wsBlueprintConfirmBar">
    <div>
      <strong>${bpConfirmed ? '故事蓝图已显式确认' : (requiresBp ? '等待创作者确认故事蓝图（确认后解锁 Step 3）' : '故事蓝图审阅')}</strong>
      <div class="muted" style="font-size:12px">${bpConfirmed
        ? `已确认版本 ${esc(ws.outline_confirmation?.confirmed_outline_version || '')}，可进入 Step 3 撰写拍摄剧本。`
        : '请核对人物、单空间、道具变化与节拍转折；确认前系统将拦截直接跳转或生成 Step 3 完整剧本。'}</div>
    </div>
    ${!ws.script_locked ? `<button type="button" id="confirmOutlineBtn" class="${bpConfirmed ? '' : 'primary'}" data-action="confirmOutlineUi">${bpConfirmed ? '重新���认当前蓝图' : '确认故事蓝图并解锁 Step 3'}</button>` : ''}
  </div>`;

  return `<div class="card" style="display:grid;gap:14px">
    <h3><span>Step 2 · 故事蓝图</span>${bpConfirmed ? '<span class="pill ok">蓝图已确认</span>' : (requiresBp ? '<span class="pill warn">待确认蓝图</span>' : '')}</h3>
    ${adaptSummary}
    ${bpGateBar}
    <div class="ws-field"><label for="olLogline">用一句话讲故事</label><input id="olLogline" value="${esc(ol.logline || '')}"></div>
    <div class="ws-form-grid">
      <div class="ws-field"><label for="olFixedStyle">全片固定风格句（逐字复用）</label><textarea id="olFixedStyle" rows="2">${esc(ol.fixed_style_sentence || '')}</textarea></div>
      <div class="ws-field"><label for="olAssetStyle">角色和道具的底图风格</label><textarea id="olAssetStyle" rows="2">${esc(ol.asset_style_sentence || '')}</textarea></div>
    </div>
    <div class="ws-field"><label for="olMood">氛围与质感偏好</label><input id="olMood" value="${esc(ol.mood_and_anti_ai || '')}"></div>

    <div>
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>人物和说话特点</strong><button type="button" data-action="addOutlineRow" data-row-kind="actor">+ 添加人物</button></div>
      <div class="ws-outline-row column-labels"><span>编号</span><span>角色名</span><span>外形与服装</span><span>说话特点</span></div>
      ${(ol.actors || []).map((a, i) => `<div class="ws-outline-row" data-ol-actor="${i}" data-audio="${esc(a.ref_audio_path || '')}">
        <input data-f="id" value="${esc(a.id || '')}" placeholder="ACT-01">
        <input data-f="name" value="${esc(a.name || '')}" placeholder="角色名">
        <input data-f="baseline_look" value="${esc(a.baseline_look || '')}" placeholder="洁净中性常服与气质">
        <input data-f="voice_anchor" value="${esc(a.voice_anchor || '')}" placeholder="固定声线（音色/语速/停顿）">
        <button type="button" data-action="removeOutlineRow" data-row-kind="actor" data-index="${i}">删</button>
      </div>`).join('')}
    </div>

    <div>
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>主要场景（建议 1–2 处）</strong><button type="button" data-action="addOutlineRow" data-row-kind="space">+ 添加空间</button></div>
      <div class="ws-outline-row space-row column-labels"><span>编号</span><span>场景名</span><span>空间与光线</span></div>
      ${(ol.spaces || []).map((s, i) => `<div class="ws-outline-row space-row" data-ol-space="${i}">
        <input data-f="id" value="${esc(s.id || '')}" placeholder="SPC-01">
        <input data-f="name" value="${esc(s.name || '')}" placeholder="单空间名">
        <input data-f="topology_and_lights" value="${esc(s.topology_and_lights || '')}" placeholder="墙体折角/门窗家具/实用光源/180°视线轴">
        <button type="button" data-action="removeOutlineRow" data-row-kind="space" data-index="${i}">删</button>
      </div>`).join('')}
    </div>

    <div>
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>重要道具及变化</strong><button type="button" data-action="addOutlineRow" data-row-kind="prop">+ 添加道具</button></div>
      <div class="ws-outline-row prop-row column-labels"><span>编号</span><span>道具名</span><span>起初</span><span>后来</span></div>
      ${(ol.props || []).map((p, i) => `<div class="ws-outline-row prop-row" data-ol-prop="${i}">
        <input data-f="id" value="${esc(p.id || '')}" placeholder="PRP-01">
        <input data-f="name" value="${esc(p.name || '')}" placeholder="道具名">
        <input data-f="s0" value="${esc(p.s0 || '')}" placeholder="起初的状态">
        <input data-f="s1" value="${esc(p.s1 || '')}" placeholder="后来的状态">
        <button type="button" data-action="removeOutlineRow" data-row-kind="prop" data-index="${i}">删</button>
      </div>`).join('')}
    </div>

    <div style="display:grid;gap:10px">
      <div style="display:flex;justify-content:space-between;align-items:center"><strong>分幕节拍大纲</strong><button type="button" data-action="addOutlineRow" data-row-kind="act">+ 添加分幕</button></div>
      ${(ol.acts || []).map((act, aIdx) => `<div class="ws-act-card" data-ol-act="${aIdx}">
        <div class="ws-form-grid">
          <div class="ws-field"><label>幕号</label><input data-f="act_id" value="${esc(act.act_id || '')}"></div>
          <div class="ws-field"><label>幕名</label><input data-f="title" value="${esc(act.title || '')}"></div>
          <div class="ws-field"><label>黄金 3 秒钩子（视觉 + 听觉）</label><input data-f="hook_3s" value="${esc(act.hook_3s || '')}"></div>
        </div>
        ${act.handoff_4d ? `<div class="ws-adapt-box">
          <strong>第 ${esc(act.act_id)} 幕如何接上前一幕</strong>
          <div class="ws-form-grid">
            <div class="ws-field"><label>1. 妆容与生理余韵</label><input data-h4="appearance" value="${esc(act.handoff_4d.appearance || '')}"></div>
            <div class="ws-field"><label>2. 情绪与声线弧</label><input data-h4="emotion_voice" value="${esc(act.handoff_4d.emotion_voice || '')}"></div>
            <div class="ws-field"><label>3. 站坐位与视线朝向</label><input data-h4="blocking_gaze" value="${esc(act.handoff_4d.blocking_gaze || '')}"></div>
            <div class="ws-field"><label>4. 场景与道具的变化</label><input data-h4="space_prop" value="${esc(act.handoff_4d.space_prop || '')}"></div>
          </div>
        </div>` : ''}
        <div style="display:grid;gap:6px">
          <div style="display:flex;justify-content:space-between;align-items:center"><span class="muted" style="font-size:12.5px">节拍推进（动作事件 / 视觉潜台词 / 台词方向）</span><button type="button" data-action="addOutlineBeat" data-act-index="${aIdx}">+ 加节拍</button></div>
          ${(act.beats || []).map((b, bIdx) => `<div class="ws-beat-row" data-ol-beat="${bIdx}">
            <input data-f="beat_id" value="${esc(b.beat_id || '')}" placeholder="B01">
            <input data-f="phase" value="${esc(b.phase || '')}" placeholder="起势/反转">
            <input data-f="summary" value="${esc(b.summary || '')}" placeholder="具象事件与动作">
            <input data-f="visual_subtext" value="${esc(b.visual_subtext || '')}" placeholder="视觉潜台词">
            <input data-f="dialogue_hint" value="${esc(b.dialogue_hint || '')}" placeholder="精炼口语方向">
            <button type="button" data-action="removeOutlineBeat" data-act-index="${aIdx}" data-beat-index="${bIdx}">删</button>
          </div>`).join('')}
        </div>
        <div class="ws-field"><label>本幕结尾收束</label><input data-f="ending" value="${esc(act.ending || '')}"></div>
      </div>`).join('')}
    </div>

    <div class="ws-field">
      <label for="olFeedback">想让 AI 迭代蓝图？写一句调整方向（可选）</label>
      <input id="olFeedback" placeholder="例如：把配角合并掉，只留母女二人；把高潮反转提前 10 秒并改用旧饭盒做物证">
    </div>
    <div class="toolbar">
      <button type="button" data-action="save_outline">保存蓝图修改</button>
      ${!ws.script_locked && !bpConfirmed ? `<button type="button" class="primary" data-action="confirmOutlineUi">确认故事蓝图并解锁 Step 3</button>` : ''}
      <button type="button" class="btn-accent" ${requiresBp && !bpConfirmed ? 'disabled title="请先确认故事蓝图"' : ''} data-action="handoffOutline">交给 AI 助手写剧本</button>
      <button type="button" style="margin-left:auto" ${requiresBp && !bpConfirmed ? 'disabled title="原创二创需先确认故事蓝图"' : ''} data-action="setWorkshopStep" data-step="3">进入 Step 3 拍摄剧本</button>
    </div>
    ${ws.pending_draft?.message ? `<p class="muted" style="margin:0;font-size:12.5px" role="status">${esc(ws.pending_draft.message)}</p>` : ''}
  </div>`;
}

function renderWorkshopStep3(ws) {
  const sp = session.projectData.script_pack || { exists: false, content: '', has_body: false };
  const locked = Boolean(ws.script_locked);
  const pending = ws.pending_draft || {};
  const hasCandidate = Boolean(pending.content);
  const saved = ws.saved_draft;
  const draftContent = hasCandidate ? pending.content : saved?.content;
  const versions = ws.versions || [];
  const existingActs = ws.existing_acts || ['01'];

  const candidateCard = draftContent ? `<div class="card" id="generatedScript" style="display:grid;gap:12px;border-color:rgba(96,165,250,.5)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <strong>已生成的剧本${saved ? ' · '+esc(saved.version_id) : ''}</strong>
      <div class="segmented">
        ${!locked ? '<button type="button" data-action="toggleScriptEdit" '+(pending.outdated ? 'disabled' : '')+'>修改这版剧本</button>' : ''}
        <button type="button" class="${session.workshopCandidateTab === 'preview' ? 'active' : ''}" data-action="showCandidateTab" data-tab="preview">排版预览</button>
        ${hasCandidate && sp.has_body ? `<button type="button" class="${session.workshopCandidateTab === 'diff' ? 'active' : ''}" data-action="showCandidateTab" data-tab="diff">与当前正文对比</button>` : ''}
      </div>
    </div>
    ${views.renderQaBanner(ws.candidate_validation, '候选稿制片体检')}
    ${pending.outdated ? '<p class="warn" style="margin:0">提示：当前剧本在生成期间已被修改，建议对照 Diff 手动合并或基于最新剧本重新生成。</p>' : ''}
    ${hasCandidate && sp.has_body && session.workshopCandidateTab === 'diff'
      ? renderDiffHtml(ws.candidate_diff)
      : `<div class="md-doc" style="max-height:460px;overflow:auto;padding-right:6px">${renderMarkdown(draftContent)}</div>`}
    <div class="toolbar">
      ${hasCandidate ? `<button type="button" class="btn-ok" ${(pending.outdated || ws.candidate_validation?.p0?.length) ? 'disabled' : ''} data-action="accept_candidate" data-draft-id="${esc(pending.draft_id)}">采用这版剧本</button>` : ''}
      <button type="button" data-action="copyDraft">复制这版剧本</button>
    </div>
  </div>` : '';

  const localReviseCard = sp.has_body && !session.scriptEditMode ? `<div class="card" style="display:grid;gap:10px">
    <h3><span>${locked ? `追加第 ${esc(ws.next_act_id)} 幕或交接续写` : '局部定向改稿（仅改选中范围，其余章节原样保护）'}</span></h3>
    ${locked
      ? `<div class="toolbar">
          <span class="muted">前面的正文已锁定，可以继续规划第 ${esc(ws.next_act_id)} 幕。</span>
          <button type="button" class="btn-accent" data-action="setWorkshopStep" data-step="1">开始规划追加第 ${esc(ws.next_act_id)} 幕 →</button>
        </div>`
      : `<div class="ws-form-grid">
          <div class="ws-field">
            <label for="wsReviseScope">修改范围</label>
            <select id="wsReviseScope">
              <option value="full">全篇润色 / 重构</option>
              <option value="style">仅改第 1 章（定调卡与两句风格句）</option>
              <option value="cast_space">仅改第 2 章（人物、声线、单空间与道具）</option>
              ${existingActs.map(a => `<option value="act:${esc(a)}">仅改第 ${esc(a)} 幕正文（保护其它幕与设定）</option>`).join('')}
              <option value="adaptation_table">仅改第 4 章（参考视频改编对照简表）</option>
            </select>
          </div>
          <div class="ws-field" style="grid-column:span 2">
            <label for="wsReviseNote">精准修改意见</label>
            <input id="wsReviseNote" placeholder="例如：把第 01 幕节拍 3 的解释性台词砍掉，改为把旧钥匙推回桌沿的无声动作">
          </div>
        </div>
        <div class="toolbar">
          <button type="button" class="btn-accent" data-action="copyRevisionRequest">复制定向改稿指令给对话中的 AI 助手</button>
        </div>
        ${pending.message ? `<p class="muted" style="margin:0;font-size:12.5px" role="status">${esc(pending.message)}</p>` : ''}`}
  </div>` : '';

  const versionCard = versions.length ? `<div class="card" style="display:grid;gap:10px">
    <div class="ws-version-bar">
      <strong>版本历史与回退（${versions.length} 版）</strong>
      <select id="wsDiffLeft">
        ${versions.slice().reverse().map(v => `<option value="${esc(v.version_id)}">${esc(v.version_id)} · ${esc(v.summary || v.source)} (${esc((v.created_at || '').slice(5, 16).replace('T', ' '))})</option>`).join('')}
      </select>
      <button type="button" data-action="openVersionDiff">对比与当前稿差异</button>
      <button type="button" data-action="readScriptVersion">查看这版全文</button>
      ${!locked ? `<button type="button" data-action="restore_version">一键回退到此版本</button>` : ''}
      ${session.workshopVersionDiff ? `<button type="button" data-action="closeVersionDiff">关闭对比</button>` : ''}
    </div>
    ${session.workshopVersionDiff ? `<div><div class="muted" style="font-size:12px;margin-bottom:6px">对比：${esc(session.workshopVersionDiff.left)} → ${esc(session.workshopVersionDiff.right)}</div>${renderDiffHtml(session.workshopVersionDiff.diff)}</div>` : ''}
  </div>` : '';

  const mainDoc = session.scriptEditMode
    ? `<div class="card" style="display:grid;gap:10px">
        <h3><span>${session.scriptEditDraft?.source ? '修改生成的剧本' : '编辑剧本正文'}</span><span class="muted">保存后可在版本历史中查看</span></h3>
        <textarea id="scriptEditorBox" aria-label="剧本全文" class="script-editor">${esc(session.scriptEditDraft?.text ?? sp.content ?? '')}</textarea>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button type="button" data-action="toggleScriptEdit">取消</button>
          <button type="button" class="btn-accent" data-action="saveProjectScript">${session.scriptEditDraft?.source ? '保存修改稿' : '保存剧本修改'}</button>
        </div>
      </div>`
    : `<div class="card">
        ${sp.has_body
          ? `<div class="toolbar"><strong>当前剧本正文</strong>${!locked ? '<button type="button" data-action="editFormalScript">修改正文</button>' : ''}</div><div class="md-doc">${renderMarkdown(sp.content)}</div>`
          : `<div class="muted" style="padding:24px 0;text-align:center">还没有剧本正文。点击「编辑剧本」开始写，也可以先整理故事蓝图。</div>`}
      </div>`;

  if (session.scriptEditMode) return mainDoc;
  return `${candidateCard}${sp.has_body ? views.renderQaBanner(ws.validation, '剧本机械体检') : ''}${renderSemanticReviewPanel(ws)}${sp.has_body || !draftContent ? mainDoc : ''}${localReviseCard}${versionCard}`;
}

function renderScriptWorkshop() {
  const ws = session.projectData.script_workshop || {
    step: 1, script_locked: Boolean(session.projectData.manifest?.project?.script_locked), next_act_id: '01',
    brief: {}, outline: null, versions: [], pending_draft: null,
    validation: null, handoff_prompts: { outline: '', script: '' },
  };
  const requiresBp = Boolean(ws.requires_blueprint_gate);
  const bpConfirmed = Boolean(ws.outline_confirmation?.is_current);
  const step = session.showGeneratedScript || session.scriptEditMode ? 3 : Number(ws.step || 1);
  const hasRefs = (session.projectData.reference_videos || []).length > 0;
  const stepper = `<div class="ws-stepper" role="tablist" aria-label="剧本共创三步流程">
    <button type="button" class="ws-step-btn ${step === 1 ? 'active' : (ws.brief?.premise || ws.brief?.reference_file ? 'done' : '')}" data-action="setWorkshopStep" data-step="1">
      <strong>1 · 创作简报</strong><small>${ws.script_locked ? `滚动追加第 ${esc(ws.next_act_id)} 幕` : (ws.brief?.mode === 'adaptation' ? '对标留骨架 / 换血肉' : '原创点子、时长与基调')}</small>
    </button>
    <button type="button" class="ws-step-btn ${step === 2 ? 'active' : (bpConfirmed || ws.outline ? 'done' : '')}" data-action="setWorkshopStep" data-step="2">
      <strong>2 · 故事蓝图</strong><small>${bpConfirmed ? '已确认蓝图 · 可写剧本' : (ws.outline ? (requiresBp ? '已起草 · 待创作者确认' : `已就绪 · ${(ws.outline.actors || []).length}人 / ${(ws.outline.spaces || []).length}景`) : (requiresBp ? '原创二创必经审核关' : '安排人物、场景与转折'))}</small>
    </button>
    <button type="button" class="ws-step-btn ${step === 3 ? 'active' : (session.projectData.script_pack?.has_body ? 'done' : '')}" data-action="setWorkshopStep" data-step="3">
      <strong>3 · 拍摄剧本</strong><small>${ws.script_locked ? '已锁本 · 可滚动追加新幕' : (requiresBp && !bpConfirmed ? '需先确认 Step 2 蓝图' : (session.projectData.script_pack?.has_body ? '机械+语义体检与定稿锁本' : '写正文并确认定稿'))}</small>
    </button>
  </div>`;

  const bodyHtml = step === 1 ? renderWorkshopStep1(ws) : step === 2 ? renderWorkshopStep2(ws) : renderWorkshopStep3(ws);


  return `<div class="ws-shell ${session.refDrawerOpen && hasRefs ? 'with-drawer' : ''}">
    <div class="ws-main">${views.renderActiveReplicaBanner()}${renderStalenessBanner(ws)}${stepper}${bodyHtml}</div>
    ${session.refDrawerOpen && hasRefs ? renderReferenceQuickDrawer() : ''}
  </div>`;
}

export function renderScriptRoom() {
  const activeMode = !session.makingTools ? 'reading' : (session.scriptSubView === 'breakdown' ? 'breakdown' : 'workshop');
  for (const [id, mode] of [['modeTabReading', 'reading'], ['modeTabBreakdown', 'breakdown'], ['modeTabWorkshop', 'workshop']]) {
    const btn = byId(id);
    if (btn) {
      btn.classList.toggle('active', activeMode === mode);
      btn.setAttribute('aria-selected', String(activeMode === mode));
    }
  }
  byId("readingBoard").hidden = session.makingTools;
  byId("makingTools").hidden = !session.makingTools;
  if (!session.makingTools) { renderReadingBoard(); views.renderNextActionBar(); return; }
  session.referenceRenderPending = false;
  const m = session.projectData.manifest;
  const sp = session.projectData.script_pack || { exists: false, content: '', has_body: false };
  const locked = Boolean(m.project.script_locked);
  const refVids = session.projectData.reference_videos || [];
  if (!session.scriptSubView) {
    session.showGeneratedScript = Boolean(readableScript()) && (!locked || session.projectData.script_workshop?.step === 3);
    session.scriptSubView = (!locked && refVids.length && !sp.has_body && !activeReplica() &&
      !readableScript() && !session.projectData.script_workshop?.brief?.premise && !session.projectData.script_workshop?.outline &&
      !session.projectData.script_workshop?.brief?.direction_id && !session.projectData.script_workshop?.free_reference) ? 'breakdown' : 'workshop';
  }

  byId('scriptSubTabs').hidden = true;
  const subB = byId('subTabBreakdown');
  const subW = byId('subTabWorkshop');
  if (subB && subW) {
    subB.classList.toggle('active', session.scriptSubView === 'breakdown');
    subB.setAttribute('aria-selected', String(session.scriptSubView === 'breakdown'));
    subW.classList.toggle('active', session.scriptSubView === 'workshop');
    subW.setAttribute('aria-selected', String(session.scriptSubView === 'workshop'));
  }

  const tb = [
    `<span class="pill ${locked ? 'ok' : 'warn'}">${locked ? '已锁本' + (m.project.script_locked_at ? ' · ' + esc(m.project.script_locked_at.slice(0, 16).replace('T', ' ')) : '') : (sp.has_body ? '待审阅锁本' : '草稿')}</span>`,
    `<button type="button" class="quiet" data-action="openReferenceImport">+ 导入参考片</button>`,
    session.scriptSubView === 'workshop' && refVids.length ? `<button type="button" data-action="toggleReferenceDrawer">${session.refDrawerOpen ? '收起原片速查' : '原片速查抽屉'}</button>` : '',
    !locked && !session.scriptEditMode && sp.has_body && session.projectData.script_workshop?.step !== 3 ? `<button id="lockScriptBtn" data-action="lockProjectScript">确认定稿并锁本</button>` : '',
    !locked && session.scriptSubView === 'workshop' ? `<button data-action="toggleScriptEdit">${session.scriptEditMode ? '取消本次修改' : '编辑剧本'}</button>` : '',
    sp.has_body ? `<button data-action="copyScript">复制剧本原文</button>` : '',
  ].filter(Boolean).join('');
  document.querySelector('#scriptToolbar').innerHTML = tb;

  document.querySelector('#scriptContainer').innerHTML =
    session.scriptSubView === 'breakdown' ? renderBreakdownRoom() : renderScriptWorkshop();
  const page = [session.currentSlug, session.scriptSubView, session.projectData.script_workshop?.step].join('/');
  if (page !== session.lastScriptPage) views.topOfWork();
  session.lastScriptPage = page;
  views.renderNextActionBar();
}
