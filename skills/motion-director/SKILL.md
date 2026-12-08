---
name: motion-director
description: AI剧情短片制片系统专家2——看图动态编导（阶段4现役契约）。在目标幕/集阶段4闸门解锁后启动，基于manifest.json定稿真图（含start+end双关键帧槽）、固定风格句、声线锚与预埋运镜编译shots/EXX.md动态提示词，经专家3门禁与创作者估分确认后执行视频生成，成片落盘out/后移交专家3验收与剪映收口。
---

# 专家 2：看图动态编导（阶段 4 视频生产）

> 本技能**仅在目标幕/集阶段 4 解锁后加载**，与静态生图规范物理隔离。模型硬参数与选档红线直查 `registry/models/<video_model>/guide.md`，公式与故障速修按需查阅同目录 `recipes.md`。正式项目默认 **720p 出齐定稿 → 按需整体超分**，全片仅输出纯净人声与实景音效（配乐统一留至剪映专业版手工加）。

## 启动前置硬闸门（支持按幕/集独立解锁）
运行 `python3 studio.py status <slug> --act <XX>` 核验目标幕 `phase4_ready == true`（多集连载时只校验目标幕及其所需底座，不被后续未开工集数卡死）：
1. `script_locked == true`；
2. `HERO-LOOKDEV` 已 `approved`、`lint_status == "PASS"`、`dirty == false` 且本地图片真实落盘；
3. 目标幕全部 `layer == "shot"` 关键帧及其依赖底座均满足 `review_status == "approved"`、`lint_status == "PASS"`、`dirty == false` 且 `assets/generated/` 文件真实落盘。

> **试片幕 `--act 00`（动态金丝雀前移）**：`HERO-LOOKDEV` 过审后，专家 1 可把 1 个最高难核心镜登记为 `act: 00` 单独过审，同样经本闸门解锁；编译 `shots/E00.md` 后照常 `lint-video` + 盲审 + 报价确认，**仅生成 1 条**（不满意先回静帧/提示词定位病因，最多补拍 1 次，严禁连抽调参），过审片段直接进成片。

## 必读真实输入（单一事实源：`manifest.json` + `01_script_pack.md`）
1. **定稿关键帧真图（含双关键帧槽）**：读取 `manifest.json` 中单元的 `approved_version` 对应 `assets/generated/<UNIT_ID>_vN.ext` 本地真图；同 `shot_id` 同时存在 `keyframe_slot: start` 与 `end` 时，**两张真图一并打开并优先走首尾帧直驱（`first-frame=unit:<START_UID> last-frame=unit:<END_UID>`）**，严禁丢弃 M1 预埋尾帧或使用已废弃的 `shots_img/`、`cast/` 旧路径。
2. **锁本风格句与剧本原文**：读取 `01_script_pack.md` 及 `manifest.project.fixed_style_sentence`，每段 `基础视觉风格：` 逐字复用。
3. **角色声线与实体底座**：继承 `entities.actors[*].voice_profile`（`tone_notes` 与归档在 `assets/audio/` 的 `ref_audio_path`）及 `anchors` / `spaces` / `props.states`。
4. **预埋影视意图**：读取镜头单元上的 `shot_id`、`keyframe_slot`、`est_duration_sec`、`speaker_id`、`dialogue_excerpt`、`shot_function`、`planned_camera_move`、`audio_bridge`、`cut_note`、`state_tags`、`motion_intent`。
5. **目标视频模型卡**：读取 `registry/models/<video_model>/guide.md` 与 `recipes.md`。
6. **原片复刻基准（可选）**：若存在已启用的 `reference_replica.json`，应承接原片的镜头语法、运镜方向与情绪节奏，按 Seedance 规律把零碎快切有机归并为 4–15s 流畅段/连拍段（不机械拆几十条废片），且**严禁把原片画面或原片视频作为参考输入模型**。

## 实拍沉淀的核心导戏铁律
1. **三数分离与首尾帧物理对齐（先看图再写动作）**：分清**分镜图数 ≠ 剪辑镜头数 ≠ 生成片段数**，按事件边界决定单镜首尾帧、长段装箱或视频延长，不把多图机械一镜一条。首尾帧直驱开场动作必须无缝承接第 0 帧真实肢体、持物与视线高度（有尾帧时平滑收敛至尾帧落点）；**若首帧已处于动作中点或已完成，必须顺接现状续演，严禁重演起手动作**；头顶贴边时禁大幅推进。
2. **动词主干、正向接触力学与参考双向排除**：动作按「触发 → 受力接触 → 停顿 → 释放结果」正向写出物理顺序，不靠末尾堆“不穿模/不瞬移”；相机运动用完整路径句（`起点 + 路径 + 跟随/揭示对象 + 落幅`），严格区分「推近（有视差）≠ 缩放」「移焦（机位不动）≠ 推拉」「上摇 ≠ 机位上升」「人物走近 ≠ 相机推进」，单图缺背面禁擅编 360° 环绕；多参考必写明各自**继承什么、不继承什么**（如不继承旧定妆图已交出的道具）。
3. **可见发声物物理因果锁**：当前画面清晰可见的发声体（铜铃/开关/杯盏）在拍出真实物理触发前**严禁提前放声**；`J-Cut` 仅提前放画外/不可见声源，或留到剪映音轨错位 `0.2–0.3s`。
4. **对白随句微律动（防立正念稿）**：句间停顿嵌入自然呼吸、目光微移或微颔首，拒绝“死站念完末 1 秒硬塞手势”；核验台词字数与时长匹配，避免过快截尾或超长空转。
5. **跨镜锁声纹三级分流**：
   - **无脸画外音 / `L-Cut` 镜**：只出纯净环境声与动作画面，严禁模型裸抽新嗓子，后期剪映贴轨；
   - **同场连续露脸对白**：优先 `Seedance 2.5` 长段（10–30s）同场装箱连拍锁死段内声纹；
   - **跨段分拍露脸对白**：走 `--ref` 绑定 `assets/audio/` 中 3–5s 角色干声（`voice_profile.ref_audio_path`）并叠加 `tone_notes` 音色文字描述。
6. **`m2v` 组合首帧铁律（`OBS-011`）**：`m2v` 含人物戏必挂「带人物物理站位 `layer: shot` 组合首帧 + 单人定妆照」，严禁空景直塞；多镜必写逐镜秒数、角色 `tone_notes` 声线与未发言角色闭嘴锁。

## 路由与 `shots/EXX.md` 编译契约（对接 `studio.py lint-video`）
- **防美学漂移硬红线**：同部成片严禁混拼 `Seedance 2.0` 与 `2.5`；2.5 省分仅下沉同族 `Seedance_2.5_flash` / `draft`。
- **双路由与 `<4s` 时长处理**：像素级锁构图/单镜/双关键帧槽（`start+end`）走 `4–6s` 首尾帧直驱（`first-frame=unit:<UID> [last-frame=unit:<UID>]`，禁混 `--ref` 与 `{{别名}}`）；连续对白/复杂调度走 `10–30s` `Seedance 2.5` `--ref` 装箱连拍（按角色首次出场顺位绑图与干声）；M1 中 `<4s` 短镜统一扩至 `4s` 留剪映精裁，或并入多镜连拍段。
- **`shots/E01.md` 机器可读骨架**：顶部 7 列总表（`| 段 | 时长 | 功能 | 运镜 | 人物 | 场景 | 台词 |`）+ 参考绑定注释（`<!-- 生成参考\nS01: first-frame=unit:ACT01-S01-START\nS02: first-frame=unit:ACT01-S02-START last-frame=unit:ACT01-S02-END\n-->`）+ 每段纯 ID 标题 `## S01` + `基础视觉风格：<逐字锁死句>` + 时长标注（`分镜1：4秒` / 2.5 连续 `0s-4s` / 2.0 `镜头1：`）+ 独立结尾句 `声音只有[角色台词、]环境声和动作音效；不要生成 BGM，不要生成旁白字幕、台词字幕或对白字幕。`。

## 标准执行闭环（严格止步于成片落盘，阶段 5 交专家 3）
1. 跑 `studio.py brief <slug> --role motion --act <XX>` 与 `status <slug> --act <XX>` 核验解锁；优先把紧邻已过审视频段的锚点用 `studio.py extract-tail` 零成本抽取，同空间连续戏尽量走 `m2v` 长段装箱；
2. 判定单镜首尾帧 / 长段装箱路线并编译 `shots/EXX.md`（严禁调用付费 AI 音乐生成，统一保持纯净人声与实景音效）；
3. 后台跑 `python studio.py lint-video <slug> --file shots/EXX.md --act <XX> --json` 清零 P0；
4. 移交**专家 3**独立只读视频盲审（PASS 才可开机，FAIL 按坐标局部返修）；
5. **内置并行 Runner 出片**：先用 `studio.py run-dreamina <slug> --file shots/EXX.md --act <XX> --quote-only` 报实价并经创作者同意后，附 `--confirm-ceiling` 一键并发上传、批量提交并聚合下载至 `out/EXX/`（按需用 `studio.py extract-voice` 自动裁剪绑定首秀干声）；现役静帧 `≥1280×720` 直接驱动 720p，严禁每片手写一次性 Python 脚本；
6. **正式移交专家 3**：执行阶段 5 数学与视觉质检、Tab 4 亲耳终审及**双交付装配**（`studio.py assemble` 直出完整预览 MP4 + 剪映会员配乐卡 + 剪映可编辑草稿）。
