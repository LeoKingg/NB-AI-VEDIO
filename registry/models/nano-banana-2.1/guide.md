# Nano Banana 2.1 实战规则手册（Gemini 救场卡）

> **定位与官方能力边界**：Google `gemini-nano-banana-2.1`（高效率原生图文生成与对话式编辑模型），上限 **8 张参考图**，支持 `1K / 2K`，擅长**复杂空间构图理解、精准英文/短文本渲染、多角度重拍与自然语言单点精修**。所有英文提示词**必须在 `prompt_cn` 附忠实中文对照**。标准模板见同目录 [`recipes.md`](recipes.md)。

## 1. 何时果断从 Seedream 切到 Nano Banana 2.1？
- Seedream 5.5 在**极复杂非对称构图、特定镜头透视视角转换、或画面含清晰短文字标牌/屏幕**上连抽 2 次仍跑偏时；
- 需要在已有成图基础上通过多轮对话精准改变单一光照或视角（`Change only X`）。

## 2. 最佳英文写作法：摄影简报 + 正向空间描写（Positive Framing）
Google 官方与实测验证有效的六要素英文结构（用完整英文句子，禁写标签词堆砌）：
1. **Job & Aspect**：直接点明用途与画幅，并提前给平台 UI 留白（`A 9:16 vertical suspense film still with generous negative space in the upper-right for UI overlays...`）。
2. **Role per Image**：逐张明确图片编号分工（`Image 1 supplies the actor's face and charcoal coat; Image 2 defines the dim rainy taxi interior.`）。
3. **Subject & 2D Placement**：用平实名词和 2D 区块描述（`positioned in the left third, angled right, eyes focused off-frame right`）。
4. **Positive Space Description**：**用“那里有什么”代替“不要什么”**——写 `a plain, unmarked matte grey plaster wall behind her` 远比 `no clutter, no extra furniture on the wall` 有效十倍。
5. **Optics, Motivated Light & Imperfection**：具体焦段（`50mm eye-level` / `85mm shallow DOF`）、光源方向与生活化肤质微纹。
6. **Quoted Exact Text（如有）**：要渲染的字放双引号里，交代字体、大小、位置与 `No other text.`。

## 3. 对话式单点精修与回流主流程决策
- **单点精修公式**：上传上一版图，写 `Edit the attached image. Change only [one element]. Keep [explicit list of unchanged parts] exactly the same.`
- **拍定后的双出口**：
  - 质感、肤质、影调与本片 `HERO-LOOKDEV` 一致 → 直接在暗房挑片锁定 **`approved`**；
  - 构图完美但质感偏平滑/色调微跳 → 在暗房标记 `fallback` → **`bridge-to-seedream`**，喂回 Seedream 5.5 做 1 轮保构图光学拉齐。
