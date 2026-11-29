# Nano Banana 2.1 实战规则手册（Gemini 救场卡）

> **定位与官方能力边界**：Google `gemini-nano-banana-2.1`（高效率原生图文生成与对话式编辑模型），上限 **8 张参考图**，支持 `1K / 2K`，擅长**复杂空间构图理解、精准英文/短文本渲染、多角度重拍与自然语言单点精修**。所有英文提示词**必须在 `prompt_cn` 附忠实中文对照**。标准模板见同目录 [`recipes.md`](recipes.md)。

## 1. 何时果断从 Seedream 切到 Nano Banana 2.1？
- Seedream 5.5 在**极复杂非对称构图、特定透视视角转换、或画面含清晰短文字标牌/屏幕**上连抽 2 次仍跑偏时；
- 需要在已有成图基础上通过多轮对话精准改变单一光照或视角（`Change only X` / 仅修改单一要素）。

## 2. 最佳英文写作法：摄影简报 + 正向空间描写
用完整英文自然句写清以下 6 要素（禁写 `8K / masterpiece` 标签词堆砌，**严禁写入 UI、安全区、字幕区等平台元词或中文摄影外号**）：
1. **Job & Aspect（用途与物理留白）**：点明画幅并用物理画面留出空白，绝不写 UI/安全区字眼。
   - 示例：`A 9:16 vertical suspense film still with generous dark negative space along the right edge and lower third.`
   - 中文：`一张 9:16 竖屏悬疑电影剧照，画面右侧边缘与下方三分之一留出大面积深暗空间空白。`
2. **Role per Image（逐图分工）**：逐张明确参考编号职责。
   - 示例：`Image 1 supplies the actor's face and charcoal coat; Image 2 defines the dim rainy taxi interior.`
   - 中文：`图1提供演员五官骨相与炭灰大衣；图2提供昏暗雨夜出租车后座空间与光影。`
3. **Subject & 2D Placement（主体与 2D 落位）**：用平实名词和 2D 区块描述站位与朝向。
   - 示例：`Positioned in the left third, torso angled right, eyes focused off-frame right.`
   - 中文：`主体落位于画面左三分之一，躯干微侧向右，视线专注盯向画外右侧。`
4. **Positive Space Description（正向空间描写）**：**用“那里有什么”代替否定句**。
   - 示例：`A plain, unmarked matte grey plaster wall stands behind her.`
   - 中文：`她身后是一面素净平整的哑光浅灰石膏墙。`
5. **Optics, Motivated Light & Style Texture（焦段、动机光与画风肌理）**：具体焦段（`50mm eye-level` / `85mm shallow DOF`）、物理光源方向与本剧既定画风质感（写实剧用生活化微纹，AI 漫剧/风格化剧目按 `00_style_matrix.md` 替换为对应笔触与硬边阴影，严禁乱塞皮肤毛孔）。
6. **Quoted Exact Text（精准短字锁定，如有）**：要渲染的短字放双引号里，写明字体、字号与屏幕内落位，并正向说明其余屏面保持素净暗色留白。

## 3. 对话式单点精修与回流主流程决策
- **单点精修公式**：上传上一版图，写 `Edit the attached image. Change only [one element]. Keep [explicit list of unchanged parts] exactly the same.`（中文：`编辑所附图片。仅修改[单一要素]，严格保持[明确列出的不变项列表]完全不变。`）
- **拍定后的双出口**：
  - 质感、画风、影调与本片 `HERO-LOOKDEV` 一致 → 直接在暗房挑片锁定 **`approved`**；
  - 构图完美但画风或色调微跳 → 在暗房标记 `fallback` → **`bridge-to-seedream`**，喂回 Seedream 5.5 做 1 轮保构图光学拉齐。
