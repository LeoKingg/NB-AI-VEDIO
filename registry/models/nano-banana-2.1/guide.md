# Nano Banana 2.1 实战规则手册（Gemini 救场卡 · 兼 Google Flow 免费出图主力）

> **定位与官方能力边界**：Google `gemini-nano-banana-2.1`（高效率原生图文生成与对话式编辑模型），上限 **8–10 张参考图**，支持 `1K / 2K`，擅长**复杂空间构图理解、精准英文/短文本渲染、多角度重拍、跨龄图生图锁脸与自然语言单点精修**。所有英文提示词**必须在 `prompt_cn` 或正文下方附忠实中文对照**。标准模板见同目录 [`recipes.md`](recipes.md)。

## 1. 何时启用 Nano Banana 2.1？
- **救场场景**：Seedream 5.5 在极复杂非对称构图、特定透视转换、或画面含清晰短文字标牌/屏幕连抽 2 次跑偏，或需多轮精准单点精修（`Change only X`）时；
- **低成本批量出图（模式 3）**：通过本机 `gflow-cli` 调度 Google Flow 免费额度批量生产角色设定图、空间母板与分镜首帧，再 0 积分导入 Dreamina 画布供 Seedance 2.5 拍片。

## 2. 最佳英文写作法：摄影简报 + 正向空间描写
用完整英文自然句写清以下 6 要素（禁直接套用中文 Seedream 长段，禁写 `8K / masterpiece` 标签词，**严禁写入 UI、安全区、字幕区等平台元词或中文摄影外号**）：
1. **Job & Aspect（用途与物理留白）**：点明画幅并用物理画面留出空白，绝不写 UI/安全区字眼。
   - 示例：`A 16:9 widescreen contemporary Chinese realist casting sheet on a clean matte medium-grey backdrop.`
   - 中文：`一张 16:9 宽屏当代华语现实主义选角定妆设定图，纯净哑光中灰背景。`
2. **Role per Image（逐图分工）**：逐张明确参考编号职责（含跨龄/换装 `i2i` 骨相锁）。
   - 示例：`Image 1 is the actor's identity anchor: strictly preserve his facial bone structure, narrow monolids, and faint mole below the left cheekbone.`
   - 中文：`图1为演员骨相锚：严格保留其面部骨骼轮廓、略窄单眼皮与左颧骨下方极淡小痣。`
3. **Subject & 2D Placement（主体与 2D 落位）**：用平实名词和 2D 区块描述左右站位与朝向（如双视图设定图 `On the left half... On the right half...`）。
4. **Positive Space Description（正向空间描写）**：**用“那里有什么”代替否定句**。
   - 示例：`A plain, unmarked matte grey plaster wall stands behind her.`
   - 中文：`她身后是一面素净平整的哑光浅灰石膏墙。`
5. **Optics, Motivated Light & Anti-Generic Casting（焦段、动机光与反均码脸）**：写清焦段与物理光源方向；写实人物禁用笼统美颜均值词，写明具体骨相差异、生活微瑕与柔和定向单侧光（AI 漫剧按 `00_style_matrix.md` 替换笔触词）。
6. **Quoted Exact Text（精准短字锁定，如有）**：要渲染的短字放双引号里，写明字体、字号与屏幕内落位，并正向说明其余屏面保持素净暗色留白。

## 3. 对话式单点精修与回流主流程决策
- **单点精修公式**：上传上一版图，写 `Edit the attached image. Change only [one element]. Keep [explicit list of unchanged parts] exactly the same.`（中文：`编辑所附图片。仅修改[单一要素]，严格保持[明确列出的不变项列表]完全不变。`）
- **拍定后的双出口**：全片同走 Nano Banana 且影调统一 → 直接暗房锁定 `approved`；仅作局部救场且色调微跳 → 标记 `fallback` → `bridge-to-seedream` 回流 Seedream 5.5 做 1 轮光学拉齐。

## 4. Google Flow（`gflow-cli`）免费调度 → Dreamina 0 积分导入闭环
- **代理与登录**：代理环境下先配置 `GFLOW_CLI_BROWSER_PROXY`（如 `http://127.0.0.1:7897`）与 `HTTP(S)_PROXY`，执行 `gflow auth login --browser chrome` 一次性登录至 Flow 编辑器主界面。
- **1K 挑片 → 2K 放大 → 0 积分回传**：
  1. `gflow image t2i/i2i --model nano2.1 --aspect 16:9`（带 `--ref` 跑跨龄/分镜），**严格串行控频**先出 **1K 原图**（`1376×768`，实测 0 Flow 积分）落盘至 `projects/<slug>/inbox/`；
  2. 创作者挑定满意图后，执行 `gflow image upscale <mediaId> --scale 2k` 升至 **2K**（`2752×1536`，实测 0 Flow 积分）；
  3. 用 `dreamina-canvas resource upload --import-kind external_generated` + `node create image --import-kind external_generated` **0 积分导入 Dreamina 云端画布**，把 Dreamina 积分集中留给 Seedance 2.5 视频生成。
- **防影调打架**：启用本模式时，空间母板、角色设定图与分镜首帧宜统一由 Nano Banana 2.1 生成，避免同片静帧跨模型质感跳变。
