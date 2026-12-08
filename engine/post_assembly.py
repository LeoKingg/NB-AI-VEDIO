"""Zero-paid-music dual-delivery assembly: playable master MP4 + SRT + Jianying VIP spotting sheet + draft."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .doctor import _find_ffmpeg
from .project_state import load_manifest, normalize_act_id, record_episode_delivery
from .qa_visual import probe_video_meta
from .storage import ManifestError, REPO_ROOT, atomic_write_text, project_dir, sandbox_path
from .video_linter import parse_video_document

CLIP_NUM_RE = re.compile(r"(\d+)")


def _clip_sort_key(path: Path) -> tuple[int, str]:
    m = CLIP_NUM_RE.search(path.stem)
    return (int(m.group(1)) if m else 999999, path.stem)


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _clip_review_status(clip_stem: str, act_label: str, reviews: dict[str, Any]) -> str:
    for key in (f"{act_label}/{clip_stem}", clip_stem):
        entry = reviews.get(key)
        if isinstance(entry, dict) and entry.get("status"):
            return str(entry["status"])
    return "pending"


def _is_skipped_by_review(clip_stem: str, act_label: str, reviews: dict[str, Any]) -> bool:
    return _clip_review_status(clip_stem, act_label, reviews) == "reshoot"


def _collect_episode_clips(
    root: Path,
    manifest: dict[str, Any],
    act_label: str,
    explicit_clips: list[str] | None = None,
) -> list[dict[str, Any]]:
    reviews = manifest.get("video_reviews") or {}
    out_act_dir = root / "out" / act_label
    paths: list[Path] = []
    if explicit_clips:
        for item in explicit_clips:
            raw = str(item).replace("\\", "/")
            cand = sandbox_path(root, raw) if ("/" in raw) else (out_act_dir / (raw if raw.endswith(".mp4") else f"{raw}.mp4"))
            if not cand.is_file():
                raise FileNotFoundError(f"Requested clip not found: {cand}")
            paths.append(cand.resolve())
    else:
        if not out_act_dir.is_dir():
            raise FileNotFoundError(f"Episode output directory not found: {out_act_dir}")
        paths = [
            p.resolve()
            for p in out_act_dir.iterdir()
            if p.is_file()
            and p.suffix.lower() == ".mp4"
            and not p.name.startswith(("_", "."))
            and not _is_skipped_by_review(p.stem, act_label, reviews)
        ]
        paths.sort(key=_clip_sort_key)
    if not paths:
        raise ManifestError(f"未在 out/{act_label} 找到可合成的成片片段")

    entries: list[dict[str, Any]] = []
    for p in paths:
        meta = probe_video_meta(p)
        entries.append({
            "stem": p.stem,
            "path": p,
            "rel": p.relative_to(root.resolve()).as_posix(),
            "duration_sec": float(meta.get("duration_sec") or 0.0),
            "width": int(meta.get("width") or 1280),
            "height": int(meta.get("height") or 720),
            "fps": float(meta.get("fps") or 24.0),
            "has_audio": bool(meta.get("has_audio")),
            "review_status": _clip_review_status(p.stem, act_label, reviews),
        })
    return entries


def generate_srt_from_episode(
    slug: str,
    act: str,
    clip_entries: list[dict[str, Any]],
    *,
    projects_root: Path | None = None,
) -> Path:
    """Build a Chinese SRT subtitle file aligned to each clip's actual measured duration."""
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    act_label = f"E{norm_act}"
    script_path = root / "shots" / f"{act_label}.md"
    seg_dialogues: dict[str, list[str]] = {}
    if script_path.is_file():
        parsed = parse_video_document(script_path.read_text(encoding="utf-8"))
        for seg in parsed.get("segments") or []:
            seg_dialogues[seg["id"]] = list(seg.get("dialogues") or [])

    srt_blocks: list[str] = []
    cursor = 0.0
    sub_idx = 1
    for entry in clip_entries:
        dur = max(0.2, float(entry["duration_sec"] or 4.0))
        lines = seg_dialogues.get(entry["stem"]) or []
        if lines:
            usable_start = cursor + 0.25
            usable_span = max(0.5, dur - 0.5)
            per_line = usable_span / len(lines)
            for l_idx, line in enumerate(lines):
                t0 = usable_start + l_idx * per_line
                t1 = min(cursor + dur - 0.1, t0 + per_line - 0.08)
                if t1 <= t0:
                    t1 = t0 + 0.5
                srt_blocks.append(f"{sub_idx}\n{_fmt_srt_time(t0)} --> {_fmt_srt_time(t1)}\n{line}\n")
                sub_idx += 1
        cursor += dur

    out_srt = root / "out" / act_label / f"{slug}_{act_label}.srt"
    atomic_write_text(out_srt, "\n".join(srt_blocks))
    return out_srt


def generate_music_spotting_sheet(
    slug: str,
    act: str,
    clip_entries: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> Path:
    """Generate a Jianying VIP free-music spotting card aligned to the real episode timeline."""
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    act_label = f"E{norm_act}"
    proj = manifest.get("project") or {}
    music = proj.get("jianying_music") or {}
    keywords = music.get("search_keywords_cn") or ["克制电影感 配乐", "情感钢琴 铺底"]
    mood = music.get("mood_cn") or "贴合故事情绪起伏，不抢人声对白"
    instruments = music.get("instruments_cn") or "钢琴 / 大提琴 / 原声吉他"
    spotting = music.get("spotting_rule_cn") or "开场先留 10–15 秒纯实景声，情绪转折点 -18dB 淡入，高潮推至 -12dB。"

    total_dur = sum(float(e["duration_sec"] or 0.0) for e in clip_entries)
    lines = [
        f"# 剪映会员免费配乐卡｜《{proj.get('title', slug)}》（{act_label}）",
        "",
        "> **零付费音乐约定**：本片成片保留纯净人声与实景音效；打开自动生成的剪映草稿后，直接在剪映音乐库搜索下方会员免费关键词拖入预留的 `bgm` 轨即可。",
        "",
        "## 一、剪映曲库搜索指引（会员免费曲库）",
        f"- **精准搜索词**：`{'` / `'.join(keywords)}`",
        f"- **情绪气质**：{mood}",
        f"- **推荐乐器**：{instruments}",
        f"- **进出轨原则**：{spotting}",
        "",
        f"## 二、本集时间轴铺乐点位表（总长 {_fmt_mmss(total_dur)}）",
        "| 起止时间 | 片段 | 时长 | 配乐与响度建议 |",
        "| :---: | :---: | :---: | :--- |",
    ]
    cursor = 0.0
    for idx, entry in enumerate(clip_entries):
        dur = float(entry["duration_sec"] or 0.0)
        cue = "纯实景声开场定调（建议暂不进乐或极轻铺底 -22dB）" if idx == 0 else (
            "高潮/情绪收束点（推高至 -12dB，结尾留 1.5s 余韵淡出）" if idx == len(clip_entries) - 1
            else "主旋律衬底（对白期间保持 -18dB～-16dB，空隙可微抬）"
        )
        lines.append(f"| `{_fmt_mmss(cursor)} - {_fmt_mmss(cursor + dur)}` | `{entry['stem']}` | `{dur:.2f}s` | {cue} |")
        cursor += dur

    out_md = root / "out" / act_label / "剪映会员配乐卡.md"
    atomic_write_text(out_md, "\n".join(lines) + "\n")
    return out_md


def _ffmpeg_concat_and_mix(
    ffmpeg_bin: str,
    clip_entries: list[dict[str, Any]],
    out_mp4: Path,
    *,
    bgm_abs: Path | None = None,
    bgm_volume: float = 0.25,
) -> None:
    target_w = clip_entries[0]["width"] or 1280
    target_h = clip_entries[0]["height"] or 720
    inputs: list[str] = []
    filter_parts: list[str] = []
    concat_labels: list[str] = []

    for idx, entry in enumerate(clip_entries):
        inputs.extend(["-i", str(entry["path"])])
        dur = max(0.3, float(entry["duration_sec"] or 4.0))
        fade_out_st = max(0.0, dur - 0.10)
        filter_parts.append(
            f"[{idx}:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,fps=24,setsar=1,format=yuv420p[v{idx}]"
        )
        if entry["has_audio"]:
            filter_parts.append(
                f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                f"afade=t=in:st=0:d=0.08,afade=t=out:st={fade_out_st:.3f}:d=0.10[a{idx}]"
            )
        else:
            filter_parts.append(f"anullsrc=channel_layout=stereo:sample_rate=44100:d={dur:.3f}[a{idx}]")
        concat_labels.append(f"[v{idx}][a{idx}]")

    n_clips = len(clip_entries)
    filter_parts.append(f"{''.join(concat_labels)}concat=n={n_clips}:v=1:a=1[vcat][acat]")
    filter_parts.append("[acat]loudnorm=I=-16:TP=-1.5:LRA=11[amain]")

    if bgm_abs is not None:
        bgm_idx = n_clips
        inputs.extend(["-stream_loop", "-1", "-i", str(bgm_abs)])
        total_dur = sum(max(0.3, float(e["duration_sec"] or 4.0)) for e in clip_entries)
        fade_bgm_out = max(0.0, total_dur - 1.5)
        filter_parts.append("[amain]asplit=2[amain_sc][amain_mix]")
        filter_parts.append(
            f"[{bgm_idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
            f"atrim=0:{total_dur:.3f},volume={bgm_volume:.2f},"
            f"afade=t=in:st=0:d=1.0,afade=t=out:st={fade_bgm_out:.3f}:d=1.5[bgm_trimmed]"
        )
        filter_parts.append("[bgm_trimmed][amain_sc]sidechaincompress=threshold=0.03:ratio=4:attack=50:release=400[bgm_ducked]")
        filter_parts.append("[amain_mix][bgm_ducked]amix=inputs=2:duration=first:normalize=0[aout]")
        audio_map = "[aout]"
    else:
        audio_map = "[amain]"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vcat]",
        "-map", audio_map,
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not out_mp4.is_file():
        raise RuntimeError(f"ffmpeg assemble failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[:500]}")


def assemble_episode(
    slug: str,
    act: str = "01",
    *,
    clips: list[str] | None = None,
    bgm_path: str | None = None,
    bgm_volume: float = 0.25,
    ending_card: str = "",
    ending_subtext: str = "",
    export_jianying: bool = True,
    draft_name: str | None = None,
    draft_root: str | None = None,
    allow_draft_preview: bool = False,
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Assemble playable master MP4 + SRT + Jianying VIP music spotting card + optional Jianying Pro draft."""
    ffmpeg_info = _find_ffmpeg()
    if not ffmpeg_info.get("found") or not ffmpeg_info.get("path"):
        raise RuntimeError("ffmpeg not found; required for episode assembly")
    ffmpeg_bin = str(ffmpeg_info["path"])

    manifest = load_manifest(slug, projects_root)
    root = project_dir(slug, projects_root)
    norm_act = normalize_act_id(act) or "01"
    act_label = f"E{norm_act}"

    existing_delivery = (manifest.get("deliveries") or {}).get(norm_act) or {}
    if not allow_draft_preview and isinstance(existing_delivery, dict) and existing_delivery.get("status") == "delivered":
        raise ManifestError(
            f"第 {norm_act} 集已完成闸 4 封版交付（第 {existing_delivery.get('revision', 1)} 版），"
            "禁止直接覆盖；如需平台审核微调请先开启受控修订（reopen-delivery）。"
        )

    clip_entries = _collect_episode_clips(root, manifest, act_label, explicit_clips=clips)
    if not allow_draft_preview:
        unapproved = [
            f"{e['stem']}({e.get('review_status') or 'pending'})"
            for e in clip_entries
            if e.get("review_status") != "approved"
        ]
        if unapproved:
            raise ManifestError(
                f"闸 4 拦截：第 {norm_act} 集仍有未通过创作者亲耳听审的片段（{', '.join(unapproved)}），"
                "请先确认全部非重拍片段均标为「通过」，或使用试剪预览模式（--draft-preview）。"
            )

    srt_path = generate_srt_from_episode(slug, norm_act, clip_entries, projects_root=projects_root)
    spotting_path = generate_music_spotting_sheet(slug, norm_act, clip_entries, manifest, projects_root=projects_root)

    bgm_abs: Path | None = None
    if bgm_path:
        raw_bgm = Path(bgm_path)
        bgm_abs = raw_bgm.resolve() if raw_bgm.is_absolute() else sandbox_path(root, str(bgm_path).replace("\\", "/"))
        if not bgm_abs.is_file():
            raise FileNotFoundError(f"BGM file not found: {bgm_abs}")

    if allow_draft_preview:
        master_mp4 = root / "out" / f"{slug}_{act_label}_preview.mp4"
    elif isinstance(existing_delivery, dict) and existing_delivery.get("status") == "revising":
        next_rev = int(existing_delivery.get("revision") or 1) + 1
        master_mp4 = root / "out" / f"{slug}_{act_label}_master_r{next_rev}.mp4"
    else:
        master_mp4 = root / "out" / f"{slug}_{act_label}_master.mp4"
    _ffmpeg_concat_and_mix(ffmpeg_bin, clip_entries, master_mp4, bgm_abs=bgm_abs, bgm_volume=bgm_volume)

    # Optional Jianying Pro editable draft export via uv + pyJianYingDraft template.
    jianying_result: dict[str, Any] = {"exported": False, "reason": "skipped"}
    if export_jianying:
        uv_bin = shutil.which("uv")
        tpl_path = REPO_ROOT / "skills/cli-runners/references/build_jianying_draft_template.py"
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        jy_default = Path(draft_root) if draft_root else (Path(local_app) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft")
        if not uv_bin:
            jianying_result = {"exported": False, "reason": "uv_not_found"}
        elif not jy_default.is_dir():
            jianying_result = {"exported": False, "reason": "jianying_draft_root_missing"}
        elif not tpl_path.is_file():
            jianying_result = {"exported": False, "reason": "template_missing"}
        else:
            title = str((manifest.get("project") or {}).get("title") or slug)
            d_name = draft_name or f"{title}_{act_label}粗剪"
            cmd = [
                uv_bin, "run", "--with", "pyJianYingDraft", str(tpl_path),
                "--slug", slug,
                "--act", norm_act,
                "--project-dir", str(root),
                "--draft-root", str(jy_default),
                "--draft-name", d_name,
                "--clips", *[e["rel"] for e in clip_entries],
                "--srt-file", str(srt_path),
            ]
            if bgm_abs is not None:
                cmd.extend(["--bgm-file", str(bgm_abs), "--bgm-volume", str(bgm_volume)])
            if ending_card:
                cmd.extend(["--ending-text", ending_card])
            if ending_subtext:
                cmd.extend(["--ending-subtext", ending_subtext])
            proc = subprocess.run(
                cmd,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            jianying_result = {
                "exported": proc.returncode == 0,
                "draft_path": str(jy_default / d_name) if proc.returncode == 0 else None,
                "output": (proc.stdout or proc.stderr or "")[:500],
            }

    master_rel = master_mp4.relative_to(root.resolve()).as_posix()
    srt_rel = srt_path.relative_to(root.resolve()).as_posix()
    spotting_rel = spotting_path.relative_to(root.resolve()).as_posix()

    delivery_entry: dict[str, Any] | None = None
    if not allow_draft_preview:
        delivery_entry = record_episode_delivery(
            slug,
            norm_act,
            {
                "clip_count": len(clip_entries),
                "clips": [e["rel"] for e in clip_entries],
                "master_mp4": master_rel,
                "srt_file": srt_rel,
                "music_spotting_sheet": spotting_rel,
                "jianying_draft": jianying_result,
            },
            projects_root=projects_root,
        )

    out_payload: dict[str, Any] = {
        "status": "preview_assembled" if allow_draft_preview else "assembled",
        "slug": slug,
        "act": norm_act,
        "clip_count": len(clip_entries),
        "master_mp4": master_rel,
        "srt_file": srt_rel,
        "music_spotting_sheet": spotting_rel,
        "jianying_draft": jianying_result,
    }
    if delivery_entry is not None:
        out_payload["delivery"] = delivery_entry
    return out_payload
