# NB-AI-VEDIO

A dependency-free local production workspace for AI-assisted narrative shorts. Milestone 1 covers script locking, look-development and storyboard gates, prompt linting, manual image ingestion, version lineage, review, an offline workbench, and an animatic-style still preview.

## Quick start

Requires Python 3.10–3.13+. FFmpeg is optional and is used only for reference-video intake.

```bash
python3 studio.py init demo --title "Demo"
# Write projects/demo/01_script_pack.md, then:
python3 studio.py lock-script demo
python3 studio.py sync demo --file projects/demo/storyboard.md
python3 studio.py lint demo
python3 studio.py serve demo --port 8765
```

Open `http://127.0.0.1:8765/` locally. Generated creator assets live under ignored `projects/`; application code and creator data stay physically separated.

Run validation with:

```bash
python3 -m unittest discover -s tests -v
```

See `docs/IMPLEMENTATION_PLAN_M1.md` for the complete contract and milestone boundaries.

