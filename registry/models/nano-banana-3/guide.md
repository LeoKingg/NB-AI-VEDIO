# Nano Banana 3 实战规则手册（双主力生图卡 · Google Flow 免费主力）

> **官方能力边界（2026-12-09 上线日一手文档校准）**：Google `gemini-nano-banana-3` 与 Seedream 5.5 并列双主力，**本仓默认思考档位为 `high`**。参考图硬上限 **14 张**（官方拆分上限：**高保真物体/场景最多 10 张 + 角色一致性最多 4 张**）；原生出图 `1K`（默认）/ `2K`，支持无损直升 `2K / 4K / 8K`（`8K` 需至少 `2K` 输入；不支持 `0.5K`/512px）；支持 14 种预设画幅（含 `16:9 / 9:16 / 21:9 / 1:4 / 4:1 / 1:8 / 8:1`）。所有英文提示词**必须在 `prompt_cn` 或正文下方附忠实中文对照**。模板见 [`recipes.md`](recipes.md)。

## 1. 主力定位与 `Thinking` 思考档位（默认 `high`）
- **双定位**：① **0 积分免费全流程主力**——经 Google Flow（`gflow`）批量产角色设定图、空间母板与分镜关键帧；② **精准局部编辑与救场**——支持提示词局部改、双图涂鸦标注改、硬二值蒙版改、原生透明底抠图与 3–6 层对齐图层拆解。
- **`Thinking` 思考档位**：支持 `minimal` / `medium` / `high`，**本仓默认统一启用 `high`**（密集构图、空间左右方位、多参考图角色一致性与对齐图层拆解最稳）；仅在快速摸索草图且追求极限速度时手动降到 `medium` 或 `minimal`。

## 2. 官方四大写作铁律（2026-12-09 提示词指南）
1. **每次编辑末尾必带 Keep Clause（锁定句）**：逐项点名不可变元素，并以 `Change nothing else.` 收尾（例如 `Keep the architecture, lighting, rug, and camera angle unchanged. Change nothing else.`）。
2. **单轮只改一个明确目标**：按位置（`the pendant lamp on the left`）、图号（`Image 2`）或彩标（`circled in red`）指向单一对象，避免一轮塞进换衣 + 换景 + 改表情三件事。
3. **涂鸦改图必用「双图法」**：同时传入 **Image 1（干净原图）+ Image 2（涂鸦标注图）**，在提示词中写清每种颜色标记的含义，并显式写 `Remove all drawn marks` + Keep Clause，防止红线像素渗色到主体边缘。
4. **从过审母图 1–2 跳分支，最后再升频**：草图与挑片一律在 `1K–2K` 完成，衍生镜头从最清晰的过审母图 1–2 跳分叉（避免长链条多轮漂移），定稿后再对唯一选中版本执行无损升频（`2K / 4K / 8K`）。

## 3. 摄影简报写法与三模式路由
- **叙事公式**：`[Subject] + [Action] + [Location/context] + [Composition] + [Style/specs]`；用具体肌理/光线/毛孔/织物褶皱替代 `8K / masterpiece` 空词。
- **正向描写为主 + 极短硬排除**：优先正向描写空景（`empty cobblestone street` 而非 `no cars`），短否定仅留给干净排除（`no logos, no watermarks`）或明确移除（`remove the mug`）。
- **模式 1｜文生图 / 跨景重拍（Reframe）**：以强重构动词起手（`Create a new image by combining...` / `Combine the provided images into a...`），避免 `Image 1 sets/provides...` 弱锁定导致模型退回广角。
- **模式 2｜同机位原位编辑（首→尾帧 / 局部修图）**：以 `Edit Image 1 directly...` 起手，**不堆砌整段画风重画词**，以 Keep Clause 锁死建筑/机位/光影。
- **模式 3｜原生透明底与图层拆解**：透明底需避免提及 `checkerboard / white background / solid background`；图层拆解需逐层命名、保持原画幅并开启 `high` 思考防偏移。

## 4. Google Flow 调度与升频闭环
- `studio.py run-flow` 默认向 `gflow` 传入 `--thinking-level high`；当本机 `gflow-cli` 升级支持 `nano3` 时自动走 `--model nano3`，在旧版 `gflow-cli` 下自动给出清晰提示并平滑兼容，定稿后再用 `studio.py upscale-2k` 仅对选中版本升频。
