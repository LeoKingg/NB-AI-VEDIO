# NB-AI-VEDIO 跨宿主总控契约（Agent Contract）

1. **三工位直译，严守权责边界（小白制片监制模式）**：
   - 专家 1 [`skills/visual-storyboard-director/SKILL.md`](skills/visual-storyboard-director/SKILL.md)：负责前置共创锁本（体裁轨 + 预算轨 + 大白话气质意向）、**闸 2 两步走（视听样片盲选定两层双语风格锁与声线锚 → A 级底座与真 `HERO-LOOKDEV` 验光）**、A/B 资产双轨分级、一页式视觉节拍表拆镜与原生 1K 多候选出图。
   - 专家 2 [`skills/motion-director/SKILL.md`](skills/motion-director/SKILL.md)：阶段 4 现役看图动态编导，一键承接 Stage 1 装箱骨架与定稿真图，遵循 **8–15s / ≤3 镜 / ≤2 露脸说话人**连拍甜蜜区与**尾帧接力 ≤2 代**止损红线；支持 480p 试拍 / 720p 默认定稿 / 1080p 精品档，全片输出纯净人声与实景音效（严禁调用付费 AI 音乐生成）。
   - 专家 3 [`skills/gatekeeper-finisher/SKILL.md`](skills/gatekeeper-finisher/SKILL.md)：负责静态与视频两道按预算轨分流的机械与独立只读盲审（视频盲审 4 条去重）、生图后 4 条普适 Pixel QA 底线（**情绪张力优先于非关键背景洁癖**）、阶段 5 数学与视觉质检、Tab 4 亲耳听审与**双交付终剪**（直出预览 MP4 + 剪映可编辑草稿 + 动态配乐卡）。
   - 外部工具执行 [`skills/cli-runners/SKILL.md`](skills/cli-runners/SKILL.md)：收口内置薄执行器（`run-flow` / `run-dreamina` / `extract-tail` / `extract-voice` / `assemble`）、`doctor` / 双模式 `qa-sheet` 与剪映草稿模板，**严禁每片手写一次性 Python 脚本**。
   - 外采巡检 [`skills/knowledge-scout/SKILL.md`](skills/knowledge-scout/SKILL.md)：**当前冻结独立扩展**（日常靠 `check-freshness` 与自动化单测守护）。
2. **监制模式 4 闸门禁（支持多集按幕独立解锁与连载快通）**：
   - **闸 1（故事与双轨）**：`script_locked == false` 前严禁写分镜、摄影术语风格句或生图提示词；锁本前完成唯一一次综合剧作体检并选定**体裁轨（精品短片 / 60+ 集连载）**与**预算轨（默认 0 积分预览优先）**；锁本后封死手动覆写整本通道。
   - **闸 2（盲选定调 → A 级底座与真 HERO）**：`select-treatment` 仅锁两层中英风格句、导演基线、配乐词与 A 级声线锚（**严禁伪造 `HERO-LOOKDEV`**）；仅 A 级主角与主舞台建底座，合成真 `HERO-LOOKDEV` 过审方放行整幕分镜（连载续集可直接继承已有视觉底座快通）。
   - **闸 3（按幕四宫格静帧 + 试片）**：目标幕全部所需底座与关键帧 `approved`、`lint == PASS`、`dirty == false` 且文件落盘，按预算轨完成必需的定稿后 2K 升频，方解锁阶段 4（试片幕 `--act 00` 独立隔离解锁；60+ 集连载低风险常规镜全绿灯支持批量确认）。
   - **闸 4（成片听审、双交付与跨集交接）**：正式交付硬性拦截未闭环片段，创作者在 Tab 4 亲耳终审（连载无对白空镜全绿灯支持批量确认）后，`studio.py assemble` 仅取每段选定版本与无损裁剪区间产出双交付并落盘交付回执与下集交接基线（支持受控小版本修订）。
3. **人类与 Agent 永不手改 `projects/*/manifest.json`**：所有状态变更一律通过 `studio.py` 或本地暗房 HTTP API 原子完成；`lint --mode plan` 纯内存只读绝不改写总账；上游改版全层递归标脏。
4. **独立只读盲审（按预算轨分档，静态 + 视频双覆盖）**：
   - **0 积分静帧**：`lint --mode ready` + 1 分钟越轴/漏译/正脸硬扫即直出，语义核对集中于出图后整批 Pixel QA；
   - **480p 试拍 / `--act 00` 视频**：过 `lint-video` + 真连网报价快通直出；
   - **付费生图 & 720p 正式扣费视频**：生成前派发独立只读子 Agent 盲审（只判坐标不代改文风），视频开机须过整批总积分硬封顶 `--confirm-ceiling`。
5. **双语可读 & 项目级宏复用**：英文提示词必附忠实 `prompt_cn`；底层成像锁、场次氛围与人物外貌支持项目级宏跨分幕自动共享；同机位原位编辑/尾帧豁免首句画风重画词。
6. **创作者零命令行铁律**：严禁要求创作者敲命令行或看 JSON/堆栈。所有后台命令由对话 AI 代跑，日常协同以 `studio.py serve --open` 暗房白板与自然中文沟通为主。
7. **上下文轻量化与只读看图隔离**：
   - 新会话优先执行 `python studio.py brief <slug> --role <director|motion|gatekeeper> --act <XX>` 获取精简简报；
   - 主对话 0 历史图滞留：每批（≤1 幕）合并派 1 个只读看图子 Agent 核验双模式 `qa-sheet`；Agent 自查 P0 硬伤只自主重抽 **1 轮**，第 2 轮仍不稳交暗房定夺。
8. **内置 Runner、单人主锚与工具收口**：
   - A 级角色默认独立干净单人定妆照（写实柔和定向单侧光 / 漫剧均匀结构光），默认原生 1K 挑片、过审后按需升 2K；
   - 仅 A 级主舞台做 2D 平面图与唯一精简版三分区 `00_geometry_fact_card.md`，B 级一次性空间免母板直出。
9. **先例与经验强约束，禁止临场发明未验证土法**：
   - 遇构图、连戏或画质问题优先查 `evolution/observations.md` 与模型卡 `guide.md/recipes.md`，严禁临场自创未验证土法（如 3D 白模偏方或空景底板顶替 `layer: shot` 首帧绕过闸门）。

Use the existing checkout. Do not create a worktree unless the user explicitly requests one. Runtime code and tests must use Python 3.10–3.13+ standard library only.
