---
name: cli-runners
description: 外部工具执行与运维运行手册（与创意三工位物理隔离）。统一收口 studio.py doctor/qa-sheet、gflow、dreamina-canvas、剪映加密草稿（pyJianYingDraft 模板）及 Git/Bridge 代理运维避坑，杜绝各剧目重复造一次性脚本。
---

# 外部工具执行与运维规范（`cli-runners`）

> 本手册仅承载**工程命令行与外部工具避坑**，不涉及剧本、构图或剪辑审美裁决。日常运行一律由对话 AI 代劳，严禁让创作者手动敲命令。

## 1. 环境体检与视觉 QA（零第三方核心依赖）
1. **Windows 解释器**：终端沙盒内一律用 `python`，**禁用 `py` 启动器**（防反复报错重试）。
2. **开工前置体检**：Stage 0A 前先跑 `python studio.py doctor [slug] --json` 核验 `ffmpeg`、外部 CLI、代理连通性与剧目 SSOT；遇失效沙箱代理（如 `127.0.0.1:57267`）立即切换至 `doctor` 探测到的可达 Clash 端口（如 `http://127.0.0.1:7897`）。
3. **50% 叠图与对比拼图**：禁止手写 PowerShell `System.Drawing` 或重复拷贝 `read_dims()`；统一调用：
   - `python studio.py qa-sheet --out <out.jpg> --images <img1> ... --base <master.jpg> --json`
   - 或 `--spec <spec.json>` 生成带 4×4 青色对齐网格的 50% 叠图/多镜对比表。

## 2. Google Flow & Dreamina 内置 Runner（禁止每片手写脚本）
1. **Google Flow 零积分多候选出图**：`python studio.py run-flow <slug> --layer hero|shot --act <XX> [--count 2..4]`（自动探测代理、`<=1 ref` 走直连、720p 默认免 2K 放大、自动批量入账与记录 `gflow_media_id`）。
2. **Dreamina 并行视频生成 & 零成本抽帧/干声**：
   - `python studio.py run-dreamina <slug> --file shots/E01.md --act 01 --quote-only` 报实价后再附 `--confirm-ceiling <N>` 并发上传+批量提交+聚合轮询+自动数学质检；
   - `python studio.py extract-tail <slug> <out/E00/S01.mp4> --unit <UNIT_ID>`（0.1s 零成本抽取过审片段尾帧接续下段）；
   - `python studio.py extract-voice <slug> <out/E01/S01.mp4> --actor <ACTOR_ID>`（零成本抽取并绑定角色干声）。

## 3. 双交付装配线 & 剪映会员配乐（严禁手改 `draft_content.json`）
1. **零付费音乐双交付**：严禁调用付费 AI 音乐生成；统一运行 `python studio.py assemble <slug> --act 01` 自动产出可播电影成片 `out/<slug>_E01_master.mp4`、`.srt` 字幕、`剪映会员配乐卡.md`，并同步调用 `pyJianYingDraft` 模板生成可编辑剪映草稿（支持可选本地免费 `--bgm <file>` 自动闪避混音）。
2. **手动剪映模板（可选微调）**：`uv run --with pyJianYingDraft skills/cli-runners/references/build_jianying_draft_template.py --slug <slug> --act 01 --draft-name "<片名>_E01粗剪"`（自动跳过 `reshoot` 与 `_` 废片，支持 `--bgm-file` / `--srt-file` / `--hook-clip`）。

## 5. Git / `gh` / Bridge 运维纪律
- **代理参数与合并复核**：本地 `git` / `gh` 撞 schannel/SSL 时显式附带 `-c http.proxy=http://127.0.0.1:7897`；`gh pr merge` 报本地拉取错不代表远程失败，必须用 `gh api` 复核 `merged:true`。
- **Bridge 与隧道探活**：判断公网桥存活**必须实测公网 `POST /mcp`**（不能只看本地进程在），过滤 `api.trycloudflare.com` 占位域名，无人工交互场景启用 `--mode=turbo`。
