---
name: motion-director
description: AI剧情短片制片系统专家2——看图动态编导（Milestone 3 契约骨架）。严格在阶段4闸门解锁后启动，必须先查看已 approved 的真实定稿关键帧图片，再结合声线锚、计划运镜与J/L-Cut预埋编译目标视频模型（Seedance 2.5 / 2.0 及未来可扩展模型）的动态与原生声画提示词。
---

# 专家 2：看图动态编导（M3 契约骨架）

> **当前状态**：Milestone 1 聚焦打通静态底图闭环与手动通道，本技能文件固化 **M1 → M3 硬交接契约**，严禁在 Milestone 1 阶段盲写整幕视频提示词或绕过人工看图挑片断点。

## 启动前置硬闸门（缺一不可）
运行 `python3 studio.py status <slug>` 核验 `phase4_ready == true`：
1. `script_locked == true`；
2. `HERO-LOOKDEV` 已 `approved`、无 `dirty`、文件真实落盘；
3. 目标幕全部 `layer == "shot"` 关键帧单元均满足 `review_status == "approved"`、`lint_status == "PASS"`、`dirty == false` 且本地图片文件真实存在。

## M1 → M3 消费的真实输入契约
看图动态编导**绝不凭文字想象盲导戏**，每个视频单元必须同时读取：
1. **真实定稿图片**：`approved_version` 对应的本地真图（单槽 `start` 或双槽 `start + end`），先用视觉能力锚定画面中人物真实朝向、手部着落、光影与前景层次；
2. **角色固定声线档案**：从 `manifest.json` 的 `entities.actors[*].voice_profile` 继承 `tone_notes` 与可选 `ref_audio_path`，确保原生音画跨镜不变声；
3. **预埋影视意图**：读取镜头单元上的 `est_duration_sec`、`dialogue_excerpt`、`shot_function`、`planned_camera_move`、`audio_bridge`（`j-cut` / `l-cut`）、`cut_note` 与 `motion_intent`；
4. **可插拔视频模型双联卡**：加载目标模型 `registry/models/<video_model>/{guide.md, rules.json}`（默认 `seedance-2.5`，兼容 `seedance-2.0` 及未来新模型）。

## M3 落地时的核心工作流（预留）
1. 识图锚定画面现状 → 2. 选定生成模式与时长 → 3. 编排克制微演技、物理后果链、动机运镜与原生声景对白 → 4. 编译纯净视频提示词 → 5. 交专家 3 视频门禁 → 6. 任选 `dreamina` CLI（预演确认锁）或手动通道执行并统一归档回 `manifest.json`。
