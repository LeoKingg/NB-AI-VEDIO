# NB-AI-VEDIO — AI 剧情短片工业化制片系统（V1.0 · Milestone 1）

面向单人 / 小团队创作者的轻量级 AI 剧情短片制片工作区：**审美归大脑、规则归脚本、模型规则可插拔、先锁本再开拍、控图先于视频、看真图再导戏、自动手动双通道**。

- **零第三方依赖**：引擎与测试仅使用 Python 3.10–3.13+ 标准库（`ffmpeg` 仅作为入口 A 参考视频拆片的可选增强工具）。
- **剧目与系统彻底隔离**：`.gitignore` 忽略整个 `projects/*`（仅保留 `projects/.gitkeep`）。
- **三工位 + 可插拔注册表**：`skills/` 内置 3 位核心专家 + 1 位外采巡检技能；`registry/` 提供数据驱动的模型双联卡、平台安全区预设、电影视觉语法五支柱与六大可扩展特殊场景家族。

## 快速上手（Milestone 1 静态底图与暗房闭环）

```bash
# 1. 初始化剧目（默认 douyin-9x16 + seedream-5.5，也可选 cinema-16x9）
python3 studio.py init my_short --title "夜雨出租车" --platform douyin-9x16

# 2. [可选·入口A] 若有本地参考视频，自动抽帧与生成接触表
python3 studio.py intake-ref my_short /path/to/reference.mp4

# 3. 与专家 1 共创完成 projects/my_short/01_script_pack.md 后锁本
python3 studio.py lock-script my_short

# 4. 阶段 0/1：登记实体或直接通过 Markdown 同步底座、Hero 定调帧与分幕镜头
python3 studio.py sync my_short --file projects/my_short/00_base_assets.md
python3 studio.py lint my_short --mode plan --json   # 规划期检查
python3 studio.py lint my_short --mode ready --json  # 执行前严格门禁

# 5. 启动本地电影暗房交互看板（一键复制 / 拖拽上传自动v1→v2 / 涂鸦挂载 / 安全区三态挑片 / 故事板联排 & ▶Animatic预演）
python3 studio.py serve my_short --port 8765

# 6. 也可导出离线只读快照或扫描 inbox/ 目录自动入账
python3 studio.py ingest my_short
python3 studio.py export-html my_short
python3 studio.py status my_short
python3 studio.py check-freshness
```

## 各 AI 宿主挂载指南

- **Antigravity / Claude Code / Codex / Cursor**：直接以本仓库为工作区打开，根目录 [`AGENTS.md`](AGENTS.md) 与 [`CLAUDE.md`](CLAUDE.md) 会自动引导路由至 [`skills/`](skills/) 下带标准 YAML Frontmatter 的 4 个技能。
- 如需挂载到全局 Skill 目录，可将 `skills/` 下 4 个子目录软链接至宿主对应的全局 skills 路径。

## 运行测试与里程碑路线

```bash
python3 -m unittest discover -s tests -v
```

- **Milestone 1（当前已完成）**：前置共创锁本 + 阶段 0（情绪板/实体/`HERO-LOOKDEV`）+ 阶段 1–2（五支柱与六大家族电影语法 + 可插拔模型卡 + 双模式门禁）+ 阶段 3 手动通道暗房看板（含 Animatic 0 积分预演）+ 原则 7 外采进化基建。
- **Milestone 2（已预留 `engine/channels/dreamina_cli.py` 契约）**：接入即梦官方 `dreamina` CLI（`-h` 自省探针 + 余额预演锁 + `submit_id` 异步同源入账）。
- **Milestone 3（已预留 `skills/motion-director/` 与 `seedance-2.5/2.0` 骨架）**：阶段 4–5 看图动态编导、成片多维质检与剪映专业版终剪收口。

完整设计规格见 [`docs/IMPLEMENTATION_PLAN_M1.md`](docs/IMPLEMENTATION_PLAN_M1.md)。
