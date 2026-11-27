# NB-AI-VEDIO Agent 入口（Claude Code / Codex / Cursor / Antigravity）

开工前请先阅读 [`AGENTS.md`](AGENTS.md)，再按当前制片阶段加载 [`skills/`](skills/) 中对应专家技能与 [`registry/`](registry/) 规则/视觉语法卡。

常用命令：

```bash
python3 studio.py --help
python3 studio.py status <slug>
python3 studio.py lint <slug> --mode plan --json
python3 studio.py lint <slug> --mode ready --json
python3 studio.py serve <slug> --port 8765
python3 -m unittest discover -s tests -v
```
