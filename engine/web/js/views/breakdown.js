import { views } from '../bindings.js';
import { renderMarkdown } from '../markdown.js';
import { activeReplica, esc, fileUrl, formatBytes, getCachedAnalysis, session } from '../store.js';
import { deleteButton } from './assets.js';
import { fetchReferenceBreakdown, transcriptSourceLabels } from './breakdown-editor.js';

function renderShotChips(shotIds) {
  const list = Array.isArray(shotIds) ? shotIds.filter(Boolean) : [];
  if (!list.length) return '<span class="muted">—</span>';
  return list.map(sid => `<button type="button" class="bd-shot-chip" data-action="jumpToShotInBreakdown" data-shot-id="${esc(sid)}">${esc(sid)}</button>`).join('');
}

function coverageLabel(val) {
  return { yes: '已覆盖', partial: '部分覆盖', no: '未覆盖', unconfirmed: '未确认' }[val] || String(val || '未确认');
}

export function renderBreakdownRoom() {
  const refVids = session.projectData.reference_videos || [];
  const summaries = session.projectData.reference_breakdowns || {};
  if (!session.selectedRefFile || !refVids.some(v => v.file === session.selectedRefFile)) {
    session.selectedRefFile = refVids[0]?.file || '';
  }
  const activeVid = refVids.find(v => v.file === session.selectedRefFile) || null;
  const analysis = activeVid ? getCachedAnalysis(activeVid.file) : null;
  const summary = activeVid ? (summaries[activeVid.file] || {}) : {};
  const evidence = analysis?.evidence || null;
  const bd = analysis?.breakdown || null;
  const status = analysis?.status || (activeVid ? 'loading' : 'idle');

  if (!activeVid) return '';
  const selectorHtml = `<div class="ref-selector-bar">
    ${refVids.map(v => {
      const sum = summaries[v.file] || {};
      const badge = sum.has_breakdown
        ? ` · ${sum.shot_count || 0}镜 · ${sum.review_status_label || '已拆'}`
        : (sum.has_evidence ? ` · ${sum.shot_count || 0}镜待拆` : '');
      return `<button type="button" class="ref-pill-btn ${v.file === activeVid.file ? 'active' : ''}" data-reference="${esc(v.file)}" data-action="selectReferenceFile">${esc(v.name)}<small class="muted">${esc(badge)}</small></button>`;
    }).join('')}
  </div>`;

  const tsLabel = transcriptSourceLabels[bd?.transcript_source || evidence?.transcript_source || 'none'] || '仅画面证据';
  if (!analysis) fetchReferenceBreakdown(activeVid.file);

  const leftRail = `<aside class="breakdown-rail">
    <div class="card" style="display:grid;gap:10px">
      <h3><span>原片监视器</span><span>${deleteButton(activeVid.file)}</span></h3>
        <video id="refMainPlayer" controls playsinline preload="metadata" style="width:100%;max-height:260px;background:#000;border-radius:8px" src="${fileUrl(activeVid.file)}"></video>
      <div class="muted" style="font-size:12px">${esc(activeVid.name)} ${activeVid.size_bytes ? '· ' + formatBytes(activeVid.size_bytes) : ''} · ${esc(tsLabel)}</div>
      ${bd ? `<div class="pills">
        <span class="pill info">${esc(bd.schema_version || '2.0')}</span>
        ${bd.report_version ? `<span class="pill">版本 ${esc(bd.report_version)}</span>` : ''}
        <span class="pill ${bd.validation?.evidence_complete ? 'ok' : 'warn'}">${esc(bd.review_status_label || summary.review_status_label || '待审阅')}</span>
      </div>` : ''}

        <div class="toolbar">
          <button type="button" class="btn-accent" data-action="showHandoff">交给 AI 助手拆解</button>
        </div>
        <p class="muted" style="font-size:12.5px;margin:0" role="status">${esc(bd ? '已同步拆解报告。点击任意镜号或时间码可直接跳播原片；支持四表折叠审阅、结构化纠错与人工事实确认。' : status === 'loading' ? '正在读取拆解记录…' : '请在对话中发给 AI 直接观看听审并落盘 V2.1 四表拆解报告，暗房会自动刷新。')}</p>

    </div>
  </aside>`;

  let rightMain = '';
  if (bd) {
    const core = bd.core_diagnosis || {};
    const cov = core.evidence_coverage || {};
    const val = bd.validation || {};
    const beats = bd.beats || [];
    const shots = bd.shots || [];
    const dna = bd.visual_dna_and_subtraction || {};
    const elements = dna.story_elements || [];
    const stats = dna.editing_stats || {};
    const adapt = bd.adaptation_blueprint || {};
    const dirs = adapt.directions || [];
    const menu = adapt.decision_menu || [];
    const mdDiverged = Boolean(analysis?.markdown_diverged || summary.markdown_diverged);
    const mdWarning = analysis?.warning || 'Markdown 拉片报告已被手工编辑，与结构化 JSON 已分叉；手工编辑 Markdown 不会自动反向同步回结构化 JSON 或改编工作台。';
    const isLegacyV20 = Boolean(summary.is_legacy_v20 || String(bd.schema_version || '2.0') < '2.1');

    const topTools = `<div class="card" style="display:grid;gap:10px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <div>
          <strong>参考片 V2.1 四表拆解报告</strong>
          <div class="muted" style="font-size:12.5px">${beats.length} 节拍 · ${shots.length} 镜头 · ${elements.length} 故事要素 · ${dirs.length} 套方向 / ${menu.length} 项改编决策</div>
        </div>
        <div class="toolbar">
          <span class="pill ${val.structural_valid !== false ? 'ok' : 'bad'}">${val.structural_valid !== false ? '结构校验通过' : '结构待补齐'}</span>
          <span class="pill ${val.evidence_complete ? 'ok' : 'warn'}">${val.evidence_complete ? '证据完整' : '证据受限/待确认'}</span>
          <button type="button" data-action="toggleStructuredEditor">${session.breakdownEditMode ? '取消结构化纠错' : '结构化行内纠错'}</button>
          ${session.breakdownEditMode ? `<button type="button" class="btn-ok" data-action="saveBreakdownInlineEdits">保存结构化修订</button>` : ''}
          <button type="button" data-action="toggleMarkdownEditor">${session.breakdownMdMode ? '返回四表视图' : '编辑 Markdown 原文'}</button>
          <button type="button" data-action="copyReport">复制报告</button>
        </div>
      </div>
      ${isLegacyV20 ? `<div class="bd-info-bar"><strong>V2.0 历史报告兼容视图：</strong>该拆解为 V2.0 旧结构，缺失的新增 V2.1 字段已以占位符安全展示；可随时交由 AI 重新拆解升级至 V2.1。</div>` : ''}
      ${mdDiverged ? `<div class="bd-warning-bar" id="bdMdDivergedBanner"><strong>Markdown 与结构化 JSON 已分叉：</strong>${esc(mdWarning)}</div>` : ''}
      ${(() => {
        const allIssues = [...(val.structural_issues || []), ...(val.evidence_issues || [])];
        const errs = allIssues.filter(i => i.severity === 'error');
        const warns = allIssues.filter(i => i.severity !== 'error');
        return (errs.length ? `<div class="bd-warning-bar danger"><strong>拆解审计阻断/待确认项：</strong>${errs.map(i => `<div>• [${esc(i.code)}] ${esc(i.message)}</div>`).join('')}</div>` : '')
          + (warns.length ? `<div class="bd-warning-bar"><strong>审计提示：</strong>${warns.map(i => `<div>• [${esc(i.code)}] ${esc(i.message)}</div>`).join('')}</div>` : '');
      })()}
    </div>`;

    if (session.breakdownMdMode) {
      rightMain = `${topTools}<div class="card" style="display:grid;gap:10px">
        <h3><span>编辑 Markdown 拉片报告</span></h3>
        <div class="bd-warning-bar"><strong>同步边界提醒：</strong>直接编辑 Markdown 仅更新阅读用 `.md` 文件，<strong>不会自动反向同步</strong>到结构化 JSON、四表可视化或改编决策工作台。如需让修订生效于下游改编，请返回使用「结构化行内纠错」。</div>
        <textarea id="bdMdEditor" class="script-editor" style="min-height:460px">${esc(analysis?.report || '')}</textarea>
        <div style="display:flex;justify-content:flex-end;gap:8px">
          <button type="button" data-action="closeMarkdownEditor">取消</button>
          <button type="button" class="btn-ok" data-action="saveBreakdownMarkdownEdit">保存 Markdown</button>
        </div>
      </div>`;
    } else {
      const evidenceCard = `<div class="bd-evidence-card" id="bdEvidenceCard">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
          <strong>证据覆盖诚实声明与人工事实确认</strong>
          <span class="pills">
            <span class="pill ${cov.full_video_read === 'yes' ? 'ok' : 'warn'}">整片观看：${esc(coverageLabel(cov.full_video_read))}</span>
            <span class="pill ${cov.audio_listened === 'yes' ? 'ok' : 'warn'}">声音听辨：${esc(coverageLabel(cov.audio_listened))}</span>
            <span class="pill ${cov.subtitle_or_transcript_available === 'yes' ? 'ok' : 'warn'}">逐字稿/字幕：${esc(coverageLabel(cov.subtitle_or_transcript_available))}</span>
            <span class="pill ${cov.creator_fact_confirmed ? 'ok' : (cov.missing_affects_core_plot ? 'bad' : 'info')}">${cov.creator_fact_confirmed ? '创作者已确认事实' : (cov.missing_affects_core_plot ? '核心证据缺失 · 需人工补充' : '无需额外补证')}</span>
          </span>
        </div>
        <div class="muted" style="font-size:12px">证据边界：${esc(core.evidence_boundary || '严格区分直接观察、实际听辨、字幕/转写与推断')}</div>
        ${(cov.unconfirmed_items || []).length ? `<div style="font-size:12.5px"><strong>未确认/缺失项清单：</strong>${esc(cov.unconfirmed_items.join('；'))}</div>` : ''}
        ${cov.has_unresolved_plot_conflict ? `<div class="bd-warning-bar danger"><strong>未解决剧情冲突：</strong>${esc(cov.unresolved_conflict_note || '请创作者核对原片后补充事实确认。')}</div>` : ''}
        ${cov.creator_fact_confirmation_invalidated ? `<div class="bd-warning-bar"><strong>先前的人工事实确认已失效：</strong>原片核心诊断或镜头事实发生实质变更，请复核并重新确认。</div>` : ''}
        ${cov.creator_supplement_note ? `<div style="font-size:12.5px"><strong>创作者已补充事实：</strong>${esc(cov.creator_supplement_note)} ${cov.creator_fact_confirmed_at ? `<span class="muted">(${esc(cov.creator_fact_confirmed_at.slice(0, 16).replace('T', ' '))})</span>` : ''}</div>` : ''}
        <div class="toolbar">
          <button type="button" id="toggleFactConfirmBtn" data-action="toggleFactConfirmation">${session.bdFactFormOpen ? '收起人工事实确认' : (cov.creator_fact_confirmed ? '更新人工补充事实' : '人工补充原片事实并确认')}</button>
        </div>
        ${session.bdFactFormOpen ? `<div id="bdFactConfirmForm" style="display:grid;gap:8px;padding-top:6px;border-top:1px solid var(--line)">
          <label class="ws-field">补充原片关键事实（必填，如缺失的对白、音效、隐藏人物关系或冲突裁定）
            <textarea id="bdFactSupplementNote" rows="3" placeholder="例如：已亲耳核对 00:18 对白为“别回头”，画面外母亲轻咳声触发反转…" data-input-action="markFactsEdited">${esc(cov.creator_supplement_note || '')}</textarea>
          </label>
          <div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px">
            ${cov.has_unresolved_plot_conflict ? `<label style="display:flex;align-items:center;gap:6px"><input type="checkbox" id="bdFactResolveConflict" checked data-change-action="markFactsEdited">同时标记上述剧情冲突已由创作者裁定解决</label>` : ''}
            <label style="display:flex;align-items:center;gap:6px"><input type="checkbox" id="bdFactMarkConfirmed" checked data-change-action="markFactsEdited">确认当前原片事实无误并刷新审计状态</label>
          </div>
          <div class="toolbar">
            <button type="button" class="btn-ok" id="submitFactConfirmBtn" data-action="confirmBreakdownFactsUi">提交人工事实确认</button>
            <button type="button" data-action="closeFactConfirmation">取消</button>
          </div>
        </div>` : ''}
      </div>`;

      const diagItems = [
        ['一句话片核', core.one_liner, 'bdEditOneLiner'],
        ['主角欲望与阻碍', core.protagonist_desire_obstacle, 'bdEditDesire'],
        ['核心痛点 / 情绪钩', core.core_pain_point, 'bdEditPain'],
        ['情绪主线弧光', core.emotion_arc, 'bdEditEmotionArc'],
        ['核心冲突机制', core.core_conflict_mechanism, 'bdEditConflict'],
        ['黄金 3 秒双钩', core.hook_3s, 'bdEditHook3s'],
        ['高潮释放机制', core.climax_release_mechanism, 'bdEditClimax'],
        ['结尾收束 / 悬念', core.ending_hook, 'bdEditEnding'],
        ['整体视听风格', core.overall_av_style, 'bdEditAvStyle'],
      ];

      const table1 = `<details class="bd-table-section" data-bd-sec="t1" ${session.bdSectionOpen.t1 ? 'open' : ''} data-toggle-action="toggleBreakdownSection" data-section="t1">
        <summary><span>表 1 · 爆款机制与节拍表（全片诊断 + 证据确认 + ${beats.length} 节拍）</span><span class="pill">${beats.length} 节拍</span></summary>
        <div class="bd-table-body">
          ${evidenceCard}
          ${session.breakdownEditMode
            ? `<div class="ws-form-grid">${diagItems.map(([lbl, v, id]) => `<div class="ws-field"><label for="${id}">${lbl}</label><input id="${id}" value="${esc(v || '')}"></div>`).join('')}</div>`
            : `<div class="bd-diag-grid">${diagItems.map(([lbl, v]) => `<div class="bd-diag-item"><small>${lbl}</small><div>${esc(v || '未确认')}</div></div>`).join('')}
               ${core.target_audience_inference ? `<div class="bd-diag-item"><small>目标受众推断</small><div>${esc(core.target_audience_inference)}</div></div>` : ''}
               ${(core.twist_points || []).length ? `<div class="bd-diag-item"><small>关键反转点</small><div>${esc(core.twist_points.join('；'))}</div></div>` : ''}
              </div>`}
          <div class="bd-data-table-wrap"><table class="bd-data-table">
            <thead><tr><th>节拍 / 阶段</th><th>时间码与镜号</th><th>剧情事件与信息增量</th><th>角色与观众情绪</th><th>留存机制与功能</th><th>删掉损失 / 可改编槽位</th></tr></thead>
            <tbody>${beats.map(b => `<tr>
              <td><strong>${esc(b.beat_id)}</strong><div class="muted">${esc(b.phase || '')}</div></td>
              <td><div>${esc(b.time_range || '—')}</div><div>${renderShotChips(b.shot_ids)}</div></td>
              <td><div>${esc(b.plot_event || b.function || '—')}</div>${b.info_delta ? `<div class="muted">信息增量：${esc(b.info_delta)}</div>` : ''}${b.knowledge_gap ? `<div class="muted">认知差：${esc(b.knowledge_gap)}</div>` : ''}</td>
              <td>${b.character_emotion ? `<div>角色：${esc(b.character_emotion)}</div>` : ''}${b.audience_cognition_emotion ? `<div>观众：${esc(b.audience_cognition_emotion)}</div>` : ''}${b.emotion_driver ? `<div class="muted">驱动：${esc(b.emotion_driver)}</div>` : ''}</td>
              <td>${(b.retention_mechanisms || []).length ? `<div>${esc(b.retention_mechanisms.join('、'))}</div>` : ''}<div>${esc(b.function || '—')}</div>${b.pacing_note ? `<div class="muted">节奏：${esc(b.pacing_note)}</div>` : ''}</td>
              <td>${b.if_removed_loss ? `<div>删掉损失：${esc(b.if_removed_loss)}</div>` : ''}${b.inherit_guidance ? `<div class="muted">继承建议：${esc(b.inherit_guidance)}</div>` : ''}${b.adaptable_slot ? `<div style="color:#93c5fd">可改槽位：${esc(b.adaptable_slot)}</div>` : ''}</td>
            </tr>`).join('') || '<tr><td colspan="6" class="muted">暂无节拍数据</td></tr>'}</tbody>
          </table></div>
        </div>
      </details>`;

      const table2 = `<details class="bd-table-section" data-bd-sec="t2" ${session.bdSectionOpen.t2 ? 'open' : ''} data-toggle-action="toggleBreakdownSection" data-section="t2">
        <summary><span>表 2 · 逐镜视听拉片表（5 组栏位 · 点击时间码跳播 · 支持结构化纠错）</span><span class="pill">${shots.length} 镜</span></summary>
        <div class="bd-table-body">
          <div class="bd-data-table-wrap"><table class="bd-data-table">
            <thead><tr><th>1. 镜号 / 帧与时间码</th><th>2. 摄影语言</th><th>3. 画面与表演</th><th>4. 对白与声音</th><th>5. 剪辑与叙事</th></tr></thead>
            <tbody>${shots.map((s, idx) => `<tr data-bd-shot-row="${idx}" data-bd-shot-id="${esc(s.shot_id)}">
              <td style="min-width:118px">
                <div style="font-weight:600;margin-bottom:4px">${esc(s.shot_id)}</div>
                ${s.frame_file ? `<img class="bd-shot-thumb" loading="lazy" src="${esc(fileUrl(s.frame_file))}" alt="${esc(s.shot_id)}" data-zoom-src="${esc(fileUrl(s.frame_file))}" data-zoom-caption="${esc(s.shot_id)} (${Number(s.start_sec || 0).toFixed(2)}s–${Number(s.end_sec || 0).toFixed(2)}s)" data-action="openZoomEl">` : '<span class="muted">无抽帧</span>'}
                <div style="margin-top:5px"><button type="button" class="bd-tc-btn" data-action="seekReferenceVideo" data-seconds="${Number(s.start_sec || 0)}">${Number(s.start_sec || 0).toFixed(1)}s–${Number(s.end_sec || 0).toFixed(1)}s</button></div>
                <div class="muted" style="font-size:11px;margin-top:3px">${Number(s.duration_sec || 0).toFixed(1)}s · ${esc(s.timecode_status || 'confirmed')}</div>
              </td>
              <td style="min-width:155px">${session.breakdownEditMode
                ? `<input class="bd-shot-input" style="min-height:28px;margin-bottom:4px" data-field="shot_size" placeholder="景别" value="${esc(s.shot_size || '')}">
                   <input class="bd-shot-input" style="min-height:28px;margin-bottom:4px" data-field="camera_angle" placeholder="机位角度" value="${esc(s.camera_angle || '')}">
                   <input class="bd-shot-input" style="min-height:28px;margin-bottom:4px" data-field="composition" placeholder="构图" value="${esc(s.composition || '')}">
                   <input class="bd-shot-input" style="min-height:28px" data-field="camera_movement" placeholder="运镜" value="${esc(s.camera_movement || '')}">`
                : `<div class="bd-kv-list">
                    <span><b>景别：</b>${esc(s.shot_size || '未确认')}</span>
                    <span><b>机位：</b>${esc(s.camera_angle || '未确认')}</span>
                    <span><b>构图：</b>${esc(s.composition || '未确认')}</span>
                    <span><b>运镜：</b>${esc(s.camera_movement || s.camera_angle_move || '未确认')}</span>
                  </div>`}</td>
              <td style="min-width:210px">${session.breakdownEditMode
                ? `<input class="bd-shot-input" style="min-height:28px;margin-bottom:4px" data-field="characters_in_frame" placeholder="出场人物" value="${esc(s.characters_in_frame || '')}">
                   <input class="bd-shot-input" style="min-height:28px;margin-bottom:4px" data-field="scene" placeholder="场景" value="${esc(s.scene || '')}">
                   <textarea class="bd-shot-input" data-field="visual_action" placeholder="动作事件">${esc(s.visual_action || '')}</textarea>
                   <input class="bd-shot-input" style="min-height:28px;margin-top:4px" data-field="expression_micro_acting" placeholder="表情��表演" value="${esc(s.expression_micro_acting || '')}">`
                : `<div class="bd-kv-list">
                    <span><b>人物：</b>${esc(s.characters_in_frame || '未确认')}</span>
                    <span><b>场景：</b>${esc(s.scene || '未确认')}</span>
                    <span><b>动作：</b>${esc(s.visual_action || '未确认')}</span>
                    ${s.expression_micro_acting && s.expression_micro_acting !== '未确认' ? `<span><b>微表演：</b>${esc(s.expression_micro_acting)}</span>` : ''}
                    ${s.props_state && s.props_state !== '未确认' ? `<span><b>道具状态：</b>${esc(s.props_state)}</span>` : ''}
                    ${s.eyeline_interaction && s.eyeline_interaction !== '未确认' ? `<span><b>视线互动：</b>${esc(s.eyeline_interaction)}</span>` : ''}
                  </div>`}</td>
              <td style="min-width:190px">${session.breakdownEditMode
                ? `<textarea class="bd-shot-input" data-field="dialogue_or_caption" placeholder="对白/字幕">${esc(s.dialogue_or_caption || s.dialogue || '')}</textarea>
                   <input class="bd-shot-input" style="min-height:28px;margin-top:4px" data-field="sound_evidence_source" placeholder="声音证据来源" value="${esc(s.sound_evidence_source || '')}">`
                : `<div class="bd-kv-list">
                    ${s.speaker && s.speaker !== '未确认' ? `<span><b>说话人：</b>${esc(s.speaker)}</span>` : ''}
                    <span><b>对白/字幕：</b>${esc(s.dialogue_or_caption || s.dialogue || '未确认')}</span>
                    ${s.ambient_sound && s.ambient_sound !== '未确认' ? `<span><b>环境音：</b>${esc(s.ambient_sound)}</span>` : ''}
                    ${s.sfx && s.sfx !== '未确认' ? `<span><b>音效：</b>${esc(s.sfx)}</span>` : ''}
                    ${s.music && s.music !== '未确认' ? `<span><b>音乐：</b>${esc(s.music)}</span>` : ''}
                    ${s.silence_pause && s.silence_pause !== '未确认' ? `<span><b>停顿/静音：</b>${esc(s.silence_pause)}</span>` : ''}
                    <span class="muted"><b>声源证据：</b>${esc(s.sound_evidence_source || '未确认')}</span>
                  </div>`}</td>
              <td style="min-width:170px">${session.breakdownEditMode
                ? `<textarea class="bd-shot-input" data-field="narrative_role" placeholder="叙事作用">${esc(s.narrative_role || '')}</textarea>
                   <input class="bd-shot-input" style="min-height:28px;margin-top:4px" data-field="emotional_effect" placeholder="情绪效果" value="${esc(s.emotional_effect || '')}">`
                : `<div class="bd-kv-list">
                    ${s.transition && s.transition !== '未确认' ? `<span><b>转场：</b>${esc(s.transition)}</span>` : ''}
                    ${s.sound_bridge && s.sound_bridge !== '未确认' ? `<span><b>声桥：</b>${esc(s.sound_bridge)}</span>` : ''}
                    <span><b>情绪效果：</b>${esc(s.emotional_effect || '未确认')}</span>
                    <span><b>叙事作用：</b>${esc(s.narrative_role || '未确认')}</span>
                    <span class="muted"><b>画面证据：</b>${esc(s.evidence_source || '未确认')}</span>
                  </div>`}</td>
            </tr>`).join('')}</tbody>
          </table></div>
        </div>
      </details>`;

      const table3 = `<details class="bd-table-section" data-bd-sec="t3" ${session.bdSectionOpen.t3 ? 'open' : ''} data-toggle-action="toggleBreakdownSection" data-section="t3">
        <summary><span>表 3 · 原片故事要素清单与视听基因（点击关联镜号跳播定位）</span><span class="pill">${elements.length} 要素</span></summary>
        <div class="bd-table-body">
          <div class="bd-kpi-grid">
            <div class="bd-kpi"><small>总镜头数</small><strong>${stats.shot_count ?? shots.length} 镜</strong></div>
            <div class="bd-kpi"><small>平均镜长</small><strong>${stats.avg_shot_sec ?? '—'}s</strong></div>
            <div class="bd-kpi"><small>最快切点</small><strong>${stats.fastest_shot_sec ?? '—'}s</strong></div>
            <div class="bd-kpi"><small>前 10 秒密度</small><strong>${stats.first_10s_shot_count ?? '—'} 镜</strong></div>
            <div class="bd-kpi"><small>原片角色 / 场景</small><strong>${dna.original_actor_count ?? '—'} 人 / ${dna.original_space_count ?? '—'} 景</strong></div>
          </div>
          <div class="bd-diag-grid">
            <div class="bd-diag-item"><small>光影与色彩</small><div>${esc(dna.lighting_and_color || '—')}</div></div>
            <div class="bd-diag-item"><small>构图与质感</small><div>${esc(dna.composition_and_texture || '—')}</div></div>
          </div>
          ${(dna.ai_subtraction_advice || []).length ? `<div class="bd-diag-item"><small>AI 制片减法建议</small><ul style="margin:4px 0 0;padding-left:18px">${dna.ai_subtraction_advice.map(a => `<li>${esc(a)}</li>`).join('')}</ul></div>` : ''}
          <div class="bd-data-table-wrap"><table class="bd-data-table">
            <thead><tr><th>编号 / 类别</th><th>要素名称</th><th>核心特征</th><th>故事作用</th><th>关联镜号 / 时间码</th><th>证据属性</th></tr></thead>
            <tbody>${elements.map(el => `<tr>
              <td><strong>${esc(el.element_id)}</strong><div class="muted">${esc(el.category || '')}</div></td>
              <td><strong>${esc(el.name || '—')}</strong></td>
              <td>${esc(el.key_traits || '未确认')}${el.details && Object.keys(el.details).length ? `<div class="muted" style="margin-top:4px;font-size:11.5px">${Object.entries(el.details).map(([k, v]) => `${esc(k)}：${esc(v)}`).join(' · ')}</div>` : ''}</td>
              <td>${esc(el.story_function || '未确认')}</td>
              <td><div>${renderShotChips(el.evidence_shots)}</div>${(el.timecodes || []).length ? `<div class="muted" style="font-size:11.5px">${esc(el.timecodes.join('、'))}</div>` : ''}</td>
              <td><span class="pill ${el.is_inferred ? 'warn' : 'ok'}">${el.is_inferred ? '分析推断' : '直接证据'}</span>${el.inference_note ? `<div class="muted" style="font-size:11.5px;margin-top:3px">${esc(el.inference_note)}</div>` : ''}</td>
            </tr>`).join('') || '<tr><td colspan="6" class="muted">��前拆解未提供表 3 故事要素清单（V2.0 兼容或待补齐）。</td></tr>'}</tbody>
          </table></div>
        </div>
      </details>`;

      const table4 = `<details class="bd-table-section" data-bd-sec="t4" ${session.bdSectionOpen.t4 ? 'open' : ''} data-toggle-action="toggleBreakdownSection" data-section="t4">
        <summary><span>表 4 · 二创改编决策表总览（只读参考 · 实操选择见上方改编决策工作台）</span><span class="pill">${dirs.length} 方向 / ${menu.length} 项</span></summary>
        <div class="bd-table-body">
          <div class="bd-diag-grid">
            <div class="bd-diag-item"><small>建议保留的爆款骨架</small><div>${esc((adapt.keep_skeleton || []).join('；') || '—')}</div></div>
            <div class="bd-diag-item"><small>优先原创替换维度</small><div>${esc((adapt.swap_dimensions || []).join('；') || '—')}</div></div>
          </div>
          <div class="bd-data-table-wrap"><table class="bd-data-table">
            <thead><tr><th>决策项 / 属性</th><th>原片设定</th><th>AI 备选方案（不自动确认）</th><th>AI 推荐与理由</th><th>联动规则</th></tr></thead>
            <tbody>${menu.map(item => `<tr>
              <td><strong>${esc(item.decision_id)} · ${esc(item.dimension)}</strong>${item.sub_dimension ? `<div class="muted">${esc(item.sub_dimension)}</div>` : ''}<div style="margin-top:4px"><span class="adapt-attr-pill">${esc(item.attribute_label || item.attribute_type)}</span></div></td>
              <td>${esc(item.original_setting || '未确认')}</td>
              <td>${(item.options || []).map(o => `<div><b>${esc(o.option_id)}</b> ${esc(o.label)}${o.detail ? `<span class="muted"> — ${esc(o.detail)}</span>` : ''}</div>`).join('') || '<span class="muted">由创作者自定义</span>'}</td>
              <td>${item.ai_recommended_option ? `<strong>${esc(item.ai_recommended_option)}</strong><div class="muted">${esc(item.ai_recommendation_reason || '')}</div>` : '<span class="muted">—</span>'}</td>
              <td>${esc((item.linkage_rules || []).join('；') || '—')}</td>
            </tr>`).join('') || '<tr><td colspan="5" class="muted">暂无表 4 改编决策菜单。</td></tr>'}</tbody>
          </table></div>
        </div>
      </details>`;

      rightMain = views.renderReplicaPanel(activeVid.file, bd) + topTools + table1 + table2 + table3 + table4;
    }
  } else if (evidence) {
    rightMain = `<div class="card" style="display:grid;gap:12px">
      <h3><span>镜头证据包已就绪 · 等待模型拉片</span><span class="pill ok">${evidence.shots?.length || 0} 个真实切镜</span></h3>
      <p class="muted">已提取镜头画面与声音线索，可以交给 AI 助手整理 V2.1 四表拆解报告。</p>
      <div class="bd-frame-strip">${(evidence.shots || []).map(s => `<div class="bd-frame-chip">
        <img loading="lazy" src="${esc(fileUrl(s.frame_file))}" alt="${esc(s.shot_id)}" data-zoom-src="${esc(fileUrl(s.frame_file))}" data-zoom-caption="${esc(s.shot_id)} (${Number(s.start_sec).toFixed(2)}s–${Number(s.end_sec).toFixed(2)}s)" data-action="openZoomEl">
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px">
          <strong>${esc(s.shot_id)}</strong>
          <button type="button" class="bd-tc-btn" data-action="seekReferenceVideo" data-seconds="${Number(s.start_sec || 0)}">${Number(s.start_sec).toFixed(1)}s</button>
        </div>
      </div>`).join('')}</div>
    </div>`;
  } else if (analysis?.legacy_report && analysis?.report) {
    rightMain = `<div class="card" style="display:grid;gap:10px">
      <h3><span>历史自由格式拉片报告（1.0 兼容视图）</span><span class="pill warn">交给 AI 重新拆解升级 V2.1</span></h3>
      <div class="md-doc">${renderMarkdown(analysis.report)}</div>
    </div>`;
  } else {
    rightMain = `<div class="card" style="display:grid;gap:10px">
      <h3><span>尚未拆解这条对标原片</span></h3>
      <p class="muted">参考片已入库。点击左侧「交给 AI 助手拆解」复制指令，由对话 AI 直接观看听审并落盘 V2.1 四表拆解报告，暗房会自动刷新展示。</p>
      ${(session.projectData.contact_sheets || []).length ? `<div><strong>已有接触表参考：</strong><div class="mood-strip" style="margin-top:8px">${session.projectData.contact_sheets.map(x => `<div class="mood-item" style="min-width:140px"><img src="${fileUrl(x.file)}" alt="${esc(x.name)}" data-zoom-src="${esc(fileUrl(x.file))}" data-zoom-caption="接触表 · ${esc(x.name)}" data-action="openZoomEl"><div class="muted">${esc(x.name)}</div></div>`).join('')}</div></div>` : ''}
    </div>`;
  }

  return `${selectorHtml}<div class="breakdown-grid">${leftRail}<div class="breakdown-main">${rightMain}</div></div>`;
}

export function renderReferenceQuickDrawer() {
  const refVids = session.projectData.reference_videos || [];
  const ws = session.projectData.script_workshop || {};
  const refFile = ws.brief?.reference_file || activeReplica()?.source_file || session.selectedRefFile || refVids[0]?.file || '';
  if (!refFile) return '<aside class="ws-drawer"><div class="card"><p class="muted">本剧目暂未上传对标原片。</p></div></aside>';
  const cached = getCachedAnalysis(refFile);
  if (!cached) fetchReferenceBreakdown(refFile);
  const bd = cached?.breakdown;
  if (!bd) {
    return `<aside class="ws-drawer"><div class="card">
      <h3><span>原片速查抽屉</span><button type="button" data-action="closeReferenceDrawer">收起</button></h3>
      <p class="muted">尚未完成 <code>${esc(refFile.split('/').pop())}</code> 的结构化拆解。</p>
      <button type="button" data-reference="${esc(refFile)}" data-action="selectReferenceFile">前往对标拉片室</button>
    </div></aside>`;
  }
  const elements = bd.visual_dna_and_subtraction?.story_elements || [];
  return `<aside class="ws-drawer">
    <div class="card" style="display:grid;gap:10px">
      <h3><span>原片速查 · ${esc(refFile.split('/').pop())}</span><button type="button" data-action="closeReferenceDrawer">收起</button></h3>
      <div style="font-size:13px"><strong>片核：</strong>${esc(bd.core_diagnosis?.one_liner || '—')}</div>
      <div style="font-size:12.5px"><strong>3 秒钩子：</strong>${esc(bd.core_diagnosis?.hook_3s || '—')}</div>
      ${elements.length ? `<div><strong style="font-size:12.5px">原片故事要素（${elements.length}）</strong>
        ${elements.slice(0, 10).map(el => `<div style="border-top:1px solid var(--line);padding:5px 0;font-size:12px">
          <b>${esc(el.element_id)} ${esc(el.name)}</b> <span class="muted">${esc(el.category)}</span>
          <div>${esc(el.story_function || el.key_traits || '')}</div>
        </div>`).join('')}
      </div>` : ''}
      <div><strong style="font-size:12.5px">节拍骨架</strong>
        ${(bd.beats || []).map(b => `<div style="border-top:1px solid var(--line);padding:6px 0;font-size:12px">
          <b>${esc(b.beat_id)} ${esc(b.phase)}</b> <span class="muted">${esc(b.time_range || '')}</span>
          <div>${esc(b.function || b.plot_event || '')}</div>
          ${b.adaptable_slot ? `<div style="color:#93c5fd">可换：${esc(b.adaptable_slot)}</div>` : ''}
        </div>`).join('')}
      </div>
      <div><strong style="font-size:12.5px">逐镜速览</strong>
        ${(bd.shots || []).slice(0, 16).map(s => `<div style="display:flex;gap:8px;align-items:center;padding:5px 0;border-top:1px solid rgba(255,255,255,.06);font-size:12px">
          ${s.frame_file ? `<img src="${esc(fileUrl(s.frame_file))}" style="width:52px;height:34px;object-fit:cover;border-radius:4px;cursor:zoom-in" data-zoom-src="${esc(fileUrl(s.frame_file))}" data-zoom-caption="${esc(s.shot_id)}" data-action="openZoomEl">` : ''}
          <div><b>${esc(s.shot_id)}</b> <span class="muted">${Number(s.duration_sec || 0).toFixed(1)}s · ${esc(s.shot_size)}</span><div>${esc((s.visual_action || '').slice(0, 48))}</div></div>
        </div>`).join('')}
      </div>
    </div>
  </aside>`;
}
