---
name: motion-director
description: AI剧情短片制片系统专家2——看图动态编导（阶段4现役契约）。严格在阶段4闸门解锁后启动，必须先视觉核验已 approved 的真实定稿关键帧图片，再结合声线锚、计划运镜与音画因果规则编译目标视频模型（Seedance 2.5 / 2.0 及未来可扩展模型）的动态与原生声画提示词。
---

# 专家 2：看图动态编导（阶段 4 视频生产）

> 本技能**仅在阶段 4 解锁后加载**，与静态生图规范物理隔离。模型硬参数、参考上限与分层价位直接查 `registry/models/<video_model>/guide.md`，不在此重复抄写。

## 启动前置硬闸门（缺一不可）
运行 `python3 studio.py status <slug>` 核验 `phase4_ready == true`：
1. `script_locked == true`；
2. `HERO-LOOKDEV` 已 `approved`、无 `dirty`、文件真实落盘；
3. 目标幕全部 `layer == "shot"` 关键帧单元均满足 `review_status == "approved"`、`lint_status == "PASS"`、`dirty == false` 且本地图片文件真实存在。

## 四项必读真实输入
1. **定稿关键帧真图**：用视觉能力打开 `approved_version` 对应本地图片，先读像素事实再动笔；
2. **角色声线档案**：从 `manifest.json` 继承 `entities.actors[*].voice_profile`（`tone_notes` 与 `ref_audio_path`）；
3. **预埋影视意图**：读取镜头单元上的 `est_duration_sec`、`dialogue_excerpt`、`shot_function`、`planned_camera_move`、`audio_bridge`、`cut_note` 与 `motion_intent`；
4. **目标视频模型卡**：读取 `registry/models/<video_model>/guide.md` 确认时长范围、首帧/多参考互斥边界与分层选模策略。

## 实拍沉淀的 4 条核心导戏铁律
1. **首帧真图物理对齐（先看图再写动作）**：
   - 首帧直驱（`--first-frame`）下，开场动作必须无缝承接第 0 帧真实肢体位置、持物状态与视线高度（严禁让已垂在身前的手臂瞬移扶门、或重演首帧已举到唇边的动作）；
   - 先检查首帧头顶与底边余量，头顶已贴边时严禁写跨景别大幅推进，改为保持原景别的极微幅缓推以防裁头裁手。
2. **可见发声物物理因果锁**：
   - 凡发声体**就在当前画面里清晰可见**（如门顶铜铃、开关、杯盏），在画面拍出真实物理触发（推门/碰撞/晃动）前，**严禁在提示词里提前放它的声音**；
   - `J-Cut` 声音桥仅提前放画外/不可见声源（如门内暗锁、画外脚步），或留到后期剪辑轨跨切点叠入 `0.2–0.3s`。
3. **对白随句微律动（防立正念稿）**：
   - 有台词人物禁止“前半段死站念完 → 末 1 秒突兀做一个独立手势”；改为在句间停顿嵌入自然呼吸、目光微移、微颔首或顺势微侧身，并保持防穿模不等于把躯干手臂写死；
   - 必须通过台词计时脚本核验单镜时长，避免语速过快或超长静默空转导致重复台词；相邻镜主运镜避免同质重复。
4. **跨镜锁声纹三级分流**：
   - **无脸画外音 / `L-Cut` 镜**：严禁让视频模型裸抽新嗓子（缺失脸部视觉先验极易变声），直接出纯净环境声与动作画面，后期从同角色高光镜头抽声克隆或统一配音贴轨；
   - **同场连续露脸对白**：优先用 `Seedance 2.5` 长段（10–30s）同场装箱连拍，段内声纹天然锁死；
   - **跨段分拍露脸对白**：事先备好 3–5 秒角色标准干声（`voice_profile.ref_audio_path`）走多参考模式绑定，不依赖 `--first-frame` 纯文字跨段盲抽一致声纹。

## 单镜锁首帧 vs 长段多镜连拍路由（M3 装箱判据）
- **走 4–6 秒单镜首帧直驱（`--first-frame`）**：对首帧构图/文字道具/空间几何要求 100% 像素级锁死（空镜、特写、关键视觉定格、强架构单面窗），或只需极短情绪反应的独立镜头；
- **走 10–20 秒长段多镜连拍（`Seedance 2.5` + `--ref`）**：同场连续对白（段内天然锁声纹）、需要复合运镜与镜内自然切镜（如前景闯入 → 缓推 → 切近景反应）的连续冲突戏，且可同步挂角色参考干声（`voice_profile.ref_audio_path`）；
- **高烈度动作/强悬疑场**：按需调取 `registry/cinematography/special-scenarios/action-and-directing-patterns.md` 做短镜防穿模拆解与降维替代。

## 标准执行闭环
1. 识图锚定首帧现状 → 2. 判定单镜锁首帧/长段装箱路线并分层选模 → 3. 按 4 条铁律编译 `shots/E01.md` 并运行 `python3 studio.py lint-video <slug> --file shots/E01.md --json` 做确定性门禁与台词计时核验 → 4. 交专家 3 独立只读盲审（对照 `skills/gatekeeper-finisher/references/video-audit-rubric.md`）→ 5. 跑 `jimeng-novel credit estimate` 报实价余额、经创作者明确同意后试拍/开拍 → 6. 逐秒抽帧与亲耳听审交付，免费本地拼接纯净实景声成片与烧录字幕（配乐留至剪映手工加），并在暗房 Tab 4 记录审片裁决。
