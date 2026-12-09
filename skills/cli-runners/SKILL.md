---
name: cli-runners
description: 外部工具执行与运维运行手册（与创意三工位物理隔离）。统一收口 studio.py doctor/qa-sheet、gflow、dreamina-canvas、剪映加密草稿（pyJianYingDraft 模板）及 Git/Bridge 代理运维避坑，杜绝各剧目重复造一次性脚本。
---

# 外部工具执行与运维规范（`cli-runners`）

> 本手册仅承载**工程命令行与外部工具避坑**，不涉及剧本、构图或剪辑审美裁决。日常运行一律由对话 AI 代劳，严禁让创作者手动敲命令。

## 1. 环境体检与双模式视觉 QA
1. **Windows 解释器**：终端沙盒内一律用 `python`，**禁用 `py` 启动器**（防反复报错重试）。
2. **开工前置体检**：Stage 0A 前先跑 `python studio.py doctor [slug] --json` 核验 `ffmpeg`、外部 CLI、代理连通性与剧目 SSOT；遇失效代理切换至 `doctor` 探测到的可达端口。
3. **双模式 `qa-sheet`（均自动绘制清晰镜号与版本号）**：
   - **同机位原位编辑镜**（`--base <master.jpg>`）：生成「50% 叠图 + 4×4 青色对齐网格」；
   - **跨机位 / 星型 / B 级镜**（不传 `--base`）：生成「纯并排对比拼图」，避免重影干扰人脸手指判读。

## 2. Google Flow & Dreamina 内置 Runner（禁止每片手写脚本）
1. **Google Flow 零积分波次出图与按需升 2K**：
   - `python studio.py run-flow <slug> --layer hero|shot --act <XX> [--count 2..4]`：自动按依赖分波次出图（先跑就绪首帧/星型镜，暂跳过待上游过审的尾帧/树状镜）、严格禁止回退未过审草图当参考、发送前校验模型参考上限；默认原生 **1K** 挑片，定稿过审后再按预算轨仅对选中版本单独执行 2K 升频。
2. **Dreamina 财务封顶并行出片 & 智能抽帧/干声**：
   - 先跑 `python studio.py run-dreamina <slug> --file shots/E01.md --act 01 --quote-only` 连网询实价并缓存报价单，经创作者同意后附 `--confirm-ceiling <总积分上限>`（整批总额递减核算、超额即停）并行提交；支持断点续跑防重复扣费、画幅/分辨率自动读剧目配置（含 `21:9` 与 `480p/720p/1080p`）、显式首尾帧参数槽及 `v1/v2` 防覆写留档；
   - `python studio.py extract-tail <slug> <out/E01/S01.mp4> --unit <UNIT_ID>`：在尾段 0.5s 内自动避开黑帧/运动糊帧，且强制最多连续接力 **2 代**；
   - `python studio.py extract-voice <slug> <out/E01/S01.mp4> --actor <ACTOR_ID>`：带静音/杂音校验与版本留存。

## 3. 双交付装配线 & 剪映专业版草稿（严禁手改 `draft_content.json`）
1. **一键双交付**：运行 `python studio.py assemble <slug> --act 01`（闸 4 硬卡口拦截未闭环片段，仅取各段唯一选定版本与无损裁剪区间），同步产出：
   - 直出预览成片 `out/<slug>_E01_master.mp4`（正字 `.srt` 字幕、人声响度均衡、可选落版字卡与本地 `--bgm` 自动侧链闪避）；
   - 剪映专业版可编辑草稿（兼容 Win/Mac 路径、适配 9:16/16:9/2.39:1 与竖屏全向安全区、接缝淡出、音乐循环与人声闪避、重导自动生成 `_修订2` 防覆写）；
   - 按本集高潮点与对白留白生成的动态 `剪映会员配乐卡.md`。
2. **手动剪映模板（可选微调）**：`uv run --with pyJianYingDraft skills/cli-runners/references/build_jianying_draft_template.py --slug <slug> --act 01 --draft-name "<片名>_E01粗剪"`。

## 4. Git / `gh` / Bridge 运维纪律
- **代理参数与合并复核**：本地 `git` / `gh` 撞 schannel/SSL 时显式附带 `-c http.proxy=http://127.0.0.1:7897`；`gh pr merge` 报本地拉取错不代表远程失败，须用 `gh api` 复核 `merged:true`。
- **Bridge 与隧道探活**：判断公网桥存活**必须实测公网 `POST /mcp`**（不能只看本地进程在），过滤 `api.trycloudflare.com` 占位域名，无人工交互场景启用 `--mode=turbo`。
