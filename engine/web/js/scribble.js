import { load, showResponseError } from './api.js';
import { fileUrl, latestFile, session, toast } from './store.js';

const scCanvas = document.querySelector('#scribbleCanvas');

const scCtx = scCanvas.getContext('2d');

function scPoint(e) {
  const rect = scCanvas.getBoundingClientRect();
  return {
    x: (e.clientX - rect.left) * (scCanvas.width / rect.width),
    y: (e.clientY - rect.top) * (scCanvas.height / rect.height),
  };
}

function scDrawArrow(ctx, x1, y1, x2, y2) {
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const head = Math.max(14, Math.min(26, Math.hypot(x2 - x1, y2 - y1) * 0.28));
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(angle - Math.PI / 6), y2 - head * Math.sin(angle - Math.PI / 6));
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(angle + Math.PI / 6), y2 - head * Math.sin(angle + Math.PI / 6));
  ctx.stroke();
}

function scRedraw() {
  scCtx.fillStyle = '#ffffff';
  scCtx.fillRect(0, 0, scCanvas.width, scCanvas.height);
  if (session.scBgImg) scCtx.drawImage(session.scBgImg, 0, 0, scCanvas.width, scCanvas.height);
  const all = session.scDrawing ? [...session.scOps, session.scDrawing] : session.scOps;
  all.forEach(op => {
    scCtx.strokeStyle = op.color;
    scCtx.lineWidth = Math.max(4, Math.round(scCanvas.width / 150));
    scCtx.lineCap = 'round';
    scCtx.lineJoin = 'round';
    if (op.tool === 'rect') {
      scCtx.strokeRect(op.x1, op.y1, op.x2 - op.x1, op.y2 - op.y1);
    } else if (op.tool === 'arrow') {
      scDrawArrow(scCtx, op.x1, op.y1, op.x2, op.y2);
    } else if (op.tool === 'pen' && op.pts?.length) {
      scCtx.beginPath();
      scCtx.moveTo(op.pts[0].x, op.pts[0].y);
      op.pts.slice(1).forEach(pt => scCtx.lineTo(pt.x, pt.y));
      scCtx.stroke();
    }
  });
}

export function openScribble(unitId, relPath) {
  session.scUnitId = unitId;
  session.scOps = [];
  session.scDrawing = null;
  session.scBgImg = null;
  const u = session.projectData.manifest.units[unitId];
  const srcRel = relPath || latestFile(u) || '';
  document.querySelector('#scribbleTitle').textContent = `30秒涂鸦定框 · ${unitId}`;
  if (srcRel) {
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1440 / img.naturalWidth, 1440 / img.naturalHeight, 1);
      scCanvas.width = Math.max(320, Math.round(img.naturalWidth * scale));
      scCanvas.height = Math.max(320, Math.round(img.naturalHeight * scale));
      session.scBgImg = img;
      scRedraw();
    };
    img.src = fileUrl(srcRel);
  } else {
    const ratio = String(u?.aspect_ratio || session.projectData.platform?.aspect_ratio || '9:16');
    if (ratio === '9:16' || ratio === '3:4') {
      scCanvas.width = 450;
      scCanvas.height = ratio === '9:16' ? 800 : 600;
    } else {
      scCanvas.width = 800;
      scCanvas.height = 450;
    }
    scRedraw();
  }
  document.querySelector('#scribbleModal').showModal();
}

export function bindScribbleControls() {
  scCanvas.addEventListener('pointerdown', e => {
    scCanvas.setPointerCapture(e.pointerId);
    const pt = scPoint(e);
    const tool = document.querySelector('#scTool').value;
    session.scDrawing = tool === 'pen' ? { tool, color: session.scColor, pts: [pt] } : { tool, color: session.scColor, x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y };
    scRedraw();
  });
  scCanvas.addEventListener('pointermove', e => {
    if (!session.scDrawing) return;
    const pt = scPoint(e);
    if (session.scDrawing.tool === 'pen') session.scDrawing.pts.push(pt);
    else { session.scDrawing.x2 = pt.x; session.scDrawing.y2 = pt.y; }
    scRedraw();
  });
  scCanvas.addEventListener('pointerup', () => {
    if (!session.scDrawing) return;
    session.scOps.push(session.scDrawing);
    session.scDrawing = null;
    scRedraw();
  });
  document.querySelector('#scColorRed').onclick = () => {
    session.scColor = '#ff3b30';
    document.querySelector('#scColorRed').classList.add('active');
    document.querySelector('#scColorBlue').classList.remove('active');
  };
  document.querySelector('#scColorBlue').onclick = () => {
    session.scColor = '#2e8bff';
    document.querySelector('#scColorBlue').classList.add('active');
    document.querySelector('#scColorRed').classList.remove('active');
  };
  document.querySelector('#scUndo').onclick = () => { session.scOps.pop(); scRedraw(); };
  document.querySelector('#scClear').onclick = () => { session.scOps = []; scRedraw(); };
  document.querySelector('#scSave').onclick = () => {
    if (!session.scUnitId) return;
    scCanvas.toBlob(async blob => {
      if (!blob) return toast('生成涂鸦失败');
      const params = new URLSearchParams({ unit_id: session.scUnitId, filename: `${session.scUnitId}_scribble.png` });
      if (session.currentSlug) params.set('project', session.currentSlug);
      const r = await fetch('/api/upload-markup?' + params.toString(), { method: 'POST', body: blob });
      if (!r.ok) return showResponseError(r, '涂鸦保存失败');
      document.querySelector('#scribbleModal').close();
      toast(`${session.scUnitId} 涂鸦已保存并挂载到参考槽`);
      await load();
    }, 'image/png');
  };
}
