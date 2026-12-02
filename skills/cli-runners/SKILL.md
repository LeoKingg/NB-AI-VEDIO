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

## 2. Google Flow CLI（`gflow` · Nano Banana 2.1）
1. **1K 先行与 2K 放大熔断**：先出 1K 选定构图与透视；调用 `gflow image upscale` 若遇上游 `UiSelectorDriftError (rc=23)` 连续失败，立即触发熔断降级保留原生 `1376×768`（已高于阶段 4 默认 720p 要求），不死等阻塞主线。
2. **原子状态与单线程入账**：临时结果写 `.tmp` 后 `replace` 落盘，成图放入 `inbox/` 后单线程跑 `python studio.py ingest <slug>`。

## 3. 海外版 Dreamina CLI（`dreamina-canvas` · Seedance 2.5）
1. **禁止预建节点批跑 `node run`**：对预先建好的画布节点批跑 `node run` 会触发 **`code=7` 状态冲突**。
2. **标准提交姿势**：改用单镜或双镜 **`dreamina-canvas node edit video ... --run --credit-ceiling <上限>`** 一体化提交；开工前先报实价与到期积分，经创作者同意后再跑。

## 4. 剪映专业版粗剪草稿导出（加密草稿避坑）
1. **严禁手改 `draft_content.json`**：新版剪映专业版已对草稿主文件启用加密（首段密文 `EAJJGwx8...`）。
2. **统一用模板经 `uv` 生成**（保持主仓零第三方依赖）：
   - `uv run --with pyJianYingDraft skills/cli-runners/references/build_jianying_draft_template.py --slug <slug> --act 01 --draft-name "<片名>_E01粗剪"`
   - 模板自动读取 `manifest.json` 中 `video_reviews`，跳过 `reshoot` 弃用镜与 `_` 前缀废片；支持 `--hook-clip S10 --hook-start 8.017 --hook-dur 4.0` 插入主镜尾段截取的开场钩子与留白黑屏/收尾字卡。

## 5. Git / `gh` / Bridge 运维纪律
- **代理参数与合并复核**：本地 `git` / `gh` 撞 schannel/SSL 时显式附带 `-c http.proxy=http://127.0.0.1:7897`；`gh pr merge` 报本地拉取错不代表远程失败，必须用 `gh api` 复核 `merged:true`。
- **Bridge 与隧道探活**：判断公网桥存活**必须实测公网 `POST /mcp`**（不能只看本地进程在），过滤 `api.trycloudflare.com` 占位域名，无人工交互场景启用 `--mode=turbo`。
