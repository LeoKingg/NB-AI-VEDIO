from __future__ import annotations

import json
from typing import Any


def render_workbench(
    embedded_state: dict[str, Any] | None = None,
    asset_prefix: str = "../",
    embedded_assets: dict[str, str] | None = None,
) -> str:
    state_json = (
        json.dumps(embedded_state, ensure_ascii=False).replace("</", "<\\/")
        if embedded_state is not None
        else "null"
    )
    prefix_json = json.dumps(asset_prefix, ensure_ascii=False)
    assets_json = (
        json.dumps(embedded_assets, ensure_ascii=False).replace("</", "<\\/")
        if embedded_assets is not None
        else "null"
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>NB-AI-VEDIO 电影暗房工作台 · V1.0</title>
<style>
:root {{
  --bg: #080a0e;
  --surface: #0e121a;
  --panel: #131823;
  --panel-2: #19202e;
  --line: #232b3b;
  --line-strong: #37445d;
  --text: #eef1f7;
  --muted: #8f9bb0;
  --accent: #eab95c;
  --accent-soft: rgba(234, 185, 92, 0.14);
  --ok: #4fd196;
  --warn: #f0a84b;
  --bad: #f06d70;
  --info: #69a7ff;
  --radius: 11px;
  --shadow: 0 10px 30px rgba(0, 0, 0, 0.36);
}}
* {{ box-sizing: border-box; }}
html {{ color-scheme: dark; }}
body {{
  margin: 0;
  min-height: 100vh;
  background:
    radial-gradient(ellipse 80% 34% at 50% -12%, rgba(234, 185, 92, 0.08), transparent 65%),
    var(--bg);
  color: var(--text);
  font: 14px/1.55 -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  -webkit-font-smoothing: antialiased;
}}
::-webkit-scrollbar {{ width: 8px; height: 8px; }}
::-webkit-scrollbar-track {{ background: #0a0d13; }}
::-webkit-scrollbar-thumb {{ background: #263043; border-radius: 99px; }}
::-webkit-scrollbar-thumb:hover {{ background: #3b4963; }}

header {{
  position: sticky; top: 0; z-index: 30;
  background: rgba(8, 10, 14, 0.9);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--line);
  padding: 12px 24px;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
}}
.brand-row {{ display: flex; align-items: center; gap: 8px; }}
header h1 {{
  font-size: 16.5px; margin: 0; letter-spacing: 0.35px; font-weight: 650;
  color: #f6f8fc;
}}
.ver-badge {{
  font-size: 10.5px; font-weight: 700; letter-spacing: 0.6px;
  color: #161209; background: linear-gradient(135deg, #f3ca74, #d99f3c);
  padding: 1px 6px; border-radius: 4px;
}}
.header-left {{ display: flex; flex-wrap: wrap; gap: 14px; align-items: center; }}
.header-meta {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}

.stage-nav {{
  position: sticky; top: 61px; z-index: 24;
  background: rgba(11, 14, 21, 0.92);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line);
  padding: 9px 24px;
  display: flex; gap: 7px; align-items: center;
  overflow-x: auto; scrollbar-width: none;
}}
.stage-nav::-webkit-scrollbar {{ display: none; }}
.stage-nav button {{
  flex: 0 0 auto;
  display: inline-flex; align-items: center; gap: 6px;
  padding: 7px 13px;
  border-radius: 99px;
  background: transparent;
  border: 1px solid transparent;
  color: var(--muted);
  font-size: 13px; font-weight: 500;
  white-space: nowrap;
}}
.stage-nav button:hover {{ color: var(--text); background: rgba(255, 255, 255, 0.04); border-color: var(--line); }}
.stage-nav button.active {{
  color: #ffe7ad;
  background: var(--accent-soft);
  border-color: rgba(234, 185, 92, 0.55);
  box-shadow: inset 0 1px 0 rgba(255, 232, 176, 0.16);
}}

button, select, input, textarea {{
  font: inherit;
  color: var(--text);
  background: #181f2c;
  border: 1px solid var(--line);
  border-radius: 8px;
}}
button {{
  padding: 7px 12px; cursor: pointer;
  transition: border-color .15s, background .15s, transform .1s, color .15s;
}}
button:hover {{ border-color: var(--line-strong); background: #202838; }}
button:active {{ transform: translateY(0.5px); }}
button.active {{ border-color: var(--accent); background: #2c2414; color: #ffe4a4; }}
button.btn-accent {{
  border-color: rgba(234, 185, 92, 0.7);
  background: linear-gradient(180deg, #352a14, #281f0f);
  color: #ffe6ab; font-weight: 600;
}}
button.btn-accent:hover {{ border-color: var(--accent); background: #3f3117; }}
button.btn-ok {{ border-color: #2b7555; background: #132c22; color: #9df2c8; }}
button.btn-ok:hover {{ border-color: var(--ok); background: #193b2d; }}
button.btn-warn {{ border-color: #825b23; background: #2d2111; color: #ffd48c; }}
button.btn-warn:hover {{ border-color: var(--warn); background: #3a2a15; }}
button.btn-bad, button.btn-err {{ border-color: #85363a; background: #2f1519; color: #ffb3b5; }}
button.btn-bad:hover, button.btn-err:hover {{ border-color: var(--bad); background: #3e1b20; }}
select, input[type="text"] {{ padding: 7px 10px; }}
textarea {{
  width: 100%; min-height: 60px; padding: 9px 10px; resize: vertical;
  background: #0c1017; border-color: var(--line);
}}
textarea:focus, input:focus, select:focus {{ outline: none; border-color: var(--accent); }}

main {{ max-width: 1620px; margin: 0 auto; padding: 18px 24px 64px; }}
section {{ display: none; }}
section.active {{ display: block; animation: fadeIn .16s ease-out; }}
@keyframes fadeIn {{ from {{ opacity: 0; transform: translateY(3px); }} to {{ opacity: 1; transform: none; }} }}

.empty-hero {{
  max-width: 600px; margin: 56px auto; text-align: center;
  background: linear-gradient(180deg, var(--panel), var(--surface));
  border: 1px solid var(--line); border-radius: 16px; padding: 40px 30px;
  box-shadow: var(--shadow);
}}
.empty-hero h2 {{ margin: 0 0 10px; font-size: 22px; color: #fff0c8; }}
.empty-hero p {{ color: var(--muted); margin: 0 0 20px; line-height: 1.75; }}

.toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }}
.toolbar-spacer {{ flex: 1 1 auto; }}
.kbd-hint {{
  font-size: 12px; color: var(--muted);
  display: inline-flex; flex-wrap: wrap; gap: 6px; align-items: center;
}}
kbd {{
  font: 11px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
  background: #0c1018; border: 1px solid var(--line-strong);
  border-bottom-width: 2px; border-radius: 4px;
  padding: 2px 5px; color: #dbe3f2;
}}

.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 16px; }}
.card {{
  background: linear-gradient(180deg, rgba(25, 32, 46, 0.55), rgba(19, 24, 35, 0.96));
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 15px;
  display: flex; flex-direction: column; gap: 10px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.22);
  transition: border-color .16s;
}}
.card:hover {{ border-color: #2f3b52; }}
.card.dirty {{ border-color: var(--warn); box-shadow: 0 0 0 1px rgba(240, 168, 75, 0.25); }}
.card h3 {{
  margin: 0; font-size: 14.5px; font-weight: 600;
  display: flex; justify-content: space-between; align-items: center; gap: 8px;
}}
.muted {{ color: var(--muted); font-size: 12.5px; }}
.pills {{ display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }}
.pill {{
  display: inline-flex; align-items: center; gap: 4px;
  border: 1px solid var(--line);
  border-radius: 99px;
  padding: 2px 8px;
  font-size: 11.5px;
  color: var(--muted);
  background: #0e121a;
  font-variant-numeric: tabular-nums;
}}
.pill.ok {{ border-color: #27684c; color: var(--ok); background: rgba(79, 209, 150, 0.08); }}
.pill.warn {{ border-color: #7c5822; color: var(--warn); background: rgba(240, 168, 75, 0.08); }}
.pill.bad, .pill.err {{ border-color: #7e3338; color: var(--bad); background: rgba(240, 109, 112, 0.08); }}
.pill.info {{ border-color: #2b4e82; color: var(--info); background: rgba(105, 167, 255, 0.08); }}

pre {{
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  background: #0b0e15;
  border: 1px solid #1f2635;
  padding: 10px 12px;
  border-radius: 8px;
  max-height: 220px;
  overflow: auto;
  font-size: 12.8px;
  line-height: 1.6;
}}
details summary {{ cursor: pointer; color: var(--accent); font-size: 13px; margin-bottom: 6px; font-weight: 500; }}
.ref-strip {{ display: flex; flex-wrap: wrap; gap: 8px; }}
.ref-chip {{
  display: flex; align-items: center; gap: 8px;
  background: #0e121b; border: 1px solid var(--line); border-radius: 8px;
  padding: 5px 8px; font-size: 12px;
}}
.ref-chip img {{ width: 42px; height: 42px; object-fit: cover; border-radius: 5px; background: #050608; cursor: zoom-in; }}
.dropzone {{
  border: 1.5px dashed #37435a;
  border-radius: 9px;
  padding: 11px;
  text-align: center;
  background: #0d1119;
  transition: border-color .15s, background .15s;
}}
.dropzone.dragover {{ border-color: var(--accent); background: #231e12; }}
.dropzone-row {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: center; margin-top: 7px; }}

.versions {{ display: flex; gap: 12px; overflow-x: auto; padding-bottom: 6px; }}
.version-card {{
  min-width: 244px; max-width: 290px; flex: 0 0 auto;
  background: #0d1017; border: 1px solid var(--line); border-radius: 9px;
  padding: 9px; display: flex; flex-direction: column; gap: 7px;
}}
.version-card.approved {{ border-color: var(--ok); box-shadow: 0 0 0 1px rgba(79, 209, 150, 0.35); }}
.frame-box {{ position: relative; background: #040508; border-radius: 7px; overflow: hidden; line-height: 0; }}
.frame-box img {{ width: 100%; max-height: 300px; object-fit: contain; display: block; cursor: zoom-in; }}
.safe-overlay {{ position: absolute; inset: 0; pointer-events: none; display: none; z-index: 6; }}
body.show-safe .safe-overlay {{ display: block; }}
.safe-inner {{
  position: absolute;
  border: 1.5px dashed rgba(255, 214, 92, 0.94);
  box-shadow: 0 0 0 9999px rgba(240, 109, 112, 0.14);
}}
.safe-label {{
  position: absolute; top: 4px; left: 6px;
  background: rgba(8, 10, 14, 0.82); color: #ffd96b;
  font-size: 10px; line-height: 1.3; padding: 2px 6px; border-radius: 4px;
  letter-spacing: 0.2px;
}}

.storyboard {{ display: flex; gap: 14px; overflow-x: auto; padding-bottom: 14px; align-items: stretch; }}
.shot-tile {{ min-width: 256px; max-width: 276px; flex: 0 0 auto; }}
.shot-tile .frame-box img {{ height: 220px; object-fit: contain; }}
.warning-banner {{
  background: rgba(240, 168, 75, 0.12); border: 1px solid #8a6220; color: #ffd893;
  border-radius: 9px; padding: 10px 13px; font-size: 13px; margin-bottom: 10px;
}}
.ok {{ color: var(--ok); }}
.bad {{ color: var(--bad); }}
.warn {{ color: var(--warn); }}

dialog {{
  width: min(1080px, 95vw);
  max-height: 94vh;
  background: #0a0d13;
  color: var(--text);
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  padding: 18px;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.72);
}}
dialog::backdrop {{ background: rgba(2, 4, 8, 0.84); backdrop-filter: blur(4px); }}
.form-stack {{ display: flex; flex-direction: column; gap: 12px; }}
.form-stack label {{ display: flex; flex-direction: column; gap: 5px; font-size: 13px; color: var(--muted); }}

.player-stage {{
  position: relative; width: 100%; height: min(58vh, 520px);
  background: #030406; border-radius: 9px; overflow: hidden;
  display: flex; align-items: center; justify-content: center;
  border: 1px solid var(--line);
}}
.player-stage img {{ max-width: 100%; max-height: 100%; object-fit: contain; display: block; }}
.player-sub {{
  position: absolute; left: 8%; right: 8%; bottom: 18px;
  text-align: center;
  background: rgba(0, 0, 0, 0.76);
  padding: 7px 14px; border-radius: 7px;
  font-size: 15px; line-height: 1.45; z-index: 8;
}}
.progress-track {{ width: 100%; height: 5px; background: #1d2433; border-radius: 99px; overflow: hidden; margin: 10px 0; }}
.progress-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, #eab95c, #ffe39b); transition: width 0.15s linear; }}
.player-controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; margin-top: 8px; }}

/* Comparison Wipe Slider Stage */
.compare-stage {{
  position: relative; width: 100%; height: min(62vh, 560px);
  background: #030406; border: 1px solid var(--line); border-radius: 10px;
  overflow: hidden; user-select: none; touch-action: none; cursor: ew-resize;
}}
.compare-stage img {{
  position: absolute; inset: 0; width: 100%; height: 100%;
  object-fit: contain; pointer-events: none; display: block;
}}
.compare-divider {{
  position: absolute; top: 0; bottom: 0; left: 50%; width: 2px;
  background: var(--accent); box-shadow: 0 0 12px rgba(234, 185, 92, 0.8);
  pointer-events: none; z-index: 8;
}}
.compare-handle {{
  position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
  width: 38px; height: 38px; border-radius: 99px;
  background: rgba(12, 16, 24, 0.92); border: 2px solid var(--accent);
  color: #ffe7ad; font-weight: 700; font-size: 14px;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.65);
  pointer-events: none; z-index: 9;
}}
.compare-badge {{
  position: absolute; top: 10px; z-index: 7; pointer-events: none;
  background: rgba(8, 10, 14, 0.82); border: 1px solid var(--line-strong);
  padding: 3px 9px; border-radius: 99px; font-size: 12px; color: #ffe7ad;
}}
.compare-badge.left {{ left: 10px; }}
.compare-badge.right {{ right: 10px; }}
.compare-range-row {{ display: flex; align-items: center; gap: 10px; margin: 10px 0; }}
.compare-range-row input[type="range"] {{
  flex: 1; accent-color: var(--accent); background: transparent; border: 0; cursor: ew-resize;
}}

/* Fast-Review Cinema Modal */
.fast-stage {{
  position: relative; width: 100%; height: min(52vh, 470px);
  background: #030406; border: 1px solid var(--line); border-radius: 10px;
  overflow: hidden; display: flex; align-items: center; justify-content: center;
}}
.fast-stage img {{ max-width: 100%; max-height: 100%; object-fit: contain; display: block; }}
.fast-ver-strip {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 10px 0 8px; }}

#toast {{
  position: fixed; right: 20px; bottom: 20px; z-index: 80;
  background: rgba(18, 24, 36, 0.96); border: 1px solid var(--accent); color: #ffe7ad;
  padding: 10px 15px; border-radius: 9px; display: none; font-size: 13px;
  box-shadow: var(--shadow);
}}
.review-form {{ display: flex; flex-direction: column; gap: 8px; padding-top: 8px; border-top: 1px solid var(--line); }}
.review-actions {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
.mood-strip {{ display: flex; gap: 10px; overflow-x: auto; padding-top: 6px; }}
.mood-item {{ min-width: 120px; max-width: 160px; text-align: center; flex: 0 0 auto; }}
.mood-item img {{ width: 100%; height: 96px; object-fit: cover; border-radius: 6px; cursor: zoom-in; border: 1px solid var(--line); }}
.scribble-wrap {{ display: flex; justify-content: center; align-items: center; background: #04060a; border: 1px solid var(--line); border-radius: 8px; padding: 8px; overflow: auto; max-height: 66vh; }}
#scribbleCanvas {{ max-width: 100%; max-height: 62vh; cursor: crosshair; background: #fff; border-radius: 4px; touch-action: none; }}

.script-layout {{ display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(300px, 0.9fr); gap: 16px; align-items: start; }}
.script-layout.single-col {{ grid-template-columns: minmax(0, 1fr); max-width: 980px; }}
.script-sidebar {{ position: sticky; top: 118px; display: flex; flex-direction: column; gap: 14px; }}
.md-doc {{ font-size: 14.5px; line-height: 1.78; color: var(--text); }}
.md-doc h1 {{ font-size: 20px; margin: 0 0 12px; color: #ffe6ab; border-bottom: 1px solid var(--line); padding-bottom: 8px; }}
.md-doc h2 {{ font-size: 16.5px; margin: 20px 0 10px; color: var(--accent); }}
.md-doc h3 {{ font-size: 14.5px; margin: 14px 0 8px; color: #b9d4ff; }}
.md-doc p {{ margin: 0 0 10px; }}
.md-doc blockquote {{ margin: 8px 0 12px; padding: 9px 13px; border-left: 3px solid var(--accent); background: #0e131d; color: #d3dae8; border-radius: 0 8px 8px 0; }}
.md-doc ul {{ margin: 0 0 12px; padding-left: 20px; }}
.md-doc li {{ margin: 5px 0; }}
.md-doc hr {{ border: 0; border-top: 1px solid var(--line); margin: 16px 0; }}
.md-doc code {{ background: #0c1018; border: 1px solid #263044; padding: 1px 6px; border-radius: 5px; font-size: 12.5px; color: #9dd4ff; }}
.md-table-wrap {{ overflow-x: auto; margin: 10px 0 14px; border: 1px solid var(--line); border-radius: 8px; }}
.md-doc table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
.md-doc th {{ background: #182030; color: #ffe6ab; text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; }}
.md-doc td {{ padding: 8px 10px; border-bottom: 1px solid #1e2535; vertical-align: top; }}
.md-doc tr:nth-child(even) td {{ background: rgba(255, 255, 255, 0.02); }}
.script-editor {{ min-height: 460px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; line-height: 1.65; }}

.video-theater {{
  background: linear-gradient(180deg, #0b0e15, #07090d);
  border: 1px solid var(--line-strong); border-radius: 13px;
  padding: 16px; margin-bottom: 18px; box-shadow: var(--shadow);
}}
.video-stage {{
  position: relative; width: 100%; background: #000;
  border-radius: 9px; overflow: hidden; line-height: 0;
}}
.video-theater .video-stage video {{ width: 100%; max-height: 64vh; background: #000; display: block; }}
.video-safe-overlay {{ inset: 0; }}
.video-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 16px; margin-bottom: 18px; }}
.video-card .video-stage video {{ width: 100%; max-height: 240px; background: #000; display: block; }}

@media (max-width: 960px) {{
  header {{ padding: 11px 16px; }}
  .stage-nav {{ top: 0; position: relative; padding: 8px 16px; }}
  main {{ padding: 14px 16px 56px; }}
  .script-layout {{ grid-template-columns: minmax(0, 1fr); }}
  .script-sidebar {{ position: static; }}
}}
@media (max-width: 640px) {{
  header {{ padding: 10px 12px; gap: 8px; }}
  .header-left, .header-meta {{ width: 100%; justify-content: space-between; }}
  main {{ padding: 12px 12px 52px; }}
  .grid, .video-grid {{ grid-template-columns: minmax(0, 1fr); }}
  .version-card {{ min-width: 220px; }}
  .kbd-hint {{ display: none; }}
  dialog {{ width: 96vw; padding: 13px; }}
  .compare-stage {{ height: min(50vh, 380px); }}
  .fast-stage {{ height: min(44vh, 340px); }}
}}
</style>
</head>
<body>
<header>
  <div class="header-left">
    <div>
      <div class="brand-row">
        <h1>🎬 电影暗房 · AI 短片制片台</h1>
        <span class="ver-badge">V1.0</span>
      </div>
      <div id="projectSubtitle" class="muted">载入中…</div>
    </div>
    <div id="projectControls" style="display:flex;gap:8px;align-items:center">
      <select id="projectSelect" title="切换剧目"></select>
      <button id="openNewProject" class="btn-accent">＋ 新建剧目</button>
    </div>
  </div>
  <div class="header-meta">
    <span id="statusPills" class="pills"></span>
    <button id="safeToggle" class="safe-toggle-btn">📐 安全区线框</button>
    <button id="exportBundleBtn" onclick="downloadOfflineBundle()">📦 导出离线审片包</button>
    <button id="copyAgentSummary">📋 复制挑片/返工摘要给 Agent</button>
  </div>
</header>

<div id="emptyState" class="empty-hero" style="display:none">
  <h2>欢迎来到你的本地电影暗房</h2>
  <p>当前还没有剧目。点下面按钮输入片名就能立刻建档，之后直接回到 AI 对话框用大白话聊故事、出分镜，再回这里拖图挑片、滑块对比、预演和审成片——全程零代码。</p>
  <button id="emptyCreateBtn" class="btn-accent" style="padding:10px 20px;font-size:15px">🎬 创建我的第一部短片</button>
</div>

<div id="workspaceShell">
  <nav class="stage-nav">
    <button data-tab="script" id="tabScript">0. 剧本审阅与锁本</button>
    <button data-tab="prompts" id="tabPrompts" class="active">1. 出图复制台</button>
    <button data-tab="review" id="tabReview">2. 单镜挑片室</button>
    <button data-tab="story" id="tabStory">3. 故事板联排 &amp; ▶ 预演</button>
    <button data-tab="videos" id="tabVideos">4. 视频成片放映厅</button>
    <button data-tab="ledger" id="tabLedger">5. 总账与门禁</button>
  </nav>

  <main>
    <section id="script">
      <div id="scriptToolbar" class="toolbar"></div>
      <div id="scriptContainer"></div>
    </section>

    <section id="prompts" class="active">
      <div id="moodboardBox"></div>
      <div id="promptFilters" class="toolbar"></div>
      <div id="promptGrid" class="grid"></div>
    </section>

    <section id="review">
      <div id="reviewFilters" class="toolbar"></div>
      <div id="reviewGrid" class="grid"></div>
    </section>

    <section id="story">
      <div class="toolbar">
        <label class="muted">选择分幕：</label>
        <select id="actSelect"></select>
        <button id="playAnimatic" class="btn-ok">▶ Animatic 0积分预演本幕</button>
        <span id="storyStats" class="muted"></span>
      </div>
      <div id="breathingBox"></div>
      <div id="arcBox" class="card" style="margin-bottom:14px"></div>
      <div id="storyboard" class="storyboard"></div>
    </section>

    <section id="videos">
      <div id="videosToolbar" class="toolbar"></div>
      <div id="videosLintBox"></div>
      <div id="videosFinalBox"></div>
      <div id="videosClipsBox"></div>
      <div id="videosQaBox"></div>
    </section>

    <section id="ledger">
      <div class="toolbar">
        <button id="runLintReady" class="btn-ok">运行机械门禁 (ready)</button>
        <button id="runLintPlan">运行规划期体检 (plan)</button>
        <button id="copyAgentSummary2">📋 复制本轮挑片摘要给 Agent</button>
      </div>
      <div id="gateBox" class="card" style="margin-bottom:14px"></div>
      <div id="lintBox" class="card" style="margin-bottom:14px"></div>
      <div id="entitiesBox" class="card" style="margin-bottom:14px"></div>
      <div id="ledgerGrid" class="grid"></div>
    </section>
  </main>
</div>

<dialog id="newProjectModal" style="width:min(480px,92vw)">
  <h3 style="margin:0 0 14px">新建一部 AI 剧情短片</h3>
  <form id="newProjectForm" class="form-stack">
    <label>短片片名（中文即可）
      <input id="npTitle" type="text" required placeholder="例如：夜雨出租车">
    </label>
    <label>目标发布画幅与安全区
      <select id="npPlatform"></select>
    </label>
    <label>主力生图模型
      <select id="npModel"></select>
    </label>
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:6px">
      <button type="button" onclick="document.querySelector('#newProjectModal').close()">取消</button>
      <button type="submit" class="btn-accent">创建并进入</button>
    </div>
  </form>
</dialog>

<dialog id="player">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap">
    <strong id="playerTitle">Animatic 预演</strong>
    <span id="playerHud" class="muted"></span>
  </div>
  <div class="player-stage">
    <img id="playerImage" alt="shot preview">
    <div class="safe-overlay"><div id="playerSafeInner" class="safe-inner"><span class="safe-label">安全区</span></div></div>
    <div id="playerDialogue" class="player-sub"></div>
  </div>
  <div class="progress-track"><div id="playerProgress" class="progress-fill"></div></div>
  <div class="player-controls">
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <button id="prev">◀ 上一镜</button>
      <button id="pause">暂停</button>
      <button id="next">下一镜 ▶</button>
      <button id="playerSafeBtn" class="safe-toggle-btn">📐 安全区</button>
    </div>
    <div style="display:flex;gap:8px;align-items:center">
      <label class="muted">倍速</label>
      <select id="speedSelect">
        <option value="0.75">0.75x</option>
        <option value="1" selected>1.0x</option>
        <option value="1.25">1.25x</option>
      </select>
      <button id="closePlayer">关闭 (Esc)</button>
    </div>
  </div>
</dialog>

<dialog id="compareModal">
  <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
    <strong id="compareTitle">🔀 多版本滑块对比</strong>
    <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">
      <label class="muted">左侧 <select id="cmpLeftSel"></select></label>
      <label class="muted">右侧 <select id="cmpRightSel"></select></label>
      <button type="button" class="safe-toggle-btn" onclick="toggleSafeZone()">📐 安全区</button>
      <button type="button" onclick="document.querySelector('#compareModal').close()">关闭 (Esc)</button>
    </div>
  </div>
  <div class="compare-stage" id="compareStage">
    <img id="cmpImgRight" alt="right version">
    <img id="cmpImgLeft" alt="left version">
    <div class="safe-overlay"><div id="cmpSafeInner" class="safe-inner"><span class="safe-label">安全区</span></div></div>
    <span class="compare-badge left" id="cmpBadgeLeft"></span>
    <span class="compare-badge right" id="cmpBadgeRight"></span>
    <div class="compare-divider" id="cmpDivider"></div>
    <div class="compare-handle" id="cmpHandle">↔</div>
  </div>
  <div class="compare-range-row">
    <span class="muted" id="cmpLeftCap">左侧</span>
    <input type="range" id="cmpRange" min="0" max="100" value="50" aria-label="版本对比滑块">
    <span class="muted" id="cmpRightCap">右侧</span>
  </div>
  <div id="cmpActions" style="display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;align-items:center">
    <span class="muted">在画面上左右拖动或拉动下方滑杆，实时像素级比对构图、表情与光影</span>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button type="button" id="cmpApproveLeft" class="btn-ok">✅ 锁定左侧版本</button>
      <button type="button" id="cmpApproveRight" class="btn-ok">✅ 锁定右侧版本</button>
    </div>
  </div>
</dialog>

<dialog id="fastReviewModal">
  <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <strong id="frTitle">⚡ 逐镜快审</strong>
      <span id="frStatusPill" class="pill"></span>
    </div>
    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
      <button type="button" id="frCompareBtn" style="display:none">🔀 滑块对比 (C)</button>
      <button type="button" id="frScribbleBtn">🎨 涂鸦</button>
      <button type="button" class="safe-toggle-btn" onclick="toggleSafeZone()">📐 安全区 (S)</button>
      <button type="button" onclick="document.querySelector('#fastReviewModal').close()">关闭 (Esc)</button>
    </div>
  </div>
  <div class="fast-stage">
    <img id="frImage" alt="fast review preview" style="display:none">
    <div id="frEmpty" class="muted" style="display:none">本镜尚未入账候选图</div>
    <div class="safe-overlay"><div id="frSafeInner" class="safe-inner"><span class="safe-label">安全区</span></div></div>
  </div>
  <div class="fast-ver-strip" id="frVerStrip"></div>
  <div id="frOfflineNote" class="muted" style="display:none;margin:6px 0"></div>
  <div id="frLiveControls" class="review-form" style="margin-top:4px">
    <textarea id="frNote" placeholder="输入单轮微调或换法意见（快捷键 R 聚焦本框）…"></textarea>
    <div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;align-items:center">
      <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">
        <button type="button" id="frPrev">◀ 上一镜</button>
        <button type="button" id="frNext">下一镜 ▶</button>
        <span class="kbd-hint"><kbd>←</kbd><kbd>→</kbd> 切镜 · <kbd>A</kbd> 通过 · <kbd>R</kbd> 批注 · <kbd>C</kbd> 对比 · <kbd>S</kbd> 安全区</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">
        <button type="button" id="frApproveBtn" class="btn-ok">✅ 锁定当前版 (A)</button>
        <button type="button" id="frReviseBtn" class="btn-warn">🔧 退回微调</button>
        <select id="frFallback">
          <option value="scribble">30s 涂鸦定框</option>
          <option value="nano-banana-2.1">Nano Banana 2.1</option>
          <option value="chatgpt-image">ChatGPT Image</option>
          <option value="bridge-to-seedream">跨模桥接回 Seedream</option>
        </select>
        <button type="button" id="frFallbackBtn" class="btn-bad">🔀 换法</button>
      </div>
    </div>
  </div>
</dialog>

<dialog id="lightbox" style="width:min(960px,94vw)">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px">
    <strong id="lightboxCaption"></strong>
    <div style="display:flex;gap:6px">
      <button type="button" class="safe-toggle-btn" onclick="toggleSafeZone()">📐 安全区</button>
      <button onclick="document.querySelector('#lightbox').close()">关闭</button>
    </div>
  </div>
  <div class="frame-box" style="max-height:78vh">
    <img id="lightboxImg" style="max-height:76vh;width:100%;object-fit:contain" alt="zoom">
    <div class="safe-overlay"><div id="lightboxSafeInner" class="safe-inner"><span class="safe-label">安全区</span></div></div>
  </div>
</dialog>

<dialog id="scribbleModal" style="width:min(880px,94vw)">
  <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
    <strong id="scribbleTitle">🎨 30秒红蓝涂鸦定框</strong>
    <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">
      <button type="button" id="scColorRed" class="active" style="border-color:#ff453a;color:#ff8a80">红笔（主体框）</button>
      <button type="button" id="scColorBlue" style="border-color:#3b82f6;color:#93c5fd">蓝笔（视线/动线）</button>
      <select id="scTool">
        <option value="rect">矩形框</option>
        <option value="arrow">方向箭头</option>
        <option value="pen">自由画笔</option>
      </select>
      <button type="button" id="scUndo">撤销</button>
      <button type="button" id="scClear">清空重写</button>
      <button type="button" id="scSave" class="btn-ok">💾 保存并挂为涂鸦</button>
      <button type="button" onclick="document.querySelector('#scribbleModal').close()">取消</button>
    </div>
  </div>
  <div class="scribble-wrap">
    <canvas id="scribbleCanvas" width="720" height="405"></canvas>
  </div>
  <div class="muted" style="margin-top:8px">提示：在画布上拖动画出红框圈定人物站位、蓝箭头标出视线或走位方向；保存后会自动挂入该镜参考涂鸦槽。</div>
</dialog>

<div id="toast"></div>

<script>
const EMBEDDED_STATE={state_json};
const OFFLINE_ASSET_PREFIX={prefix_json};
const EMBEDDED_ASSETS={assets_json};
let state = null;
let currentSlug = null;
let promptFilter = 'all';
let reviewFilter = 'all';
let selectedAct = null;
let activeShots = [];
let cursor = 0;
let timer = null;
let paused = false;
let speed = 1.0;
let scriptEditMode = false;
let lastAutoTabSlug = null;

// Comparison slider & Fast-Review state
let cmpUnitId = null;
let cmpSplit = 50;
let cmpDragging = false;
let frUnits = [];
let frIdx = 0;
let frSelectedVer = null;

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({{ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }}[c]));
const isOffline = () => EMBEDDED_STATE !== null;
const fileUrl = p => {{
  if (EMBEDDED_ASSETS && Object.prototype.hasOwnProperty.call(EMBEDDED_ASSETS, p)) return EMBEDDED_ASSETS[p];
  if (isOffline()) return OFFLINE_ASSET_PREFIX + p;
  const encoded = p.split('/').map(encodeURIComponent).join('/');
  return currentSlug ? `/p/${{encodeURIComponent(currentSlug)}}/files/${{encoded}}` : `/files/${{encoded}}`;
}};
const hasPlayableVideo = p => {{
  if (!isOffline()) return true;
  if (!EMBEDDED_ASSETS) return true;
  return Object.prototype.hasOwnProperty.call(EMBEDDED_ASSETS, p);
}};

function clipPosterFile(clip) {{
  if (clip?.poster_file) return clip.poster_file;
  const units = Object.values(state?.manifest?.units || {{}});
  const name = String(clip?.name || '');
  const groupAct = String(clip?.group || '').replace(/^(?:e|ep|act)/i, '').replace(/^0+/, '');
  const pickFile = u => {{
    const approved = u?.approved_version;
    if (approved) {{
      const rec = (u.versions || []).find(v => v.version === approved);
      if (rec?.file) return rec.file;
    }}
    return latestFile(u);
  }};
  const candidates = units.filter(u => {{
    const uid = String(u.id || '');
    const sid = String(u.shot_id || '');
    const uAct = String(u.act || '').replace(/^0+/, '');
    if (uid === name || sid === name) return true;
    if (uid === name + '-START' || uid.endsWith('-' + name + '-START')) {{
      return !groupAct || !uAct || uAct === groupAct;
    }}
    if (sid.endsWith('-' + name) || uid.endsWith('-' + name)) {{
      return !groupAct || !uAct || uAct === groupAct;
    }}
    return false;
  }});
  candidates.sort((a, b) => {{
    const sa = String(a.keyframe_slot || 'start') === 'start' ? 0 : 1;
    const sb = String(b.keyframe_slot || 'start') === 'start' ? 0 : 1;
    return sa - sb;
  }});
  for (const u of candidates) {{
    const f = pickFile(u);
    if (f) return f;
  }}
  return null;
}}

function recomputePhase4Local() {{
  if (!state?.manifest) return;
  const m = state.manifest;
  const blockers = [];
  if (!m.project?.script_locked) blockers.push('剧本尚未锁本');
  const units = Object.values(m.units || {{}});
  const hero = m.units?.['HERO-LOOKDEV'];
  if (!hero || hero.review_status !== 'approved' || hero.dirty || !hero.approved_version || hero.lint_status !== 'PASS') {{
    blockers.push('HERO-LOOKDEV 未过审定调或未通过 lint');
  }}
  const shots = units.filter(u => u.layer === 'shot');
  if (!shots.length) blockers.push('尚无分镜镜头');
  shots.forEach(s => {{
    if (s.review_status !== 'approved' || s.dirty || !s.approved_version || s.lint_status !== 'PASS') {{
      blockers.push(`${{s.id}} 未过审或未通过 lint`);
    }}
  }});
  state.phase4_ready = blockers.length === 0;
  state.phase4_blockers = blockers;
}}

function draftStorageKey() {{
  return currentSlug ? 'nb_ai_vedio_draft_' + currentSlug : '';
}}

function saveOfflineDraft() {{
  if (!isOffline() || !state?.manifest) return;
  try {{
    const key = draftStorageKey();
    if (!key) return;
    const unitReviews = {{}};
    Object.entries(state.manifest.units || {{}}).forEach(([uid, u]) => {{
      unitReviews[uid] = {{
        review_status: u.review_status,
        approved_version: u.approved_version,
        review_note: u.review_note,
        fallback_route: u.fallback_route,
        dirty: u.dirty,
      }};
    }});
    localStorage.setItem(key, JSON.stringify({{
      script_locked: state.manifest.project?.script_locked,
      script_content: state.script_pack?.content,
      unitReviews,
      video_reviews: state.manifest.video_reviews || {{}},
    }}));
  }} catch (_err) {{
    // Sandboxed iframes may disallow localStorage; in-memory state still works cleanly.
  }}
}}

function restoreOfflineDraft() {{
  if (!isOffline() || !state?.manifest) return;
  try {{
    const key = draftStorageKey();
    if (!key) return;
    const raw = localStorage.getItem(key);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (typeof saved.script_locked === 'boolean') state.manifest.project.script_locked = saved.script_locked;
    if (typeof saved.script_content === 'string' && state.script_pack) {{
      state.script_pack.content = saved.script_content;
      state.script_pack.has_body = Boolean(saved.script_content.trim());
    }}
    if (saved.unitReviews) {{
      Object.entries(saved.unitReviews).forEach(([uid, rec]) => {{
        const u = state.manifest.units?.[uid];
        if (u) Object.assign(u, rec);
      }});
    }}
    if (saved.video_reviews) {{
      state.manifest.video_reviews = saved.video_reviews;
      const v = state.videos || {{}};
      [...(v.finals || []), ...(v.clips || [])].forEach(item => {{
        const cid = item.clip_id || item.name;
        if (saved.video_reviews[cid]) item.review = saved.video_reviews[cid];
      }});
    }}
    recomputePhase4Local();
  }} catch (_err) {{
    // Ignore storage access or parse errors safely.
  }}
}}

function isTypingTarget(el) {{
  if (!el) return false;
  const tag = (el.tagName || '').toUpperCase();
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
}}

function formatBytes(n) {{
  const v = Number(n || 0);
  if (!v) return '';
  if (v < 1024 * 1024) return (v / 1024).toFixed(0) + ' KB';
  return (v / (1024 * 1024)).toFixed(1) + ' MB';
}}

function syncSafeButtons() {{
  const on = document.body.classList.contains('show-safe');
  document.querySelectorAll('.safe-toggle-btn').forEach(btn => btn.classList.toggle('active', on));
}}

function toggleSafeZone() {{
  document.body.classList.toggle('show-safe');
  syncSafeButtons();
}}

function downloadOfflineBundle() {{
  if (isOffline()) return toast('当前已是离线审片包');
  if (!currentSlug) return toast('请先选择一部剧目');
  toast('📦 正在打包完整离线审片包（含剧本、分镜图与视频）…');
  window.location.href = '/api/export-bundle?project=' + encodeURIComponent(currentSlug);
}}

function activateTab(tabName) {{
  const btn = document.querySelector(`[data-tab="${{tabName}}"]`);
  const sec = document.querySelector('#' + tabName);
  if (!btn || !sec) return;
  document.querySelectorAll('[data-tab], section').forEach(x => x.classList.remove('active'));
  btn.classList.add('active');
  sec.classList.add('active');
}}

function renderMdInline(raw) {{
  let s = esc(raw);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  s = s.replace(/\\*\\*([^*]+)\\*\\*/g, '<strong>$1</strong>');
  s = s.replace(/\\*([^*]+)\\*/g, '<em>$1</em>');
  return s;
}}

function isTableSep(line) {{
  const t = line.trim();
  if (!t.includes('|') || !t.includes('-')) return false;
  return /^[|:\\-\\s]+$/.test(t);
}}

function splitTableRow(line) {{
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  return t.split('|').map(c => c.trim());
}}

function renderMarkdown(md) {{
  const lines = String(md || '').replace(/\\r\\n/g, '\\n').split('\\n');
  const out = [];
  let i = 0;
  while (i < lines.length) {{
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {{ i++; continue; }}
    if (trimmed === '---' || trimmed === '***') {{
      out.push('<hr>');
      i++;
      continue;
    }}
    if (trimmed.startsWith('### ')) {{
      out.push('<h3>' + renderMdInline(trimmed.slice(4)) + '</h3>');
      i++;
      continue;
    }}
    if (trimmed.startsWith('## ')) {{
      out.push('<h2>' + renderMdInline(trimmed.slice(3)) + '</h2>');
      i++;
      continue;
    }}
    if (trimmed.startsWith('# ')) {{
      out.push('<h1>' + renderMdInline(trimmed.slice(2)) + '</h1>');
      i++;
      continue;
    }}
    if (trimmed.startsWith('> ')) {{
      const q = [];
      while (i < lines.length && lines[i].trim().startsWith('> ')) {{
        q.push(renderMdInline(lines[i].trim().slice(2)));
        i++;
      }}
      out.push('<blockquote>' + q.join('<br>') + '</blockquote>');
      continue;
    }}
    if (trimmed.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {{
      const heads = splitTableRow(lines[i]);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().includes('|')) {{
        bodyRows.push(splitTableRow(lines[i]));
        i++;
      }}
      const ths = heads.map(h => '<th>' + renderMdInline(h) + '</th>').join('');
      const trs = bodyRows.map(r => '<tr>' + r.map(c => '<td>' + renderMdInline(c) + '</td>').join('') + '</tr>').join('');
      out.push('<div class="md-table-wrap"><table><thead><tr>' + ths + '</tr></thead><tbody>' + trs + '</tbody></table></div>');
      continue;
    }}
    if (/^[-*]\\s+/.test(trimmed)) {{
      const items = [];
      while (i < lines.length && /^[-*]\\s+/.test(lines[i].trim())) {{
        let itemText = lines[i].trim().replace(/^[-*]\\s+/, '');
        itemText = itemText.replace(/^\\[ \\]\\s*/, '☐ ').replace(/^\\[[xX]\\]\\s*/, '☑ ');
        items.push('<li>' + renderMdInline(itemText) + '</li>');
        i++;
      }}
      out.push('<ul>' + items.join('') + '</ul>');
      continue;
    }}
    const para = [];
    while (i < lines.length) {{
      const cur = lines[i].trim();
      if (!cur || cur === '---' || cur.startsWith('#') || cur.startsWith('> ') || /^[-*]\\s+/.test(cur)) break;
      if (cur.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) break;
      para.push(renderMdInline(cur));
      i++;
    }}
    if (para.length) out.push('<p>' + para.join('<br>') + '</p>');
    else i++;
  }}
  return out.join('');
}}

function toast(msg) {{
  const el = document.querySelector('#toast');
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(el._t);
  el._t = setTimeout(() => el.style.display = 'none', 2600);
}}

function safeMarginStyle() {{
  const m = state?.platform?.safe_zone_margins_pct || {{ top: 13, right: 16, bottom: 28, left: 5 }};
  return `top:${{m.top}}%;right:${{m.right}}%;bottom:${{m.bottom}}%;left:${{m.left}}%;`;
}}

function safeLabelText() {{
  const m = state?.platform?.safe_zone_margins_pct || {{ top: 13, right: 16, bottom: 28, left: 5 }};
  return `安全区 T${{m.top}}% R${{m.right}}% B${{m.bottom}}% L${{m.left}}%`;
}}

function latestFile(u) {{
  if (!u || !u.versions || !u.versions.length) return null;
  const approved = u.versions.find(v => v.version === u.approved_version);
  return (approved || u.versions[u.versions.length - 1]).file || null;
}}

async function copyText(text, label = '已复制') {{
  try {{
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      await navigator.clipboard.writeText(text);
    }} else {{
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }}
    toast(label);
  }} catch (err) {{
    toast('复制失败，请手动选中复制');
  }}
}}

async function load(slugOverride) {{
  if (slugOverride !== undefined) currentSlug = slugOverride;
  if (isOffline()) {{
    if (!state) {{
      state = EMBEDDED_STATE;
      currentSlug = state?.manifest?.project?.slug || null;
      restoreOfflineDraft();
    }}
    render();
    return;
  }}
  const url = currentSlug ? '/api/state?project=' + encodeURIComponent(currentSlug) : '/api/state';
  const resp = await fetch(url);
  state = await resp.json();
  currentSlug = state?.manifest?.project?.slug || null;
  render();
}}

function statusPillClass(st) {{
  if (st === 'approved' || st === 'PASS') return 'ok';
  if (st === 'revise' || st === 'fallback' || st === 'WARN') return 'warn';
  if (st === 'FAIL' || st === 'reshoot') return 'bad';
  return '';
}}

function populateNewProjectOptions() {{
  const platforms = state?.platforms || [{{ id: 'douyin-9x16', name: '抖音/视频号竖屏 9:16' }}, {{ id: 'cinema-16x9', name: '横屏短片 16:9' }}];
  const models = state?.image_models || [{{ id: 'seedream-5.5', name: 'Seedream 5.5 (即梦主力生图)' }}];
  document.querySelector('#npPlatform').innerHTML = platforms.map(p => `<option value="${{esc(p.id)}}">${{esc(p.name)}}</option>`).join('');
  document.querySelector('#npModel').innerHTML = models.map(m => `<option value="${{esc(m.id)}}">${{esc(m.name)}}</option>`).join('');
}}

function openNewProjectDialog() {{
  populateNewProjectOptions();
  document.querySelector('#npTitle').value = '';
  document.querySelector('#newProjectModal').showModal();
  document.querySelector('#npTitle').focus();
}}

function renderHeader() {{
  const controls = document.querySelector('#projectControls');
  controls.style.display = isOffline() ? 'none' : 'flex';
  const expBtn = document.querySelector('#exportBundleBtn');
  if (expBtn) expBtn.style.display = isOffline() || state?.empty ? 'none' : 'inline-flex';
  const projects = state?.projects || [];
  const select = document.querySelector('#projectSelect');
  if (projects.length) {{
    select.style.display = 'inline-block';
    select.innerHTML = projects.map(p => `<option value="${{esc(p.slug)}}" ${{p.slug === currentSlug ? 'selected' : ''}}>${{esc(p.title)}} (${{p.unit_count}}镜)</option>`).join('');
  }} else {{
    select.style.display = 'none';
  }}

  if (state?.empty || !state?.manifest) {{
    document.querySelector('#projectSubtitle').textContent = '尚未创建剧目 · 点「＋ 新建剧目」开始你的第一部短片';
    document.querySelector('#statusPills').innerHTML = '';
    return;
  }}

  const m = state.manifest;
  const units = Object.values(m.units || {{}});
  const shots = units.filter(u => u.layer === 'shot');
  const approvedShots = shots.filter(u => u.review_status === 'approved' && !u.dirty).length;
  const dirtyCount = units.filter(u => u.dirty).length;
  const platName = state.platform ? `${{state.platform.name}} (${{state.platform.aspect_ratio}})` : m.project.platform;
  const modeSuffix = isOffline() ? (EMBEDDED_ASSETS ? ' · 独立交互暗房（免服务直开）' : ' · 离线审片包') : '';
  document.querySelector('#projectSubtitle').textContent = `${{m.project.title}} · ${{platName}}${{modeSuffix}}`;
  const pills = [
    `<span class="pill ${{m.project.script_locked ? 'ok' : 'bad'}}">锁本:${{m.project.script_locked ? '已锁' : '未锁'}}</span>`,
    `<span class="pill info">镜头定稿:${{approvedShots}}/${{shots.length}}</span>`,
    dirtyCount ? `<span class="pill warn">待重审脏依赖:${{dirtyCount}}</span>` : '',
    `<span class="pill ${{state.phase4_ready ? 'ok' : 'warn'}}">阶段4:${{state.phase4_ready ? '已解锁' : '未解锁'}}</span>`,
  ].filter(Boolean).join('');
  document.querySelector('#statusPills').innerHTML = pills;

  const tabScript = document.querySelector('#tabScript');
  if (tabScript) tabScript.textContent = m.project.script_locked ? '0. 剧本审阅 · 已锁' : '0. 剧本审阅与锁本';
  const tabReview = document.querySelector('#tabReview');
  if (tabReview) tabReview.textContent = units.length ? `2. 单镜挑片室 (${{approvedShots}}/${{shots.length}})` : '2. 单镜挑片室';
}}

function renderRefStrip(u) {{
  const units = state.manifest.units || {{}};
  const refs = u.refs || [];
  const aux = u.aux_inputs || [];
  if (!refs.length && !aux.length) return '';
  let html = '<div class="ref-strip">';
  refs.forEach((refId, idx) => {{
    const target = units[refId];
    const img = latestFile(target);
    const fname = img ? img.split('/').pop() : '待出图';
    html += `<div class="ref-chip">${{img ? `<img src="${{fileUrl(img)}}" alt="${{esc(refId)}}" data-zoom-src="${{esc(fileUrl(img))}}" data-zoom-caption="图${{idx+1}} · ${{esc(refId)}}" onclick="openZoomEl(this)">` : ''}}<div><b>图${{idx + 1}} · ${{esc(refId)}}</b><div class="muted">${{esc(fname)}}</div></div></div>`;
  }});
  aux.forEach((rel, idx) => {{
    html += `<div class="ref-chip" style="border-color:#8a6220"><img src="${{fileUrl(rel)}}" alt="markup" data-zoom-src="${{esc(fileUrl(rel))}}" data-zoom-caption="涂鸦${{idx+1}} · ${{esc(u.id)}}" onclick="openZoomEl(this)"><div><b>涂鸦${{idx + 1}}</b><div class="muted">${{esc(rel.split('/').pop())}}</div></div></div>`;
  }});
  html += '</div>';
  return html;
}}

function renderMoodboard() {{
  const mb = state.moodboard || [];
  const cs = state.contact_sheets || [];
  const box = document.querySelector('#moodboardBox');
  if (!mb.length && !cs.length) {{
    box.innerHTML = '';
    return;
  }}
  const items = [
    ...mb.map(x => `<div class="mood-item"><img src="${{fileUrl(x.file)}}" alt="${{esc(x.name)}}" data-zoom-src="${{esc(fileUrl(x.file))}}" data-zoom-caption="情绪板 · ${{esc(x.name)}}" onclick="openZoomEl(this)"><div class="muted">情绪板 · ${{esc(x.name)}}</div></div>`),
    ...cs.map(x => `<div class="mood-item"><img src="${{fileUrl(x.file)}}" alt="${{esc(x.name)}}" data-zoom-src="${{esc(fileUrl(x.file))}}" data-zoom-caption="参考拆片接触表 · ${{esc(x.name)}}" onclick="openZoomEl(this)"><div class="muted">拆片接触表 · ${{esc(x.name)}}</div></div>`),
  ].join('');
  box.innerHTML = `<details class="card" style="margin-bottom:14px" open><summary>🎨 阶段 0 情绪板 &amp; 参考视频拆片对照（${{mb.length + cs.length}} 张）</summary><div class="mood-strip">${{items}}</div></details>`;
}}

function renderPromptDeck() {{
  const units = Object.values(state.manifest.units || {{}});
  const acts = [...new Set(units.filter(u => u.layer === 'shot').map(u => String(u.act || '01')))].sort();
  const filterButtons = [
    ['all', `全部 (${{units.length}})`],
    ['hero', 'Hero 定调'],
    ['entity', '实体底座'],
    ...acts.map(a => [`act:${{a}}`, `第 ${{a}} 幕`]),
    ['todo', '待出图 / 返工'],
  ];
  document.querySelector('#promptFilters').innerHTML = filterButtons.map(([key, label]) =>
    `<button class="${{promptFilter === key ? 'active' : ''}}" onclick="setPromptFilter('${{esc(key)}}')">${{esc(label)}}</button>`
  ).join('');

  const filtered = units.filter(u => {{
    if (promptFilter === 'hero') return u.layer === 'hero';
    if (promptFilter === 'entity') return u.layer === 'entity';
    if (promptFilter === 'todo') return u.review_status !== 'approved' || u.dirty;
    if (promptFilter.startsWith('act:')) return u.layer === 'shot' && String(u.act || '01') === promptFilter.slice(4);
    return true;
  }});

  document.querySelector('#promptGrid').innerHTML = filtered.map(u => {{
    const versions = u.versions || [];
    const aux = u.aux_inputs || [];
    const parentOpts = `<option value="">自动接续最新版</option>` + versions.map(v => `<option value="${{esc(v.version)}}">基于 ${{esc(v.version)}}</option>`).join('');
    const markupOpts = `<option value="">不关联涂鸦</option>` + aux.map((m, i) => `<option value="${{esc(m)}}">关联 涂鸦${{i + 1}} (${{esc(m.split('/').pop())}})</option>`).join('');
    return `<article class="card ${{u.dirty ? 'dirty' : ''}}">
      <h3><span>${{esc(u.id)}} · ${{esc(u.title || '')}}</span><span class="pill ${{statusPillClass(u.review_status)}}">${{esc(u.review_status)}}</span></h3>
      <div class="pills">
        <span class="pill">${{esc(u.layer)}}</span>
        <span class="pill info">${{esc(u.model || state.manifest.project.default_image_model)}}</span>
        ${{u.aspect_ratio ? `<span class="pill">${{esc(u.aspect_ratio)}}</span>` : ''}}
        ${{u.resolution ? `<span class="pill">${{esc(u.resolution)}}</span>` : ''}}
        ${{u.planned_camera_move ? `<span class="pill">运镜:${{esc(u.planned_camera_move)}}</span>` : ''}}
        ${{u.keyframe_slot && u.layer === 'shot' ? `<span class="pill">槽位:${{esc(u.keyframe_slot)}}</span>` : ''}}
        ${{u.dirty ? `<span class="pill warn">上游改版·已标脏</span>` : ''}}
      </div>
      ${{renderRefStrip(u)}}
      <pre>${{esc(u.prompt || '')}}</pre>
      ${{u.prompt_cn ? `<details open><summary>中文对照译文</summary><pre>${{esc(u.prompt_cn)}}</pre></details>` : ''}}
      ${{u.review_note ? `<div class="muted">上次批注：${{esc(u.review_note)}} ${{u.fallback_route ? `[${{esc(u.fallback_route)}}]` : ''}}</div>` : ''}}
      <div class="toolbar" style="margin-bottom:0">
        <button onclick="copyUnitPrompt('${{esc(u.id)}}')">📋 复制纯净提示词</button>
        ${{u.prompt_cn ? `<button onclick="copyUnitPromptCn('${{esc(u.id)}}')">复制中文对照</button>` : ''}}
        <button type="button" onclick="openScribble('${{esc(u.id)}}', '')">🎨 网页画 30s 涂鸦</button>
      </div>
      ${{isOffline() ? '' : `
      <div class="dropzone" ondragover="dragOver(event,this)" ondragleave="dragLeave(this)" ondrop="dropImage(event,'${{esc(u.id)}}',this)">
        <div class="muted">将网页端生成的图片直接拖拽到此框，自动归档为下一版本 (v${{versions.length + 1}})</div>
        <div class="dropzone-row">
          <select id="pv-${{esc(u.id)}}">${{parentOpts}}</select>
          ${{aux.length ? `<select id="mk-${{esc(u.id)}}">${{markupOpts}}</select>` : ''}}
          <label><button type="button" onclick="this.nextElementSibling.click()">选择图片</button><input type="file" accept="image/*" style="display:none" onchange="uploadImage('${{esc(u.id)}}',this.files[0])"></label>
          <label><button type="button" onclick="this.nextElementSibling.click()">+ 挂本地涂鸦</button><input type="file" accept="image/*" style="display:none" onchange="uploadMarkup('${{esc(u.id)}}',this.files[0])"></label>
        </div>
      </div>`}}
    </article>`;
  }}).join('') || '<p class="muted">当前筛选下暂无出图单元。回到 AI 对话框聊透剧本并锁本，分镜词就会自动出现在这里。</p>';
}}

function getFilteredReviewUnits() {{
  const units = Object.values(state?.manifest?.units || {{}});
  return units.filter(u => {{
    if (reviewFilter === 'pending') return u.review_status === 'pending';
    if (reviewFilter === 'rework') return u.review_status === 'revise' || u.review_status === 'fallback';
    if (reviewFilter === 'approved') return u.review_status === 'approved';
    if (reviewFilter === 'dirty') return !!u.dirty;
    return true;
  }});
}}

function renderReviewRoom() {{
  const units = Object.values(state.manifest.units || {{}});
  const filters = [
    ['all', `全部 (${{units.length}})`],
    ['pending', '待挑片'],
    ['rework', '微调 / 换法'],
    ['approved', '已通过'],
    ['dirty', '已标脏'],
  ];
  const filtered = getFilteredReviewUnits();
  document.querySelector('#reviewFilters').innerHTML =
    filters.map(([k, l]) => `<button class="${{reviewFilter === k ? 'active' : ''}}" onclick="setReviewFilter('${{esc(k)}}')">${{esc(l)}}</button>`).join('') +
    (filtered.length ? `<span class="toolbar-spacer"></span><button class="btn-accent" id="openFastReviewBtn" onclick="openFastReview()">⚡ 逐镜快审（键盘模式）</button>` : '');

  document.querySelector('#reviewGrid').innerHTML = filtered.map(u => {{
    const vers = u.versions || [];
    const versionsHtml = vers.map(v => {{
      const isApp = u.approved_version === v.version && u.review_status === 'approved';
      const lineage = `${{v.version}} ← ${{v.parent_version || 'root'}}${{v.markup_file ? ' + 涂鸦' : ''}}`;
      return `<div class="version-card ${{isApp ? 'approved' : ''}}">
        <div class="frame-box">
          <img src="${{fileUrl(v.file)}}" alt="${{esc(u.id)}} ${{esc(v.version)}}" data-zoom-src="${{esc(fileUrl(v.file))}}" data-zoom-caption="${{esc(u.id)}} · ${{esc(lineage)}}" onclick="openZoomEl(this)">
          <div class="safe-overlay"><div class="safe-inner" style="${{safeMarginStyle()}}"><span class="safe-label">${{esc(safeLabelText())}}</span></div></div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong>${{esc(lineage)}}</strong>
          <span class="pill">${{esc(v.model || '')}}</span>
        </div>
        <div class="muted">${{esc(v.original_filename || '')}}</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn-ok" style="flex:1" onclick="submitReview('${{esc(u.id)}}','approved','${{esc(v.version)}}')">✅ 锁定 ${{esc(v.version)}}</button><button type="button" data-sc-unit="${{esc(u.id)}}" data-sc-file="${{esc(v.file)}}" onclick="openScribble(this.dataset.scUnit,this.dataset.scFile)">🎨 涂鸦</button></div>
      </div>`;
    }}).join('') || '<p class="muted">尚未上传候选图，请先在「出图复制台」拖拽入账。</p>';

    return `<article class="card ${{u.dirty ? 'dirty' : ''}}">
      <h3>
        <span>${{esc(u.id)}} · ${{esc(u.title || '')}}</span>
        <span class="pills">
          ${{vers.length >= 2 ? `<button type="button" style="padding:3px 9px;font-size:12px" onclick="openCompareModal('${{esc(u.id)}}')">🔀 滑块对比</button>` : ''}}
          <button type="button" style="padding:3px 9px;font-size:12px" onclick="openFastReview('${{esc(u.id)}}')">⚡ 快审</button>
          <span class="pill ${{statusPillClass(u.review_status)}}">${{esc(u.review_status)}}${{u.approved_version ? ' · ' + esc(u.approved_version) : ''}}</span>
        </span>
      </h3>
      <div class="versions">${{versionsHtml}}</div>
      <div class="review-form">
        <textarea id="note-${{esc(u.id)}}" placeholder="输入单轮精修意见（微调只改 1 处）或换法说明…">${{esc(u.review_note || '')}}</textarea>
        <div class="review-actions">
          <button class="btn-warn" onclick="submitReview('${{esc(u.id)}}','revise',null)">🔧 退回单轮微调 (revise)</button>
          <select id="fb-${{esc(u.id)}}">
            <option value="scribble" ${{u.fallback_route === 'scribble' ? 'selected' : ''}}>30s 涂鸦定框</option>
            <option value="nano-banana-2.1" ${{u.fallback_route === 'nano-banana-2.1' ? 'selected' : ''}}>Nano Banana 2.1 直用</option>
            <option value="chatgpt-image" ${{u.fallback_route === 'chatgpt-image' ? 'selected' : ''}}>ChatGPT Image 直用</option>
            <option value="bridge-to-seedream" ${{u.fallback_route === 'bridge-to-seedream' ? 'selected' : ''}}>跨模桥接回 Seedream 统一光学</option>
          </select>
          <button class="btn-bad" onclick="submitReview('${{esc(u.id)}}','fallback',null)">🔀 换法救场 (fallback)</button>
        </div>
      </div>
    </article>`;
  }}).join('') || '<p class="muted">当前筛选下暂无单元。</p>';
}}

function applyCompareSplit(pct) {{
  cmpSplit = Math.max(0, Math.min(100, Number(pct)));
  const leftImg = document.querySelector('#cmpImgLeft');
  const div = document.querySelector('#cmpDivider');
  const hdl = document.querySelector('#cmpHandle');
  const rng = document.querySelector('#cmpRange');
  if (leftImg) leftImg.style.clipPath = `inset(0 ${{100 - cmpSplit}}% 0 0)`;
  if (div) div.style.left = `${{cmpSplit}}%`;
  if (hdl) hdl.style.left = `${{cmpSplit}}%`;
  if (rng && Number(rng.value) !== Math.round(cmpSplit)) rng.value = String(Math.round(cmpSplit));
}}

function renderComparePair() {{
  const u = state?.manifest?.units?.[cmpUnitId];
  if (!u || !(u.versions || []).length) return;
  const lv = document.querySelector('#cmpLeftSel').value;
  const rv = document.querySelector('#cmpRightSel').value;
  const leftObj = u.versions.find(v => v.version === lv) || u.versions[0];
  const rightObj = u.versions.find(v => v.version === rv) || u.versions[u.versions.length - 1];
  document.querySelector('#cmpImgLeft').src = fileUrl(leftObj.file);
  document.querySelector('#cmpImgRight').src = fileUrl(rightObj.file);
  document.querySelector('#cmpBadgeLeft').textContent = `左 · ${{leftObj.version}}`;
  document.querySelector('#cmpBadgeRight').textContent = `右 · ${{rightObj.version}}`;
  document.querySelector('#cmpLeftCap').textContent = leftObj.version;
  document.querySelector('#cmpRightCap').textContent = rightObj.version;
  document.querySelector('#cmpApproveLeft').textContent = `✅ 锁定左侧 (${{leftObj.version}})`;
  document.querySelector('#cmpApproveRight').textContent = `✅ 锁定右侧 (${{rightObj.version}})`;
  document.querySelector('#cmpSafeInner').style.cssText = safeMarginStyle();
  applyCompareSplit(cmpSplit);
}}

function openCompareModal(unitId) {{
  const u = state?.manifest?.units?.[unitId];
  if (!u || (u.versions || []).length < 2) return toast('至少需要 2 个版本才能使用滑块对比');
  cmpUnitId = unitId;
  cmpSplit = 50;
  const vers = u.versions;
  const defaultRight = vers[vers.length - 1].version;
  const defaultLeft = (u.approved_version && u.approved_version !== defaultRight)
    ? u.approved_version
    : vers[vers.length - 2].version;
  const opts = vers.map(v => `<option value="${{esc(v.version)}}">${{esc(v.version)}} (${{esc(v.model || '')}})</option>`).join('');
  const lSel = document.querySelector('#cmpLeftSel');
  const rSel = document.querySelector('#cmpRightSel');
  lSel.innerHTML = opts;
  rSel.innerHTML = opts;
  lSel.value = defaultLeft;
  rSel.value = defaultRight;
  document.querySelector('#compareTitle').textContent = `🔀 多版本滑块对比 · ${{u.id}} · ${{u.title || ''}}`;
  document.querySelector('#cmpApproveLeft').style.display = 'inline-block';
  document.querySelector('#cmpApproveRight').style.display = 'inline-block';
  renderComparePair();
  document.querySelector('#compareModal').showModal();
  syncSafeButtons();
}}

function renderFastReviewCurrent() {{
  if (!frUnits.length) return;
  frIdx = (frIdx + frUnits.length) % frUnits.length;
  const id = frUnits[frIdx];
  const u = state?.manifest?.units?.[id];
  if (!u) return;
  const vers = u.versions || [];
  if (!frSelectedVer || !vers.some(v => v.version === frSelectedVer)) {{
    const preferred = vers.find(v => v.version === u.approved_version) || vers[vers.length - 1];
    frSelectedVer = preferred ? preferred.version : null;
  }}
  const curVerObj = vers.find(v => v.version === frSelectedVer) || null;
  document.querySelector('#frTitle').textContent = `[${{frIdx + 1}}/${{frUnits.length}}] ${{u.id}} · ${{u.title || ''}}`;
  const pill = document.querySelector('#frStatusPill');
  pill.className = 'pill ' + statusPillClass(u.review_status);
  pill.textContent = u.review_status + (u.approved_version ? ' · ' + u.approved_version : '');

  const img = document.querySelector('#frImage');
  const emp = document.querySelector('#frEmpty');
  if (curVerObj) {{
    img.src = fileUrl(curVerObj.file);
    img.style.display = 'block';
    emp.style.display = 'none';
  }} else {{
    img.style.display = 'none';
    emp.style.display = 'block';
  }}
  document.querySelector('#frSafeInner').style.cssText = safeMarginStyle();
  document.querySelector('#frCompareBtn').style.display = vers.length >= 2 ? 'inline-block' : 'none';
  document.querySelector('#frScribbleBtn').style.display = 'inline-block';
  document.querySelector('#frVerStrip').innerHTML = vers.length
    ? `<span class="muted">版本切换：</span>` + vers.map(v => {{
        const active = v.version === frSelectedVer ? 'active' : '';
        const mark = u.approved_version === v.version && u.review_status === 'approved' ? ' ✅' : '';
        return `<button type="button" class="${{active}}" onclick="selectFastReviewVer('${{esc(v.version)}}')">${{esc(v.version)}}${{mark}}</button>`;
      }}).join('')
    : '<span class="muted">暂无候选版本</span>';

  document.querySelector('#frLiveControls').style.display = 'flex';
  const offNote = document.querySelector('#frOfflineNote');
  offNote.style.display = 'none';
  document.querySelector('#frNote').value = u.review_note || '';
  document.querySelector('#frFallback').value = u.fallback_route || 'scribble';
  const appBtn = document.querySelector('#frApproveBtn');
  appBtn.disabled = !curVerObj;
  appBtn.textContent = curVerObj ? `✅ 锁定 ${{curVerObj.version}} (A)` : '暂无版本可锁';
  syncSafeButtons();
}}

function selectFastReviewVer(ver) {{
  frSelectedVer = ver;
  renderFastReviewCurrent();
}}

function openFastReview(startUnitId) {{
  const list = getFilteredReviewUnits();
  if (!list.length) return toast('当前筛选下没有可审镜头');
  frUnits = list.map(u => u.id);
  const pos = startUnitId ? frUnits.indexOf(startUnitId) : 0;
  frIdx = pos >= 0 ? pos : 0;
  frSelectedVer = null;
  renderFastReviewCurrent();
  document.querySelector('#fastReviewModal').showModal();
}}

async function fastReviewAction(status) {{
  if (!frUnits.length) return;
  const id = frUnits[frIdx];
  const note = document.querySelector('#frNote')?.value || '';
  const fallbackRoute = status === 'fallback' ? (document.querySelector('#frFallback')?.value || 'scribble') : null;
  const version = status === 'approved' ? frSelectedVer : null;
  if (status === 'approved' && !version) return toast('该镜头尚无候选图版本');
  if (isOffline()) {{
    const u = state?.manifest?.units?.[id];
    if (!u) return;
    u.review_status = status;
    u.review_note = note;
    if (status === 'approved') {{
      u.approved_version = version;
      u.dirty = false;
      u.fallback_route = null;
    }} else if (status === 'fallback') {{
      u.fallback_route = fallbackRoute;
    }}
    recomputePhase4Local();
    saveOfflineDraft();
    render();
    toast(`${{id}} 已暂存为 ${{status}} · 审完点顶部「复制摘要给 Agent」即可同步`);
  }} else {{
    const r = await fetch('/api/review', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ project: currentSlug, unit_id: id, status, version, note, fallback_route: fallbackRoute }}),
    }});
    if (!r.ok) return toast('保存失败：' + (await r.text()));
    toast(`${{id}} 已标记为 ${{status}}${{version ? ' (' + version + ')' : ''}}`);
    await load();
  }}
  if (status === 'approved' && frIdx + 1 < frUnits.length) {{
    frIdx += 1;
    frSelectedVer = null;
  }}
  renderFastReviewCurrent();
}}

function renderStoryboard() {{
  const allShots = state.storyboard || [];
  const acts = [...new Set([...Object.keys(state.manifest.acts || {{}}), ...allShots.map(s => String(s.act || '01'))])].sort();
  if (!selectedAct || !acts.includes(selectedAct)) selectedAct = acts[0] || '01';

  const select = document.querySelector('#actSelect');
  select.innerHTML = acts.map(a => `<option value="${{esc(a)}}" ${{a === selectedAct ? 'selected' : ''}}>第 ${{esc(a)}} 幕</option>`).join('');
  select.onchange = () => {{ selectedAct = select.value; renderStoryboard(); }};

  activeShots = allShots.filter(s => String(s.act || '01') === selectedAct);
  const totalSec = activeShots.reduce((acc, s) => acc + Number(s.est_duration_sec || 0), 0);
  document.querySelector('#storyStats').textContent = `共 ${{activeShots.length}} 关键帧 · 估算总时长 ${{totalSec.toFixed(1)}}s`;

  const warnings = (state.breathing_warnings || {{}})[selectedAct] || [];
  document.querySelector('#breathingBox').innerHTML = warnings.map(w =>
    `<div class="warning-banner">🌬️ 呼吸节奏体检：${{esc(w.message)}}</div>`
  ).join('');

  const actObj = (state.manifest.acts || {{}})[selectedAct];
  const arcLines = actObj?.visual_arc || [];
  document.querySelector('#arcBox').innerHTML = `<h3>第 ${{esc(selectedAct)}} 幕 · 全幕视觉弧线（Visual Arc）</h3>` +
    (arcLines.length ? arcLines.map(x => `<div style="font-size:13px">• ${{esc(x)}}</div>`).join('') : '<div class="muted">暂无视觉弧线记录</div>');

  document.querySelector('#storyboard').innerHTML = activeShots.map(u => {{
    const img = latestFile(u);
    return `<article class="card shot-tile ${{u.dirty ? 'dirty' : ''}}">
      <div class="frame-box">
        ${{img ? `<img src="${{fileUrl(img)}}" alt="${{esc(u.id)}}" data-zoom-src="${{esc(fileUrl(img))}}" data-zoom-caption="${{esc(u.id)}} · ${{esc(u.title||'')}}" onclick="openZoomEl(this)">` : '<div style="height:220px;display:flex;align-items:center;justify-content:center" class="muted">待出图</div>'}}
        <div class="safe-overlay"><div class="safe-inner" style="${{safeMarginStyle()}}"><span class="safe-label">${{esc(safeLabelText())}}</span></div></div>
      </div>
      <h3><span>#${{esc(u.shot_order ?? '-')}} ${{esc(u.id)}}</span><span class="pill ${{statusPillClass(u.review_status)}}">${{esc(u.keyframe_slot || 'start')}}</span></h3>
      <div class="pills">
        <span class="pill">${{esc(u.est_duration_sec || 0)}}s</span>
        ${{u.shot_function ? `<span class="pill info">${{esc(u.shot_function)}}</span>` : ''}}
        <span class="pill">运镜:${{esc(u.planned_camera_move || 'locked')}}</span>
        <span class="pill">声桥:${{esc(u.audio_bridge || 'none')}}</span>
      </div>
      ${{u.dialogue_excerpt ? `<div style="font-size:13px">「${{esc(u.dialogue_excerpt)}}」</div>` : ''}}
      ${{u.cut_note ? `<div class="muted">衔接：${{esc(u.cut_note)}}</div>` : ''}}
    </article>`;
  }}).join('') || '<p class="muted">本幕尚无镜头关键帧。</p>';
}}

function renderLedger() {{
  const m = state.manifest;
  const units = Object.values(m.units || {{}});
  document.querySelector('#gateBox').innerHTML = `
    <h3 class="${{state.phase4_ready ? 'ok' : 'bad'}}">阶段 4 动态编导解锁闸门：${{state.phase4_ready ? '已解锁 ✅' : '未解锁 🔒'}}</h3>
    <div class="muted">${{state.phase4_blockers.length ? '阻塞项：' + esc(state.phase4_blockers.join(' / ')) : 'Hero 定调帧及全部镜头关键帧均已过审落盘，可安全移交看图动态编导。'}}</div>
  `;

  const lint = m.last_lint;
  if (lint) {{
    const rows = (lint.findings || []).map(f => `<div><span class="pill ${{f.level === 'P0' ? 'bad' : 'warn'}}">${{esc(f.level)}} · ${{esc(f.rule_id)}}</span> <b>${{esc(f.unit_id || 'GLOBAL')}}</b>：${{esc(f.message)}}</div>`).join('');
    document.querySelector('#lintBox').innerHTML = `<h3>最近机械门禁结果（模式: ${{esc(lint.mode || 'ready')}}）· <span class="${{lint.status === 'PASS' ? 'ok' : 'bad'}}">${{esc(lint.status)}}</span> (P0=${{lint.p0}} / P1=${{lint.p1}})</h3>${{rows || '<div class="ok">零告警通过</div>'}}`;
  }} else {{
    document.querySelector('#lintBox').innerHTML = '<h3>机械门禁状态</h3><div class="muted">尚未在看板运行过门禁，点击上方按钮即可实时检测。</div>';
  }}

  const ent = m.entities || {{}};
  const entHtml = ['actors', 'spaces', 'props'].map(group => {{
    const items = Object.entries(ent[group] || {{}});
    if (!items.length) return `<div class="muted">${{group}}：暂无登记</div>`;
    return `<div><b>${{group}}</b>：` + items.map(([id, obj]) => {{
      const detail = group === 'actors'
        ? [obj.voice_profile?.tone_notes, obj.voice_profile?.ref_audio_path ? `干声:${{obj.voice_profile.ref_audio_path}}` : ''].filter(Boolean).join(' · ')
        : group === 'props' ? JSON.stringify(obj.states || {{}}) : (obj.angle_plates || []).join(',');
      return `<span class="pill">${{esc(id)}} · ${{esc(obj.name || '')}} ${{detail ? '(' + esc(detail) + ')' : ''}}</span>`;
    }}).join(' ') + '</div>';
  }}).join('');
  document.querySelector('#entitiesBox').innerHTML = `<h3>实体资产档案（Actors / Spaces / Props）</h3>${{entHtml}}`;

  document.querySelector('#ledgerGrid').innerHTML = units.map(u => `
    <article class="card ${{u.dirty ? 'dirty' : ''}}">
      <h3><span>${{esc(u.id)}}</span><span class="pill ${{statusPillClass(u.review_status)}}">${{esc(u.review_status)}}</span></h3>
      <div class="pills">
        <span class="pill">${{esc(u.layer)}}</span>
        <span class="pill ${{statusPillClass(u.lint_status)}}">lint:${{esc(u.lint_status)}}</span>
        <span class="pill">版本数:${{(u.versions || []).length}}</span>
        ${{u.approved_version ? `<span class="pill ok">定稿:${{esc(u.approved_version)}}</span>` : ''}}
        ${{u.dirty ? `<span class="pill warn">dirty</span>` : ''}}
      </div>
      ${{(u.depends_on || []).length ? `<div class="muted">依赖：${{esc(u.depends_on.join(', '))}}</div>` : ''}}
      ${{u.review_note ? `<div class="muted">批注：${{esc(u.review_note)}}</div>` : ''}}
    </article>
  `).join('');
}}

function renderScriptRoom() {{
  const m = state.manifest;
  const sp = state.script_pack || {{ exists: false, content: '', has_body: false }};
  const locked = Boolean(m.project.script_locked);
  const refVids = state.reference_videos || [];
  const sheets = state.contact_sheets || [];
  const mb = state.moodboard || [];

  const tb = [
    `<span class="pill ${{locked ? 'ok' : 'warn'}}">${{locked ? '✅ 已锁本' + (m.project.script_locked_at ? ' · ' + esc(m.project.script_locked_at.slice(0, 16).replace('T', ' ')) : '') : '⏳ 待导演审阅锁本'}}</span>`,
    !locked && sp.has_body ? `<button class="btn-ok" id="lockScriptBtn" onclick="lockProjectScript()">🔒 确认并锁本（进入阶段 0 出图）</button>` : '',
    `<button onclick="toggleScriptEdit()">${{scriptEditMode ? '👀 返回排版阅读' : '✏️ 在线微调剧本'}}</button>`,
    scriptEditMode ? `<button class="btn-accent" onclick="saveProjectScript()">💾 保存剧本修改</button>` : '',
    `<button onclick="copyText(state.script_pack?.content || '', '已复制完整剧本原文')">📋 复制剧本原文</button>`,
  ].filter(Boolean).join('');
  document.querySelector('#scriptToolbar').innerHTML = tb;

  const hasSidebar = true;
  const mainCard = scriptEditMode
    ? `<div class="card">
        <h3><span>编辑剧本包 · 01_script_pack.md</span><span class="muted">保存后直接生效</span></h3>
        <textarea id="scriptEditorBox" class="script-editor">${{esc(sp.content || '')}}</textarea>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button onclick="toggleScriptEdit()">取消</button>
          <button class="btn-accent" onclick="saveProjectScript()">💾 保存修改</button>
        </div>
      </div>`
    : `<div class="card">
        ${{sp.has_body
          ? `<div class="md-doc">${{renderMarkdown(sp.content)}}</div>`
          : `<div class="muted" style="padding:24px 0;text-align:center">当前尚未起草剧本正文。在对话框聊完故事创意，或在右侧上传对标参考视频，定稿剧本包就会直接排版展示在这里。</div>`}}
      </div>`;

  const sideCards = [];
  if (refVids.length || !isOffline()) {{
    const refList = refVids.map(v => `<div>
        ${{hasPlayableVideo(v.file) ? `<video controls playsinline preload="metadata" style="width:100%;max-height:240px;background:#000;border-radius:7px" src="${{fileUrl(v.file)}}"></video>` : `<div class="muted" style="padding:8px 10px;background:#0c1018;border:1px solid var(--line);border-radius:7px">原片已建档（查看下方拉片接触表对照逐镜画面）</div>`}}
        <div class="muted" style="margin-top:4px">${{esc(v.name)}} ${{v.size_bytes ? '· ' + formatBytes(v.size_bytes) : ''}}</div>
      </div>`).join('');
    const refUpload = isOffline() ? '' : `<div class="dropzone" id="refVideoDropzone" style="margin-top:${{refVids.length ? '10px' : '0'}}" onclick="document.getElementById('refVideoInput').click()" ondragover="dragOver(event,this)" ondragleave="dragLeave(this)" ondrop="dropReferenceVideo(event,this)">
        <div>${{refVids.length ? '➕ 追加 / 替换对标参考视频' : '🎬 拖拽或点击上传对标参考视频'}}</div>
        <div class="muted" style="margin-top:4px">支持 MP4 / MOV / WebM / MKV，上传后自动拆解拉片接触表</div>
        <input type="file" id="refVideoInput" accept=".mp4,.mov,.webm,.mkv,video/*" style="display:none" onclick="event.stopPropagation()" onchange="uploadReferenceVideo(this.files?.[0]);this.value=''">
      </div>`;
    sideCards.push(`<div class="card">
      <h3><span>🎞️ 对标参考原片</span><span class="pill ${{refVids.length ? 'info' : ''}}">${{refVids.length ? refVids.length + ' 条' : '入口 A · 可选'}}</span></h3>
      ${{refList}}
      ${{refUpload}}
    </div>`);
  }}
  if (sheets.length || mb.length) {{
    const thumbs = [
      ...sheets.map(x => `<div class="mood-item" style="min-width:140px"><img src="${{fileUrl(x.file)}}" alt="${{esc(x.name)}}" data-zoom-src="${{esc(fileUrl(x.file))}}" data-zoom-caption="参考拆片接触表 · ${{esc(x.name)}}" onclick="openZoomEl(this)"><div class="muted">${{esc(x.name)}}</div></div>`),
      ...mb.map(x => `<div class="mood-item" style="min-width:140px"><img src="${{fileUrl(x.file)}}" alt="${{esc(x.name)}}" data-zoom-src="${{esc(fileUrl(x.file))}}" data-zoom-caption="情绪板 · ${{esc(x.name)}}" onclick="openZoomEl(this)"><div class="muted">${{esc(x.name)}}</div></div>`),
    ].join('');
    sideCards.push(`<div class="card">
      <h3><span>🧩 拉片接触表 &amp; 情绪板</span><span class="muted">点击放大对照</span></h3>
      <div class="mood-strip">${{thumbs}}</div>
    </div>`);
  }}
  sideCards.push(`<div class="card">
    <h3><span>🎬 导演审阅批注</span><span class="pill">${{locked ? '已定本' : '改稿 / 确认'}}</span></h3>
    <textarea id="scriptFeedbackNote" placeholder="写下你想调整的场景、角色性别或台词修改意见（例如：把第 4 组天台换成老书店，主角改成女性）…"></textarea>
    <div style="display:flex;flex-wrap:wrap;gap:8px">
      <button onclick="copyScriptFeedback()">📋 复制修改意见给 Agent</button>
      ${{!locked && sp.has_body ? `<button class="btn-ok" onclick="lockProjectScript()">✅ 满意，立即锁本</button>` : ''}}
    </div>
  </div>`);

  document.querySelector('#scriptContainer').innerHTML = `<div class="script-layout ${{hasSidebar ? '' : 'single-col'}}">
    <div>${{mainCard}}</div>
    ${{hasSidebar ? `<aside class="script-sidebar">${{sideCards.join('')}}</aside>` : ''}}
  </div>`;
}}

function videoStatusMeta(status) {{
  const map = {{
    approved: ['✅ 已通过', 'ok'],
    revise: ['✂ 需微调', 'warn'],
    reshoot: ['🔄 需重拍', 'err'],
    pending: ['⏳ 待审片', ''],
  }};
  return map[status] || map.pending;
}}

function renderVideos() {{
  const v = state.videos || {{ finals: [], clips: [], qa_sheets: [] }};
  const finals = v.finals || [];
  const clips = v.clips || [];
  const qa = v.qa_sheets || [];
  const scripts = state.video_scripts || [];
  const vlint = state.manifest?.last_video_lint || null;
  const tabBtn = document.querySelector('#tabVideos');
  if (tabBtn) {{
    const countLabel = finals.length || clips.length ? ` (${{finals.length}}成片/${{clips.length}}镜)` : '';
    tabBtn.textContent = `4. 视频成片放映厅${{countLabel}}`;
  }}

  const allItems = [...finals, ...clips];
  const approvedCnt = allItems.filter(x => x.review?.status === 'approved').length;
  const reviseCnt = allItems.filter(x => x.review?.status === 'revise').length;
  const reshootCnt = allItems.filter(x => x.review?.status === 'reshoot').length;

  const lintPill = vlint
    ? `<span class="pill ${{vlint.status === 'PASS' ? 'ok' : 'err'}}">视频提示词门禁：${{esc(vlint.status)}} (P0=${{vlint.p0}} / P1=${{vlint.p1}})</span>`
    : (scripts.length ? '<span class="pill">视频提示词门禁：未运行</span>' : '');

  document.querySelector('#videosToolbar').innerHTML = [
    `<span class="pill ok">通过 ${{approvedCnt}}</span>`,
    reviseCnt ? `<span class="pill warn">微调 ${{reviseCnt}}</span>` : '',
    reshootCnt ? `<span class="pill err">重拍 ${{reshootCnt}}</span>` : '',
    lintPill,
    `<button type="button" class="safe-toggle-btn" onclick="toggleSafeZone()">📐 视频安全区线框</button>`,
    !isOffline() && scripts.length ? `<button id="runVideoLintBtn" onclick="runVideoLint()">🔍 检查视频提示词门禁 (${{esc(scripts[0])}})</button>` : '',
    allItems.length ? `<button id="copyVideoSummary" class="btn-accent" onclick="copyVideoSummary()">📋 复制视频审片/返工单给 Agent</button>` : '',
  ].filter(Boolean).join('');

  if (vlint && (vlint.findings || []).length) {{
    document.querySelector('#videosLintBox').innerHTML = `
      <div class="card" style="margin-bottom:14px">
        <h3><span>🔍 视频提示词门禁报告 · ${{esc(vlint.file || '')}} (${{esc(vlint.model || '')}})</span><span class="pill ${{vlint.status === 'PASS' ? 'ok' : 'err'}}">${{esc(vlint.status)}}</span></h3>
        <div class="muted" style="max-height:180px;overflow:auto">
          ${{(vlint.findings || []).map(f => `<div><span class="pill ${{f.level === 'P0' ? 'err' : 'warn'}}">${{esc(f.level)}}</span> <strong>${{esc(f.unit_id || 'GLOBAL')}}</strong> [${{esc(f.rule_id)}}] ${{esc(f.message)}}</div>`).join('')}}
        </div>
      </div>`;
  }} else {{
    document.querySelector('#videosLintBox').innerHTML = '';
  }}

  const safeStyle = safeMarginStyle();
  const safeLbl = esc(safeLabelText());

  if (finals.length) {{
    document.querySelector('#videosFinalBox').innerHTML = finals.map(f => {{
      const st = f.review?.status || 'pending';
      const [stLabel, stCls] = videoStatusMeta(st);
      const cid = f.clip_id || f.name;
      const playable = hasPlayableVideo(f.file);
      return `
      <div class="video-theater" data-video-card="1" data-clip-id="${{esc(cid)}}">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
          <h3 style="margin:0;color:#ffe6ab">🎬 完整成片放映 · ${{esc(f.filename)}}</h3>
          <div class="pills">
            <span class="pill ${{stCls}}">${{stLabel}}</span>
            ${{f.size_bytes ? `<span class="pill">${{formatBytes(f.size_bytes)}}</span>` : ''}}
            ${{playable ? `<a href="${{fileUrl(f.file)}}" download="${{esc(f.filename)}}" style="color:var(--accent);font-size:12.5px;text-decoration:none;padding:2px 9px;border:1px solid var(--line);border-radius:99px">⬇ 下载 MP4</a>` : ''}}
          </div>
        </div>
        <div class="video-stage">
          ${{playable ? `<video controls playsinline preload="metadata" src="${{fileUrl(f.file)}}"></video>` : `<div class="muted" style="padding:36px 16px;text-align:center">高清原片请在侧栏视频产物卡片播放</div>`}}
          <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${{safeStyle}}"><span class="safe-label">${{safeLbl}}</span></div></div>
        </div>
        <div style="margin-top:10px;display:flex;flex-direction:column;gap:8px">
          <textarea class="vnote-input" placeholder="记录成片验收意见（如：00:25 字幕偏晚 0.2s、01:05 车铃切点很棒）…">${{esc(f.review?.note || '')}}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:8px">
            <button class="btn-ok" data-clip-id="${{esc(cid)}}" onclick="submitVideoReview(this, 'approved')">✅ 确认成片定稿</button>
            <button class="btn-warn" data-clip-id="${{esc(cid)}}" onclick="submitVideoReview(this, 'revise')">✂ 需后期微调</button>
            <button class="btn-err" data-clip-id="${{esc(cid)}}" onclick="submitVideoReview(this, 'reshoot')">🔄 需返工重剪</button>
          </div>
        </div>
      </div>`;
    }}).join('');
  }} else {{
    document.querySelector('#videosFinalBox').innerHTML = clips.length
      ? '<div class="card" style="margin-bottom:14px"><div class="muted">已生成下方单镜视频，合成整片后完整放映厅会自动出现在这里。</div></div>'
      : '<div class="card" style="margin-bottom:14px"><h3>🎬 视频成片放映厅</h3><div class="muted">本项目尚未生成阶段 4 动态视频。完成静态关键帧挑片解锁阶段 4 并开机出片后，完整成片、单镜视频与接缝质检图都会自动汇聚在这里在线放映与逐镜打分。</div></div>';
  }}

  if (clips.length) {{
    const groups = new Map();
    clips.forEach(c => {{
      const g = c.group || '单镜片段';
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(c);
    }});
    document.querySelector('#videosClipsBox').innerHTML = Array.from(groups.entries()).map(([gName, items]) => `
      <h3 style="margin:0 0 10px;color:var(--accent)">🎞️ ${{esc(gName)}} · 独立单镜审片（${{items.length}} 镜）</h3>
      <div class="video-grid">${{items.map(c => {{
        const st = c.review?.status || 'pending';
        const [stLabel, stCls] = videoStatusMeta(st);
        const cid = c.clip_id || c.name;
        const playable = hasPlayableVideo(c.file);
        const poster = playable ? null : clipPosterFile(c);
        const mediaHtml = playable
          ? `<video controls playsinline preload="metadata" src="${{fileUrl(c.file)}}"></video>`
          : (poster
              ? `<img src="${{fileUrl(poster)}}" alt="${{esc(c.name)}}" style="width:100%;max-height:220px;object-fit:contain;display:block;cursor:zoom-in" data-zoom-src="${{esc(fileUrl(poster))}}" data-zoom-caption="${{esc(cid)}} · 首帧参考" onclick="openZoomEl(this)">`
              : `<div class="muted" style="padding:28px 12px;text-align:center">片头/片尾卡 · 请看上方完整成片</div>`);
        return `
        <article class="card video-card" data-video-card="1" data-clip-id="${{esc(cid)}}">
          <h3>
            <span>${{esc(c.name)}}</span>
            <span class="pills">
              <span class="pill ${{stCls}}">${{stLabel}}</span>
              ${{c.duration_sec ? `<span class="pill">${{esc(c.duration_sec)}}s</span>` : ''}}
              <span class="pill">${{formatBytes(c.size_bytes)}}</span>
            </span>
          </h3>
          <div class="video-stage">
            ${{mediaHtml}}
            <div class="safe-overlay video-safe-overlay"><div class="safe-inner" style="${{safeStyle}}"><span class="safe-label">${{safeLbl}}</span></div></div>
          </div>
          ${{c.dialogue && c.dialogue !== '无' ? `<div style="font-size:12.5px;color:#ffe6ab">💬 ${{esc(c.dialogue)}}</div>` : ''}}
          <div class="muted">${{esc(c.file)}}${{c.camera_move ? ' · 运镜：' + esc(c.camera_move) : ''}}</div>
          <textarea class="vnote-input" style="min-height:46px" placeholder="写下本镜具体秒位问题（如：00:02.1 咬字略轻 / 手部轻微穿模）…">${{esc(c.review?.note || '')}}</textarea>
          <div style="display:flex;flex-wrap:wrap;gap:6px">
            <button class="btn-ok" data-clip-id="${{esc(cid)}}" onclick="submitVideoReview(this, 'approved')">✅ 通过</button>
            <button class="btn-warn" data-clip-id="${{esc(cid)}}" onclick="submitVideoReview(this, 'revise')">✂ 裁剪/调音</button>
            <button class="btn-err" data-clip-id="${{esc(cid)}}" onclick="submitVideoReview(this, 'reshoot')">🔄 需重拍</button>
          </div>
        </article>`;
      }}).join('')}}</div>
    `).join('');
  }} else {{
    document.querySelector('#videosClipsBox').innerHTML = '';
  }}

  document.querySelector('#videosQaBox').innerHTML = qa.length
    ? `<div class="card">
         <h3><span>🔍 接缝 / 字幕 / 逐秒抽帧审片拼图（${{qa.length}} 张）</span><span class="muted">点击大图核查</span></h3>
         <div class="mood-strip">${{qa.map(q => `
           <div class="mood-item" style="min-width:200px;max-width:260px">
             <img src="${{fileUrl(q.file)}}" alt="${{esc(q.name)}}" style="height:110px" data-zoom-src="${{esc(fileUrl(q.file))}}" data-zoom-caption="视频审片拼图 · ${{esc(q.name)}}" onclick="openZoomEl(this)">
             <div class="muted">${{esc(q.name)}}</div>
           </div>
         `).join('')}}</div>
       </div>`
    : '';
  syncSafeButtons();
}}

function render() {{
  renderHeader();
  const isEmpty = Boolean(state?.empty || !state?.manifest);
  document.querySelector('#emptyState').style.display = isEmpty ? 'block' : 'none';
  document.querySelector('#workspaceShell').style.display = isEmpty ? 'none' : 'block';
  if (isEmpty) return;
  renderScriptRoom();
  renderMoodboard();
  renderPromptDeck();
  renderReviewRoom();
  renderStoryboard();
  renderVideos();
  renderLedger();
  if (lastAutoTabSlug !== currentSlug) {{
    lastAutoTabSlug = currentSlug;
    scriptEditMode = false;
    const m = state.manifest;
    const unitCount = Object.keys(m.units || {{}}).length;
    const finalCount = (state.videos?.finals || []).length;
    if (!m.project.script_locked || unitCount === 0) activateTab('script');
    else if (state.phase4_ready && finalCount > 0) activateTab('videos');
    else activateTab('prompts');
  }}
  document.querySelector('#playerSafeInner').style.cssText = safeMarginStyle();
  document.querySelector('#lightboxSafeInner').style.cssText = safeMarginStyle();
  syncSafeButtons();
}}

function toggleScriptEdit() {{
  scriptEditMode = !scriptEditMode;
  renderScriptRoom();
}}

async function saveProjectScript() {{
  const content = document.querySelector('#scriptEditorBox')?.value || '';
  if (isOffline()) {{
    if (state?.script_pack) {{
      state.script_pack.content = content;
      state.script_pack.has_body = Boolean(content.trim());
    }}
    scriptEditMode = false;
    saveOfflineDraft();
    render();
    copyText(content, '💾 已暂存剧本修改并复制全文，可粘贴发给 Agent 同步落盘');
    return;
  }}
  const r = await fetch('/api/script', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ project: currentSlug, content }}),
  }});
  if (!r.ok) return toast('保存失败：' + (await r.text()));
  scriptEditMode = false;
  toast('💾 剧本包修改已保存');
  await load();
}}

async function lockProjectScript() {{
  if (isOffline()) {{
    if (state?.manifest?.project) {{
      state.manifest.project.script_locked = true;
      state.manifest.project.script_locked_at = new Date().toISOString();
    }}
    recomputePhase4Local();
    saveOfflineDraft();
    render();
    copyText(`《${{state?.manifest?.project?.title || ''}}》剧本已审阅确认，请正式锁本并启动阶段 0 定调。`, '✅ 已标记锁本并复制确认指令，发回对话即可立即开机');
    return;
  }}
  const r = await fetch('/api/lock-script', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ project: currentSlug }}),
  }});
  if (!r.ok) return toast('锁本失败：' + (await r.text()));
  toast('✅ 已正式锁本！请回到对话告诉我已锁本，马上启动阶段 0 定调');
  await load();
}}

function copyScriptFeedback() {{
  const m = state?.manifest;
  const note = document.querySelector('#scriptFeedbackNote')?.value?.trim() || '';
  const msg = note
    ? `## 剧本修改意见 · 《${{m?.project?.title || ''}}》(${{m?.project?.slug || ''}})\\n${{note}}`
    : `《${{m?.project?.title || ''}}》剧本已审阅确认，可以锁本并进入阶段 0 定调。`;
  copyText(msg, '已复制剧本审阅意见，可直接发给 Agent');
}}

function setPromptFilter(v) {{ promptFilter = v; renderPromptDeck(); }}
function setReviewFilter(v) {{ reviewFilter = v; renderReviewRoom(); }}
function copyUnitPrompt(id) {{ copyText(state.manifest.units[id]?.prompt || '', `已复制 ${{id}} 纯净提示词`); }}
function copyUnitPromptCn(id) {{ copyText(state.manifest.units[id]?.prompt_cn || '', `已复制 ${{id}} 中文对照`); }}

function buildAgentSummary() {{
  if (!state?.manifest) return '当前尚未选择剧目。';
  const m = state.manifest;
  const units = Object.values(m.units || {{}});
  const lines = [`## 挑片与返工摘要 · ${{m.project.title}} (${{m.project.slug}})`, `- 阶段4解锁状态：${{state.phase4_ready ? '已解锁' : '未解锁（阻塞：' + state.phase4_blockers.join(', ') + '）'}}`];
  const approved = units.filter(u => u.review_status === 'approved' && !u.dirty);
  const revise = units.filter(u => u.review_status === 'revise');
  const fallback = units.filter(u => u.review_status === 'fallback');
  const dirty = units.filter(u => u.dirty);
  lines.push(`- 已通过 (${{approved.length}})：${{approved.map(u => `${{u.id}}(${{u.approved_version}})`).join(', ') || '无'}}`);
  if (revise.length) {{
    lines.push('### 需单轮微调 (revise)');
    revise.forEach(u => lines.push(`- **${{u.id}}**：${{u.review_note || '（未填具体意见）'}}`));
  }}
  if (fallback.length) {{
    lines.push('### 需换法救场 (fallback)');
    fallback.forEach(u => lines.push(`- **${{u.id}}** [${{u.fallback_route || 'scribble'}}]：${{u.review_note || '（未填说明）'}}`));
  }}
  if (dirty.length) {{
    lines.push(`### 上游改版触发标脏 (dirty)：${{dirty.map(u => u.id).join(', ')}}`);
  }}
  return lines.join('\\n');
}}

function dragOver(e, el) {{ e.preventDefault(); el.classList.add('dragover'); }}
function dragLeave(el) {{ el.classList.remove('dragover'); }}
function dropImage(e, unitId, el) {{
  e.preventDefault();
  el.classList.remove('dragover');
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadImage(unitId, file);
}}

async function uploadImage(id, file) {{
  if (!file || isOffline()) return;
  const pv = document.querySelector(`#pv-${{CSS.escape(id)}}`)?.value || '';
  const mk = document.querySelector(`#mk-${{CSS.escape(id)}}`)?.value || '';
  const params = new URLSearchParams({{ unit_id: id, filename: file.name }});
  if (currentSlug) params.set('project', currentSlug);
  if (pv) params.set('parent_version', pv);
  if (mk) params.set('markup_file', mk);
  const r = await fetch('/api/upload?' + params.toString(), {{ method: 'POST', body: file }});
  if (!r.ok) return toast('上传失败：' + (await r.text()));
  const data = await r.json();
  toast(data.duplicate ? `${{id}} 已有相同内容图片（已跳过重复）` : `${{id}} 已归档为 ${{data.record.version}}`);
  await load();
}}

async function uploadMarkup(id, file) {{
  if (!file || isOffline()) return;
  const params = new URLSearchParams({{ unit_id: id, filename: file.name }});
  if (currentSlug) params.set('project', currentSlug);
  const r = await fetch('/api/upload-markup?' + params.toString(), {{ method: 'POST', body: file }});
  if (!r.ok) return toast('涂鸦上传失败：' + (await r.text()));
  toast(`${{id}} 已挂载 30s 涂鸦图`);
  await load();
}}

function dropReferenceVideo(e, el) {{
  e.preventDefault();
  el.classList.remove('dragover');
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadReferenceVideo(file);
}}

async function uploadReferenceVideo(file) {{
  if (!file || isOffline()) return;
  toast('正在上传并拆解对标视频，请稍候…');
  const params = new URLSearchParams({{ filename: file.name }});
  if (currentSlug) params.set('project', currentSlug);
  const r = await fetch('/api/upload-reference?' + params.toString(), {{ method: 'POST', body: file }});
  if (!r.ok) return toast('对标视频上传失败：' + (await r.text()));
  const data = await r.json();
  const frames = data.intake?.frames ? `，已自动拆出 ${{data.intake.frames}} 帧拉片接触表` : '';
  toast(`对标视频已上传：${{data.name}}${{frames}}`);
  await load();
}}

async function submitReview(id, status, version) {{
  const note = document.querySelector(`#note-${{CSS.escape(id)}}`)?.value || '';
  const fallbackRoute = status === 'fallback' ? (document.querySelector(`#fb-${{CSS.escape(id)}}`)?.value || 'scribble') : null;
  if (isOffline()) {{
    const u = state?.manifest?.units?.[id];
    if (!u) return;
    u.review_status = status;
    u.review_note = note;
    if (status === 'approved') {{
      u.approved_version = version || u.approved_version || (u.versions?.length ? u.versions[u.versions.length - 1].version : null);
      u.dirty = false;
      u.fallback_route = null;
    }} else if (status === 'fallback') {{
      u.fallback_route = fallbackRoute;
    }}
    recomputePhase4Local();
    saveOfflineDraft();
    render();
    toast(`${{id}} 已暂存为 ${{status}} · 审完点顶部「复制摘要给 Agent」即可同步`);
    return;
  }}
  const r = await fetch('/api/review', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ project: currentSlug, unit_id: id, status, version, note, fallback_route: fallbackRoute }}),
  }});
  if (!r.ok) return toast('保存失败：' + (await r.text()));
  toast(`${{id}} 已更新为 ${{status}}${{version ? ' (' + version + ')' : ''}}`);
  await load();
}}

async function runLint(mode) {{
  if (isOffline()) return toast('独立审片页已附最新门禁结果；需重跑时在对话里通知我即可');
  const r = await fetch('/api/lint', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ project: currentSlug, mode }}),
  }});
  const data = await r.json();
  toast(`门禁完成 (${{mode}})：${{data.status}} · P0=${{data.p0}} P1=${{data.p1}}`);
  await load();
}}

async function submitVideoReview(btn, status) {{
  const clipId = btn?.dataset?.clipId || '';
  const card = btn?.closest('[data-video-card]');
  const note = card?.querySelector('.vnote-input')?.value || '';
  if (isOffline()) {{
    const rec = {{ clip_id: clipId, status, note, updated_at: new Date().toISOString() }};
    if (!state.manifest.video_reviews) state.manifest.video_reviews = {{}};
    state.manifest.video_reviews[clipId] = rec;
    const v = state.videos || {{}};
    [...(v.finals || []), ...(v.clips || [])].forEach(item => {{
      if ((item.clip_id || item.name) === clipId) item.review = rec;
    }});
    saveOfflineDraft();
    render();
    toast(`${{clipId}} 已暂存为 ${{videoStatusMeta(status)[0]}} · 点上方「复制视频审片/返工单给 Agent」即可发回`);
    return;
  }}
  const r = await fetch('/api/video-review', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ project: currentSlug, clip_id: clipId, status, note }}),
  }});
  if (!r.ok) return toast('保存视频审片失败：' + (await r.text()));
  toast(`${{clipId}} 已标记为 ${{videoStatusMeta(status)[0]}}`);
  await load();
}}

async function runVideoLint() {{
  if (isOffline()) return toast('离线快照无法运行视频门禁');
  const r = await fetch('/api/lint-video', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ project: currentSlug }}),
  }});
  if (!r.ok) return toast('视频门禁运行失败：' + (await r.text()));
  const data = await r.json();
  toast(`视频门禁完成 (${{data.model}})：${{data.status}} · P0=${{data.p0}} P1=${{data.p1}}`);
  await load();
}}

function buildVideoAgentSummary() {{
  if (!state?.manifest) return '当前尚未选择剧目。';
  const m = state.manifest;
  const v = state.videos || {{ finals: [], clips: [] }};
  const all = [...(v.finals || []), ...(v.clips || [])];
  const approved = all.filter(x => x.review?.status === 'approved');
  const revise = all.filter(x => x.review?.status === 'revise');
  const reshoot = all.filter(x => x.review?.status === 'reshoot');
  const lines = [`## 视频审片与返工单 · ${{m.project.title}} (${{m.project.slug}})`];
  lines.push(`- 已通过 (${{approved.length}})：${{approved.map(x => x.clip_id || x.name).join(', ') || '无'}}`);
  if (revise.length) {{
    lines.push('### 需后期裁剪/调音微调 (revise)');
    revise.forEach(x => lines.push(`- **${{x.clip_id || x.name}}**：${{x.review?.note || '（未填具体秒位意见）'}}`));
  }}
  if (reshoot.length) {{
    lines.push('### 需单镜重拍 (reshoot)');
    reshoot.forEach(x => lines.push(`- **${{x.clip_id || x.name}}**：${{x.review?.note || '（未填重拍原因）'}}`));
  }}
  if (!revise.length && !reshoot.length) {{
    lines.push('- 当前无待返工片段，成片与单镜均已确认或待审。');
  }}
  return lines.join('\\n');
}}

function copyVideoSummary() {{
  copyText(buildVideoAgentSummary(), '已复制视频审片/返工单，可直接粘贴给 Agent');
}}

function openZoom(url, caption) {{
  document.querySelector('#lightboxImg').src = url;
  document.querySelector('#lightboxCaption').textContent = caption;
  document.querySelector('#lightbox').showModal();
  syncSafeButtons();
}}
function openZoomEl(el) {{
  openZoom(el.dataset.zoomSrc || '', el.dataset.zoomCaption || '');
}}

function showShot(i) {{
  if (!activeShots.length) return;
  cursor = (i + activeShots.length) % activeShots.length;
  const u = activeShots[cursor];
  const src = latestFile(u);
  document.querySelector('#playerImage').src = src ? fileUrl(src) : '';
  document.querySelector('#playerTitle').textContent = `[${{cursor + 1}}/${{activeShots.length}}] ${{u.id}} · ${{u.title || ''}}`;
  document.querySelector('#playerHud').textContent = `${{u.est_duration_sec || 2}}s · ${{u.shot_function || 'shot'}} · 运镜:${{u.planned_camera_move || 'locked'}} · 声桥:${{u.audio_bridge || 'none'}}${{u.cut_note ? ' · ' + u.cut_note : ''}}`;
  const dlg = document.querySelector('#playerDialogue');
  dlg.textContent = u.dialogue_excerpt || '';
  dlg.style.display = u.dialogue_excerpt ? 'block' : 'none';
  document.querySelector('#playerProgress').style.width = `${{((cursor + 1) / activeShots.length) * 100}}%`;
  clearTimeout(timer);
  const ms = Math.max(250, (Number(u.est_duration_sec || 2) * 1000) / speed);
  if (!paused) timer = setTimeout(() => showShot(cursor + 1), ms);
}}

document.querySelector('#projectSelect').onchange = e => load(e.target.value);
document.querySelector('#openNewProject').onclick = openNewProjectDialog;
document.querySelector('#emptyCreateBtn').onclick = openNewProjectDialog;
document.querySelector('#newProjectForm').onsubmit = async e => {{
  e.preventDefault();
  const title = document.querySelector('#npTitle').value.trim();
  const platform = document.querySelector('#npPlatform').value;
  const image_model = document.querySelector('#npModel').value;
  if (!title) return;
  const r = await fetch('/api/projects', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ title, platform, image_model }}),
  }});
  if (!r.ok) return toast('创建失败：' + (await r.text()));
  const created = await r.json();
  document.querySelector('#newProjectModal').close();
  toast(`已创建剧目《${{title}}》`);
  await load(created.slug);
}};

document.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => activateTab(b.dataset.tab));
document.querySelector('#safeToggle').onclick = toggleSafeZone;
document.querySelector('#playerSafeBtn').onclick = toggleSafeZone;
document.querySelector('#copyAgentSummary').onclick = () => copyText(buildAgentSummary(), '已复制挑片/返工摘要，可直接粘贴给 Agent');
document.querySelector('#copyAgentSummary2').onclick = () => copyText(buildAgentSummary(), '已复制挑片/返工摘要，可直接粘贴给 Agent');
document.querySelector('#runLintReady').onclick = () => runLint('ready');
document.querySelector('#runLintPlan').onclick = () => runLint('plan');
document.querySelector('#playAnimatic').onclick = () => {{
  if (!activeShots.length) return toast('本幕尚无可预演镜头');
  paused = false;
  document.querySelector('#pause').textContent = '暂停';
  document.querySelector('#player').showModal();
  showShot(0);
}};
document.querySelector('#pause').onclick = () => {{
  paused = !paused;
  document.querySelector('#pause').textContent = paused ? '继续' : '暂停';
  if (paused) clearTimeout(timer); else showShot(cursor);
}};
document.querySelector('#prev').onclick = () => showShot(cursor - 1);
document.querySelector('#next').onclick = () => showShot(cursor + 1);
document.querySelector('#speedSelect').onchange = e => {{ speed = Number(e.target.value) || 1; if (!paused) showShot(cursor); }};
document.querySelector('#closePlayer').onclick = () => {{ clearTimeout(timer); document.querySelector('#player').close(); }};

// Comparison Slider bindings
const cmpStageEl = document.querySelector('#compareStage');
function updateSplitFromPointer(e) {{
  const rect = cmpStageEl.getBoundingClientRect();
  if (!rect.width) return;
  applyCompareSplit(((e.clientX - rect.left) / rect.width) * 100);
}}
cmpStageEl.addEventListener('pointerdown', e => {{
  cmpDragging = true;
  cmpStageEl.setPointerCapture(e.pointerId);
  updateSplitFromPointer(e);
}});
cmpStageEl.addEventListener('pointermove', e => {{
  if (cmpDragging) updateSplitFromPointer(e);
}});
cmpStageEl.addEventListener('pointerup', () => {{ cmpDragging = false; }});
document.querySelector('#cmpRange').oninput = e => applyCompareSplit(e.target.value);
document.querySelector('#cmpLeftSel').onchange = renderComparePair;
document.querySelector('#cmpRightSel').onchange = renderComparePair;
document.querySelector('#cmpApproveLeft').onclick = async () => {{
  const v = document.querySelector('#cmpLeftSel').value;
  if (!cmpUnitId || !v) return;
  await submitReview(cmpUnitId, 'approved', v);
  document.querySelector('#compareModal').close();
  if (document.querySelector('#fastReviewModal').open) renderFastReviewCurrent();
}};
document.querySelector('#cmpApproveRight').onclick = async () => {{
  const v = document.querySelector('#cmpRightSel').value;
  if (!cmpUnitId || !v) return;
  await submitReview(cmpUnitId, 'approved', v);
  document.querySelector('#compareModal').close();
  if (document.querySelector('#fastReviewModal').open) renderFastReviewCurrent();
}};

// Fast-Review bindings
document.querySelector('#frPrev').onclick = () => {{ frIdx -= 1; frSelectedVer = null; renderFastReviewCurrent(); }};
document.querySelector('#frNext').onclick = () => {{ frIdx += 1; frSelectedVer = null; renderFastReviewCurrent(); }};
document.querySelector('#frApproveBtn').onclick = () => fastReviewAction('approved');
document.querySelector('#frReviseBtn').onclick = () => fastReviewAction('revise');
document.querySelector('#frFallbackBtn').onclick = () => fastReviewAction('fallback');
document.querySelector('#frCompareBtn').onclick = () => {{
  if (frUnits.length) openCompareModal(frUnits[frIdx]);
}};
document.querySelector('#frScribbleBtn').onclick = () => {{
  if (!frUnits.length) return;
  const id = frUnits[frIdx];
  const u = state?.manifest?.units?.[id];
  const vObj = (u?.versions || []).find(v => v.version === frSelectedVer);
  openScribble(id, vObj?.file || '');
}};

window.addEventListener('keydown', e => {{
  const playerDlg = document.querySelector('#player');
  if (playerDlg.open) {{
    if (e.code === 'Space') {{ e.preventDefault(); document.querySelector('#pause').click(); }}
    else if (e.code === 'ArrowLeft') {{ e.preventDefault(); showShot(cursor - 1); }}
    else if (e.code === 'ArrowRight') {{ e.preventDefault(); showShot(cursor + 1); }}
    else if (e.code === 'KeyS') {{ e.preventDefault(); toggleSafeZone(); }}
    else if (e.code === 'Escape') {{ clearTimeout(timer); }}
    return;
  }}
  const cmpDlg = document.querySelector('#compareModal');
  if (cmpDlg.open && !isTypingTarget(e.target)) {{
    if (e.code === 'ArrowLeft') {{ e.preventDefault(); applyCompareSplit(cmpSplit - 5); }}
    else if (e.code === 'ArrowRight') {{ e.preventDefault(); applyCompareSplit(cmpSplit + 5); }}
    else if (e.code === 'KeyS') {{ e.preventDefault(); toggleSafeZone(); }}
    return;
  }}
  const frDlg = document.querySelector('#fastReviewModal');
  if (frDlg.open && !isTypingTarget(e.target)) {{
    if (e.code === 'ArrowLeft' || e.code === 'KeyK') {{ e.preventDefault(); frIdx -= 1; frSelectedVer = null; renderFastReviewCurrent(); }}
    else if (e.code === 'ArrowRight' || e.code === 'KeyJ') {{ e.preventDefault(); frIdx += 1; frSelectedVer = null; renderFastReviewCurrent(); }}
    else if (e.code === 'KeyA') {{ e.preventDefault(); fastReviewAction('approved'); }}
    else if (e.code === 'KeyR') {{ e.preventDefault(); document.querySelector('#frNote')?.focus(); }}
    else if (e.code === 'KeyC' && frUnits.length) {{ e.preventDefault(); openCompareModal(frUnits[frIdx]); }}
    else if (e.code === 'KeyS') {{ e.preventDefault(); toggleSafeZone(); }}
  }}
}});

let scUnitId = null, scColor = '#ff3b30', scBgImg = null, scOps = [], scDrawing = null;
const scCanvas = document.querySelector('#scribbleCanvas');
const scCtx = scCanvas.getContext('2d');

function scPoint(e) {{
  const rect = scCanvas.getBoundingClientRect();
  return {{
    x: (e.clientX - rect.left) * (scCanvas.width / rect.width),
    y: (e.clientY - rect.top) * (scCanvas.height / rect.height),
  }};
}}

function scDrawArrow(ctx, x1, y1, x2, y2) {{
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const head = Math.max(14, Math.min(26, Math.hypot(x2 - x1, y2 - y1) * 0.28));
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(angle - Math.PI / 6), y2 - head * Math.sin(angle - Math.PI / 6));
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - head * Math.cos(angle + Math.PI / 6), y2 - head * Math.sin(angle + Math.PI / 6));
  ctx.stroke();
}}

function scRedraw() {{
  scCtx.fillStyle = '#ffffff';
  scCtx.fillRect(0, 0, scCanvas.width, scCanvas.height);
  if (scBgImg) scCtx.drawImage(scBgImg, 0, 0, scCanvas.width, scCanvas.height);
  const all = scDrawing ? [...scOps, scDrawing] : scOps;
  all.forEach(op => {{
    scCtx.strokeStyle = op.color;
    scCtx.lineWidth = Math.max(4, Math.round(scCanvas.width / 150));
    scCtx.lineCap = 'round';
    scCtx.lineJoin = 'round';
    if (op.tool === 'rect') {{
      scCtx.strokeRect(op.x1, op.y1, op.x2 - op.x1, op.y2 - op.y1);
    }} else if (op.tool === 'arrow') {{
      scDrawArrow(scCtx, op.x1, op.y1, op.x2, op.y2);
    }} else if (op.tool === 'pen' && op.pts?.length) {{
      scCtx.beginPath();
      scCtx.moveTo(op.pts[0].x, op.pts[0].y);
      op.pts.slice(1).forEach(pt => scCtx.lineTo(pt.x, pt.y));
      scCtx.stroke();
    }}
  }});
}}

function openScribble(unitId, relPath) {{
  scUnitId = unitId;
  scOps = [];
  scDrawing = null;
  scBgImg = null;
  const u = state.manifest.units[unitId];
  const srcRel = relPath || latestFile(u) || '';
  document.querySelector('#scribbleTitle').textContent = `🎨 30秒涂鸦定框 · ${{unitId}}`;
  if (srcRel) {{
    const img = new Image();
    img.onload = () => {{
      const scale = Math.min(720 / img.naturalWidth, 960 / img.naturalHeight, 1.5);
      scCanvas.width = Math.max(320, Math.round(img.naturalWidth * scale));
      scCanvas.height = Math.max(320, Math.round(img.naturalHeight * scale));
      scBgImg = img;
      scRedraw();
    }};
    img.src = fileUrl(srcRel);
  }} else {{
    const ratio = String(u?.aspect_ratio || state.platform?.aspect_ratio || '9:16');
    if (ratio === '9:16' || ratio === '3:4') {{
      scCanvas.width = 450;
      scCanvas.height = ratio === '9:16' ? 800 : 600;
    }} else {{
      scCanvas.width = 800;
      scCanvas.height = 450;
    }}
    scRedraw();
  }}
  document.querySelector('#scribbleModal').showModal();
}}

scCanvas.addEventListener('pointerdown', e => {{
  scCanvas.setPointerCapture(e.pointerId);
  const pt = scPoint(e);
  const tool = document.querySelector('#scTool').value;
  scDrawing = tool === 'pen' ? {{ tool, color: scColor, pts: [pt] }} : {{ tool, color: scColor, x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y }};
  scRedraw();
}});
scCanvas.addEventListener('pointermove', e => {{
  if (!scDrawing) return;
  const pt = scPoint(e);
  if (scDrawing.tool === 'pen') scDrawing.pts.push(pt);
  else {{ scDrawing.x2 = pt.x; scDrawing.y2 = pt.y; }}
  scRedraw();
}});
scCanvas.addEventListener('pointerup', () => {{
  if (!scDrawing) return;
  scOps.push(scDrawing);
  scDrawing = null;
  scRedraw();
}});

document.querySelector('#scColorRed').onclick = () => {{
  scColor = '#ff3b30';
  document.querySelector('#scColorRed').classList.add('active');
  document.querySelector('#scColorBlue').classList.remove('active');
}};
document.querySelector('#scColorBlue').onclick = () => {{
  scColor = '#2e8bff';
  document.querySelector('#scColorBlue').classList.add('active');
  document.querySelector('#scColorRed').classList.remove('active');
}};
document.querySelector('#scUndo').onclick = () => {{ scOps.pop(); scRedraw(); }};
document.querySelector('#scClear').onclick = () => {{ scOps = []; scRedraw(); }};
document.querySelector('#scSave').onclick = () => {{
  if (!scUnitId) return;
  if (isOffline()) {{
    const dataUrl = scCanvas.toDataURL('image/png');
    const key = `assets/markups/${{scUnitId}}_scribble_${{Date.now()}}.png`;
    if (EMBEDDED_ASSETS) EMBEDDED_ASSETS[key] = dataUrl;
    const u = state?.manifest?.units?.[scUnitId];
    if (u) {{
      if (!u.aux_inputs) u.aux_inputs = [];
      u.aux_inputs.push(key);
    }}
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `${{scUnitId}}_scribble.png`;
    a.click();
    document.querySelector('#scribbleModal').close();
    render();
    toast(`${{scUnitId}} 涂鸦已下载到本地，直接拖进对话框发给我即可按涂鸦精修`);
    return;
  }}
  scCanvas.toBlob(async blob => {{
    if (!blob) return toast('生成涂鸦失败');
    const params = new URLSearchParams({{ unit_id: scUnitId, filename: `${{scUnitId}}_scribble.png` }});
    if (currentSlug) params.set('project', currentSlug);
    const r = await fetch('/api/upload-markup?' + params.toString(), {{ method: 'POST', body: blob }});
    if (!r.ok) return toast('涂鸦保存失败：' + (await r.text()));
    document.querySelector('#scribbleModal').close();
    toast(`${{scUnitId}} 涂鸦已保存并挂载到参考槽`);
    await load();
  }}, 'image/png');
}};

load();
</script>
</body>
</html>
"""
