import { load, showResponseError, uploadMedia } from '../api.js';
import { views } from '../bindings.js';
import { syncSafeButtons } from '../modals.js';
import {
  activeReplica,
  byId,
  copyText,
  esc,
  fileUrl,
  findReplicaShot,
  formatBytes,
  safeLabelText,
  safeMarginStyle,
  session,
  toast,
  videoStatusMeta,
  workAct,
  workLabel,
} from '../store.js';
import { renderCompactReplicaCompare } from './adaptation.js';
import { deleteButton } from './assets.js';

function resolveVideoActs(clips) {
  const acts = new Set(Object.keys(session.projectData?.manifest?.acts || {}).map(a => workAct(a)));
  for (const c of clips) {
    if (c.group) acts.add(workAct(c.group));
  }
  const sorted = [...acts].filter(Boolean).sort();
  if (!sorted.length) sorted.push('01');
  if (!session.videoAct || !sorted.includes(session.videoAct)) {
    const firstWithClips = clips.find(c => c.group);
    session.videoAct = firstWithClips ? workAct(firstWithClips.group) : sorted[0];
  }
  return sorted;
}

function renderVideos() {
  const v = session.projectData.videos || { finals: [], clips: [], qa_sheets: [] };
  const finals = v.finals || [];
  const clips = v.clips || [];
  const qa = v.qa_sheets || [];
  const scripts = session.projectData.video_scripts || [];
  const vlint = session.projectData.manifest?.last_video_lint || null;
  const acts = resolveVideoActs(clips);
  const currentAct = session.videoAct || '01';
  const actClips = clips.filter(c => !c.group || workAct(c.group) === currentAct);
  const allItems = [...finals, ...clips];
  const approvedCnt = allItems.filter(x => x.review?.status === 'approved').length;
  const reviseCnt = allItems.filter(x => ['revise', 'audio_only'].includes(x.review?.status)).length;
  const reshootCnt = allItems.filter(x => ['reshoot', 'fallback_still'].includes(x.review?.status)).length;
  const greenSilentCount = actClips.filter(c => {
    if (c.review?.status === 'approved') return false;
    const qaRec = c.qa || {};
    const qaOk = String(qaRec.status || '').toUpperCase() === 'PASS' || String(qaRec.verdict || '').toLowerCase() === 'pass' || qaRec.passed === true;
    const dlg = String(c.dialogue || '').trim();
    const hasDlg = Boolean(dlg && !['无', '—', '-', '无对白', 'none', 'None'].includes(dlg));
    return qaOk && !hasDlg;
  }).length;

  const lintPill = vlint
    ? `<span class="pill ${vlint.status === 'PASS' ? 'ok' : 'err'}">视频提示词门禁：${esc(vlint.status)} (P0=${vlint.p0} / P1=${vlint.p1})</span>`
    : (scripts.length ? '<span class="pill">视频提示词门禁：未运行</span>' : '');

  document.querySelector('#videosToolbar').innerHTML = [
    `<label style="display:inline-flex;align-items:center;gap:6px">当前合成幕 <select id="videoActSelect" data-change-action="selectVideoAct">${acts.map(a => `<option value="${esc(a)}" ${a === currentAct ? 'selected' : ''}>第 ${esc(a)} 幕 (E${esc(a)})</option>`).join('')}</select></label>`,
    `<span class="pill ok">通过 ${approvedCnt}</span>`,
    reviseCnt ? `<span class="pill warn">微调/调音 ${reviseCnt}</span>` : '',
    reshootCnt ? `<span class="pill err">重拍/退帧 ${reshootCnt}</span>` : '',
    lintPill,
    `<button type="button" class="safe-toggle-btn" data-action="toggleSafeZone">安全区线框</button>`,
    scripts.length ? `<button id="runVideoLintBtn" data-action="runVideoLint">检查视频提示词门禁 (${esc(scripts[0])})</button>` : '',
    greenSilentCount ? `<button id="batchApproveVideosBtn" class="btn-ok" data-action="batchApproveGreenVideos">批量确认无对白绿灯镜 (${greenSilentCount})</button>` : '',
    clips.length ? `<button id="assembleBtn" class="btn-ok" data-action="assembleEpisode">合成第 ${esc(currentAct)} 幕双交付成片</button>` : '',
    allItems.length ? `<button id="copyVideoSummary" class="btn-accent" data-action="copyVideoSummary">复制视频审片/返工单给 Agent</button>` : '',
  ].filter(Boolean).join('');

  const delivery = session.projectData.manifest?.deliveries?.[currentAct];
  const handoff = session.projectData.manifest?.episode_handoffs?.[currentAct];
  const deliveryCard = delivery ? `
    <div class="card delivery-receipt-box" style="margin-bottom:14px">
      <h3><span>闸 4 交付回执 · 第 ${esc(currentAct)} 幕</span><span class="pill ${delivery.status === 'delivered' ? 'ok' : 'warn'}">${delivery.status === 'delivered' ? '已封版交付 (r' + esc(delivery.revision || 1) + ')' : esc(delivery.status || '待交付')}</span></h3>
      <div class="muted">直出成片：<strong>${esc(delivery.master_mp4 || '—')}</strong> · 字幕：${esc(delivery.srt_file || '—')}</div>
      <div class="muted" style="margin-top:4px">剪映草稿：${delivery.jianying_draft?.exported
        ? `<span class="pill ok">已导出</span> ${esc(delivery.jianying_draft.draft_name || delivery.jianying_draft.draft_path || '')}`
        : `<span class="pill err">未导出</span> ${esc(delivery.jianying_draft?.reason || '见补救���引')}`}</div>
      ${handoff ? `<div class="muted" style="margin-top:4px">跨集交接归档：<span class="pill ok">已沉淀</span> ${esc(handoff.handoff_file || '')}${handoff.tail_frame ? ` · 末帧 ${esc(handoff.tail_frame)}` : ''}</div>` : ''}
    </div>` : '';

  const jyMusic = session.projectData.manifest?.project?.jianying_music;
  const musicCard = jyMusic ? `
    <div class="card" style="margin-bottom:14px">
      <h3><span>剪映会员免费配乐指引</span><span class="pill ok">零付费音乐</span></h3>
      <div class="muted">搜索关键词：<strong>${esc((jyMusic.search_keywords_cn || []).join(' / '))}</strong> · ${esc(jyMusic.mood_cn || '')}</div>
      <div class="muted" style="margin-top:4px">${esc(jyMusic.spotting_rule_cn || '')}</div>
    </div>` : '';

  if (vlint && (vlint.findings || []).length) {
    document.querySelector('#videosLintBox').innerHTML = deliveryCard + musicCard + `
      <div class="card" style="margin-bottom:14px">
        <h3><span>视频提示词门禁报告 · ${esc(vlint.file || '')} (${esc(vlint.model || '')})</span><span class="pill ${vlint.status === 'PASS' ? 'ok' : 'err'}">${esc(vlint.status)}</span></h3>
        <div class="muted" style="max-height:180px;overflow:auto">
          ${(vlint.findings || []).map(f => `<div><span class="pill ${f.level === 'P0' ? 'err' : 'warn'}">${esc(f.level)}</span> <strong>${esc(f.unit_id || 'GLOBAL')}</strong> [${esc(f.rule_id)}] ${esc(f.message)}</div>`).join('')}
        </div>
      </div>`;
  } else {
    document.querySelector('#videosLintBox').innerHTML = deliveryCard + musicCard;
  }

  const safeStyle = safeMarginStyle();
  const safeLbl = esc(safeLabelText());
  const rep = activeReplica();
  const repMonitor = rep && rep.source_file
    ? `<details class="card" style="margin-bottom:14px"><summary style="cursor:pointer;font-weight:600">原片对照 · ${esc(rep.source_file.split('/').pop())}（${rep.profile === 'reskin' ? '换设定复刻' : '高保真'} · ${rep.shot_map?.length || 0} 镜）</summary><div style="margin-top:10px"><video controls playsinline preload="metadata" style="width:100%;max-height:300px;background:#000;border-radius:8px" src="${esc(fileUrl(rep.source_file))}"></video></div></details>`
    : '';

  if (finals.length) {
    document.querySelector('#videosFinalBox').innerHTML = repMonitor + finals.map(f => {
      const st = f.review?.status || 'pending';
      const [stLabel, stCls] = videoStatusMeta(st);
      const cid = f.clip_id || f.name;
      return `
      <div class="video-theater" data-media-version="${esc(f.media_version)}" data-video-card="1" data-clip-id="${esc(cid)}">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
          <h3 style="margin:0;color:var(--text)">完整成片 · ${esc(f.filename)}</h3>
          <div class="pills">
            <span class="pill ${stCls}">${stLabel}</span>
            ${f.size_bytes ? `<span class="pill">${formatBytes(f.size_bytes)}</span>` : ''}
          </div>
        </div>
        <div class="video-stage">
          <video controls playsinline preload="metadata" src="${fileUrl(f.file)}"></video>
          <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${safeStyle}"><span class="safe-label">${safeLbl}</span></div></div>
        </div>
        <div style="margin-top:10px;display:flex;flex-direction:column;gap:8px">
          <textarea class="vnote-input" placeholder="记录成片验收意见（如：00:25 字幕偏晚 0.2s、01:05 车铃切点很棒）…">${esc(f.review?.note || '')}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:8px">
            <a class="btn-link-secondary" href="${esc(fileUrl(f.file))}" download="${esc(f.filename)}">下载视频</a>
            <button class="btn-ok" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="approved">确认成片定稿</button> ${deleteButton(f.file)}
            <button class="btn-warn" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="revise">需后期微调</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="reshoot">需返工重剪</button>
          </div>
        </div>
      </div>`;
    }).join('');
  } else {
    document.querySelector('#videosFinalBox').innerHTML = repMonitor + (clips.length
      ? '<div class="card" style="margin-bottom:14px"><div class="muted">已生成下方单镜视频，合成整片后完整放映厅会自动出现在这里。</div></div>'
      : '<div class="card" style="margin-bottom:14px"><h3>视频成片放映厅</h3><div class="muted">本幕画面定稿并通过检查后，就可以制作视频。在这里看整片、听每一镜，并记下修改意见。</div></div>');
  }

  if (clips.length) {
    const groups = new Map();
    clips.forEach(c => {
      const g = c.group || '单镜片段';
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(c);
    });
    document.querySelector('#videosClipsBox').innerHTML = Array.from(groups.entries()).map(([gName, items]) => `
      <h3 style="margin:0 0 10px;color:var(--text)">${esc(gName)} · 独立单镜审片（${items.length} 镜）</h3>
      <div class="video-grid">${items.map(c => {
        const st = c.review?.status || 'pending';
        const [stLabel, stCls] = videoStatusMeta(st);
        const cid = c.clip_id || c.name;
        const refShot = findReplicaShot({ clipName: c.name, shotId: c.name });
        const mediaHtml = `<video controls playsinline preload="metadata" ${c.poster_file ? `poster="${esc(fileUrl(c.poster_file))}"` : ''} src="${fileUrl(c.file)}"></video>`;
        const qaRec = c.qa || null;
        const qaStatus = String(qaRec?.status || qaRec?.verdict || '').toUpperCase();
        const tsVal = c.review?.trim_start != null ? String(c.review.trim_start) : '';
        const teVal = c.review?.trim_end != null ? String(c.review.trim_end) : '';
        return `
        <article class="card video-card" data-media-version="${esc(c.media_version)}" data-video-card="1" data-clip-id="${esc(cid)}">
          <h3>
            <span>${esc(c.name)}</span>
            <span class="pills">
              <span class="pill ${stCls}">${stLabel}</span>
              ${qaStatus ? `<span class="pill ${qaStatus === 'PASS' ? 'ok' : 'err'}">QA ${esc(qaStatus)}</span>` : ''}
              ${c.duration_sec ? `<span class="pill">${esc(c.duration_sec)}s</span>` : ''}
              <span class="pill">${formatBytes(c.size_bytes)}</span>
            </span>
          </h3>
          <div class="video-stage">
            ${mediaHtml}
            <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${safeStyle}"><span class="safe-label">${safeLbl}</span></div></div>
          </div>
          ${refShot ? renderCompactReplicaCompare(refShot, '原片镜对照') : ''}
          ${c.dialogue && c.dialogue !== '无' ? `<div style="font-size:12.5px;color:var(--text)">${esc(c.dialogue)}</div>` : ''}
          ${c.camera_move ? `<div class="muted">运镜 · ${esc(workLabel(c.camera_move))}</div>` : ''}
          <div class="vtrim-row">
            <label>保留起(s)<input type="number" step="0.1" min="0" class="vtrim-start" placeholder="0.0" value="${esc(tsVal)}"></label>
            <label>保留止(s)<input type="number" step="0.1" min="0" class="vtrim-end" placeholder="自动" value="${esc(teVal)}"></label>
          </div>
          <textarea class="vnote-input" style="min-height:46px" placeholder="写下具体秒位问题（如：裁掉前 0.8s / 仅后期补画外音 / 回退重修首帧手部）…">${esc(c.review?.note || '')}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:6px">
            <button class="btn-ok" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="approved">通过</button>
            <button class="btn-warn" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="revise">裁切微调</button>
            <button class="btn-warn" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="audio_only">仅换声/补独白</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="reshoot">重绘/单镜重拍</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="fallback_still">回退精修首帧</button>
            <button type="button" class="quiet" data-clip-id="${esc(cid)}" data-action="syncClipFeedback">同步意见给专家</button>
            ${deleteButton(c.file)}
          </div>
        </article>`;
      }).join('')}</div>
    `).join('');
  } else {
    document.querySelector('#videosClipsBox').innerHTML = '';
  }

  document.querySelector('#videosQaBox').innerHTML = qa.length
    ? `<div class="card">
         <h3><span>接缝 / 字幕 / 逐秒抽帧审片拼图（${qa.length} 张）</span><span class="muted">点击大图核查</span></h3>
         <div class="mood-strip">${qa.map(q => `
           <div class="mood-item" style="min-width:200px;max-width:260px">
             <img src="${fileUrl(q.file)}" alt="${esc(q.name)}" style="height:110px" data-zoom-src="${esc(fileUrl(q.file))}" data-zoom-caption="视频审片拼图 · ${esc(q.name)}" data-action="openZoomEl">
             <div class="muted">${esc(q.name)}</div>
           </div>
         `).join('')}</div>
       </div>`
    : '';
  syncSafeButtons();
}

export function selectVideoAct(act) {
  session.videoAct = workAct(act);
  renderVideos();
}

export async function submitVideoReview(btn, status) {
  const clipId = btn?.dataset?.clipId || '';
  const card = btn?.closest('[data-video-card]');
  const mediaVersion = card?.dataset.mediaVersion;
  if (status === 'approved' && !card?.querySelector('video')) return toast('请先打开可播放的视频');
  const note = card?.querySelector('.vnote-input')?.value || '';
  const rawTs = card?.querySelector('.vtrim-start')?.value ?? '';
  const rawTe = card?.querySelector('.vtrim-end')?.value ?? '';
  const trim_start = rawTs !== '' ? Number(rawTs) : null;
  const trim_end = rawTe !== '' ? Number(rawTe) : null;
  const r = await fetch('/api/video-review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, clip_id: clipId, media_version: mediaVersion, status, note, trim_start, trim_end }),
  });
  if (!r.ok) return showResponseError(r, '保存视频审片失败');
  const result = await r.json();
  if (result.changed) { await load(); toast(result.message); return; }
  toast(`${clipId} 已标记为 ${videoStatusMeta(status)[0]}`);
  await load();
}

export function syncClipFeedbackUi(btn) {
  const clipId = btn?.dataset?.clipId || '';
  const card = btn?.closest('[data-video-card]');
  const note = (card?.querySelector('.vnote-input')?.value || '').trim();
  const rawTs = card?.querySelector('.vtrim-start')?.value ?? '';
  const rawTe = card?.querySelector('.vtrim-end')?.value ?? '';
  const clips = [...(session.projectData?.videos?.clips || []), ...(session.projectData?.videos?.finals || [])];
  const item = clips.find(c => (c.clip_id || c.name) === clipId);
  const st = item?.review?.status || 'revise';
  const targetRole = st === 'fallback_still' ? '专家 1（视觉分镜导演）' : '专家 2（动态导演）';
  const trimTxt = (rawTs !== '' || rawTe !== '') ? `；保留裁剪区间：${rawTs || '0'}s–${rawTe || '尾'}s` : '';
  const msg = `请${targetRole}处理《${session.projectData?.manifest?.project?.title || session.currentSlug}》片段 ${clipId}（处置态：${videoStatusMeta(st)[0]}${trimTxt}）：\n${note || '请按暗房审片状态跟进修订。'}`;
  copyText(msg, `已复制 ${clipId} 救片指令给${targetRole}`);
}

export async function batchApproveGreenVideosUi() {
  const act = session.videoAct || '01';
  const r = await fetch('/api/video-review/batch-approve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, act }),
  });
  if (!r.ok) return showResponseError(r, '批量确认视频失败');
  const data = await r.json();
  toast(data.count ? `已批量确认 ${data.count} 条无对白绿灯镜（跳过 ${data.skipped_dialogue_ids?.length || 0} 条有对白镜留待人工听审）` : '当前幕没有符合条件的无对白绿灯镜');
  await load();
}

export async function runVideoLint() {
  const r = await fetch('/api/lint-video', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug }),
  });
  if (!r.ok) return showResponseError(r, '视频门禁运行失败');
  const data = await r.json();
  toast(`视频门禁完成 (${data.model})：${data.status} · P0=${data.p0} P1=${data.p1}`);
  await load();
}

export function buildVideoAgentSummary() {
  if (!session.projectData?.manifest) return '当前尚未选择剧目。';
  const m = session.projectData.manifest;
  const v = session.projectData.videos || { finals: [], clips: [] };
  const all = [...(v.finals || []), ...(v.clips || [])];
  const approved = all.filter(x => x.review?.status === 'approved');
  const revise = all.filter(x => x.review?.status === 'revise');
  const audioOnly = all.filter(x => x.review?.status === 'audio_only');
  const reshoot = all.filter(x => x.review?.status === 'reshoot');
  const fallbackStill = all.filter(x => x.review?.status === 'fallback_still');
  const lines = [`## 视频审片与三级救片单 · ${m.project.title} (${m.project.slug})`];
  lines.push(`- 已通过 (${approved.length})：${approved.map(x => x.clip_id || x.name).join(', ') || '无'}`);
  if (revise.length) {
    lines.push('### 裁切微调 (revise → 后期/合成自动截取)');
    revise.forEach(x => {
      const tr = (x.review?.trim_start != null || x.review?.trim_end != null) ? ` [保留 ${x.review?.trim_start ?? 0}s–${x.review?.trim_end ?? '尾'}s]` : '';
      lines.push(`- **${x.clip_id || x.name}**${tr}：${x.review?.note || '（未填具体秒位意见）'}`);
    });
  }
  if (audioOnly.length) {
    lines.push('### 仅换声音/后期补独白 (audio_only → 不重拍画面)');
    audioOnly.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填配音/独白意见）'}`));
  }
  if (reshoot.length) {
    lines.push('### 局部重绘或单镜重拍 (reshoot → 专家 2)');
    reshoot.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填重拍原因）'}`));
  }
  if (fallbackStill.length) {
    lines.push('### 回退精修首帧 (fallback_still → 专家 1)');
    fallbackStill.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填首帧修改意见）'}`));
  }
  if (!revise.length && !audioOnly.length && !reshoot.length && !fallbackStill.length) {
    lines.push('- 当前无待返工片段，成片与单镜均已确认或待审。');
  }
  return lines.join('\n');
}

export function copyVideoSummary() {
  copyText(buildVideoAgentSummary(), '已复制视频审片/救片单，可直接粘贴给 Agent');
}

function jianyingRemedyText(jy) {
  const reason = jy?.reason || 'unknown';
  if (reason === 'uv_not_found') return '未检测到 uv 命令。请安装 uv，或直接在剪映新建草稿后手动导入已生成的 MP4 与 SRT 字幕文件。';
  if (reason === 'jianying_draft_root_missing') return `未找到剪映草稿目录（期望：${jy?.expected_root || '默认目录'}）。请在剪映设置中确认草稿路径，或手动导入已生成的 MP4 与 SRT。`;
  if (reason === 'template_failed') return `草稿脚本执行失败：${jy?.error || '未知错误'}。直出 MP4 与 SRT 已保存成功，可直接导入剪映精修。`;
  return '直出成片与字幕已生成，可在剪映中手动导入 MP4 与 SRT 继续精修。';
}

export async function assembleEpisodeUi() {
  const project = session.currentSlug;
  if (!project) return;
  const act = byId('videoActSelect')?.value || session.videoAct || '01';
  session.videoAct = workAct(act);
  toast(`正在合成第 ${session.videoAct} 幕双交付成片（MP4 + 剪映配乐卡 + 草稿）…`, true);
  const r = await fetch('/api/post/assemble', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project, act: session.videoAct, export_jianying: true }),
  });
  if (!r.ok) return showResponseError(r, '成片合成失败');
  const data = await r.json();
  const jy = data.jianying_draft || {};
  const jyOk = Boolean(jy.exported);
  const dlg = byId('assemblyResultDialog');
  if (dlg) {
    byId('assemblyResultTitle').textContent = jyOk
      ? `第 ${session.videoAct} 幕双交付完成`
      : `第 ${session.videoAct} 幕：直出成片已生成，但剪映草稿导出失败`;
    byId('assemblyResultBody').innerHTML = `
      <div class="card">
        <strong>1. 直出预览成片</strong> <span class="pill ok">成功</span>
        <div class="muted" style="margin-top:4px">MP4：<code>${esc(data.master_mp4 || '')}</code></div>
        <div class="muted">字幕：<code>${esc(data.srt_file || '')}</code> · 配乐卡：<code>${esc(data.music_spotting_sheet || '')}</code></div>
      </div>
      <div class="card" style="border-color:${jyOk ? 'rgba(52,211,153,.45)' : 'rgba(248,113,113,.6)'}">
        <strong>2. 剪映可编辑草稿</strong> <span class="pill ${jyOk ? 'ok' : 'err'}">${jyOk ? '导出成功' : '导出失败'}</span>
        ${jyOk
          ? `<div class="muted" style="margin-top:4px">草稿名：<strong>${esc(jy.draft_name || '')}</strong><br>路径：<code>${esc(jy.draft_path || '')}</code></div>`
          : `<div style="margin-top:4px;color:#fca5a5">原因：${esc(jy.reason || '未知')}</div><div class="muted" style="margin-top:4px">手动补救指引：${esc(jianyingRemedyText(jy))}</div>`}
      </div>
      ${data.episode_handoff ? `<div class="card">
        <strong>3. 跨集交接自动归档（G6-07）</strong> <span class="pill ok">已沉淀</span>
        <div class="muted" style="margin-top:4px">归档文件：<code>${esc(data.episode_handoff.handoff_file || '')}</code>${data.episode_handoff.tail_frame ? `<br>末镜裁定尾帧：<code>${esc(data.episode_handoff.tail_frame)}</code>` : ''}</div>
      </div>` : ''}`;
    dlg.showModal();
  }
  toast(jyOk ? `第 ${session.videoAct} 幕双交付完成：${data.master_mp4}` : '直出成片已生成，但剪映草稿导出失败（请看弹窗补救指引）');
  await load();
}

export function renderScreeningRoom() {
  const groups = new Set((session.projectData.videos?.clips || []).map(c => c.group).filter(Boolean));
  for (const act of Object.keys(session.projectData.manifest.acts || {})) groups.add('E' + act);
  const picker = document.getElementById('videoGroup');
  const selected = picker.value;
  picker.innerHTML = '<option value="">整片</option>' + [...groups].sort().map(g => `<option value="${esc(g)}">单镜 · ${esc(g)}</option>`).join('') + '<option value=":new">自定义单镜分组</option>';
  picker.value = groups.has(selected) || selected === ':new' ? selected : '';
  document.getElementById('groupNameLabel').hidden = picker.value !== ':new';
  renderVideos();
}

export function openVideo(clip) {
  if (!clip) return;
  views.activateTab('videos');
  const cid = clip.clip_id || clip.name;
  const card = [...document.querySelectorAll('[data-video-card]')].find(el => el.dataset.clipId === cid);
  if (card) { card.setAttribute('tabindex','-1'); card.focus({preventScroll:true}); card.scrollIntoView({block:'center'}); }
}

export function bindVideosControls() {
  document.getElementById('videoGroup').onchange = event => {
    const label = document.getElementById('groupNameLabel');
    label.hidden = event.target.value !== ':new';
    if (!label.hidden) document.getElementById('groupName').focus();
  };
  document.getElementById('videoUpload').onchange = e => {
    const selected = document.getElementById('videoGroup').value;
    const group = selected === ':new' ? document.getElementById('groupName').value.trim() : selected;
    if (selected === ':new' && !group) toast('请先填写单镜分组名称');
    else uploadMedia('video', e.target.files[0], {group});
    e.target.value = '';
  };
}
