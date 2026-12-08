# NB-AI-VEDIO — AI 剧情短片制片系统 · 电影暗房 V2.0

面向单人 / 小团队创作者的轻量级 AI 剧情短片工业化制片工作区：**大白话和对话 AI 导戏 + 浏览器电影暗房全流程审剧本、挑静帧、看成片**，覆盖从一句话点子/参考视频改编到 16:9 / 9:16 完整成片交付，全程零代码门槛。

---

## 一、创作者 10 秒上手（零命令行）

你不需要懂代码，也不需要自己敲任何命令。日常拍片只有两个动作：

1. **双击打开本地「电影暗房」网页**
   - **macOS**：直接双击仓库里的 [`打开电影暗房_Mac.command`](打开电影暗房_Mac.command)
   - **Windows**：直接双击仓库里的 [`打开电影暗房_Windows.bat`](打开电影暗房_Windows.bat)
   - 在项目大厅选择 **新建原创剧目** 或 **上传对标视频改编**。已有剧目可按片名搜索、按画幅筛选，点封面进入工作台。
   - 在 **剧本与对标** 上传参考片后，点击 **交给 AI 助手拆解** 落盘 V2.1 四张核心表拆解报告（爆款机制与节拍、逐镜视听、故事要素清单、二创改编决策菜单，支持证据诚实降级与人工事实确认）；在改编决策工作台可比较 2–3 套整体方向、逐项选配/自定义并显式确认——原味复刻直进 Step 3，原创二创必经 Step 2 故事蓝图审核确认后再生成完整剧本并展示机械+9 维语义体检，最终确认 **锁本**。
   - 在 **视觉资产库** 整理情绪板、角色干声与参考素材。**创作工作区** 默认展示节点画布，拖入静帧后点击节点即可复制提示词、对比版本、红蓝涂鸦与挑片；切换到 **分镜导演台** 可按幕播放 0 积分预演。
   - 打开 **成片放映厅** 播放视频、亲耳听审、记录返工批注。底部指令条可一键复制当前剧目的下一步任务给对话 AI，后台落盘会自动同步到打开的暗房。
2. **用大白话在 AI 工具里开拍**
   - 用 Antigravity / Claude Code / Codex / Cursor 打开本文件夹，直接对 AI 说：
     > 「我想拍一条 1 分钟左右的【写你的故事点子，或拖一段参考视频进来】，按视觉分镜导演流程先陪我聊透故事再锁本，后台命令和记账全由你帮我跑。」
   - [`AGENTS.md`](AGENTS.md) 已内置**“创作者零命令行铁律”**，对话 AI 会在后台代跑建档、锁本、双道门禁、生图/拍片与剪映交接，只用自然中文影视制片语言和你沟通。

---

## 二、系统架构一览

- **三工位现役流水线（[`skills/`](skills/)）**：
  - **专家 1（视觉分镜导演）**：双入口剧本共创锁本、阶段 0 L1 极速定调（洁净跨集底座 + `HERO-LOOKDEV`）、阶段 1 按幕滚动拆镜与三态返工；
  - **专家 2（看图动态编导）**：阶段 4 现役视频编导，基于 `manifest.json` 定稿真图（含 `start + end` 双关键帧槽）、固定风格句与声线锚编译 `shots/EXX.md`，输出纯净人声与实景音效（配乐留至剪映专业版手工加）；
  - **专家 3（门禁与终剪师）**：静态 + 视频双道**先确定性脚本（`lint` / `lint-video`）后按扣费分档的独立只读盲审**（扣费生成于生成前盲审；0 积分静帧直出后整批真图核对），独家负责生图后 5 项几何与 5 项 I2V 起手帧排雷核对、阶段 5 视觉质检、本地暗房 Tab 4 创作者亲耳听审协同与剪映专业版终剪交接；
  - **外部工具执行（[`skills/cli-runners/SKILL.md`](skills/cli-runners/SKILL.md)）**：与创意三工位物理隔离的外部 CLI 与剪映粗剪模板手册，收口 `gflow`、`dreamina-canvas`、代理自检与 `pyJianYingDraft` 导出规范；
  - **外采巡检（当前冻结独立扩展）**：日常靠 `check-freshness` 与自动化 Docs-as-Tests 守护注册表健康。
- **可插拔注册表（[`registry/`](registry/)）**：
  - **生图双联卡**：`seedream-5.5`（主力，支持 CLI `{{别名}}` 与同机位编辑）、`nano-banana-2.1` & `chatgpt-image`（救场与跨模桥接）；
  - **视频双联卡（现役激活）**：`seedance-2.5`（主力，4–30s，支持同场装箱连拍与参考干声）、`seedance-2.0`（4–15s，高性价比省分与氛围/短台词档）；
  - **平台预设**：`douyin-9x16`（实测安全区 `T13% / R16% / B28% / L5%`）、`cinema-16x9`（`B14%` 字幕留白）；
  - **电影视觉语法库**：6 维物理光学控制、五大支柱（10 类原子动机运镜 + M1 反向静态预埋）与**七大特殊场景家族库（A–G，含动作冲突与复合导演视听模式）**。
- **零第三方依赖与彻底隔离**：纯 Python 3.10–3.13+ 标准库（零第三方包、零 `ffmpeg` 依赖，本地暗房专注反馈白板，字卡/配乐/终剪统一交剪映专业版）；`.gitignore` 彻底忽略 `projects/*`，系统代码与个人剧目资产完全隔离。

---

## 三、后台引擎命令速查（供 AI 代理与开发者参考）

```bash
python3 studio.py serve --open                                             # 启动本地多剧目暗房并自动打开浏览器
python3 studio.py doctor [my_short] --json                                 # 环境、代理、外部 CLI 与剧目 SSOT 一键体检
python3 studio.py set-project my_short --image-model nano-banana-2.1       # 原子切换剧目默认生图/视频模型或平台
python3 studio.py qa-sheet --out qa.jpg --images s04.jpg --base master.jpg # 生成 50% 叠图 + 4x4 网格视觉 QA 拼图（仅限 Windows，依赖 PowerShell System.Drawing）
python3 studio.py init my_short --title "夜雨出租车"                        # 初始化剧目（自动建 shots/ out/ assets/audio/）
python3 studio.py save-breakdown my_short reference/ref.mp4 --json-file bd.json  # 落盘参考片 V2.1 五模块四表拆解
python3 studio.py workshop-status my_short                                 # 查看三步剧本工坊状态、过期提示与交接
python3 studio.py save-outline my_short --json-file outline.json           # 落盘 Step 2 故事蓝图
python3 studio.py confirm-outline my_short                                 # 显式确认 Step 2 蓝图（二创必经）
python3 studio.py save-script-draft my_short --file draft.md --accept      # 校验并落盘 Step 3 剧本稿（含锁本前门禁）
python3 studio.py save-script-review my_short --json-file review.json      # 落盘入口 A 9 维语义质量验收
python3 studio.py init-replica my_short reference/ref.mp4 --profile reskin --confirm  # 保存并确认改编/复刻配置
python3 studio.py save-linkage-review my_short --json-file linkage.json    # 落盘 9 项改编联动语义审核
python3 studio.py lock-script my_short                                     # 锁本并自动提取全片固定风格句
python3 studio.py sync my_short --file projects/my_short/02_act01_storyboard.md
python3 studio.py lint my_short --mode plan --json                         # 静态规划期预检（不写 PASS）
python3 studio.py lint my_short --mode ready --json                        # 静态执行前严格门禁（拦 HERO/dirty/悬空引用）
python3 studio.py ingest my_short                                          # 扫描 inbox/ 自动入账
python3 studio.py status my_short --act 01                                 # 按幕/集独立核验阶段 4 闸门解锁
python3 studio.py lint-video my_short --file shots/E01.md --act 01 --json  # 阶段 4 视频提示词机械门禁
python3 studio.py video-review my_short E01/S01 --status approved          # 记录单镜/成片视频审片裁决
python3 studio.py check-freshness                                          # 规则卡保鲜度检查
python3 -m unittest discover -s tests -v                                   # 运行全套自动化与 Docs-as-Tests 防线
```
