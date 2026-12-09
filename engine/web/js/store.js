export const session = {
  projectData: null,
  currentSlug: null,
  view: 'script',
  creationMode: 'director',
  loadSerial: 0,
  foregroundLoads: 0,
  polling: false,
  pointerBusy: false,
  dropping: false,
  dialogAction: 'create',
  dialogSlug: null,
  projectSaving: false,
  selectedAct: null,
  videoAct: null,
  activeShots: [],
  cursor: 0,
  timer: null,
  paused: false,
  speed: 1.0,
  scriptEditMode: false,
  scriptEditDraft: null,
  showGeneratedScript: false,
  inspectedUnit: null,
  inspectorVersion: null,
  directorUnit: null,
  directorVersion: null,
  returnFocus: null,
  assetToDelete: null,
  cmpUnitId: null,
  cmpSplit: 50,
  cmpDragging: false,
  frUnits: [],
  frIdx: 0,
  frSelectedVer: null,
  lastManualToastAt: -Infinity,
  scriptSubView: null,
  selectedRefFile: '',
  lastScriptPage: '',
  outlineDraftDirty: false,
  referenceRenderPending: false,
  routeSaving: false,
  breakdownEditMode: false,
  breakdownMdMode: false,
  bdFactFormOpen: false,
  bdFactDirty: false,
  bdSectionOpen: { t1: true, t2: false, t3: false, t4: false },
  preservedCustomNotice: null,
  refDrawerOpen: false,
  workshopCandidateTab: 'preview',
  workshopVersionDiff: null,
  replicaDraft: null,
  directorReplicaCompare: true,
  directorReplicaRefId: '',
  scUnitId: null,
  scColor: '#ff3b30',
  scBgImg: null,
  scOps: [],
  scDrawing: null,
  makingTools: false,
  displayedScript: null,
  readerRequest: 0,
  selectedQuote: '',
};

export const byId = id => document.getElementById(id);

export const viewNames = {script:'剧本', assets:'角色与定调', create:'分镜', videos:'视频与成片', ledger:'项目体检'};

export function projectAssetUrl(slug, file, revision) {
  const url = '/p/' + encodeURIComponent(slug) + '/files/' + file.split('/').map(encodeURIComponent).join('/');
  return revision ? url + '?v=' + encodeURIComponent(revision) : url;
}

export function approvedStill(unit) {
  if (!unit || unit.review_status !== 'approved' || unit.dirty) return false;
  const record = unit.versions?.find(v=>v.version === unit.approved_version);
  return Boolean(record?.file && (!session.projectData.available_version_files || session.projectData.available_version_files.includes(record.file)));
}

export function readableScript() {
  const ws = session.projectData?.script_workshop;
  return ws?.pending_draft?.content || session.projectData?.script_pack?.has_body || ws?.saved_draft?.content;
}

const workLabels = {
  locked: '固定机位', 'dolly-in': '推镜', 'dolly-out': '拉镜', pan: '摇镜', track: '横移',
  follow: '跟拍', crane: '升降', arc: '环绕', handheld: '手持', 'rack-focus': '移焦',
  establishing: '建立环境', dialogue: '对白', reaction: '反应', insert: '插入', atmosphere: '氛围',
  none: '无', 'j-cut': '声音先入', 'l-cut': '声音延续', start: '首帧', mid: '中间帧', end: '尾帧',
  hero: '全片定调图', entity: '角色与场景底图', shot: '分镜', approved: '已定稿', pending: '待审',
  revise: '待微调', fallback: '待换法', reshoot: '待重拍', actors: '角色', spaces: '场景', props: '道具',
};

export const workLabel = value => workLabels[value] || value || '—';

export function workAct(value) {
  const raw = String(value ?? '').trim();
  const match = /^(?:act|ep|e)?0*(\d+)$/i.exec(raw);
  return match ? match[1].padStart(2, '0') : raw;
}

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[c]));

export const fileUrl = p => {
  if (session.currentSlug) return projectAssetUrl(session.currentSlug, p, session.projectData?.revision);
  const encoded = p.split('/').map(encodeURIComponent).join('/');
  return '/files/' + encoded;
};

export function isTypingTarget(el) {
  if (!el) return false;
  const tag = (el.tagName || '').toUpperCase();
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
}

export function formatBytes(n) {
  const v = Number(n || 0);
  if (!v) return '';
  if (v < 1024 * 1024) return (v / 1024).toFixed(0) + ' KB';
  return (v / (1024 * 1024)).toFixed(1) + ' MB';
}

export function toast(msg, background = false) {
  if (background && performance.now() - session.lastManualToastAt < 4000) return;
  if (!background) session.lastManualToastAt = performance.now();
  const el = document.querySelector('#toast');
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(el._t);
  el._t = setTimeout(() => el.style.display = 'none', background ? 2400 : 4000);
}

export function safeMarginStyle() {
  const m = session.projectData?.platform?.safe_zone_margins_pct || { top: 13, right: 16, bottom: 28, left: 5 };
  return `top:${m.top}%;right:${m.right}%;bottom:${m.bottom}%;left:${m.left}%;`;
}

export function safeLabelText() {
  const m = session.projectData?.platform?.safe_zone_margins_pct || { top: 13, right: 16, bottom: 28, left: 5 };
  return `安全区 T${m.top}% R${m.right}% B${m.bottom}% L${m.left}%`;
}

export function latestFile(u) {
  return chooseVersion(u)?.file || null;
}

export async function copyText(text, label = '已复制') {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    toast(label);
  } catch (err) {
    toast('复制失败，请手动选中复制');
  }
}

export function statusPillClass(st) {
  if (st === 'approved' || st === 'PASS') return 'ok';
  if (st === 'revise' || st === 'fallback' || st === 'WARN') return 'warn';
  if (st === 'FAIL' || st === 'reshoot') return 'bad';
  return '';
}

export function reviewTitle(unit) {
  return unit.title && unit.title !== unit.id ? unit.id + ' · ' + unit.title : unit.id;
}

export const refAnalysisCache = new Map();

export const refAnalysisBusy = new Set();

export function analysisCacheKey(slug, file) {
  return JSON.stringify([slug || '', file || '']);
}

export function getCachedAnalysis(file) {
  return refAnalysisCache.get(analysisCacheKey(session.currentSlug, file)) || null;
}

export function activeReplica() {
  const rep = session.projectData?.reference_replica;
  return rep && rep.enabled ? rep : null;
}

export function findReplicaShot({ shotId = '', unitId = '', clipName = '', shotOrder = null } = {}) {
  const rep = activeReplica();
  if (!rep || !Array.isArray(rep.shot_map) || !rep.shot_map.length) return null;
  const list = rep.shot_map;
  const normSid = String(shotId || '').trim().toUpperCase();
  const normUid = String(unitId || '').trim().toUpperCase();
  const normClip = String(clipName || '').trim().toUpperCase();
  if (normSid) {
    const exact = list.find(s => String(s.target_shot_id || '').toUpperCase() === normSid || String(s.ref_shot_id || '').toUpperCase() === normSid);
    if (exact) return exact;
    const suffix = normSid.split('-').pop();
    const bySuffix = list.find(s => String(s.ref_shot_id || '').toUpperCase() === suffix);
    if (bySuffix) return bySuffix;
  }
  if (normClip) {
    const byClip = list.find(s => String(s.ref_shot_id || '').toUpperCase() === normClip || String(s.target_shot_id || '').toUpperCase() === normClip);
    if (byClip) return byClip;
  }
  if (normUid) {
    const m = normUid.match(/\b(S\d{1,3})\b/);
    if (m) {
      const byToken = list.find(s => String(s.ref_shot_id || '').toUpperCase() === m[1]);
      if (byToken) return byToken;
    }
  }
  if (Number.isInteger(Number(shotOrder)) && Number(shotOrder) >= 1) {
    const byOrder = list.find(s => Number(s.order) === Number(shotOrder));
    if (byOrder) return byOrder;
  }
  return list[0] || null;
}

export function videoStatusMeta(status) {
  const map = {
    approved: ['已通过', 'ok'],
    revise: ['裁切微调', 'warn'],
    audio_only: ['仅换声音/补独白', 'warn'],
    reshoot: ['局部重绘/重拍', 'err'],
    fallback_still: ['回退精修首帧', 'err'],
    pending: ['待审片', ''],
  };
  return map[status] || map.pending;
}

export function chooseVersion(unit, requested) {
  const list = (unit?.versions || []).filter(v=>!session.projectData.available_version_files || session.projectData.available_version_files.includes(v.file));
  return list.find(v => v.version === requested) || list.find(v => v.version === unit.approved_version) || list[list.length - 1];
}

export function versionOptions(versions) {
  return versions.map(v => `<option value="${esc(v.version)}">${esc(v.version)}</option>`).join('');
}
