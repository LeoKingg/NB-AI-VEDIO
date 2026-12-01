# Nano Banana 2.1 实战规则手册（双主力生图卡 · Google Flow 免费主力）

> **官方能力边界（2026-12 校准）**：Google `gemini-nano-banana-2.1` 与 Seedream 5.5 并列双主力。参考图硬上限 **14 张**（官方高保真分配上限：**最多 4 角色一致 + 最多 10 物体保真**，复杂场景按需分层、忌无序堆图）；支持 `1K / 2K / 4K`（默认 `1K`，2.1 已移除 `512px` 并修复宽画幅拼接伪影）及 `1:1 / 3:4 / 4:3 / 9:16 / 16:9 / 2:3 / 3:2 / 4:5 / 5:4 / 21:9 / 1:4 / 4:1 / 1:8 / 8:1`（不含 `9:21`）。所有英文提示词**必须在 `prompt_cn` 或正文下方附忠实中文对照**。模板见 [`recipes.md`](recipes.md)。

## 1. 主力/救场定位与 `Thinking` 三档调度
- **双定位**：① **模式 3 免费全流程主力**——经 `gflow-cli` 调度 Google Flow 批量产角色设定图、空间母板与分镜关键帧；② **复杂救场**——在非对称构图、精准短文字或单点精修连抽跑偏时接管。
- **`Thinking` 思考档位**：`minimal`（快速探索构图草图）｜`medium`（默认甜点档，日常出图与空间左右方位更稳）｜`high`（密集排版或多重约束叠加）。

## 2. 最佳英文写作法（摄影简报 + 语义正向描写）
用完整英文自然句写清 6 要素（禁 `8K / masterpiece` 空词，禁 UI/安全区/字幕区元词、中文教材外号与静帧运镜动词）：
1. **Job & Aspect**：点明画幅与物理留白（如 `A 16:9 widescreen contemporary Chinese realist film still...`）。
2. **Role per Image**：逐张写清参考图职责（含跨龄/换装骨相锚）。
3. **Subject & 2D Placement**：用平实名词与 2D 区块描述站位与朝向（如双视图 `On the left half... On the right half...`）。
4. **Semantic Negative Prompts（正向描写）**：用“那里真实可见什么”替代否定词，避免 `do not tilt/warp/add` 触发反向召回（如 `A plain, unmarked matte grey plaster wall stands behind her.`）。
5. **Optics, Motivated Light & Anti-Generic Casting**：写清焦段、物理光源与差异化骨相/生活微瑕，禁用美颜均值词。
6. **Quoted Exact Text**：画内短字放双引号 `""` 内，写明字体与落位，其余屏面正向描述为素净留白。

## 3. 官方三模式起手路由与 Keep-List 前置法则
严格区分“重新生成”与“原位编辑”，均以**强动词起手**：
- **模式 1｜文生图 / 跨景切特写重拍（T2I / Camera Reframe）**：叙事公式 `[Subject] + [Action] + [Location] + [Camera/Composition] + [Style]`；多图跨景重组（如全景切特写、换机位）用 `Create a new image by combining the elements from the provided images. Take [Image 1] and place it with [Image 2]...`，允许重排构图。
- **模式 2｜同机位原位编辑 / 语义遮罩（含首→尾帧链式派生）**：用 `Edit Image 1 directly...` 或 `Using the provided image...` 起手，**Keep-List 强制前置**——先列出须保持像素与几何不变的墙体、门窗、机位与光影，再写单一改动；**原位编辑前勿堆砌长段画风重画词**，防模型整间重画导致透视跑偏。
- **模式 3｜多轮分步迭代 + 细节重申**：复杂加人/换装/重打光拆步执行，每轮用文字重申需死锁的面部与服饰细节；仅作局部救场且影调微跳时，走 `bridge-to-seedream` 1 轮光学拉齐。

## 4. 已知边界与官方弱点避坑（Model Card 实证）
- **左右方位易错**：关键站位除写 `screen-left / screen-right` 外，**必绑定画面固定物理地标**（如靠近窗帘侧/挂钟墙侧），并优先用 `medium` 思考档。
- **极小文字易糊**：大中号短字精确率高（约 92.5%）；极小密排文字易糊，背景票据/书页宜按不可读手写笔迹处理，强排版精度需求可切 `Nano Banana Pro`（98.3%）。
- **参考图水印污染 & 尺寸忽略**：`--ref` 底图必须绝对无角标/水印（否则会被忠实重绘进成图）；纯文字物理尺寸（如房间英尺数）易被忽略，比例靠参照物与画面占比锁定。

## 5. Google Flow（`gflow-cli`）零积分调度 → Dreamina 导入闭环
- **代理与登录**：配置 `GFLOW_CLI_BROWSER_PROXY`（如 `http://127.0.0.1:7897`）与 `HTTP(S)_PROXY`，执行 `gflow auth login --browser chrome`。
- **1K 快验 → 2K 放大 → 0 积分回传**：串行跑 `gflow image t2i/i2i --model nano2.1 --aspect 16:9` 先出 `1K`（`1376×768`）验构图 → 挑定后 `gflow image upscale <mediaId> --scale 2k` 升 `2K`（`2752×1536`）→ 用 `dreamina-canvas resource upload` 0 积分导入画布供 Seedance 2.5 拍片；同片静帧尽量同源防影调打架。
