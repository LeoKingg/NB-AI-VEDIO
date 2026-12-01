# L1 实战观察本（`evolution/observations.md`）

> **定位与防火墙**：本文件是「**解法 → 经验 → 规范**」三阶晋升漏斗的 **L1 观察层**。
> - 凡在单次拍片踩坑中发现的临时解法、模型脾气或透视/文字避坑思路，**一律先记入本表观察，严禁直接修改 `skills/` 或 `registry/`**。
> - **晋升条件**：同一条观察必须在**不同镜头或不同项目稳定复现并验证有效 ≥ 3 次（`hits >= 3/3`）**，且满足 [`admission-policy.md`](admission-policy.md) 四维门槛后，才允许提报至 [`candidates.md`](candidates.md) 生成 `CAND-XXX`，经创作者明确拍板后合并入正式规范。
> - **状态枚举**：`hypothesis`（刚提出待验证）｜`observing`（已成功 1–2 次，继续攒证据）｜`ready-for-candidate`（满 3 次稳定复现，可提报）｜`promoted`（已转入 `candidates.md`）｜`discarded`（后续复测证伪或无明显收益，留档防重踩）。

---

## 当前观察条目

### `OBS-001`｜Nano Banana 2.1 禁用 `prop sheet / prop card` 等制片元词防印字穿帮
- **状态**：`observing`（验证进度：`1/3`）
- **涉及模型 / 环节**：`nano-banana-2.1`（Stage 0A 道具卡）
- **观察现象**：英文提示词写入 `film prop sheet` / `prop card` 后，模型将元标签直接印刷在明信片与档案簿画面中。
- **候选解法**：改为纯物理棚拍描述（`studio overhead photograph ... on a blank seamless matte medium-grey surface`），不出现 `sheet / card` 类制片元词。
- **验证记录**：
  1. `2026-12-01` · `old_table_life` · `V2-POSTCARD-16x9 v2`：移除元词重抽后画面纯净无印刷标签（有效）。

### `OBS-002`｜中国短剧调用 Nano Banana 2.1 生成纸质单据/档案须显式锁简体中文
- **状态**：`observing`（验证进度：`1/3`）
- **涉及模型 / 环节**：`nano-banana-2.1`（道具卡 & 含单据/药盒/体检单镜头）
- **观察现象**：英文提示词仅写“手写墨迹/档案簿”未显式指定中文排版时，模型默认生成英文手写体与拉丁字符，放在中国现实主义短剧中明显穿帮。
- **候选解法**：在英文提示词中用双引号显式锁死核心简体中文表头（如 `"人生档案"`、`"姓名：陈远"`）并声明 `authentic Chinese bureaucratic document aesthetic, handwritten Simplified Chinese characters`。
- **验证记录**：
  1. `2026-12-01` · `old_table_life` · `V2-STAMP-16x9 v3`：显式锁简体中文表头后，创作者暗房核对通过（有效）。

### `OBS-003`｜Nano Banana 2.1「固定空间母板 + 16:9 双视图角色卡」原位合成防歪桌
- **状态**：`hypothesis`（验证进度：`0/3` · 待 `HERO-LOOKDEV v4` 首测）
- **涉及模型 / 环节**：`nano-banana-2.1`（Stage 0B / Stage 1 多图合成）
- **观察现象**：以 3/4 斜角空间母板为图 1、叠加 16:9 双视图角色卡与 90° 俯拍道具卡生成中景时，按“重画新剧照”口径起笔会导致桌面被拉歪或掀翻。
- **候选解法**：
  1. 中景不混喂 90° 垂直俯拍道具卡；
  2. 改用纯原位编辑口径（`Edit Image 1 directly as the fixed background photograph...`）锁死图 1 原始透视；
  3. 显式指令仅提取双视图角色卡中的人物与衣物、忽略灰底与左右分屏排版；
  4. 严守正向空间描写，绝不写 `do not tilt / warp / flatten` 否定词。
- **验证记录**：
  - 待跑 `old_table_life` · `HERO-LOOKDEV v4` 验证。
