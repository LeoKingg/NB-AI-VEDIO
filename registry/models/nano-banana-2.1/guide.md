# Nano Banana 2.1 实战救场指南（Gemini 原生生图）

> 定位：当 Seedream 5.5 在**极复杂空间构图、多视角重拍、精准英文/短文本、或特殊几何遮挡**上反复抽偏时启用。**所有英文提示词必须在 `prompt_cn` 中附带忠实中文对照。**

## 1. 最佳提示词范式：英文摄影师简报（Full Sentences, Positive Framing）
Nano Banana 2.1 深度吃透完整英文句子与正向空间描述，避免写“no clutter / don't put X”，改为直接描述该区域有什么（`a plain weathered plaster wall`）：
1. **Job & Frame**：先说明这是一帧电影剧照与画幅用途（`A 9:16 narrative film still...`），并预先给 UI 安全区留空间。
2. **Explicit Reference Roles**：逐张按顺位分配单一职责（`Image 1 is the actor's facial and wardrobe reference; keep her bone structure and charcoal coat unchanged. Image 2 defines the dim taxi interior layout and wet window light.`）。
3. **Subject, Blocking & Gaze**：写清人物在画面中的精确分区、姿态起势与视线方向（`positioned in the left third, body angled right, eyes focused off-frame right`）。
4. **Light, Optics & Imperfection**：交代物理实用光源方向、阴影衰减、焦段景深（`50mm eye-level, shallow depth of field`）以及非完美的真实肤质与细微胶片颗粒。
5. **Exact Quoted Text（如有）**：短文字放入双引号并说明排版位置与质感（`displaying "Missed Call (3)" in clean white sans-serif on a cracked phone screen`）。

## 2. 对话式单轮精修范式（Change Only X）
修改时直接上传上一版，采用官方最稳双段结构：
- `Edit the attached image. Change only [specific element]. Keep [explicit list: face proportions, lighting direction, camera angle, framing, and background props] exactly unchanged.`

## 3. 回流主流程决策（Direct vs Bridge）
- **直用（`nano-banana-2.1`）**：若成片色温、肤质和光学颗粒与本片 Hero 定调帧足够一致，可直接挑片 `approved` 入库；
- **跨模桥接（`bridge-to-seedream`）**：若构图完全对味但肤质偏平滑/色调与前后 Seedream 镜头有割裂感，在挑片室标记 `fallback` + `bridge-to-seedream`，把这张图作为构图底图喂回 Seedream 5.5 做 1 轮光学与肤质拉齐。
