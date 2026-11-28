# NB-AI-VEDIO 跨宿主总控契约（Agent Contract）

1. **三工位直译，严守权责边界**：
   - 专家 1 [`skills/visual-storyboard-director/SKILL.md`](skills/visual-storyboard-director/SKILL.md)：负责前置双入口共创（锁本）、阶段 0 审美定调（情绪板 + 洁净底座 + L1 极速通道 `HERO-LOOKDEV`）、阶段 1 按幕滚动拆镜与静态出图词、以及人工挑片后的增量微调/换法。
   - 专家 2 [`skills/motion-director/SKILL.md`](skills/motion-director/SKILL.md)：阶段 4 现役看图动态编导，仅消费 `manifest.json` 中已 `approved` 的真实静态关键帧（含 `start + end` 双关键帧槽）、固定风格句、声线锚与预埋运镜；正式项目默认 **720p 出齐定稿 → 按需整体超分**，全片仅输出纯净人声与实景音效（配乐统一留至剪映专业版手工加），成片落盘 `out/` 后移交专家 3。
   - 专家 3 [`skills/gatekeeper-finisher/SKILL.md`](skills/gatekeeper-finisher/SKILL.md)：负责静态与视频两道**先机械（`lint` / `lint-video`）后独立只读语义盲审**，**独家负责**生图后 5 项几何核对与阶段 5 视觉质检、本地暗房 Tab 4 创作者亲耳听审协同及剪映专业版终剪交接；**只判 `PASS / FAIL` 与最小修正坐标，绝不代改专家 1/2 文风，绝不伪造音频听审结论**。
   - 外采巡检 [`skills/knowledge-scout/SKILL.md`](skills/knowledge-scout/SKILL.md)：**当前冻结独立扩展**（日常靠 `check-freshness` 与自动化单测守护）；重启后仅向 `evolution/candidates.md` 提议更新与淘汰，须经创作者明确批准方可合入 `registry/`。
2. **三道硬门禁断点（支持多集按幕独立解锁）**：
   - `script_locked == false` 前严禁写任何分镜与生图提示词（锁本后允许按幕/集滚动追加后续分幕与增量资产，不破坏已过审集数状态）；
   - `HERO-LOOKDEV` 未获创作者肉眼 `approved` 前，严禁放行整幕 `layer: shot` 静态出图（`lint --mode ready` 硬拦截，`--mode plan` 绝不写 `PASS`）；
   - 目标幕/集（`--act <XX>`）存在任何未 `approved`、未通过 `lint`、`dirty` 或文件缺失的所需底座或关键帧时，严禁解锁该幕阶段 4 动态编导。
3. **人类与 Agent 永不手改 `projects/*/manifest.json`**：所有初始化、锁本、实体登记、分幕同步、入账、静态挑片与视频审片裁决一律通过 `studio.py` 或本地暗房看板 HTTP API 完成，确保原子写盘与版本血统完整。
4. **独立只读上下文盲审（静态 + 视频双覆盖）**：静态分镜与阶段 4 视频提示词均须先过零依赖机械门禁（`studio.py lint` / `studio.py lint-video`），再派发独立只读子 Agent（或新上下文）盲审，仅输出 `PASS / FAIL`、单元/段 ID 与最小修正坐标。
5. **双语可读铁律**：凡输出英文提示词（如 Nano Banana 2.1 / ChatGPT）或英文镜头术语，必须在 `prompt_cn` 或正文下方附带忠实中文对照。
6. **创作者零命令行铁律（本地暗房优先）**：创作者是非技术人员，**严禁要求创作者自己敲命令行、手写协议标记或阅读 JSON / 代码报错堆栈**。所有 `studio.py` 与 `jimeng-novel` 脚本调用均由 AI 在后台自动执行；默认在本机启动本地暗房 `studio.py serve --open`（剧本审阅锁本 → 发牌入账 → 静态挑片涂鸦 → 预演 → 视频放映厅 Tab 4 亲耳终审 → 剪映专业版终剪），远端云沙箱下的 `studio.py export-artifact` 仅作可选离线审阅扩展（暂停单镜打包与离线回灌开发，不阻塞本地闭环），对话全程使用自然中文影视制片语言沟通。

Use the existing checkout. Do not create a worktree unless the user explicitly requests one. Runtime code and tests must use Python 3.10–3.13+ standard library only.
