---
name: knowledge-scout
description: AI剧情短片制片系统外采巡检技能（当前独立扩展已冻结）。日常由 studio.py check-freshness 与自动化单测 tests/test_docs_and_registry_integrity.py 守护注册表保鲜、正则与体积预算；后续如重启外采，仅向 evolution/candidates.md 提议更新与淘汰，须经创作者明确批准方可合入 registry/。
---

# 外采巡检与持续进化技能（当前冻结独立扩展）

> **当前状态：冻结独立外采扩展**。在系统用现役流程稳定交付至少 2–3 部完整短片前，不再扩建复杂外采治理模块；日常仅依赖 `python3 studio.py check-freshness` 与 `tests/test_docs_and_registry_integrity.py` 自动守护注册表保鲜度、正则合法性与文档体积预算。

## 保留的三条底线纪律（重启外采时严格遵守）
1. **信源白名单约束**：仅从 [`evolution/sources.json`](../../evolution/sources.json) 登记的官方更新日志与实测信源采集，拒绝二手搬运。
2. **严守体积与淘汰红线**：新增条款必须标明拟替换或淘汰的旧条款，核心 `guide.md` 严守 `≤120` 行与字节预算（已由自动化单测硬校验）。
3. **人审批准与权限边界**：外采调研**只允许写入 [`evolution/candidates.md`](../../evolution/candidates.md)**，严禁未经创作者明确批准直接修改 `registry/`，亦不得越权改写 `skills/` 或 `engine/`（对齐 [`AGENTS.md`](../../AGENTS.md)）。
