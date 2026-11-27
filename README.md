# NB-AI-VEDIO — AI 剧情短片工业化制片系统（V1.0 · Milestone 1）

面向单人 / 小团队创作者的轻量级 AI 剧情短片制片工作区：**大白话和 AI 对话导戏 + 浏览器暗房点鼠标拖图挑片**，全程零代码门槛。

---

## 一、创作者 10 秒上手（零命令行）

你不需要懂代码，也不需要自己敲任何命令。日常拍片只有两个动作：

1. **双击打开本地「电影暗房」网页**
   - **macOS**：直接双击仓库里的 [`打开电影暗房_Mac.command`](打开电影暗房_Mac.command)
   - **Windows**：直接双击仓库里的 [`打开电影暗房_Windows.bat`](打开电影暗房_Windows.bat)
   - 浏览器会自动弹出暗房页面，你可以在顶部直接 **「＋ 新建剧目」** 或 **切换不同短片**，后续一键复制提示词、鼠标拖图自动归档 `v1/v2`、开抖音/横屏安全区红框挑片、点 **「▶ 预演本幕」** 看节奏。
2. **用大白话在 AI 工具里开拍**
   - 用 Antigravity / Claude Code / Codex / Cursor 打开本文件夹，直接对 AI 说：
     > 「我想拍一条 30 秒的【写你的故事点子，或拖一段参考视频进来】，按视觉分镜导演流程先陪我聊透故事再锁本，后台命令和记账全由你帮我跑。」
   - [`AGENTS.md`](AGENTS.md) 已内置**“创作者零命令行铁律”**，AI 会在后台自动替你完成建档、锁本、门禁与同步，只用中文制片语言和你沟通。

---

## 二、系统架构一览

- **三工位 + 外采进化（[`skills/`](skills/)）**：
  - 专家 1（视觉分镜导演，兼前置共创与阶段 0 定调）
  - 专家 2（看图动态编导 · M3 契约骨架）
  - 专家 3（门禁与终剪师 · M1 确定性门禁+独立只读盲审，M3 质检/剪映收口）
  - 外采巡检（原则 7 定期外采进化 + 审批制 `evolution/candidates.md`）
- **可插拔注册表（[`registry/`](registry/)）**：
  - 生图模型双联卡：`seedream-5.5`（主力）、`nano-banana-2.1` & `chatgpt-image`（救场与跨模桥接）+ `seedance-2.5/2.0` M3 占位；
  - 平台预设：`douyin-9x16`（真实竖屏安全区 `T13% / R16% / B28% / L5%`）、`cinema-16x9`（`B14%` 字幕留白）；
  - 电影视觉语法五支柱（含 10 类动机运镜与 M1 反向静态预埋、剪辑句法与 J/L-Cut）+ 六大特殊场景家族库。
- **零第三方依赖与彻底隔离**：纯 Python 3.10–3.13+ 标准库（`ffmpeg` 仅作参考视频自动抽帧的可选增强）；`.gitignore` 彻底忽略 `projects/*`，系统代码与个人剧目资产完全隔离。

---

## 三、后台引擎命令速查（供 AI 代理与开发者参考）

```bash
python3 studio.py serve --open                        # 启动多剧目暗房并自动打开浏览器
python3 studio.py init my_short --title "夜雨出租车"   # 初始化剧目
python3 studio.py intake-ref my_short ref.mp4         # [可选] 抽转场帧与接触表
python3 studio.py lock-script my_short                # 锁本
python3 studio.py sync my_short --file projects/my_short/02_act01.md
python3 studio.py lint my_short --mode plan --json    # 规划期门禁
python3 studio.py lint my_short --mode ready --json   # 执行前严格门禁
python3 studio.py ingest my_short                     # 扫描 inbox/ 自动入账
python3 studio.py export-html my_short                # 导出离线只读快照
python3 studio.py status my_short                     # 查看全局进度与阶段4闸门
python3 studio.py check-freshness                     # 规则卡保鲜度检查
python3 -m unittest discover -s tests -v              # 运行全套自动化测试
```

完整设计规格见 [`docs/IMPLEMENTATION_PLAN_M1.md`](docs/IMPLEMENTATION_PLAN_M1.md)。
