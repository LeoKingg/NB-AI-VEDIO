import { esc } from './store.js';

export function renderMdInline(raw) {
  let s = esc(raw);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
  return s;
}

function isTableSep(line) {
  const t = line.trim();
  if (!t.includes('|') || !t.includes('-')) return false;
  return /^[|:\-\s]+$/.test(t);
}

function splitTableRow(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  return t.split('|').map(c => c.trim());
}

export function renderMarkdown(md) {
  const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) { i++; continue; }
    if (trimmed === '---' || trimmed === '***') {
      out.push('<hr>');
      i++;
      continue;
    }
    if (trimmed.startsWith('### ')) {
      out.push('<h3>' + renderMdInline(trimmed.slice(4)) + '</h3>');
      i++;
      continue;
    }
    if (trimmed.startsWith('## ')) {
      out.push('<h2>' + renderMdInline(trimmed.slice(3)) + '</h2>');
      i++;
      continue;
    }
    if (trimmed.startsWith('# ')) {
      out.push('<h1>' + renderMdInline(trimmed.slice(2)) + '</h1>');
      i++;
      continue;
    }
    if (trimmed.startsWith('> ')) {
      const q = [];
      while (i < lines.length && lines[i].trim().startsWith('> ')) {
        q.push(renderMdInline(lines[i].trim().slice(2)));
        i++;
      }
      out.push('<blockquote>' + q.join('<br>') + '</blockquote>');
      continue;
    }
    if (trimmed.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const heads = splitTableRow(lines[i]);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().includes('|')) {
        bodyRows.push(splitTableRow(lines[i]));
        i++;
      }
      const ths = heads.map(h => '<th>' + renderMdInline(h) + '</th>').join('');
      const trs = bodyRows.map(r => '<tr>' + r.map(c => '<td>' + renderMdInline(c) + '</td>').join('') + '</tr>').join('');
      out.push('<div class="md-table-wrap"><table><thead><tr>' + ths + '</tr></thead><tbody>' + trs + '</tbody></table></div>');
      continue;
    }
    if (/^[-*]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        let itemText = lines[i].trim().replace(/^[-*]\s+/, '');
        itemText = itemText.replace(/^\[ \]\s*/, '').replace(/^\[[xX]\]\s*/, '');
        items.push('<li>' + renderMdInline(itemText) + '</li>');
        i++;
      }
      out.push('<ul>' + items.join('') + '</ul>');
      continue;
    }
    const para = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (!cur || cur === '---' || cur.startsWith('#') || cur.startsWith('> ') || /^[-*]\s+/.test(cur)) break;
      if (cur.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) break;
      para.push(renderMdInline(cur));
      i++;
    }
    if (para.length) out.push('<p>' + para.join('<br>') + '</p>');
    else i++;
  }
  return out.join('');
}

export function renderDiffHtml(rows) {
  if (!rows || !rows.length) return '<div class="muted" style="padding:10px 12px">两版内容完全一致，无行级差异。</div>';
  return `<div class="ws-diff-box">${rows.map(r => {
    const prefix = r.kind === 'add' ? '+ ' : r.kind === 'del' ? '- ' : r.kind === 'hunk' ? '' : '  ';
    return `<div class="ws-diff-line ${esc(r.kind)}">${esc(prefix + r.text)}</div>`;
  }).join('')}</div>`;
}
