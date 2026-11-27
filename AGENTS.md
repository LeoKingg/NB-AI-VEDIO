# NB-AI-VEDIO 跨宿主总控契约（Agent Contract）

1. **三工位直译，严守权责边界**：
   - 专家 1 [`skills/visual-storyboard-director/SKILL.md`](skills/visual-storyboard-director/SKILL.md)：负责前置双入口共创（锁本）、阶段 0 审美定调（情绪板 + 实体底座 + `HERO-LOOKDEV` 试拍帧）、阶段 1 拆镜与静态出图词、以及人工挑片后的增量微调/换法。
   - 专家 2 [`skills/motion-director/SKILL.md`](skills/motion-director/SKILL.md)：M3 启用的看图动态编导，仅消费已 `approved` 的真实静态关键帧、声线锚与预埋运镜。
   - 专家 3 [`skills/gatekeeper-finisher/SKILL.md`](skills/gatekeeper-finisher/SKILL.md)：负责机械门禁与独立语义盲审（M1），以及成片质检与剪映收口（M3）；**只判 `PASS / FAIL` 与最小修正坐标，绝不代改专家 1 文风**。
   - 外采巡检 [`skills/knowledge-scout/SKILL.md`](skills/knowledge-scout/SKILL.md)：仅向 `evolution/candidates.md` 提议更新与淘汰，须经创作者明确批准方可合入 `registry/`。
2. **三道硬门禁断点**：
   - `script_locked == false` 前严禁写任何分镜与生图提示词；
   - `HERO-LOOKDEV` 未获创作者肉眼 `approved` 前，严禁铺开整幕静态出图；
   - 存在任何未 `approved`、未通过 `lint`、`dirty` 或文件缺失的镜头关键帧时，严禁解锁阶段 4 动态编导。
3. **人类与 Agent 永不手改 `projects/*/manifest.json`**：所有初始化、锁本、实体登记、分幕同步、入账与挑片裁决一律通过 `studio.py` 或本地暗房看板 HTTP API 完成，确保原子写盘与版本血统完整。
4. **独立只读上下文盲审**：语义盲审优先派发独立只读子 Agent（或新上下文），仅输出 `PASS / FAIL`、单元 ID 与最小修正坐标。
5. **双语可读铁律**：凡输出英文提示词（如 Nano Banana 2.1 / ChatGPT）或英文镜头术语，必须在 `prompt_cn` 或正文下方附带忠实中文对照。
6. **创作者零命令行铁律（导演优先交互）**：创作者是非技术人员，**严禁要求创作者自己敲命令行、手写协议标记或阅读 JSON / 代码报错堆栈**。所有 `studio.py` 脚本调用、项目初始化、锁本、同步、门禁与启动暗房看板均由 AI 在后台自动执行；对话全程使用自然中文影视制片语言沟通，暗房启动后直接给出可点击网址与大白话下一步指引。

Use the existing checkout. Do not create a worktree unless the user explicitly requests one. Runtime code and tests must use Python 3.10–3.13+ standard library only.
