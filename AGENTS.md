# NB-AI-VEDIO 跨宿主总控契约（Agent Contract）

1. **三工位直译，严守权责边界**：
   - 专家 1 [`skills/visual-storyboard-director/SKILL.md`](skills/visual-storyboard-director/SKILL.md)：负责前置双入口共创（锁本）、阶段 0 审美定调（情绪板 + 洁净底座 + L1 极速通道 `HERO-LOOKDEV`）、阶段 1 按幕滚动拆镜与静态出图词、以及人工挑片后的增量微调/换法。
   - 专家 2 [`skills/motion-director/SKILL.md`](skills/motion-director/SKILL.md)：阶段 4 现役看图动态编导，仅消费 `manifest.json` 中已 `approved` 的真实静态关键帧（含 `start + end` 双关键帧槽）、固定风格句、声线锚与预埋运镜；正式项目默认 **720p 出齐定稿 → 按需整体超分**，全片仅输出纯净人声与实景音效（配乐统一留至剪映专业版手工加），成片落盘 `out/` 后移交专家 3。
   - 专家 3 [`skills/gatekeeper-finisher/SKILL.md`](skills/gatekeeper-finisher/SKILL.md)：负责静态与视频两道**先机械（`lint` / `lint-video`）后独立只读语义盲审**，**独家负责**生图后「5 项几何 + 5 项 I2V 起手帧排雷」核对与阶段 5 视觉质检、本地暗房 Tab 4 创作者亲耳听审协同及剪映专业版终剪交接；**只判 `PASS / FAIL` 与最小修正坐标，绝不代改专家 1/2 文风，绝不伪造音频听审结论**。
   - 外部工具执行 [`skills/cli-runners/SKILL.md`](skills/cli-runners/SKILL.md)：与创意三工位物理隔离的纯工程运行手册，统一收口 `doctor` / `qa-sheet`、`gflow`、`dreamina-canvas`、剪映加密草稿与 Git/Bridge 运维避坑。
   - 外采巡检 [`skills/knowledge-scout/SKILL.md`](skills/knowledge-scout/SKILL.md)：**当前冻结独立扩展**（日常靠 `check-freshness` 与自动化单测守护）；重启后仅向 `evolution/candidates.md` 提议更新与淘汰，须经创作者明确批准方可合入 `registry/`。
2. **三道硬门禁断点（支持多集按幕独立解锁）**：
   - `script_locked == false` 前严禁写任何分镜与生图提示词（锁本后允许按幕/集滚动追加后续分幕与增量资产，不破坏已过审集数状态）；
   - `HERO-LOOKDEV` 未获创作者肉眼 `approved` 前，严禁放行整幕 `layer: shot` 静态出图（`lint --mode ready` 硬拦截，`--mode plan` 绝不写 `PASS`）；
   - 目标幕/集（`--act <XX>`）存在任何未 `approved`、未通过 `lint`、`dirty` 或文件缺失的所需底座或关键帧时，严禁解锁该幕阶段 4 动态编导。
3. **人类与 Agent 永不手改 `projects/*/manifest.json`**：所有初始化、锁本、实体登记、分幕同步、入账、静态挑片与视频审片裁决一律通过 `studio.py` 或本地暗房看板 HTTP API 完成，确保原子写盘与版本血统完整。
4. **独立只读上下文盲审（静态 + 视频双覆盖）**：静态分镜与阶段 4 视频提示词均须先过零依赖机械门禁（`studio.py lint` / `studio.py lint-video`），再派发独立只读子 Agent（或新上下文）盲审，仅输出 `PASS / FAIL`、单元/段 ID 与最小修正坐标。
5. **双语可读铁律**：凡输出英文提示词（如 Nano Banana 2.1 / ChatGPT）或英文镜头术语，必须在 `prompt_cn` 或正文下方附带忠实中文对照。
6. **创作者零命令行铁律（本地暗房优先）**：创作者是非技术人员，**严禁要求创作者自己敲命令行、手写协议标记或阅读 JSON / 代码报错堆栈**。所有 `studio.py` 与 `jimeng-novel` 脚本调用均由对话 AI 代为执行；默认在本机启动���地暗房 `studio.py serve --open` 作为纯粹反馈白板（剧本审阅锁本 → 静态挑片涂鸦 → 预演 → 视频放映厅 Tab 4 亲耳终审 → 剪映专业版终剪），对话全程使用自然中文影视制片语言沟通。
7. **上下文轻量化、只读看图隔离与安全批处理**：
   - **主对话 0 历史图滞留（客观硬核对外包只读子 Agent）**：生图后的客观硬核对（5 项几何、50% 叠图防缩放、道具/服化/明信片/老花镜检查）一律派发独立只读子 Agent 按 [`skills/gatekeeper-finisher/references/semantic-audit-rubric.md`](skills/gatekeeper-finisher/references/semantic-audit-rubric.md) 的最小切片核验，仅回传精简文字表；主对话不在大批量核验中直接 `read_file` 留存历史图片。**主观电影审美微调与最终拍板**仍交创作者在本地暗房（`studio.py serve --open`）亲眼定夺，子 Agent 不越权做审美裁决。
   - **软红线 ~120k–150k 主动落盘切会话（磁盘即唯一真相源）**：上下文接近 120k–150k 或跨大阶段（改引擎 / 跑实验 / 批量出图）时，由 Agent **主动**将当前进度、最新资产版本及创作者口头拍板偏好增量落盘至 `projects/<slug>/HANDOFF.md`，再提醒创作者开干净新对话续跑；严禁把盯 Token 或手写交接单转嫁给创作者。
   - **削减串行微往返与严守门禁边界**：优先使用当前环境一次通过的 Python 解释器（Windows 沙盒下用 `python`，禁用 `py` 启动器）；修改分镜后优先用 `studio.py lint <slug> --file <path> --mode plan|ready` 一步原子完成 `sync + lint`；禁止用复杂 `python -c` 一行脚本替代 `edit_file`；**严禁**将未过检编辑与外部生图/视频生成打包进同一条无门禁命令。
   - **外部生图并发护栏**：严禁在一次性项目脚本里散落手写多线程并发；若未来引入受控并发，必须先做 2 路金丝雀风控验证并收口至单一复用 Runner（线程锁原子写状态文件 + 限流自动降级串行 + 汇合后单线程 `ingest`），且严禁默认启用到付费 2K / 视频生成阶段。
8. **开工锁轨、1 镜金丝雀与工具收口铁律**：
   - **开工锁轨**：Stage 0A 前先跑 `python studio.py doctor [slug]` 体检环境/代理/CLI 并锁死主力生图与视频通道模型；中途换轨必须通过 `studio.py set-project` 同步更新 `manifest.json` 并对齐 `00_style_matrix.md`。
   - **1 镜金丝雀先行（Canary-First）**：凡启用新工艺、固定机位跨时段序列（≥3 镜）或新视频模型/档位，严禁直接整批并发或连跑；须先挑 **1 镜最高难样本**通过 50% 叠图 + I2V 排雷或单镜视频快检，再放行余下镜头。
   - **几何事实卡三分区**：《空间既定几何事实卡》强制拆分「静态建筑拓扑」「四角边缘防缩放地标（原位 Edit Keep-List 必点名）」「动态时间锚点（挂钟/日历/天色仅锁位置形制、禁锁读数，跨时段逐镜必填目标值）」。
   - **公共工具收口**：环境体检用 `studio.py doctor`，拼图与 50% 叠图用 `studio.py qa-sheet`，外部 CLI 与剪映粗剪导出走 [`skills/cli-runners/SKILL.md`](skills/cli-runners/SKILL.md)，禁止在剧目 `reference/` 重复复制代理、尺寸解析与 PowerShell 拼图脚本。

Use the existing checkout. Do not create a worktree unless the user explicitly requests one. Runtime code and tests must use Python 3.10–3.13+ standard library only.
