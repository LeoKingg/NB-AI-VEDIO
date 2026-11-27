---
name: knowledge-scout
description: AI剧情短片制片系统原则7维护技能——定期外采与持续进化巡检员。负责执行规则卡保鲜检查、按权威信源白名单调研官方模型更新与高价值影视/AI制片方法，将精炼提案与拟淘汰旧条款写入 evolution/candidates.md，严格等待创作者明确批准后方可合入 registry/ 或 engine/。
---

# 原则 7：外采巡检与持续进化技能

本技能防止系统闭门造车，同时**铁腕防止知识库只增不减、重新膨胀成噪音堆**。

## 核心纪律
1. **信源白名单约束**：仅从 [`evolution/sources.json`](../../evolution/sources.json) 登记的权威官方日志与经确认的社区信源采集信息，拒绝营销号与二手搬运。
2. **人审批准制**：外采调研**只允许写入 [`evolution/candidates.md`](../../evolution/candidates.md)**，严禁未经创作者明确勾选或口头批准直接修改 `registry/` 或 `engine/`。
3. **强制新陈代谢（防膨胀）**：每张模型 `guide.md` 软上限 **≤120 行**（见 `sources.json` 的 `max_guide_lines`）。每条新增提案必须明确声明是否**替换（Replace）或淘汰（Deprecate）**哪条旧经验；不能带来实测可验证收益的内容一律不入库。

## 标准巡检工作流（4 步）
1. **保鲜期扫描**：执行 `python3 studio.py check-freshness`，列出超过 `stale_after_days` 的模型卡与平台预设。
2. **权威外采验证**：针对过期卡片或创作者指定主题（如 Seedream 新版本、Dreamina CLI 参数变化、Nano Banana / GPT Image 更新、高价值镜头巧思），核验官方更新日志与可复用实测依据。
3. **写入暂存审定池**：向 `evolution/candidates.md` 追加精炼提案，每条必填：
   - 发现日期与官方/信源 URL；
   - 目标影响文件（如 `registry/models/seedream-5.5/guide.md` 或 `rules.json`）；
   - 拟新增/修订的最小改动内容；
   - **拟替换或淘汰的过时旧条款**；
   - 回滚说明与创作者状态标签（`[PENDING]`）。
4. **批准合入与记账**：创作者明确回复批准某条提案后，才执行文件更新、刷新对应卡片的 `last_verified` 日期，并在 [`evolution/CHANGELOG.md`](../../evolution/CHANGELOG.md) 记录本次升级与淘汰摘要。
