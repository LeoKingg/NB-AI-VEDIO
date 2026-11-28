# Evolution Candidates（待创作者审批候选池）

> 遵循 [`evolution/admission-policy.md`](admission-policy.md) 原则 7：**未经创作者明确批准，以下条目严禁合入 `registry/`、`skills/` 或 `engine/`**。
> 批复方式：创作者只需回复“全部同意合入”或指定编号（如“同意 CAND-001~004，暂缓 CAND-005”），AI 即可自动落盘并更新 `CHANGELOG.md`。

---

## 本轮专项调研来源（2026-11-27 实采核验）

| 编号 | 信源 | 权威等级 | 发布 / 实测日期 | URL |
| :---: | :--- | :---: | :---: | :--- |
| S1 | BytePlus ModelArk — Dreamina Seedance 2.5 series prompt guide | 官方 | 2026-11-26 | https://docs.byteplus.com/en/docs/modelark/seedance-2-5-prompt-guide |
| S2 | 火山方舟 — Doubao Seedance 2.5 系列提示词指南（中文官方版） | 官方 | 2026-11-27 | https://ark.volcengine.com/region:cn-beijing/docs/seedance-2-5-prompt-guide |
| S3 | BytePlus / 火山方舟 — Dreamina / Doubao Seedance 2.0 系列提示词指南 | 官方 | 2026-11-24 | https://docs.byteplus.com/en/docs/modelark/seedance-2-0-prompt-guide |
| S4 | `jimeng-novel model describe` 实机参数探针（2.5 / 2.5_flash / 2.5_draft / 2.0_fast_vision） | 实机实测 | 2026-11-27 | 本地 CLI 实测 |
| S5 | Fuser & Runway — Seedance 2.5 Production Prompt Guides（含 480p/720p 实拍对比与长段实战案例） | 社区验证 | 2026-09-25 / 09-29 | https://fuser.studio/articles/seedance-2-5-prompt-guide ; https://runway.com/resources/seedance-2-5-prompt-guide |

---

## CAND-001 `[PENDING]` — 修正 Seedance 2.5 硬参数、防跨代混用漂移与锁定任务边界

- **目标文件**：[`registry/models/seedance-2.5/rules.json`](../registry/models/seedance-2.5/rules.json)、[`registry/models/seedance-2.5/guide.md`](../registry/models/seedance-2.5/guide.md)
- **依据信源**：S1、S2、S4
- **四维准入检查**：信源可追溯 ✅ ｜ 跨项目复现 ✅ ｜ 高增益防返工 ✅ ｜ 防膨胀（`guide.md` 严控 ≤45 行）✅
- **拟改动内容**：
  1. **`rules.json` 参数纠偏**：将 `capabilities.max_prompt_chars` 由 `5000` 更正为 **`15000`**（S4 实测 `Seedance_2.5` / `Seedance_2.5_flash` / `Seedance_2.5_draft` 均为 15000 字上限，避免长段 30s 多镜连拍被误拦）；新增能力声明 `supports_timestamps: true`、`supports_multiview_ref: true`、`supports_extension: true`、`recommended_v2v_output_format: "mov"`。
  2. **同片防美学漂移硬红线（纠正现行误区）**：S1/S2 官方 FAQ 明确指出 **Seedance 2.5 与 2.0 美学风格偏好差异显著，同图同词会出明显不同影调/质感**；因此同一部成片内如需降本省分，**只能下沉到 2.5 同族的 `Seedance_2.5_flash` 或 `Seedance_2.5_draft`**，严禁混拼 2.0 与 2.5（若须在 2.5 续写 2.0 旧镜头，应将 2.0 成片作为延长任务输入并选 `mov` 输出保风格）。
  3. **有锁定 vs 无锁定任务分类与素材最优甜区**：补充 `guide.md` 精简表——
     - **有锁定任务**（编辑 / 首尾帧 / 延长）：严格锁定画幅（`ratio=adaptive`），编辑任务锁定原片时长（`duration=-1`，2.5 原片编 2.5 误差 0s，非 2.5 原片最大 ±0.3s），必须带明确触发词且推荐 `mov` 输出；
     - **无锁定任务**（全模态参考 / 宫格分镜 / 多关键帧）：自由时长与画幅（原生支持 `[0.4, 2.5]`）；
     - **最优素材甜区（非硬上限）**：人物图 1–8 主体（多视图仅限 1–5 主体，超 5 主体须拆单视角独立图）、音视频参考 1–5 主体且单段 5–10s、视频编辑原片 ≤20s 配 1–5 参考图、宫格线稿 ≤15 格且无文字。
- **拟替换 / 删除的过时旧条款**：
  - 删除 [`registry/models/seedance-2.5/guide.md`](../registry/models/seedance-2.5/guide.md) 第 15 行中的 `或 seedance-2.0`（防止同片混代导致影调断裂）；
  - 替换 [`registry/models/seedance-2.5/rules.json`](../registry/models/seedance-2.5/rules.json) 第 18 行 `"max_prompt_chars": 5000` → `15000`。
- **迁移影响与回滚**：仅收紧跨代混用建议并放宽 2.5 字数上限，零破坏现有项目；回滚仅需 `git revert`。

---

## CAND-002 `[PENDING]` — 新建 Seedance 2.5 实战配方库 `recipes.md`（与薄 `guide.md` 物理分离）

- **目标文件**：新建 `registry/models/seedance-2.5/recipes.md`（参考 [`registry/models/seedream-5.5/recipes.md`](../registry/models/seedream-5.5/recipes.md) 架构，按场景按需查阅，不占常驻上下文）
- **依据信源**：S1、S2、S5
- **四维准入检查**：信源可追溯 ✅ ｜ 跨项目复现 ✅ ｜ 高增益防返工 ✅ ｜ 防膨胀（独立按需文件，不撑大 `guide.md`）✅
- **拟写入的 6 大核心配方与正反例**：
  1. **官方四段式长镜结构（10–30s 同场多镜连拍）**：
     - `【统一风格与约束】` → `【参考素材映射清单】（按角色首次出场顺位上传编号，1 对 1 绑图与声纹，严禁只靠图内文字写名字）` → `【一句话总纲 + 人物相对身高与左右站位锚】` → `【连续无断档整数秒时间轴 镜头N｜0s-3s / 3s-7s…（黄金单拍 6–8s，收尾 3–4s，严禁 0-3s 跳 5-6s 断档或高频亚秒抖动）】` → `【贯穿一致性与纯实景声收尾】`；
     - 含 **30s 长片防人物漂移技巧**（每 2–3 拍简短复述核心外观锚点）、**超 4s 单拍复合运镜**（2.5 可在单拍内做跟拍+环绕，不必机械切镜）、**小众镜头术语 `[术语 + 画面结果]` 写法**（如移焦/擦除转场写清第几秒触发与方向）及 **`V.O.` 闭唇内心独白配方**。
  2. **多主体防串脸 / 防双胞胎 / 防顺序错位配方**：
     - 按**首出场先后顺序**上传参考图并顺号绑定；同一物体多角度图必须显式写明「图1/图2/图3 为同一盏灯，画面中仅出现一盏」；参考视频已精准时只写「严格参考视频1的动作与运镜」，**不复述细节防语义打架**；多人场末尾附固定防分身约束句。
  3. **视频局部编辑 & 多机位重拍配方（`taskType=edit`）**：
     - 句式铁律：**范围 + 时间戳 + A→B 变化 + 明确保持不变项**；**直接点名「视频1」而非写「参考视频1」**（防被误判为普通全模态参考任务）；覆盖改口型对白/换表情/换局部动作/抹除杂物/换机位重拍，优先 `mov` 输出。
  4. **视频前/后延长与无缝过渡配方**：
     - 必须含显式触发词（「向后延长视频1 / 续写视频1前5秒」），支持接续同片风格并严控叠加次数（防劣化）。
  5. **线稿分镜 vs 多关键帧直驱 & 3D 粗白模驱动配方**：
     - 宫格线稿（≤15 格、极简火柴人/线稿、无文字）仅控剧情走势；需像素级严对齐分镜时改用**多独立关键帧直驱**（首句声明「按顺序将图片1至图片N作为关键帧」）；3D 白模参考优先**粗粒度几何体**而非精细模型，并写清「白模色块 → 角色参考图」映射。
  6. **表演外化、声学与高频故障修复清单**：
     - **情绪物理外化表**（少用抽象成语，用肩/眼/呼吸/手指细节）；
     - **强情绪防“瞳孔发光”**：将「狂热膜拜 / 极度惊骇」改写为中性强度词并附「正常人眼，眼睛不发光」；
     - **参考干声防偏音**：绑 `@音频N` 时**必须叠加音色文字描述**（如低沉浑厚带颗粒感的中年男声）且让台词情绪贴近参考干声；
     - **多音字/生僻字防读错**：台词提示词内可用同音常用字替代（仅在最终 `.srt` 字幕保留正确汉字）；
     - **严控无 BGM / 无字幕**：在允许的反向约束里并列同义词（无背景音乐、无配乐、无旋律；无字幕、无文字），且参考图本身先去净无关文字；横屏误出字幕概率显著低于竖屏。
- **拟替换 / 删除的过时旧条款**：无删除，新增与 `seedream-5.5/recipes.md` 对称的按需配方层。
- **迁移影响与回滚**：纯增量按需文档，零代码破坏；回滚删除文件即可。

---

## CAND-003 `[PENDING]` — 校准 Seedance 2.0 模型卡并补齐 `recipes.md`（与 2.5 精准划界）

- **目标文件**：[`registry/models/seedance-2.0/guide.md`](../registry/models/seedance-2.0/guide.md)、[`registry/models/seedance-2.0/rules.json`](../registry/models/seedance-2.0/rules.json)、新建 `registry/models/seedance-2.0/recipes.md`
- **依据信源**：S1、S3、S4、S5
- **四维准入检查**：信源可追溯 ✅ ｜ 跨项目复现 ✅ ｜ 高增益防返工 ✅ ｜ 防膨胀（`guide.md` ≤35 行）✅
- **拟改动内容**：
  1. **补齐 4 条官方证实的 2.0 独有硬边界**：
     - **不响应时间戳**：2.0 仅识别镜头序号（`分镜1 / Shot 1`），**严禁写 `0s-3s` 精确时间戳**（官方明确提示强行限定时长会导致生成异常）；
     - **不建议使用多视图/三视图角色卡**：2.0 易将多角度三视图误判为多人分身触发双胞胎，应拆成「纯正脸无表情大头照（占幅大、无背景干扰）+ 独立全身服装图」；
     - **单镜单运镜 + 4–5 素材甜区**：单镜只写 1 种基础运镜（同时推拉摇移显著降低稳定性）；全片多人场景单图超 4 人时先分组生图再图生视频；
     - **声画四符体系 & 延长接缝急救**：2.0 原生支持 `{台词}` / `<音效>` / `(音乐—我方禁用)` / `【字幕—我方禁用】`；若视频延长接缝跳帧，后期剪映标准裁切位为**前段尾裁 6 帧 + 后段头裁 1 帧**；多次延长人脸劣化时可先转纯白 3D 模型视频再续写。
  2. **`rules.json` 能力字段补充**：新增 `supports_timestamps: false`、`supports_multiview_ref: false`、`one_move_per_shot: true`。
- **拟替换 / 删除的过时旧条款**：替换 [`registry/models/seedance-2.0/guide.md`](../registry/models/seedance-2.0/guide.md) 末尾升级建议，明确「全片测试或独立 2.0 轻片可全程用 2.0，但正式 2.5 成片不要混插 2.0 片段」。
- **迁移影响与回滚**：不影响已归档的《圆缺》历史剧本；回滚仅需 `git revert`。

---

## CAND-004 `[PENDING]` — 将官方高频雷区沉淀为 `video_linter.py` 确定性机审规则

- **目标文件**：[`engine/video_linter.py`](../engine/video_linter.py)、[`registry/models/seedance-2.5/rules.json`](../registry/models/seedance-2.5/rules.json)、[`registry/models/seedance-2.0/rules.json`](../registry/models/seedance-2.0/rules.json)、[`tests/test_video_linter_and_post.py`](../tests/test_video_linter_and_post.py)
- **依据信源**：S1、S2、S3
- **四维准入检查**：信源可追溯 ✅ ｜ 跨项目复现 ✅ ｜ 高增益防返工（拍前 0 积分拦截）✅ ｜ 防膨胀（仅加 4 条高信噪比确定性检查）✅
- **拟新增机审规则**：
  1. `VID-20-TIMESTAMP`（**P1 预警**，仅 `seedance-2.0` 触发）：正文出现 `0s-3s` / `[0-2s]` / `0秒-3秒` 等精确时间区间时提醒「Seedance 2.0 不响应精确时间戳，建议改用镜头序号（镜头1/镜头2）」。
  2. `VID-25-TIMELINE-GAP`（**P0 阻断**，仅 `seedance-2.5` 使用时间戳写法时触发）：自动校验同一段内各时间戳区间是否连续递增、无断档（如 `0-3s` 直接跳 `5-8s`）且未超出总时长。
  3. `VID-EDIT-MISREF`（**P1 预警**）：含编辑/延长指令（「局部修改 / 替换 / 延长 / 续写」）却写了「参考视频1」而非直接点名「视频1」时预警防误分类。
  4. `VID-GLOW-EYE-CUE`（**P1 预警**，仅 `seedance-2.5`）：出现「狂热 / 极度惊骇 / 双眼放光」等已知易诱发瞳孔发光的极端情绪词且正文未声明「眼睛不发光 / 正常人眼」时提醒。
- **拟替换 / 删除的过时旧条款**：同步放宽 `seedance-2.5/rules.json` 的 `max_prompt_chars` 至 `15000`。
- **迁移影响与回滚**：对《圆缺》等存量 2.0 首帧单镜剧本 **0 误报**（无时间戳写法，全部继续 `PASS`）；回滚仅需 `git revert`。

---

## CAND-005 `[PENDING]` — 轻量化同步 `motion-director` 与 `video-audit-rubric` 索引

- **目标文件**：[`skills/motion-director/SKILL.md`](../skills/motion-director/SKILL.md)、[`skills/gatekeeper-finisher/references/video-audit-rubric.md`](../skills/gatekeeper-finisher/references/video-audit-rubric.md)
- **依据信源**：S1、S2、S3
- **四维准入检查**：信源可追溯 ✅ ｜ 跨项目复现 ✅ ｜ 高增益防返工 ✅ ｜ 防膨胀（严格净增 ≤8 行，详细语法留在 `recipes.md`）✅
- **拟改动内容**：
  1. `motion-director/SKILL.md`：在“必读真实输入”中注明按需查阅 `registry/models/<video_model>/recipes.md`；在选模与多参考路由补充「同片不混用 2.0/2.5」「多参考按首出场顺位绑定」「参考干声叠加音色文字描述」3 条精炼指针。
  2. `video-audit-rubric.md`：在阶段 4 盲审表补充检查「2.0 误用时间戳 / 2.5 时间轴断档 / 多人顺位错配 / 极端情绪词瞳孔发光风险」。
- **拟替换 / 删除的过时旧条款**：替换 `motion-director/SKILL.md` 第 39 行对长段连拍的笼统描述，改为指向新配方与连续整数秒时间轴规范。
- **迁移影响与回滚**：零破坏；回滚仅需 `git revert`。
