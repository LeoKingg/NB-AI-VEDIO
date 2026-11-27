---
name: knowledge-scout
description: AI剧情短片制片系统原则7维护技能——定期外采与持续进化巡检员。负责执行规则卡保鲜检查、按权威信源白名单调研官方模型更新与高口碑开源/AI影视实战社区成果，按准入标准将精炼提案与拟淘汰旧条款写入 evolution/candidates.md，严格等待创作者明确批准后方可合入 registry/ 或 engine/。
---

# 原则 7：外采巡检与持续进化技能

本技能防止系统闭门造车，同时**铁腕防止知识库只增不减、重新膨胀成噪音堆**。

## 核心纪律
1. **信源白名单约束**：仅从 [`evolution/sources.json`](../../evolution/sources.json) 登记的官方更新日志与高口碑开源/影视实测社区采集信息，拒绝营销号与二手搬运。
2. **严格准入与防膨胀**：每条拟入库知识必须通过 [`evolution/admission-policy.md`](../../evolution/admission-policy.md) 四维准入检查，且模型核心 `guide.md` 严守 `≤120` 行预算（模板放进同目录 `recipes.md`）。
3. **人审批准制**：外采调研**只允许写入 [`evolution/candidates.md`](../../evolution/candidates.md)**，严禁未经创作者明确批准直接修改 `registry/` 或 `engine/`。

## 标准巡检工作流（4 步）
1. **保鲜期扫描**：后台执行 `python3 studio.py check-freshness`，列出超过 `stale_after_days` 的模型卡与平台预设。
2. **权威外采与实测核验**：针对过期卡片或创作者指定主题（如 Seedream 新版本、Dreamina CLI 能力、Nano Banana / GPT Image 更新、高价值电影镜头巧思），核验官方文档与可复现依据。
3. **写入待审候选池**：向 `evolution/candidates.md` 追加精炼提案，每条必填：发现日期与信源 URL、目标文件、准入 4 项验证结论、拟改动内容、**拟替换或淘汰的过时旧条款**、回滚说明与 `[PENDING]` 状态。
4. **批准合入与记账**：创作者明确批准后更新目标文件、刷新 `last_verified` 日期，并在 [`evolution/CHANGELOG.md`](../../evolution/CHANGELOG.md) 记录本次升级与淘汰摘要。
