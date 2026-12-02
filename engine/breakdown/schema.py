from __future__ import annotations

from typing import Any
from ..storage import ManifestError, utcnow
from .audit import audit_breakdown
from .fields import (
    ADAPTATION_ATTRIBUTE_TYPES,
    REVIEW_STATUS_LABELS,
    SCHEMA_VERSION,
    UNCONFIRMED_MARK,
    bool_value,
    breakdown_report_version,
    core_facts_digest,
    int_or_none,
    normalize_attribute_type,
    normalize_category,
    normalize_evidence_coverage,
    normalize_review_status,
    number_value,
    str_list,
    text_value,
)


def validate_and_normalize_breakdown(
    raw: dict[str, Any],
    *,
    source_file: str,
    evidence: dict[str, Any] | None = None,
    source_identity: str = "",
    model: str = "",
    focus_note: str = "",
    review_status: str | None = None,
    existing_breakdown: dict[str, Any] | None = None,
    creator_confirmed_facts: bool = False,
    creator_supplement_note: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize the 5-module V2.1 breakdown structure without dropping new fields."""
    if not isinstance(raw, dict):
        raise ManifestError("拆解结果必须是结构化 JSON 对象。")

    ev = evidence or {}
    ev_shots = {s["shot_id"]: s for s in (ev.get("shots") or []) if isinstance(s, dict) and s.get("shot_id")}
    ev_shot_order = [s["shot_id"] for s in (ev.get("shots") or []) if isinstance(s, dict) and s.get("shot_id")]

    raw_core = raw.get("core_diagnosis") if isinstance(raw.get("core_diagnosis"), dict) else {}
    one_liner = text_value(raw_core.get("one_liner") or raw.get("one_liner"))
    if not one_liner:
        raise ManifestError("拆解结果缺少「一句话片核（core_diagnosis.one_liner）」。")

    transcript_source = text_value(raw.get("transcript_source") or ev.get("transcript_source") or "none")
    default_boundary = {
        "user_srt": "依据真实切镜抽帧与创作者提供的 SRT 时间码字幕；未提供额外音频听审结论。",
        "user_transcript": "依据真实切镜抽帧与创作者补充的原片逐字稿；未提供额外音效/配乐听审结论。",
        "embedded_subtitle": "依据真实切镜抽帧与视频内嵌文本字幕轨；未编造画面外音频信息。",
        "local_asr": "依据真实切镜抽帧与本机语音转写逐字稿；细节字句以画面字幕为准。",
        "none": "仅依据可见画面与已有文本证据；未实际听辨语音对白、声线、音效或配乐时按「未确认」如实标注。",
    }.get(transcript_source, "严格区分直接观察、实际听辨、字幕/转写、人工补充与分析推断。")

    evidence_coverage = normalize_evidence_coverage(
        raw_core.get("evidence_coverage"),
        transcript_source=transcript_source,
        evidence=evidence,
    )

    core_diagnosis = {
        "one_liner": one_liner,
        "protagonist_desire_obstacle": text_value(raw_core.get("protagonist_desire_obstacle"), UNCONFIRMED_MARK),
        "target_audience_inference": text_value(raw_core.get("target_audience_inference"), UNCONFIRMED_MARK),
        "core_pain_point": text_value(raw_core.get("core_pain_point"), UNCONFIRMED_MARK),
        "emotion_arc": text_value(raw_core.get("emotion_arc"), UNCONFIRMED_MARK),
        "core_conflict_mechanism": text_value(raw_core.get("core_conflict_mechanism"), UNCONFIRMED_MARK),
        "hook_3s": text_value(raw_core.get("hook_3s"), UNCONFIRMED_MARK),
        "twist_points": str_list(raw_core.get("twist_points")),
        "climax_release_mechanism": text_value(raw_core.get("climax_release_mechanism"), UNCONFIRMED_MARK),
        "ending_hook": text_value(raw_core.get("ending_hook"), UNCONFIRMED_MARK),
        "overall_av_style": text_value(raw_core.get("overall_av_style"), UNCONFIRMED_MARK),
        "evidence_boundary": text_value(raw_core.get("evidence_boundary")) or default_boundary,
        "evidence_coverage": evidence_coverage,
    }

    # Module 2: beats (Table 1B)
    raw_beats = raw.get("beats") if isinstance(raw.get("beats"), list) else []
    beats: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_beats, start=1):
        if not isinstance(item, dict):
            continue
        beats.append({
            "beat_id": text_value(item.get("beat_id")) or f"B{idx:02d}",
            "phase": text_value(item.get("phase")) or "推进",
            "time_range": text_value(item.get("time_range")),
            "shot_ids": str_list(item.get("shot_ids")),
            "plot_event": text_value(item.get("plot_event")),
            "info_delta": text_value(item.get("info_delta")),
            "knowledge_gap": text_value(item.get("knowledge_gap")),
            "character_emotion": text_value(item.get("character_emotion")),
            "audience_cognition_emotion": text_value(item.get("audience_cognition_emotion")),
            "emotion_driver": text_value(item.get("emotion_driver")),
            "retention_mechanisms": str_list(item.get("retention_mechanisms")),
            "pacing_note": text_value(item.get("pacing_note")),
            "function": text_value(item.get("function")),
            "if_removed_loss": text_value(item.get("if_removed_loss")),
            "inherit_guidance": text_value(item.get("inherit_guidance")),
            "adaptable_slot": text_value(item.get("adaptable_slot")),
        })

    # Module 3: shots (Table 2 — 5 column groups with fixed subfields)
    raw_shots = raw.get("shots") if isinstance(raw.get("shots"), list) else []
    raw_shot_ids: list[str] = []
    shots_by_id: dict[str, dict[str, Any]] = {}
    ordered_incoming: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_shots, start=1):
        if not isinstance(item, dict):
            continue
        sid = text_value(item.get("shot_id")) or f"S{idx:02d}"
        raw_shot_ids.append(sid)
        if sid not in shots_by_id:
            shots_by_id[sid] = item
        ordered_incoming.append({"shot_id": sid, **item})

    def _normalize_shot(sid: str, ms: dict[str, Any], es: dict[str, Any] | None) -> dict[str, Any]:
        if es is not None:
            start = number_value(es.get("start_sec"))
            end = number_value(es.get("end_sec"), start)
            dur = number_value(es.get("duration_sec"), max(0.0, end - start))
            frame_file = text_value(es.get("frame_file"))
            cue = text_value(es.get("cue_text"))
            default_tc_status = "confirmed"
        else:
            start = number_value(ms.get("start_sec"))
            end = number_value(ms.get("end_sec"), start)
            raw_dur = ms.get("duration_sec")
            dur = number_value(raw_dur, round(end - start, 2)) if raw_dur is not None else round(end - start, 2)
            frame_file = text_value(ms.get("frame_file"))
            cue = ""
            default_tc_status = "confirmed" if end > start else "pending_review"

        tc_status = text_value(ms.get("timecode_status")) or default_tc_status
        shot_size = text_value(ms.get("shot_size"), UNCONFIRMED_MARK)
        camera_angle = text_value(ms.get("camera_angle"), UNCONFIRMED_MARK)
        composition = text_value(ms.get("composition"), UNCONFIRMED_MARK)
        camera_movement = text_value(ms.get("camera_movement"), UNCONFIRMED_MARK)
        camera_angle_move = text_value(ms.get("camera_angle_move"))
        if not camera_angle_move:
            parts = [p for p in (camera_angle, camera_movement) if p and p != UNCONFIRMED_MARK]
            camera_angle_move = " / ".join(parts) if parts else UNCONFIRMED_MARK

        dialogue = text_value(ms.get("dialogue"))
        dialogue_or_caption = text_value(ms.get("dialogue_or_caption"))
        if not dialogue_or_caption and cue:
            tag = "[逐字稿]" if transcript_source in {"user_srt", "local_asr"} else "[字幕]"
            dialogue_or_caption = f"{tag} {cue}"
        if not dialogue and dialogue_or_caption and not dialogue_or_caption.startswith("[画面无可读字幕"):
            dialogue = dialogue_or_caption
        if not dialogue:
            dialogue = UNCONFIRMED_MARK
        if not dialogue_or_caption:
            dialogue_or_caption = dialogue if dialogue != UNCONFIRMED_MARK else "[画面无可读字幕/未提供逐字稿]"

        default_sound_src = (
            "转写" if cue and transcript_source in {"user_srt", "local_asr"}
            else "字幕" if cue
            else "实际听辨" if evidence_coverage["audio_listened"] == "yes"
            else UNCONFIRMED_MARK
        )
        sound_evidence_source = text_value(ms.get("sound_evidence_source")) or default_sound_src
        visual_evidence_source = text_value(ms.get("evidence_source")) or (
            "直接观察" if (frame_file or evidence_coverage["full_video_read"] == "yes") else UNCONFIRMED_MARK
        )

        return {
            "shot_id": sid,
            "frame_file": frame_file,
            "start_sec": start,
            "end_sec": end,
            "duration_sec": dur,
            "timecode_status": tc_status,
            # 摄影语言
            "shot_size": shot_size,
            "camera_angle": camera_angle,
            "composition": composition,
            "camera_movement": camera_movement,
            "camera_angle_move": camera_angle_move,
            # 画面与表演
            "characters_in_frame": text_value(ms.get("characters_in_frame"), UNCONFIRMED_MARK),
            "scene": text_value(ms.get("scene"), UNCONFIRMED_MARK),
            "costume_makeup": text_value(ms.get("costume_makeup"), UNCONFIRMED_MARK),
            "props_state": text_value(ms.get("props_state"), UNCONFIRMED_MARK),
            "visual_action": text_value(ms.get("visual_action"), UNCONFIRMED_MARK),
            "expression_micro_acting": text_value(ms.get("expression_micro_acting"), UNCONFIRMED_MARK),
            "eyeline_interaction": text_value(ms.get("eyeline_interaction"), UNCONFIRMED_MARK),
            # 对白与声音
            "speaker": text_value(ms.get("speaker"), UNCONFIRMED_MARK),
            "dialogue": dialogue,
            "narration": text_value(ms.get("narration"), UNCONFIRMED_MARK),
            "voiceover_offscreen": text_value(ms.get("voiceover_offscreen"), UNCONFIRMED_MARK),
            "ambient_sound": text_value(ms.get("ambient_sound"), UNCONFIRMED_MARK),
            "sfx": text_value(ms.get("sfx"), UNCONFIRMED_MARK),
            "music": text_value(ms.get("music"), UNCONFIRMED_MARK),
            "silence_pause": text_value(ms.get("silence_pause"), UNCONFIRMED_MARK),
            "sound_evidence_source": sound_evidence_source,
            "dialogue_or_caption": dialogue_or_caption,
            # 剪辑与叙事
            "transition": text_value(ms.get("transition"), UNCONFIRMED_MARK),
            "sound_bridge": text_value(ms.get("sound_bridge"), UNCONFIRMED_MARK),
            "emotional_effect": text_value(ms.get("emotional_effect"), UNCONFIRMED_MARK),
            "narrative_role": text_value(ms.get("narrative_role"), UNCONFIRMED_MARK),
            "evidence_source": visual_evidence_source,
        }

    shots: list[dict[str, Any]] = []
    if ev_shot_order:
        for sid in ev_shot_order:
            shots.append(_normalize_shot(sid, shots_by_id.get(sid) or {}, ev_shots[sid]))
    else:
        for item in ordered_incoming:
            shots.append(_normalize_shot(item["shot_id"], item, None))

    # Module 4: visual_dna_and_subtraction + Table 3 story_elements
    raw_dna = (
        raw.get("visual_dna_and_subtraction")
        if isinstance(raw.get("visual_dna_and_subtraction"), dict)
        else {}
    )
    editing_stats = dict(ev.get("editing_stats") or {})
    if not editing_stats and shots:
        durs = [s["duration_sec"] for s in shots if s["duration_sec"] > 0]
        total_dur = max((s["end_sec"] for s in shots), default=0.0)
        editing_stats = {
            "shot_count": len(shots),
            "duration_sec": round(total_dur, 2),
            "avg_shot_sec": round(sum(durs) / len(durs), 2) if durs else 0.0,
            "fastest_shot_sec": round(min(durs), 2) if durs else 0.0,
            "longest_shot_sec": round(max(durs), 2) if durs else 0.0,
            "first_10s_shot_count": sum(1 for s in shots if s["start_sec"] < 10.0),
        }
    elif isinstance(raw_dna.get("editing_stats"), dict) and not editing_stats:
        editing_stats = raw_dna["editing_stats"]

    raw_elements = raw_dna.get("story_elements")
    if raw_elements is None and isinstance(raw.get("story_elements"), list):
        raw_elements = raw.get("story_elements")
    story_elements: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_elements if isinstance(raw_elements, list) else [], start=1):
        if not isinstance(item, dict):
            continue
        raw_details = item.get("details") if isinstance(item.get("details"), dict) else {}
        details = {str(k).strip(): text_value(v) for k, v in raw_details.items() if str(k).strip() and text_value(v)}
        story_elements.append({
            "element_id": text_value(item.get("element_id")) or f"EL{idx:02d}",
            "category": normalize_category(item.get("category")),
            "name": text_value(item.get("name")),
            "key_traits": text_value(item.get("key_traits"), UNCONFIRMED_MARK),
            "story_function": text_value(item.get("story_function"), UNCONFIRMED_MARK),
            "evidence_shots": str_list(item.get("evidence_shots")),
            "timecodes": str_list(item.get("timecodes")),
            "is_inferred": bool_value(item.get("is_inferred"), False),
            "inference_note": text_value(item.get("inference_note")),
            "details": details,
        })

    visual_dna = {
        "lighting_and_color": text_value(raw_dna.get("lighting_and_color")),
        "composition_and_texture": text_value(raw_dna.get("composition_and_texture")),
        "editing_stats": editing_stats,
        "original_actor_count": int_or_none(raw_dna.get("original_actor_count")),
        "original_space_count": int_or_none(raw_dna.get("original_space_count")),
        "ai_subtraction_advice": str_list(raw_dna.get("ai_subtraction_advice")),
        "story_elements": story_elements,
    }

    # Module 5: adaptation_blueprint (Table 4A directions + Table 4B decision_menu)
    raw_adapt = (
        raw.get("adaptation_blueprint")
        if isinstance(raw.get("adaptation_blueprint"), dict)
        else {}
    )
    raw_dirs = raw_adapt.get("directions") if isinstance(raw_adapt.get("directions"), list) else []
    directions: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_dirs, start=1):
        if isinstance(item, str) and item.strip():
            text = item.strip()
            directions.append({
                "id": f"DIR-{idx:02d}",
                "title": text[:48],
                "premise": text,
                "one_line_new_story": text,
                "core_characters_relations": UNCONFIRMED_MARK,
                "core_conflict_motivation": UNCONFIRMED_MARK,
                "inherited_mechanisms": [],
                "major_original_changes": [],
                "emotional_outlet": UNCONFIRMED_MARK,
                "required_linkages": [],
                "potential_risks": [],
                "keep": [],
                "swap": [],
                "target_space": "",
                "core_prop": "",
                "hook_idea": "",
                "comparison": {
                    "emotional_resonance": UNCONFIRMED_MARK,
                    "mechanism_inheritance": UNCONFIRMED_MARK,
                    "originality_space": UNCONFIRMED_MARK,
                    "plot_coherence": UNCONFIRMED_MARK,
                    "ai_production_difficulty": UNCONFIRMED_MARK,
                    "recommendation_summary": UNCONFIRMED_MARK,
                },
                "preset_decisions": {},
            })
        elif isinstance(item, dict):
            title = text_value(item.get("title") or item.get("name"))
            one_line = text_value(item.get("one_line_new_story") or item.get("premise") or item.get("summary") or title)
            if not title and not one_line:
                continue
            raw_comp = item.get("comparison") if isinstance(item.get("comparison"), dict) else {}
            raw_preset = item.get("preset_decisions") if isinstance(item.get("preset_decisions"), dict) else {}
            preset_decisions = {
                str(k).strip(): text_value(v)
                for k, v in raw_preset.items()
                if str(k).strip() and text_value(v)
            }
            inherited = str_list(item.get("inherited_mechanisms") or item.get("keep"))
            changes = str_list(item.get("major_original_changes") or item.get("swap"))
            directions.append({
                "id": text_value(item.get("id")) or f"DIR-{idx:02d}",
                "title": title or one_line[:48],
                "premise": text_value(item.get("premise")) or one_line,
                "one_line_new_story": one_line,
                "core_characters_relations": text_value(item.get("core_characters_relations"), UNCONFIRMED_MARK),
                "core_conflict_motivation": text_value(item.get("core_conflict_motivation"), UNCONFIRMED_MARK),
                "inherited_mechanisms": inherited,
                "major_original_changes": changes,
                "emotional_outlet": text_value(item.get("emotional_outlet"), UNCONFIRMED_MARK),
                "required_linkages": str_list(item.get("required_linkages")),
                "potential_risks": str_list(item.get("potential_risks")),
                "keep": str_list(item.get("keep")) or inherited,
                "swap": str_list(item.get("swap")) or changes,
                "target_space": text_value(item.get("target_space")),
                "core_prop": text_value(item.get("core_prop")),
                "hook_idea": text_value(item.get("hook_idea")),
                "comparison": {
                    "emotional_resonance": text_value(raw_comp.get("emotional_resonance"), UNCONFIRMED_MARK),
                    "mechanism_inheritance": text_value(raw_comp.get("mechanism_inheritance"), UNCONFIRMED_MARK),
                    "originality_space": text_value(raw_comp.get("originality_space"), UNCONFIRMED_MARK),
                    "plot_coherence": text_value(raw_comp.get("plot_coherence"), UNCONFIRMED_MARK),
                    "ai_production_difficulty": text_value(raw_comp.get("ai_production_difficulty"), UNCONFIRMED_MARK),
                    "recommendation_summary": text_value(raw_comp.get("recommendation_summary"), UNCONFIRMED_MARK),
                },
                "preset_decisions": preset_decisions,
            })

    raw_menu = raw_adapt.get("decision_menu") if isinstance(raw_adapt.get("decision_menu"), list) else []
    decision_menu: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_menu, start=1):
        if not isinstance(item, dict):
            continue
        attr_type = normalize_attribute_type(item.get("attribute_type") or item.get("attribute_label"))
        raw_opts = item.get("options") if isinstance(item.get("options"), list) else []
        options: list[dict[str, str]] = []
        for oidx, opt in enumerate(raw_opts, start=1):
            if isinstance(opt, str) and opt.strip():
                options.append({"option_id": f"OPT-{oidx}", "label": opt.strip(), "detail": ""})
            elif isinstance(opt, dict):
                label = text_value(opt.get("label") or opt.get("title") or opt.get("value"))
                detail = text_value(opt.get("detail") or opt.get("description"))
                if not label and not detail:
                    continue
                options.append({
                    "option_id": text_value(opt.get("option_id") or opt.get("id")) or f"OPT-{oidx}",
                    "label": label or detail[:40],
                    "detail": detail,
                })
        decision_menu.append({
            "decision_id": text_value(item.get("decision_id") or item.get("id")) or f"AD{idx:02d}",
            "dimension": text_value(item.get("dimension"), "核心剧情"),
            "sub_dimension": text_value(item.get("sub_dimension")),
            "original_setting": text_value(item.get("original_setting"), UNCONFIRMED_MARK),
            "linked_elements": str_list(item.get("linked_elements")),
            "linked_beats": str_list(item.get("linked_beats")),
            "options": options,
            "ai_recommended_option": text_value(item.get("ai_recommended_option")),
            "ai_recommendation_reason": text_value(item.get("ai_recommendation_reason")),
            "attribute_type": attr_type,
            "attribute_label": ADAPTATION_ATTRIBUTE_TYPES[attr_type],
            "linkage_rules": str_list(item.get("linkage_rules")),
            "depends_on": str_list(item.get("depends_on")),
            "can_delete": bool_value(item.get("can_delete"), attr_type != "core_narrative_function"),
        })

    adaptation_blueprint = {
        "keep_skeleton": str_list(raw_adapt.get("keep_skeleton")),
        "swap_dimensions": str_list(raw_adapt.get("swap_dimensions")),
        "directions": directions,
        "decision_menu": decision_menu,
    }

    requested_status = normalize_review_status(
        review_status if review_status is not None else raw.get("review_status"),
        "ready_for_review",
    )
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source_file": source_file,
        "source_identity": source_identity or text_value(raw.get("source_identity")),
        "model": model or text_value(raw.get("model")),
        "updated_at": utcnow(),
        "focus_note": focus_note.strip() or text_value(raw.get("focus_note")) or text_value(ev.get("focus_note")),
        "transcript_source": transcript_source,
        "review_status": requested_status,
        "review_status_label": REVIEW_STATUS_LABELS[requested_status],
        "data_isolation": {
            "original_facts_locked_from_adaptation": True,
            "ai_recommendations_require_creator_confirmation": True,
        },
        "core_diagnosis": core_diagnosis,
        "beats": beats,
        "shots": shots,
        "visual_dna_and_subtraction": visual_dna,
        "adaptation_blueprint": adaptation_blueprint,
    }

    # Resolve creator_fact_confirmed strictly from explicit creator action or unchanged prior confirmation.
    # Never allow AI-authored raw JSON to self-confirm missing core evidence.
    cov = result["core_diagnosis"]["evidence_coverage"]
    if creator_supplement_note is not None:
        cov["creator_supplement_note"] = text_value(creator_supplement_note)
    prev_cov = (
        (existing_breakdown.get("core_diagnosis") or {}).get("evidence_coverage")
        if isinstance(existing_breakdown, dict)
        and isinstance(existing_breakdown.get("core_diagnosis"), dict)
        and isinstance((existing_breakdown.get("core_diagnosis") or {}).get("evidence_coverage"), dict)
        else {}
    )
    if not cov["creator_supplement_note"] and prev_cov.get("creator_supplement_note"):
        cov["creator_supplement_note"] = text_value(prev_cov.get("creator_supplement_note"))

    current_facts_digest = core_facts_digest(result)
    if creator_confirmed_facts:
        if cov["missing_affects_core_plot"] and not cov["creator_supplement_note"]:
            raise ManifestError("核心证据缺失时，创作者人工确认必须填写具体补充事实说明。")
        cov["creator_fact_confirmed"] = True
        cov["creator_fact_confirmed_at"] = utcnow()
        cov["creator_fact_confirmed_digest"] = current_facts_digest
        cov["creator_fact_confirmation_invalidated"] = False
    elif prev_cov.get("creator_fact_confirmed"):
        prev_digest = text_value(prev_cov.get("creator_fact_confirmed_digest"))
        if prev_digest and prev_digest == current_facts_digest and cov["creator_supplement_note"]:
            cov["creator_fact_confirmed"] = True
            cov["creator_fact_confirmed_at"] = text_value(prev_cov.get("creator_fact_confirmed_at"))
            cov["creator_fact_confirmed_digest"] = prev_digest
            cov["creator_fact_confirmation_invalidated"] = False
        else:
            cov["creator_fact_confirmed"] = False
            cov["creator_fact_confirmed_at"] = ""
            cov["creator_fact_confirmed_digest"] = ""
            cov["creator_fact_confirmation_invalidated"] = True

    validation = audit_breakdown(result, evidence=evidence, raw_shot_ids=raw_shot_ids)
    # Enforce honest degradation: never allow confirmed/ready_for_review if blocking core evidence/conflict exists.
    result["review_status"] = validation["completeness_level"]
    result["review_status_label"] = validation["completeness_label"]
    result["report_version"] = breakdown_report_version(result)
    result["validation"] = validation
    return result
