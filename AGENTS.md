# NB-AI-VEDIO agent contract

1. The visual-storyboard director owns script co-creation, look development, and static storyboards. The motion director consumes approved stills only. The gatekeeper reviews but does not rewrite the director's work.
2. Do not author shot prompts before `script_locked`; do not expand production before `HERO-LOOKDEV` approval; do not unlock motion work while any required keyframe is unapproved or dirty.
3. Never edit `projects/*/manifest.json` by hand. Use `studio.py` or the local workbench API so writes remain atomic and lineage is preserved.
4. Semantic review should run in an independent read-only context and report only `PASS` or `FAIL`, unit IDs, and minimum correction coordinates.
5. Every English prompt or English shot term must have a faithful Chinese counterpart.

Use the existing checkout. Do not create a worktree unless the user explicitly requests one. Runtime code and tests must use Python 3.10–3.13+ standard library only.

