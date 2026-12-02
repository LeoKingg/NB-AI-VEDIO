# NB-AI-VEDIO Agent 入口（Claude Code / Codex / Cursor / Antigravity）

开工前请先阅读 [`AGENTS.md`](AGENTS.md)，再按当前制片阶段加载 [`skills/`](skills/) 中对应专家技能与 [`registry/`](registry/) 规则/视觉语法卡。

常用命令：

```bash
python3 studio.py --help
python3 studio.py doctor [slug] --json
python3 studio.py set-project <slug> --image-model <model>
python3 studio.py qa-sheet --out <out.jpg> --images <img1> <img2> --base <master.jpg> --json
python3 studio.py status <slug>
python3 studio.py lint <slug> --mode plan --json
python3 studio.py lint <slug> --mode ready --json
python3 studio.py lint <slug> --file projects/<slug>/02_act01_storyboard.md --mode plan --json
python3 studio.py lint <slug> --file projects/<slug>/02_act01_storyboard.md --mode ready --json
python3 studio.py serve <slug> --port 8765
python3 -m unittest discover -s tests -v
```

> 解释器提示：macOS/Linux 使用 `python3`；Windows（尤其终端沙盒内）直接使用 `python`，**禁用 `py` 启动器**（避免反复触发 `No installed Python found!` 重试）。
