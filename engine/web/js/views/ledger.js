import { load, showResponseError } from '../api.js';
import { byId, copyText, esc, session, statusPillClass, toast, workAct, workLabel } from '../store.js';
import { unitDisplayName } from './canvas.js';

export function filteredLedgerUnits(units) {
  const scope = document.getElementById('ledgerScope').value;
  const status = document.getElementById('ledgerStatus').value;
  return units.filter(u => {
    if (scope.startsWith('act:') && (u.layer !== 'shot' || workAct(u.act || '01') !== scope.slice(4))) return false;
    if (['hero','entity'].includes(scope) && u.layer !== scope) return false;
    if (status === 'todo') return u.review_status !== 'approved' || u.dirty;
    if (status === 'rework') return ['revise','fallback'].includes(u.review_status);
    if (status === 'dirty') return u.dirty;
    return status === 'all' || u.review_status === status;
  });
}

export function renderLedger() {
  const m = session.projectData.manifest;
  const units = Object.values(m.units || {});
  const gates = Object.entries(session.projectData.phase4_by_act || {});
  byId('gateBox').innerHTML = `<h3>视频开拍条件</h3><p>${session.projectData.phase4_ready ? '所需画面已通过检查，可以编排视频。' :
    !m.project.script_locked ? '先确认剧本，再挑选定调图和分镜画面。' : '先补齐本幕底图与关键帧，并完成检查。'}</p>
    <div class="pills">${gates.map(([act,g])=>`<span class="pill ${g.ready ? 'ok' : 'warn'}">第 ${esc(act)} 幕 · ${g.ready ? '可以开拍' : '待检查'}</span>`).join('')}</div>`;
  const lint = m.last_lint;
  const findings = lint?.findings || [];
  const details = findings.map(f=>`<li>${esc(f.level)} · ${esc(f.rule_id)} · ${esc(f.unit_id || '全片')}　${esc(f.message)}</li>`).join('');
  const blockers = (session.projectData.phase4_blockers || []).map(id=>`<li>${esc(id)}</li>`).join('');
  byId('lintBox').innerHTML = `<h3>最近一次检查</h3><p>${!lint ? '尚未检查，可以先检查分镜计划。' :
    findings.length ? `有 ${Number(lint.p0 || 0)} 项必改，${Number(lint.p1 || 0)} 条建议。` :
    lint.mode === 'plan' ? '分镜计划已检查，开拍前还需核对实际画面。' : '检查已通过。'}</p>
    ${details || blockers ? `<details><summary>查看详细技术清单</summary><ul>${blockers}${details}</ul></details>` : ''}`;
  const entities = m.entities || {};
  byId('entitiesBox').innerHTML = '<h3>角色、场景与道具档案</h3>' + ['actors','spaces','props'].map(group=>{
    const rows = Object.entries(entities[group] || {}).map(([id,item])=>{
      let info;
      if (group === 'actors') info = [item.voice_profile?.tone_notes, item.voice_profile?.ref_audio_path ? '已绑定干声' : ''].filter(Boolean).join(' · ');
      if (group === 'spaces') info = item.angle_plates?.length ? '已登记 '+item.angle_plates.length+' 个补充视角' : '';
      if (group === 'props') info = Object.values(item.states || {}).map(value=>unitDisplayName(m.units?.[value],entities) || value).join(' → ');
      const name = item.name && item.name !== id ? item.name : workLabel(group);
      return `<span class="pill">${esc(name)}${info ? ' · '+esc(info) : ''}</span>`;
    });
    return `<div class="pills"><b>${workLabel(group)}</b> ${rows.join('') || '<span class="muted">尚未登记</span>'}</div>`;
  }).join('');
  const scope = document.getElementById('ledgerScope');
  const previous = scope.value;
  const acts = [...new Set(units.filter(u => u.layer === 'shot').map(u => workAct(u.act || '01')))].sort();
  scope.replaceChildren(new Option('全部单元','all'), new Option('全片定调图','hero'), new Option('角色与场景底图','entity'),
    ...acts.map(a => new Option('第 ' + a + ' 幕', 'act:' + a)));
  if ([...scope.options].some(o => o.value === previous)) scope.value = previous;
  const filtered = filteredLedgerUnits(units);
  const fastButton = document.getElementById('ledgerFastReview');
  fastButton.disabled = !filtered.length;
  fastButton.textContent = `逐镜快审（${filtered.length}）`;
  document.querySelector('#ledgerGrid').innerHTML = filtered.map(u => `
    <article class="card ${u.dirty ? 'dirty' : ''}">
      <h3><button data-unit="${esc(u.id)}" data-action="openUnitInspector" title="打开属性检查器">${esc(unitDisplayName(u,m.entities))}</button><span class="pill ${statusPillClass(u.review_status)}">${esc(workLabel(u.review_status))}</span></h3>
      <div class="pills">
        <span class="pill">${esc(workLabel(u.layer))}</span>
        <span class="pill">${u.lint_status === 'PASS' ? '检查通过' : u.lint_status === 'FAIL' ? '需修正' : '待检查'}</span>
        <span class="pill">版本数:${(u.versions || []).length}</span>
        ${u.approved_version ? `<span class="pill ok">定稿:${esc(u.approved_version)}</span>` : ''}
        ${u.dirty ? `<span class="pill warn">上游画面已更新</span>` : ''}
      </div>
      <details><summary>查看登记信息</summary><small>${esc([u.id, ...(u.depends_on || [])].join(" / "))}</small></details>
      ${u.review_note ? `<div class="muted">批注：${esc(u.review_note)}</div>` : ''}
    </article>
  `).join('') || '<p class="muted">当前条件下没有镜头。</p>';
}

export function copyUnitPrompt(id) { copyText(session.projectData.manifest.units[id]?.prompt || '', `已复制 ${id} 纯净提示词`); }

export function copyUnitPromptCn(id) { copyText(session.projectData.manifest.units[id]?.prompt_cn || '', `已复制 ${id} 中文对照`); }

export function buildAgentSummary() {
  if (!session.projectData?.manifest) return '当前尚未选择剧目。';
  const m = session.projectData.manifest;
  const units = Object.values(m.units || {});
  const lines = [`## 挑片与返工摘要 · ${m.project.title} (${m.project.slug})`, `- 阶段4解锁状态：${session.projectData.phase4_ready ? '已解锁' : '未解锁（阻塞：' + session.projectData.phase4_blockers.join(', ') + '）'}`];
  const approved = units.filter(u => u.review_status === 'approved' && !u.dirty);
  const revise = units.filter(u => u.review_status === 'revise');
  const fallback = units.filter(u => u.review_status === 'fallback');
  const dirty = units.filter(u => u.dirty);
  lines.push(`- 已通过 (${approved.length})：${approved.map(u => `${u.id}(${u.approved_version})`).join(', ') || '无'}`);
  if (revise.length) {
    lines.push('### 需单轮微调 (revise)');
    revise.forEach(u => lines.push(`- **${u.id}**：${u.review_note || '（未填具体意见）'}`));
  }
  if (fallback.length) {
    lines.push('### 需换法救场 (fallback)');
    fallback.forEach(u => lines.push(`- **${u.id}** [${u.fallback_route || 'scribble'}]：${u.review_note || '（未填说明）'}`));
  }
  if (dirty.length) {
    lines.push(`### 上游改版触发标脏 (dirty)：${dirty.map(u => u.id).join(', ')}`);
  }
  return lines.join('\n');
}

export async function runLint(mode) {
  const r = await fetch('/api/lint', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, mode }),
  });
  if (!r.ok) return showResponseError(r, '门禁未完成');
  const data = await r.json();
  toast(`门禁完成 (${mode})：${data.status} · P0=${data.p0} P1=${data.p1}`);
  await load();
}
