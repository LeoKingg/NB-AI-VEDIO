# 暗房架构地图

CLI（studio.py）和本地 HTTP 暗房共同操作同一份项目。下表按文件说明写入职责，路径相对于单个剧目目录。

| 持久化文件 | 写入职责 |
| --- | --- |
| manifest.json | `project_state.save_manifest` 写入。初始化、入账、审片和门禁通过同一把锁更新。 |
| 01_script_pack.md | `storage.write_script` 原子写入。初始化、手动保存、采纳及追加幕共用此入口。 |
| script_workshop/state.json、同目录下的版本记录 | `workshop.records` 写入状态与版本快照，读取时把旧候选稿映射为 `pending_draft`。 |
| reference_replica.json | `adaptation_config` 写入原片选择、改编决策与确认状态。 |
| reference/breakdown/* | `breakdown.store` 写入结构化事实和 Markdown 报告，同时读取既有证据。 |
| .canvas_layout.json | `web_server.routes` 的画布布局接口校验坐标后保存。 |

## 运行路径

```text
studio.py / web_server.routes → services → workshop / adaptation_config
                              ↘ linter / video_linter → project_state
workshop → adaptation_config → breakdown → project_state → storage / registry
web_server.app → routes → media_ops / state_builder
web/main.js → js/main.js → 视图、事件分发、API 和共享状态
```

- CLI 与 HTTP 共用 `services.run_and_persist_lint` 和 `run_and_persist_video_lint`。计划校验不会把分镜提升为开拍就绪。
- 所有锁本入口均调用 `workshop.validation.lock_project_script`，在同一把锁下核对入口 A 蓝图、剧本内容与版本。原有 `manifest.lock_script` 仍指向这个入口。
- 参考片的结构化报告、审核和 Markdown 渲染分别由 `breakdown.schema`、`audit` 和 `render_md` 维护。`reference_breakdown`、`script_workshop`、`reference_replica` 和 `server` 保留原有公开导入。
- 暗房首页引用 `/static/styles.css` 和 `/static/main.js`。浏览器直接载入模块。素材页接收情绪板和角色干声，放映厅接收成片和分镜视频。

## 制片术语

| 名称 | 在工作台中的含义 |
| --- | --- |
| Stage 0 | 定调，确认底座与 HERO-LOOKDEV 英雄样片。 |
| Stage 1 | 按幕拆镜并编写静态提示词。 |
| Stage 2–3 | 静态门禁、出图入账与创作者挑片。 |
| Stage 4 | 针对已通过门禁的真实关键帧编写动态指令，按镜制作视频。 |
| Stage 5 | 视觉质检、创作者听审与终剪交接。 |
| Entry A / B | A 从参考视频拆解、改编或复刻起步。B 从原创简报、蓝图和三步共创起步。 |
| Step 1 / 2 / 3 | 剧本工坊中的创作意图、故事蓝图、完整剧本。 |
| Layer entity / hero / shot | 实体底座、定调样片、按镜组织的静态关键帧。 |
| Profile faithful / reskin | 忠实复刻或更换设定后改编，后者需确认故事蓝图。 |
