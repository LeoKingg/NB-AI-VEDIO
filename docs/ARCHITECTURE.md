# 暗房架构地图

CLI（studio.py）和本地 HTTP 暗房共同操作同一份项目。下表按文件说明写入职责，路径相对于单个剧目目录。

| 持久化文件 | 写入职责 |
| --- | --- |
| manifest.json | manifest 模块保存项目、版本、审片与门禁状态，其他模块通过其接口入账。 |
| 01_script_pack.md | 初始化创建剧本模板，剧本工坊负责采纳、手动保存及追加幕。 |
| script_workshop/state.json、同目录下的版本记录 | 剧本工坊维护蓝图、语义审阅、候选稿和历史。 |
| reference_replica.json | 改编配置模块维护原片选择、改编决策与确认状态。 |
| reference/breakdown/* | 参考片拆解模块维护结构化事实、报告和校订。 |
| .canvas_layout.json | 暗房的画布布局接口校验坐标后保存。 |

## 目标依赖方向

每一层只调用下方所需模块。底层模块之间也按职责单向引用。

```text
studio.py / web_server
  → services（锁本、校验结果写回与跨域协调）
  → workshop（剧本与蓝图）
  → adaptation（原片改编配置）
  → breakdown（事实和报告）
  → linter / video_linter / doctor
  → manifest / ingest
  → storage / media / registry / parser / cli_probe / qa_visual
```

## 制片术语

| 名称 | 在工作台中的含义 |
| --- | --- |
| Stage 0 | 定调，确认底座与 HERO-LOOKDEV 英雄样片。 |
| Stage 1 | 按幕拆镜并编写静态提示词。 |
| Stage 2–3 | 静态门禁、出图入账与创作者挑片。 |
| Stage 4 | 针对已通过门禁的真实关键帧编写动态指令，按镜制作视频。 |
| Stage 5 | 视觉质检、创作者听审与终剪交接。 |
| Entry A / B | 从创意、参考片起步共创，或从已有剧本起步。 |
| Step 1 / 2 / 3 | 剧本工坊中的创作意图、故事蓝图、完整剧本。 |
| Layer entity / hero / shot | 实体底座、定调样片、按镜组织的静态关键帧。 |
| Profile faithful / reskin | 忠实复刻或更换设定后改编，后者需确认故事蓝图。 |
