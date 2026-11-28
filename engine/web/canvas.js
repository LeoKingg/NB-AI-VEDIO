function unitDisplayName(unit, entities = {}) {
  if (!unit) return '';
  if (unit.id === 'HERO-LOOKDEV' || unit.layer === 'hero') return '全片定调图';
  if (unit.layer === 'entity') {
    const records = entities[unit.entity_group] || {};
    const entity = records[unit.entity_id];
    if (entity?.name && entity.name !== unit.entity_id) return entity.name;
    for (const group of Object.values(entities)) {
      for (const [id,record] of Object.entries(group || {})) {
        const linked = [record.master_asset,record.anchor_asset,...(record.anchors || []),
          ...(record.angle_plates || []),...Object.values(record.states || {})];
        if (linked.includes(unit.id) && record.name && record.name !== id) return record.name;
      }
    }
  }
  if (unit.title && unit.title !== unit.id) return unit.title;
  if (unit.layer === 'shot') return '第 '+(unit.shot_order || 1)+' 镜 · '+({start:'首帧',mid:'中间帧',end:'尾帧'}[unit.keyframe_slot] || '关键帧');
  return ({actors:'角色底图',spaces:'场景底图',props:'道具底图'}[unit.entity_group] || '参考底图');
}

/* Pipeline layout is a presentation preference. Edges always come from project data. */
const StudioCanvas = (() => {
  const nodeWidth = 212, nodeHeight = 154, columnSpacing = 268, rowSpacing = 198;
  const minZoom = 0.25, maxZoom = 2;
  const svgNS = 'http://www.w3.org/2000/svg';
  const labels = ['剧本', '角色与场景底图', '全片定调图', '分幕镜头', '视频成片'];
  const empty = ['待写入剧本', '等待登记底图', '等待全片定调图', '等待拆镜', '等待成片'];
  const statusLabels = {pending:'待挑片', approved:'已通过', revise:'待微调', fallback:'待换法', reshoot:'待重拍', dirty:'上游画面已更新', draft:'草稿', media:'已入库'};
  const groupLabels = {actors:'角色', spaces:'场景', props:'道具'};
  const slots = {start:'首帧', mid:'中帧', end:'尾帧'};
  let active = null;
  let writeChain = Promise.resolve(), pendingWrites = 0;

  function el(tag, cls, parent, content) {
    const item = document.createElement(tag);
    if (cls) item.className = cls;
    if (content !== undefined) item.textContent = content;
    parent.append(item);
    return item;
  }

  function svg(tag, attrs, parent) {
    const item = document.createElementNS(svgNS, tag);
    for (const [k,v] of Object.entries(attrs)) item.setAttribute(k,v);
    parent.append(item);
    return item;
  }

  function tool(parent, glyph, label, action) {
    const btn = el('button', 'cv-tool', parent);
    btn.type = 'button';
    btn.title = label;
    btn.setAttribute('aria-label', label);
    btn.innerHTML = icon(glyph, 16);
    btn.addEventListener('click', action);
    return btn;
  }

  function graph(data) {
    const m = data.manifest;
    const nodes = new Map(), links = [], columns = Array.from({length:5},()=>[]);
    const lanes = new Map();
    const put = (col, node) => {
      node.col = col;
      nodes.set(node.key, node);
      columns[col].push(node);
      return node;
    };
    const references = data.reference_videos || [];
    const scriptBody = (data.script_pack?.content || '').split(/\r?\n/).find(l => l.trim() && !l.trim().startsWith('#'));
    put(0, {key:'@script', type:'script', title:'剧本', caption:m.project.script_locked ? '剧本已锁定' : '剧本待锁定',
      glyph:'script', excerpt:scriptBody || '审阅剧本，或拖入对标视频', image:data.contact_sheets?.[0]?.file,
      status:m.project.script_locked ? 'approved' : 'draft'});
    for (const r of references) put(0,{key:'@ref:'+r.file, type:'reference', title:r.name, caption:'对标视频', glyph:'film', status:'media'});
    const files = new Map();
    const units = Object.values(m.units || {});
    // The storyboard carries the server's act / shot / keyframe ordering. Offline
    // review edits update manifest.units, so read the actual records from there.
    const shotRank = new Map((data.storyboard || []).map((shot, index) => [shot.id, index]));
    const rank = unit => unit.layer === 'shot' ? shotRank.get(unit.id) ?? units.length : -1;
    const ordered = units.sort((a, b) => rank(a) - rank(b));
    for (const u of ordered) {
      const col = u.layer === 'shot' ? 3 : u.layer === 'hero' || u.id === 'HERO-LOOKDEV' ? 2 : 1;
      const versions = u.versions || [];
      const approved = u.review_status === 'approved' && versions.find(v => v.version === u.approved_version);
      const version = approved || versions.at(-1);
      for (const v of versions) if (v.file) files.set(v.file, u.id);
      const slot = slots[u.keyframe_slot] || '关键帧';
      const caption = col === 3 ? ('第 '+(u.act || '01')+' 幕 · '+slot) :
        col === 2 ? '画面风格基准' : (groupLabels[u.entity_group] || '视觉')+'底图';
      const node = put(col,{key:u.id, type:'unit', unit:u, title:unitDisplayName(u,m.entities), caption, image:version?.file,
        version:version?.version, glyph:col === 3 ? 'film' : 'image', status:u.dirty ? 'dirty' : u.review_status || 'pending'});
      if (col === 3) {
        const act = String(u.act || '01');
        if (!lanes.has(act)) lanes.set(act,[]);
        lanes.get(act).push(node);
      }
    }
    const videos = data.videos || {};
    for (const clip of [...(videos.clips || []), ...(videos.finals || [])]) {
      put(4,{key:'@video:'+clip.file, type:'video', clip, title:clip.filename, glyph:'film',
        caption:clip.group ? clip.group+' · 单镜视频' : '整片', image:clip.poster_file, status:clip.review?.status || 'pending'});
    }
    if (!columns[4].length) put(4,{key:'@out', type:'output', title:'成片放映厅', caption:'视频收片', glyph:'upload', excerpt:'拖入整片视频', status:'media'});
    for (const n of nodes.values()) {
      let deps = [];
      if (n.unit) deps = [...(n.unit.refs || []), ...(n.unit.depends_on || [])];
      if (n.clip) deps = [n.clip.first_frame, n.clip.last_frame].filter(Boolean).map(raw => {
        const ref = String(raw).replace(/^(unit:|file:)/,'').trim().replaceAll('\\','/');
        return nodes.has(ref) ? ref : files.get(ref);
      });
      for (const from of new Set(deps)) {
        if (from !== n.key && nodes.has(from)) links.push({from, to:n.key, dirty:n.unit?.dirty || nodes.get(from).unit?.dirty});
      }
    }
    const maxLane = Math.max(1,...Array.from(lanes.values(),a=>Math.min(2,a.length)));
    const xs = columns.map((_,i)=>i*columnSpacing + (i === 4 ? (maxLane-1)*columnSpacing : 0));
    columns.forEach((col,i)=>col.forEach((n,j)=>{ n.x=xs[i]; n.y=j*rowSpacing; }));
    let top = 28;
    for (const row of lanes.values()) {
      row.forEach((n,j)=>{n.x=xs[3]+j%maxLane*columnSpacing; n.y=top+Math.floor(j/maxLane)*rowSpacing;});
      top += Math.ceil(row.length/maxLane)*rowSpacing + 46;
    }
    return {nodes,links,columns,lanes,xs};
  }

  function persisted(c) {
    if (!c.opts.isOffline) return c.data.canvas_layout || {};
    try {
      const local = localStorage.getItem('studio-canvas:'+c.slug);
      return local ? JSON.parse(local) || {} : c.data.canvas_layout || {};
    } catch { return c.data.canvas_layout || {}; }
  }

  function save(c) {
    const layout = {...c.layout};
    c.data.canvas_layout = layout;
    if (c.opts.isOffline) {
      try { localStorage.setItem('studio-canvas:'+c.slug, JSON.stringify(layout)); }
      catch { c.opts.notify('浏览器无法保存画布位置'); }
      return;
    }
    pendingWrites++;
    writeChain = writeChain.then(async () => {
      const r = await fetch('/api/canvas-layout',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({project:c.slug,layout})});
      if (!r.ok) throw new Error();
    }).catch(()=>c.opts.notify('画布位置保存失败，可再次拖动重试')).finally(()=>{pendingWrites--;});
  }

  function bounds(c) {
    const nodes = Array.from(c.nodes.values());
    const left = Math.min(...nodes.map(n=>n.x), ...c.xs)-25;
    const top = Math.min(...nodes.map(n=>n.y),0)-64;
    const right = Math.max(...nodes.map(n=>n.x+nodeWidth),c.xs[4]+nodeWidth)+25;
    const bottom = Math.max(...nodes.map(n=>n.y+nodeHeight),nodeHeight)+26;
    return {left,top,right,bottom};
  }

  function drawMap(c) {
    if (!c.host.clientWidth || !c.host.clientHeight) return;
    const b = c.bounds;
    const x = -c.tx/c.z, y = -c.ty/c.z, w = c.host.clientWidth/c.z, h = c.host.clientHeight/c.z;
    const left = Math.min(x,b.left), top = Math.min(y,b.top);
    const width = Math.max(x+w,b.right)-left, height = Math.max(y+h,b.bottom)-top;
    c.map.setAttribute('viewBox',[left,top,width,height].join(' '));
    for (const [k,v] of Object.entries({x,y,width:w,height:h})) c.viewport.setAttribute(k,v);
  }

  function viewport(c) {
    c.world.style.transform = 'translate('+c.tx+'px,'+c.ty+'px) scale('+c.z+')';
    const pitch = Math.max(9,22*c.z);
    c.host.style.backgroundSize = pitch+'px '+pitch+'px';
    c.host.style.backgroundPosition = c.tx+'px '+c.ty+'px';
    c.zoomLabel.textContent = Math.round(c.z*100)+'%';
    drawMap(c);
  }

  function fit(c) {
    const w = c.host.clientWidth, h = c.host.clientHeight;
    c.viewMode = 'fit';
    if (!w || !h) return;
    const b = c.bounds;
    c.z = Math.max(minZoom, Math.min(1, (w-40)/(b.right-b.left), (h-78)/(b.bottom-b.top)));
    c.tx = (w-(b.right-b.left)*c.z)/2-b.left*c.z;
    c.ty = (h-46-(b.bottom-b.top)*c.z)/2-b.top*c.z;
    viewport(c);
  }

  function resizeView(c) {
    const width = c.host.clientWidth, height = c.host.clientHeight;
    if (!width || !height) return;
    if (c.viewMode === 'initial' && width < 650) {
      // Five columns at the overview scale are unreadable on a phone. Start
      // on the relevant frame, and keep the full graph within reach on the map.
      const frames = c.columns[3];
      const node = frames.find(frame => frame.status !== 'approved') || frames[0] ||
        c.nodes.get('HERO-LOOKDEV') || c.nodes.get('@script');
      c.z = Math.max(minZoom, Math.min(1, (width-40)/nodeWidth, (height-110)/nodeHeight));
      c.tx = width/2 - (node.x + nodeWidth/2)*c.z;
      c.ty = (height-66)/2 - (node.y + nodeHeight/2)*c.z;
      viewport(c);
    } else if (c.viewMode !== 'manual') {
      const previousMode = c.viewMode;
      fit(c);
      c.viewMode = previousMode;
    } else {
      // Preserve the middle of a manually positioned view when the inspector
      // or a device rotation changes the space available to the canvas.
      if (c.lastWidth && c.lastHeight) {
        c.tx += (width-c.lastWidth)/2;
        c.ty += (height-c.lastHeight)/2;
      }
      viewport(c);
    }
    c.lastWidth = width;
    c.lastHeight = height;
  }

  function zoom(c, factor, x = c.host.clientWidth/2, y = c.host.clientHeight/2) {
    c.viewMode = 'manual';
    const next = Math.max(minZoom, Math.min(maxZoom, c.z*factor));
    c.tx=x-(x-c.tx)*next/c.z;
    c.ty=y-(y-c.ty)*next/c.z;
    c.z=next;
    viewport(c);
  }

  function geometry(c) {
    for (const n of c.nodes.values()) {
      n.dom.style.transform = 'translate('+n.x+'px,'+n.y+'px)';
      n.mini.setAttribute('x',n.x);
      n.mini.setAttribute('y',n.y);
    }
    for (const e of c.links) {
      const a=c.nodes.get(e.from), b=c.nodes.get(e.to);
      const x1=a.x+nodeWidth, y1=a.y+nodeHeight/2, x2=b.x, y2=b.y+nodeHeight/2;
      const bend = Math.max(55,Math.abs(x2-x1)*.45);
      e.path.setAttribute('d','M '+x1+' '+y1+' C '+(x1+bend)+' '+y1+', '+(x2-bend)+' '+y2+', '+x2+' '+y2);
    }
    for (const [act,nodes] of c.lanes) {
      const box=c.laneBoxes.get(act);
      const x=Math.min(...nodes.map(n=>n.x))-14, y=Math.min(...nodes.map(n=>n.y))-30;
      box.style.left=x+'px';
      box.style.top=y+'px';
      box.style.width=Math.max(...nodes.map(n=>n.x))+nodeWidth+14-x+'px';
      box.style.height=Math.max(...nodes.map(n=>n.y))+nodeHeight+12-y+'px';
    }
    c.bounds=bounds(c);
    drawMap(c);
  }

  function highlight(c, key) {
    if (c.hover === key) return;
    c.hover=key;
    const visited = new Set(), edges = new Set();
    if (key) {
      for (const direction of ['parents','children']) {
        const seen=new Set([key]), queue=[key];
        while (queue.length) {
          const cur = queue.pop();
          visited.add(cur);
          for (const e of c.nodes.get(cur)[direction]) {
            const other = direction === 'parents' ? e.from : e.to;
            edges.add(e);
            if (!seen.has(other)) { seen.add(other); queue.push(other); }
          }
        }
      }
    }
    for (const n of c.nodes.values()) {
      n.dom.classList.toggle('cv-linked',visited.has(n.key));
      n.dom.classList.toggle('cv-dim',Boolean(key) && !visited.has(n.key));
    }
    for (const e of c.links) {
      e.path.classList.toggle('cv-traced',edges.has(e));
      e.path.classList.toggle('cv-dim',Boolean(key) && !edges.has(e));
    }
  }

  function open(c,n) {
    if (n.type === 'unit') c.opts.openUnit(n.key);
    else if (n.type === 'video' || n.type === 'output') c.opts.openVideo(n.clip || null);
    else c.opts.openScript();
  }

  function videoGroup(node) {
    if (node.unit?.layer !== 'shot') return node.clip?.group || '';
    const act = String(node.unit.act || '01');
    const number = act.match(/^(?:act|ep|e)?0*(\d+)$/i);
    return number ? 'E' + number[1].padStart(2, '0') : act;
  }

  async function drop(c,n,file) {
    if (c.opts.isOffline) return c.opts.notify('请在本地暗房上传素材');
    const video = /\.(mp4|mov|webm|mkv)$/i.test(file.name);
    const image = /\.(png|jpe?g|webp|gif|avif)$/i.test(file.name);
    if (video && ['script','reference'].includes(n.type)) await c.opts.uploadReference(file);
    else if (video && (['video','output'].includes(n.type) || n.unit?.layer === 'shot')) {
      await c.opts.uploadVideo(file, videoGroup(n));
    } else if (image && n.unit) await c.opts.uploadImage(n.key,file);
    else c.opts.notify(n.unit ? '此节点可接收静帧图片，分镜节点也可接收本幕视频' : '请拖入 MP4、MOV、WebM 或 MKV 视频');
  }

  function card(c,n) {
    const article=el('article','cv-node',c.world);
    n.dom=article;
    article.dataset.nodeId=n.key;
    const main=el('button','cv-open',article);
    main.type='button';
    main.setAttribute('aria-label',n.title+'，'+n.caption);
    main.title=n.title;
    const thumb=el('span','cv-thumb',main);
    if (n.image) {
      const img=el('img','',thumb);
      img.alt = '';
      img.draggable = false;
      img.style.objectFit = 'contain';
      img.src = c.opts.fileUrl(n.image);
    } else {
      const placeholder=el('span','cv-placeholder',thumb);
      placeholder.innerHTML=icon(n.glyph,24);
      if (n.excerpt) el('span','cv-excerpt',placeholder,n.excerpt);
    }
    if (n.version) el('span','cv-version',thumb,n.version);
    const foot=el('span','cv-foot',main);
    el('strong','',foot,n.title);
    const meta=el('span','cv-meta',foot);
    el('span','cv-caption',meta,n.caption);
    const stamp = n.type === 'video' && n.status === 'pending' ? '待审片' :
      n.status === 'dirty' ? '待复审' : statusLabels[n.status];
    if (stamp) {
      const tag=el('span','cv-status',meta,stamp);
      tag.dataset.status=n.status;
    }
    main.addEventListener('click',()=>{if (performance.now()>=c.ignoreClickUntil) open(c,n);});
    if (n.unit) {
      const bar=el('div','cv-node-tools',article);
      tool(bar,'copy','复制提示词',()=>c.opts.copyPrompt(n.key));
      tool(bar,'eye','逐镜快审',()=>c.opts.fastReview(n.key));
      if (n.version) tool(bar,'check','通过画面中的 '+n.version,()=>c.opts.approve(n.key,n.version));
    }
    article.addEventListener('pointerenter',()=>{if (!c.drag) highlight(c,n.key);});
    article.addEventListener('pointerleave',()=>{if (!c.drag) highlight(c,null);});
    article.addEventListener('focusin',()=>highlight(c,n.key));
    article.addEventListener('focusout',e=>{if (!article.contains(e.relatedTarget)) highlight(c,null);});
    article.addEventListener('dragover',e=>{
      if (!e.dataTransfer.types.includes('Files')) return;
      e.preventDefault(); e.dataTransfer.dropEffect='copy'; article.classList.add('cv-receiving');
    });
    article.addEventListener('dragleave',e=>{if (!article.contains(e.relatedTarget)) article.classList.remove('cv-receiving');});
    article.addEventListener('drop',e=>{
      e.preventDefault(); e.stopPropagation(); article.classList.remove('cv-receiving');
      const file=e.dataTransfer.files[0];
      if (file) drop(c,n,file).catch(()=>c.opts.notify('上传失败，请重试'));
    });
    n.mini=svg('rect',{width:nodeWidth,height:nodeHeight,rx:8,class:'cv-mini-node'},c.mapNodes);
  }

  function gestures(c) {
    const host=c.host;
    host.addEventListener('wheel',e=>{
      if (e.target.closest('.cv-dock,.cv-map')) return;
      e.preventDefault();
      const box=host.getBoundingClientRect();
      const delta=e.deltaY*(e.deltaMode===1 ? 16 : e.deltaMode===2 ? host.clientHeight : 1);
      zoom(c,Math.exp(-Math.max(-300,Math.min(300,delta))*.002),e.clientX-box.left,e.clientY-box.top);
    },{passive:false});
    host.addEventListener('dblclick',e=>{
      if (!e.target.closest('.cv-node,.cv-dock,.cv-map')) fit(c);
    });
    host.addEventListener('pointerdown',e=>{
      if (c.drag || e.button!==0 || e.target.closest('.cv-tool,.cv-dock,.cv-map')) return;
      const article=e.target.closest('.cv-node');
      const n=article ? c.nodes.get(article.dataset.nodeId) : null;
      const target=article?.querySelector('.cv-open') || host;
      c.drag={pid:e.pointerId,n,startX:e.clientX,startY:e.clientY,x:n?n.x:c.tx,y:n?n.y:c.ty,moved:false};
      target.setPointerCapture(e.pointerId);
    });
    host.addEventListener('pointermove',e=>{
      const d=c.drag;
      if (!d || d.pid!==e.pointerId) return;
      const dx=e.clientX-d.startX, dy=e.clientY-d.startY;
      if (!d.moved && Math.hypot(dx,dy)<4) return;
      d.moved=true;
      c.viewMode='manual';
      host.classList.add('cv-dragging');
      if (d.n) {
        d.n.x=Math.round(d.x+dx/c.z);
        d.n.y=Math.round(d.y+dy/c.z);
        geometry(c);
      } else { c.tx=d.x+dx; c.ty=d.y+dy; viewport(c); }
    });
    function release(e) {
      const d=c.drag;
      if (!d || d.pid!==e.pointerId) return;
      c.drag=null;
      host.classList.remove('cv-dragging');
      if (d.moved) {
        c.ignoreClickUntil=performance.now()+100;
        if (d.n) {
          c.layout[d.n.key]={x:d.n.x,y:d.n.y};
          save(c);
        }
      }
      highlight(c,null);
    }
    host.addEventListener('pointerup',release);
    host.addEventListener('pointercancel',release);
    host.addEventListener('lostpointercapture',release);
    host.addEventListener('keydown',e=>{
      if (e.target!==host) return;
      const moves={ArrowUp:[0,64],ArrowDown:[0,-64],ArrowLeft:[64,0],ArrowRight:[-64,0]};
      if (moves[e.key]) {
        e.preventDefault();
        c.viewMode='manual';
        c.tx+=moves[e.key][0];
        c.ty+=moves[e.key][1];
        viewport(c);
      }
      if (e.key==='+' || e.key==='=') zoom(c,1.25);
      if (e.key==='-') zoom(c,.8);
      if (e.key==='0') fit(c);
    });
    function navigateMap(e) {
      const gesture=c.mapDrag;
      if (!gesture || e.pointerId!==gesture.pid) return;
      const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(gesture.inverse);
      c.viewMode = 'manual';
      c.tx=c.host.clientWidth/2-p.x*c.z;
      c.ty=c.host.clientHeight/2-p.y*c.z;
      viewport(c);
    }
    c.map.addEventListener('pointerdown',e=>{
      const matrix=c.map.getScreenCTM();
      if (e.button!==0 || !matrix) return;
      c.mapDrag={pid:e.pointerId,inverse:matrix.inverse()};
      c.map.setPointerCapture(e.pointerId);
      navigateMap(e);
    });
    c.map.addEventListener('pointermove',navigateMap);
    c.map.addEventListener('lostpointercapture',()=>{ c.mapDrag=null; });
  }

  function render(container,data,opts) {
    if (!container || !data?.manifest) return;
    const slug=data.manifest.project.slug;
    const old=active?.slug === slug ? active : null;
    active?.resize.disconnect();
    container.replaceChildren();
    const host=el('div','cv-surface',container);
    host.tabIndex=0;
    host.setAttribute('aria-label','全景关系图，可用方向键平移，加减号缩放，数字零适应全图');
    const c = {
      ...graph(data), slug, host, data, opts,
      tx:old?.tx ?? 0, ty:old?.ty ?? 0, z:old?.z ?? 1,
      lastWidth:old?.lastWidth, lastHeight:old?.lastHeight,
      viewMode:old?.viewMode || 'initial', ignoreClickUntil:0, laneBoxes:new Map(),
    };
    active=c;
    c.layout={...persisted(c)};
    c.world=el('div','cv-world',host);
    c.wires=svg('svg',{class:'cv-wires','aria-hidden':'true',width:1,height:1},c.world);
    for (const n of c.nodes.values()) {
      n.parents=[]; n.children=[];
      n.home={x:n.x,y:n.y};
      const position=c.layout[n.key];
      if (Number.isFinite(position?.x) && Number.isFinite(position?.y)) { n.x=position.x; n.y=position.y; }
    }
    for (const e of c.links) {
      c.nodes.get(e.from).children.push(e);
      c.nodes.get(e.to).parents.push(e);
      e.path=svg('path',{class:e.dirty?'cv-wire cv-dirty':'cv-wire'},c.wires);
    }
    for (const [i,group] of c.columns.entries()) {
      const label=el('span','cv-column',c.world,labels[i]);
      label.style.left=c.xs[i]+'px';
      if (!group.length) {
        const slot=el('div','cv-empty',c.world,empty[i]);
        slot.style.left=c.xs[i]+'px';
      }
    }
    for (const act of c.lanes.keys()) {
      const lane=el('div','cv-lane',c.world);
      el('span','',lane,'第 '+act+' 幕');
      c.laneBoxes.set(act,lane);
    }
    c.map=svg('svg',{class:'cv-map','aria-label':'小地图，点击定位画布',role:'img'},host);
    c.mapNodes=svg('g',{},c.map);
    c.viewport=svg('rect',{class:'cv-viewport'},c.map);
    for (const n of c.nodes.values()) card(c,n);
    const dock=el('div','cv-dock',host);
    tool(dock,'minus','缩小',()=>zoom(c,.8));
    c.zoomLabel=el('span','cv-scale',dock);
    tool(dock,'plus','放大',()=>zoom(c,1.25));
    el('span','cv-divider',dock);
    tool(dock,'focus','适应全图',()=>fit(c));
    tool(dock,'layout','自动重排',()=>{
      c.layout={};
      for (const n of c.nodes.values()) {n.x=n.home.x;n.y=n.home.y;}
      geometry(c); fit(c); save(c);
    });
    geometry(c);
    gestures(c);
    c.resize = new ResizeObserver(() => resizeView(c));
    c.resize.observe(host);
    resizeView(c);
  }

  return {render, fit:()=>{if(active) fit(active);}, busy:()=>Boolean(pendingWrites || active?.drag || active?.mapDrag || active?.host.querySelector('.cv-receiving'))};
})();
