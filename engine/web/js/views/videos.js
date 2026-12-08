import { load, showResponseError, uploadMedia } from '../api.js';
import { views } from '../bindings.js';
import { syncSafeButtons } from '../modals.js';
import {
  activeReplica,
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
  workLabel,
} from '../store.js';
import { renderCompactReplicaCompare } from './adaptation.js';
import { deleteButton } from './assets.js';

function renderVideos() {
  const v = session.projectData.videos || { finals: [], clips: [], qa_sheets: [] };
  const finals = v.finals || [];
  const clips = v.clips || [];
  const qa = v.qa_sheets || [];
  const scripts = session.projectData.video_scripts || [];
  const vlint = session.projectData.manifest?.last_video_lint || null;
  const allItems = [...finals, ...clips];
  const approvedCnt = allItems.filter(x => x.review?.status === 'approved').length;
  const reviseCnt = allItems.filter(x => x.review?.status === 'revise').length;
  const reshootCnt = allItems.filter(x => x.review?.status === 'reshoot').length;

  const lintPill = vlint
    ? `<span class="pill ${vlint.status === 'PASS' ? 'ok' : 'err'}">视频提示词门禁：${esc(vlint.status)} (P0=${vlint.p0} / P1=${vlint.p1})</span>`
    : (scripts.length ? '<span class="pill">视频提示词门禁：未运行</span>' : '');

  document.querySelector('#videosToolbar').innerHTML = [
    `<span class="pill ok">通过 ${approvedCnt}</span>`,
    reviseCnt ? `<span class="pill warn">微调 ${reviseCnt}</span>` : '',
    reshootCnt ? `<span class="pill err">重拍 ${reshootCnt}</span>` : '',
    lintPill,
    `<button type="button" class="safe-toggle-btn" data-action="toggleSafeZone">安全区线框</button>`,
    scripts.length ? `<button id="runVideoLintBtn" data-action="runVideoLint">检查视频提示词门禁 (${esc(scripts[0])})</button>` : '',
    clips.length ? `<button id="assembleBtn" class="btn-ok" data-action="assembleEpisode">一键合成双交付成片</button>` : '',
    allItems.length ? `<button id="copyVideoSummary" class="btn-accent" data-action="copyVideoSummary">复制视频审片/返工单给 Agent</button>` : '',
  ].filter(Boolean).join('');

  const jyMusic = session.projectData.manifest?.project?.jianying_music;
  const musicCard = jyMusic ? `
    <div class="card" style="margin-bottom:14px">
      <h3><span>剪映会员免费配乐指引</span><span class="pill ok">零付费音乐</span></h3>
      <div class="muted">搜索关键词：<strong>${esc((jyMusic.search_keywords_cn || []).join(' / '))}</strong> · ${esc(jyMusic.mood_cn || '')}</div>
      <div class="muted" style="margin-top:4px">${esc(jyMusic.spotting_rule_cn || '')}</div>
    </div>` : '';

  if (vlint && (vlint.findings || []).length) {
    document.querySelector('#videosLintBox').innerHTML = musicCard + `
      <div class="card" style="margin-bottom:14px">
        <h3><span>视频提示词门禁报告 · ${esc(vlint.file || '')} (${esc(vlint.model || '')})</span><span class="pill ${vlint.status === 'PASS' ? 'ok' : 'err'}">${esc(vlint.status)}</span></h3>
        <div class="muted" style="max-height:180px;overflow:auto">
          ${(vlint.findings || []).map(f => `<div><span class="pill ${f.level === 'P0' ? 'err' : 'warn'}">${esc(f.level)}</span> <strong>${esc(f.unit_id || 'GLOBAL')}</strong> [${esc(f.rule_id)}] ${esc(f.message)}</div>`).join('')}
        </div>
      </div>`;
  } else {
    document.querySelector('#videosLintBox').innerHTML = musicCard;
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
        return `
        <article class="card video-card" data-media-version="${esc(c.media_version)}" data-video-card="1" data-clip-id="${esc(cid)}">
          <h3>
            <span>${esc(c.name)}</span>
            <span class="pills">
              <span class="pill ${stCls}">${stLabel}</span>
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
          <textarea class="vnote-input" style="min-height:46px" placeholder="写下本镜具体秒位问题（如：00:02.1 咬字略轻 / 手部轻微穿模）…">${esc(c.review?.note || '')}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:6px">
            <button class="btn-ok" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="approved">通过</button>
            <button class="btn-warn" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="revise">裁剪/调音</button>
            <button class="btn-err" data-clip-id="${esc(cid)}" data-action="reviewVideo" data-verdict="reshoot">需重拍</button> ${deleteButton(c.file)}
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

export async function submitVideoReview(btn, status) {
  const clipId = btn?.dataset?.clipId || '';
  const card = btn?.closest('[data-video-card]');
  const mediaVersion = card?.dataset.mediaVersion;
  if (status === 'approved' && !card?.querySelector('video')) return toast('请先打开可播放的视频');
  const note = card?.querySelector('.vnote-input')?.value || '';
  const r = await fetch('/api/video-review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project: session.currentSlug, clip_id: clipId, media_version: mediaVersion, status, note }),
  });
  if (!r.ok) return showResponseError(r, '保存视频审片失败');
  const result = await r.json();
  if (result.changed) {await load(); toast(result.message); return;}
  toast(`${clipId} 已标记为 ${videoStatusMeta(status)[0]}`);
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
  const reshoot = all.filter(x => x.review?.status === 'reshoot');
  const lines = [`## 视频审片与返工单 · ${m.project.title} (${m.project.slug})`];
  lines.push(`- 已通过 (${approved.length})：${approved.map(x => x.clip_id || x.name).join(', ') || '无'}`);
  if (revise.length) {
    lines.push('### 需后期裁剪/调音微调 (revise)');
    revise.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填具体秒位意见）'}`));
  }
  if (reshoot.length) {
    lines.push('### 需单镜重拍 (reshoot)');
    reshoot.forEach(x => lines.push(`- **${x.clip_id || x.name}**：${x.review?.note || '（未填重拍原因）'}`));
  }
  if (!revise.length && !reshoot.length) {
    lines.push('- 当前无待返工片段，成片与单镜均已确认或待审。');
  }
  return lines.join('\n');
}

export function copyVideoSummary() {
  copyText(buildVideoAgentSummary(), '已复制视频审片/返工单，可直接粘贴给 Agent');
}

export async function assembleEpisodeUi() {
  const project = session.currentSlug;
  if (!project) return;
  const act = session.selectedAct || '01';
  toast('正在合成双交付成片（MP4 + 剪映配乐卡 + 草稿）…', true);
  const r = await fetch('/api/post/assemble', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project, act, export_jianying: true }),
  });
  if (!r.ok) return showResponseError(r, '成片合成失败');
  const data = await r.json();
  toast(`合成完成：${data.master_mp4}`);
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
