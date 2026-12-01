from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from engine.manifest import ManifestError, init_project
from engine.reference_breakdown import (
    LEGACY_UNANALYZED_MARK,
    MARKDOWN_EDIT_WARNING,
    SCHEMA_VERSION,
    audit_breakdown,
    breakdown_paths,
    build_agent_breakdown_handoff,
    build_breakdown_llm_prompt,
    cleanup_breakdown,
    confirm_breakdown_facts,
    is_legacy_breakdown,
    list_reference_breakdowns,
    load_breakdown,
    render_breakdown_markdown,
    save_breakdown,
    save_breakdown_markdown,
    validate_and_normalize_breakdown,
)


SAMPLE_BREAKDOWN_JSON = {
    "core_diagnosis": {
        "one_liner": "母亲在三次全家福合影中始终被挤在镜头外，第四次她自己按下快门定格空桌。",
        "emotion_arc": "热闹喜庆 → 隐忍失落 → 无声决裂",
        "hook_3s": "开场 1.2 秒手机倒计时嘀声 + 母亲端菜退出画面边缘的错位构图。",
        "twist_points": ["14秒：女儿重新排座却忘了留椅子", "38秒：母亲悄悄把围裙解下放在门把上"],
        "ending_hook": "手机相册里唯一一张清晰合影只有母亲的背影和半碗冷汤。",
    },
    "beats": [
        {
            "beat_id": "B01",
            "phase": "起势",
            "time_range": "00:00-00:06",
            "shot_ids": ["S01", "S02"],
            "function": "建立生日饭局氛围并埋下母亲缺席构图伏笔",
            "pacing_note": "两镜快切建立，3秒内抛钩子",
            "adaptable_slot": "可替换为任意家庭或职场集体照场景",
        },
        {
            "beat_id": "B02",
            "phase": "反转",
            "time_range": "00:06-00:14",
            "shot_ids": ["S02"],
            "function": "特写道具变化揭露心理防线松动",
            "pacing_note": "长镜停顿 1 秒放大静音压迫感",
            "adaptable_slot": "可替换核心物证（旧怀表/工牌/裂屏手机）",
        },
    ],
    "shots": [
        {
            "shot_id": "S01",
            "start_sec": 0.0,
            "end_sec": 3.0,
            "duration_sec": 3.0,
            "shot_size": "中景",
            "camera_angle_move": "正面固定机位",
            "visual_action": "圆桌前一家人挤向镜头，最左侧一只手正把汤碗端进画面。",
            "dialogue_or_caption": "[画面字幕] 三、二、一，笑！",
            "narrative_role": "黄金 3 秒视觉与构图错位钩子",
        },
        {
            "shot_id": "S02",
            "start_sec": 3.0,
            "end_sec": 8.0,
            "duration_sec": 5.0,
            "shot_size": "特写",
            "camera_angle_move": "低机位微推",
            "visual_action": "桌上旧手机倒计时跳到 0，闪光灯亮起。",
            "dialogue_or_caption": "[画面字幕] 再来一张！",
            "narrative_role": "制造重复节奏感",
        },
    ],
    "visual_dna_and_subtraction": {
        "lighting_and_color": "2700K 餐厅暖顶灯配窗外冷蓝夜色，暗部偏冷青。",
        "composition_and_texture": "35mm 实拍微颗粒，前景虚化茶杯制造窥视纵深。",
        "original_actor_count": 5,
        "original_space_count": 3,
        "ai_subtraction_advice": [
            "将原片 5 位亲戚合并为 2 位核心主角（母亲 + 女儿）",
            "将厨房/客厅/楼道 3 个场景收敛为 1 个老餐桌单空间",
        ],
    },
    "adaptation_blueprint": {
        "keep_skeleton": ["3秒倒计时错位钩子", "三次重复构图升级", "静默1秒后无声收尾"],
        "swap_dimensions": ["人物关系（改师徒或父女）", "空间（改深夜修表铺）", "核心道具（旧怀表）"],
        "directions": [
            {
                "id": "DIR-01",
                "title": "深夜老餐馆父女打烊账本",
                "premise": "打烊前女儿连拍三条探店视频，父亲每次都主动退到油烟帘后。",
                "keep": ["3秒构图错位钩子", "三次重复动作升级"],
                "swap": ["改父女关系", "改深夜老面馆单空间"],
                "target_space": "深夜老面馆后厨与堂食隔断单空间",
                "core_prop": "旧账本（S0摊开记账 → S1合上塞进抽屉）",
                "hook_idea": "手机补光灯啪地亮起，父亲本能把烫红的手背藏到围裙下。",
            }
        ],
    },
}


SAMPLE_BREAKDOWN_V21_JSON = {
    "review_status": "ready_for_review",
    "transcript_source": "user_srt",
    "core_diagnosis": {
        "one_liner": "母亲亲手端出自己的生日蛋糕却三次被家人挤出镜头外，第四次她关灯离开只留下空椅子。",
        "protagonist_desire_obstacle": "渴望在生日夜获得家人的看见与陪伴，却被习以为常的索取与忽视一再推到边缘。",
        "target_audience_inference": "25–45岁承担家庭照料角色的城市观众（基于家庭情感付出失衡母题的内容推断，非平台实测数据）。",
        "core_pain_point": "长期默默付出被当成理所当然，连属于自己的节日都沦为背景板。",
        "emotion_arc": "满怀期待 → 隐忍失落 → 积压爆发前静音 → 清醒抽离的克制释放",
        "core_conflict_mechanism": "期待建立与期待落空叠加不公平感，通过三次重复错位把委屈推到临界点。",
        "hook_3s": "1.2 秒手机倒计时嘀声 + 母亲端着亮烛蛋糕被推到画面最边缘的错位构图。",
        "twist_points": ["14秒：女儿重排座位却唯独没给母亲留椅子", "36秒：母亲自己按下定时快门，反手解下围裙挂在门把上"],
        "climax_release_mechanism": "不吵闹不哭诉，用‘替全家拍完最后一张合影后独自离席’完成尊严回收。",
        "ending_hook": "闪光灯定格满桌笑脸，前景只有熄灭的蜡烛与半件晃动的旧围裙。",
        "overall_av_style": "写实室内暖顶灯配冷青走廊暗部，手持微晃近景放大呼吸与眼神停顿。",
        "evidence_boundary": "已完整观看原片画面并核对创作者提供的 SRT 字幕，环境音与配乐基于直接听审记录。",
        "evidence_coverage": {
            "full_video_read": "yes",
            "full_timeline_confirmed": "yes",
            "full_shot_cuts_confirmed": "yes",
            "audio_listened": "yes",
            "subtitle_or_transcript_available": "yes",
            "unconfirmed_items": [],
            "missing_affects_core_plot": False,
            "has_unresolved_plot_conflict": False,
        },
    },
    "beats": [
        {
            "beat_id": "B01",
            "phase": "起势",
            "time_range": "00:00-00:06",
            "shot_ids": ["S01", "S02"],
            "plot_event": "母亲端着点亮蜡烛的蛋糕走进饭厅，一家人正忙着挤在手机镜头前自拍。",
            "info_delta": "今天是母亲生日，但她一出场就被物理边缘化。",
            "knowledge_gap": "观众看见母亲眼神里的期待与被挡住的蛋糕，家人完全没注意。",
            "character_emotion": "满怀期待瞬间转为尴尬隐忍",
            "audience_cognition_emotion": "立刻替母亲感到委屈并期待家人道歉",
            "emotion_driver": "高付出期待与冰冷忽视的即时反差",
            "retention_mechanisms": ["期待建立与落空", "不公平感"],
            "pacing_note": "两镜快切，3秒内抛出视觉错位",
            "function": "建立合理情感期待并制造第一重落差",
            "if_removed_loss": "后续离席将失去情感积累与共情正当性",
            "inherit_guidance": "继承‘建立合理期待→瞬间落空’的机制，不机械照搬生日蛋糕",
            "adaptable_slot": "可替换为任何付出者被忽视的日常仪式",
        },
        {
            "beat_id": "B02",
            "phase": "爆点",
            "time_range": "00:06-00:14",
            "shot_ids": ["S02"],
            "plot_event": "母亲没有争吵，亲自按下倒计时快门后解下围裙放在椅背转身出门。",
            "info_delta": "母亲不再等待认可，主动结束单向付出。",
            "knowledge_gap": "家人以为她在帮忙拍照，只有观众看见门把上晃动的围裙。",
            "character_emotion": "从隐忍转为冷静决绝",
            "audience_cognition_emotion": "憋屈情绪得到克制却有力的释放",
            "emotion_driver": "主角从被动承受���向主动选择",
            "retention_mechanisms": ["主角与观众的信息差", "情绪释放"],
            "pacing_note": "快门前静默 1 秒放大情绪张力",
            "function": "完成人物觉醒与观众情绪释放",
            "if_removed_loss": "全片停留在卖惨而无情绪出口",
            "inherit_guidance": "保留‘静音停顿 + 道具状态变化完成体面抽离’的释放方式",
            "adaptable_slot": "核心信物放下动作可替换为合上账本/摘下工牌",
        },
    ],
    "shots": [
        {
            "shot_id": "S01",
            "start_sec": 0.0,
            "end_sec": 6.0,
            "duration_sec": 6.0,
            "timecode_status": "confirmed",
            "shot_size": "中景",
            "camera_angle": "平视略偏右",
            "composition": "圆桌居中占三分之二，母亲被挤在左边缘前景",
            "camera_movement": "固定机位",
            "characters_in_frame": "母亲、女儿、父亲",
            "scene": "老式家庭餐厅",
            "costume_makeup": "母亲系洗白碎花围裙，家人穿节日新衣",
            "props_state": "点亮蜡烛的生日蛋糕（烛火摇晃）",
            "visual_action": "母亲双手托蛋糕停在桌边，女儿伸手把她往画外轻推半步腾机位",
            "expression_micro_acting": "母亲嘴角刚扬起又僵住，眼睑微垂",
            "eyeline_interaction": "母亲望向女儿，女儿只盯着手机屏幕",
            "speaker": "女儿",
            "dialogue": "妈你往边上站一下，挡光了！",
            "narration": "无",
            "voiceover_offscreen": "无",
            "ambient_sound": "碗筷轻碰与电视背景声",
            "sfx": "手机倒计时嘀嘀声",
            "music": "无",
            "silence_pause": "被推后停顿 0.8 秒",
            "sound_evidence_source": "实际听辨",
            "transition": "硬切",
            "sound_bridge": "倒计时嘀声延续至下一镜",
            "emotional_effect": "瞬间刺痛观众，建立不公平感",
            "narrative_role": "黄金 3 秒视觉与台词双钩",
            "evidence_source": "直接观察",
        },
        {
            "shot_id": "S02",
            "start_sec": 6.0,
            "end_sec": 14.0,
            "duration_sec": 8.0,
            "timecode_status": "confirmed",
            "shot_size": "近景",
            "camera_angle": "低机位微仰",
            "composition": "前景虚化手机支架，中景母亲解围裙背影",
            "camera_movement": "缓慢前推",
            "characters_in_frame": "母亲",
            "scene": "老式家庭餐厅",
            "costume_makeup": "碎花围裙解下",
            "props_state": "围裙搭在空椅背上，手机闪光灯亮起",
            "visual_action": "母亲按下快门，冷静解开围裙搭在空椅背，推门而出",
            "expression_micro_acting": "深吸一口气，眼神平静不再回头",
            "eyeline_interaction": "不再看镜头与家人，视线直指门外",
            "speaker": "无",
            "dialogue": "无",
            "narration": "无",
            "voiceover_offscreen": "女儿画外喊“三二一！”",
            "ambient_sound": "门轴轻响",
            "sfx": "快门咔嚓声",
            "music": "低沉钢琴单音切入",
            "silence_pause": "解围裙前 1 秒全静音",
            "sound_evidence_source": "实际听辨",
            "transition": "黑屏收尾",
            "sound_bridge": "关门声与快门声叠合",
            "emotional_effect": "克制而锋利的情绪释放",
            "narrative_role": "高潮反转与情绪出口",
            "evidence_source": "直接观察",
        },
    ],
    "visual_dna_and_subtraction": {
        "lighting_and_color": "2700K 暖顶灯与门口冷蓝走廊形成冷暖割裂。",
        "composition_and_texture": "35mm 实拍细颗粒，前景遮挡营造局外人压迫感。",
        "original_actor_count": 5,
        "original_space_count": 2,
        "ai_subtraction_advice": [
            "将 5 位亲戚收敛为 2 位核心主角",
            "全片只保留 1 个独立餐厅单空间",
        ],
        "story_elements": [
            {
                "element_id": "EL01",
                "category": "人物",
                "name": "母亲",
                "key_traits": "50岁左右（推测），穿旧碎花围裙，习惯照顾他人却渴望被看见",
                "story_function": "情感共鸣载体，推动期待建立与清醒离席",
                "evidence_shots": ["S01", "S02"],
                "timecodes": ["00:00-00:14"],
                "is_inferred": True,
                "inference_note": "具体年龄为基于外貌的推测",
                "details": {"desire": "被家人看见", "obstacle": "家人的习惯性忽视"},
            },
            {
                "element_id": "EL02",
                "category": "人物关系",
                "name": "母女关系",
                "key_traits": "单向照料与习以为常的索取，女儿掌握现场话语权",
                "story_function": "制造家庭内部不公平感与冲突升级",
                "evidence_shots": ["S01"],
                "timecodes": ["00:00-00:06"],
                "is_inferred": False,
            },
            {
                "element_id": "EL03",
                "category": "道具",
                "name": "旧碎花围裙",
                "key_traits": "洗白棉布，从系在身上变为搭在空椅背上",
                "story_function": "象征照料者身份；解下动作完成无声决裂与情绪释放",
                "evidence_shots": ["S01", "S02"],
                "timecodes": ["00:00-00:14"],
                "is_inferred": False,
                "details": {"state_change": "系在身上 -> 解下搭在空椅背"},
            },
            {
                "element_id": "EL04",
                "category": "场景",
                "name": "老式家庭餐厅",
                "key_traits": "狭小暖光圆桌区配偏冷门廊边界",
                "story_function": "封闭聚会空间放大主角被挤出画面的物理边缘感",
                "evidence_shots": ["S01", "S02"],
                "timecodes": ["00:00-00:14"],
                "is_inferred": False,
            },
            {
                "element_id": "EL05",
                "category": "服装与造型",
                "name": "母亲旧毛衣与碎花围裙 vs 家人节日新衣",
                "key_traits": "灰旧居家服与鲜亮节日装的阶层/角色分工反差",
                "story_function": "视觉化体现主角在家中的服务者地位",
                "evidence_shots": ["S01"],
                "timecodes": ["00:00-00:06"],
                "is_inferred": False,
            },
        ],
    },
    "adaptation_blueprint": {
        "keep_skeleton": ["建立合理期待→即时落空", "静音停顿+物证状态变化完成体面抽离"],
        "swap_dimensions": ["人物关系", "核心道具", "场景空间"],
        "directions": [
            {
                "id": "DIR-01",
                "title": "老面馆父女打烊账本",
                "one_line_new_story": "女儿带网红团队拍老店转型视频，连拍三次都让父亲躲到油烟帘后，父亲合上旧账本安静关掉后厨总闸。",
                "core_characters_relations": "沉默寡言的老面馆父亲 × 急于证明自己的返乡女儿",
                "core_conflict_motivation": "父亲想守住老手艺尊严并帮女儿，女儿嫌父亲形象不够体面屡次让他避镜",
                "inherited_mechanisms": ["期待建立与落空", "主角与观众的信息差", "道具状态变化完成克制释放"],
                "major_original_changes": ["母女改父女", "生日聚会改老店探店拍摄", "围裙改旧账本与手背烫伤"],
                "emotional_outlet": "女儿回放素材看见油烟帘后父亲烫红的手背与合上的旧账本，主动关掉补光灯",
                "required_linkages": ["换父女关系后须同步替换围裙为旧账本，结局由离席改为双向醒悟或安静关闸"],
                "potential_risks": ["若女儿态度过于刻薄易脸谱化，需给足创业焦虑动机"],
                "target_space": "深夜老面馆单空间",
                "core_prop": "旧账本（S0摊开记账 → S1合上推回柜台）",
                "hook_idea": "手机补光灯啪地亮起，父亲本能把烫红的手背藏到油烟帘后。",
                "comparison": {
                    "emotional_resonance": "高（父爱沉默与代际误解极易击中两代观众）",
                    "mechanism_inheritance": "完整继承期待落差与无声情绪释放",
                    "originality_space": "高（人物关系、空间与信物均具独立表达）",
                    "plot_coherence": "高（人物动机与因果闭环自然）",
                    "ai_production_difficulty": "低（2人1景，静态与动作均稳）",
                    "recommendation_summary": "综合首推：兼顾高共鸣、强原创与低 AI 制片风险。",
                },
                "preset_decisions": {"AD01": "OPT-1", "AD02": "OPT-1"},
            },
            {
                "id": "DIR-02",
                "title": "修表铺师徒交接旧怀表",
                "one_line_new_story": "徒弟签下连锁品牌合作拍摄宣传片，三次把老师傅请出镜头，师傅放下调好时间的旧怀表摘下老花镜。",
                "core_characters_relations": "老修表师傅 × 追求商业扩张的徒弟",
                "core_conflict_motivation": "师徒对传统手艺价值的认知撕裂",
                "inherited_mechanisms": ["期待落空", "不公平感", "无声抽离"],
                "major_original_changes": ["家庭关系改职场师徒", "餐桌改老巷修表柜台"],
                "emotional_outlet": "老师傅把修好的怀表推回桌面，静默 1 秒后拉下卷帘门半格",
                "required_linkages": ["改师徒后对白需去除亲情撒娇感，强化利益与尊重冲突"],
                "potential_risks": ["情感共鸣门槛略高于家庭亲情"],
                "target_space": "老巷修表铺柜台单空间",
                "core_prop": "旧怀表（S0停走拆开 → S1走动合盖推回）",
                "hook_idea": "补光灯打亮新招牌，老师傅托着旧怀表被摄影师比手势请出画框。",
                "comparison": {
                    "emotional_resonance": "中高（偏向职场与匠人尊严共鸣）",
                    "mechanism_inheritance": "完整继承",
                    "originality_space": "高",
                    "plot_coherence": "高",
                    "ai_production_difficulty": "低（2人1景，手部与怀表特写���控）",
                    "recommendation_summary": "备选强项：差异化最明显，适合想避开家庭题材同质化时选用。",
                },
                "preset_decisions": {"AD01": "OPT-2", "AD02": "OPT-2"},
            },
        ],
        "decision_menu": [
            {
                "decision_id": "AD01",
                "dimension": "人物关系",
                "sub_dimension": "核心情感纽带",
                "original_setting": "家庭内默默付出的母亲与忽视她的女儿",
                "linked_elements": ["EL01", "EL02"],
                "linked_beats": ["B01", "B02"],
                "options": [
                    {"option_id": "OPT-1", "label": "老面馆父女", "detail": "沉默手艺父亲 × 急于转型拍视频的女儿"},
                    {"option_id": "OPT-2", "label": "修表铺师徒", "detail": "老修表匠 × 追逐商业包装的徒弟"},
                ],
                "ai_recommended_option": "OPT-1",
                "ai_recommendation_reason": "父女关系的克制隐忍与原片情绪机制契合度最高且受众面广。",
                "attribute_type": "linked_adaptation",
                "linkage_rules": ["更换人物关系后必须同步调整核心道具(AD02)与对白口吻"],
                "depends_on": [],
                "can_delete": False,
            },
            {
                "decision_id": "AD02",
                "dimension": "道具",
                "sub_dimension": "核心情感信物",
                "original_setting": "洗白旧碎花围裙（系在身上→解下搭椅背）",
                "linked_elements": ["EL03"],
                "linked_beats": ["B02"],
                "options": [
                    {"option_id": "OPT-1", "label": "旧账本", "detail": "S0摊开记账 → S1合上推回柜台边缘"},
                    {"option_id": "OPT-2", "label": "旧怀表", "detail": "S0拆开停走 → S1合盖走动推回桌面"},
                ],
                "ai_recommended_option": "OPT-1",
                "ai_recommendation_reason": "旧账本自然匹配老面馆父女设定并具备清晰视觉状态变化。",
                "attribute_type": "linked_adaptation",
                "linkage_rules": ["须与 AD01 选定的人物身份和空间职业相匹配"],
                "depends_on": ["AD01"],
                "can_delete": False,
            },
            {
                "decision_id": "AD03",
                "dimension": "核心剧情",
                "sub_dimension": "情绪机制骨架",
                "original_setting": "期待建立→被忽视落空→静默1秒后以物证状态变化完成体面抽离",
                "linked_elements": ["EL01", "EL03"],
                "linked_beats": ["B01", "B02"],
                "options": [
                    {"option_id": "OPT-1", "label": "完整继承情绪机制并重构事件", "detail": "保留期待落差与无声释放，重写具体事件与台词"},
                    {"option_id": "OPT-2", "label": "改为双向醒悟的温和释放", "detail": "对手回看画面发现细节后主动关灯致歉"},
                ],
                "ai_recommended_option": "OPT-1",
                "ai_recommendation_reason": "保留高共鸣核心机制同时确保新故事表达独立。",
                "attribute_type": "core_narrative_function",
                "linkage_rules": ["核心叙事功能若放弃，需重新设计全片高潮与结尾情绪出口"],
                "depends_on": ["AD01", "AD02"],
                "can_delete": False,
            },
            {
                "decision_id": "AD04",
                "dimension": "视觉表达",
                "sub_dimension": "服化与环境装饰细节",
                "original_setting": "洗白碎花居家围裙与暖光家用圆桌装饰",
                "linked_elements": ["EL05", "EL04"],
                "linked_beats": ["B01"],
                "options": [
                    {"option_id": "OPT-1", "label": "深灰布面工服配冷暖反差面馆隔断", "detail": "突出烟火气与手艺人质感"},
                    {"option_id": "OPT-2", "label": "藏青马甲配老木柜台与台灯暖光", "detail": "强化老巷匠人沉静氛围"},
                ],
                "ai_recommended_option": "OPT-1",
                "ai_recommendation_reason": "外观细节可自由替换且与老面馆方案一致。",
                "attribute_type": "free_adaptation",
                "linkage_rules": [],
                "depends_on": [],
                "can_delete": True,
            },
        ],
    },
}


class ReferenceBreakdownV2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name) / "projects"
        init_project("demo", "全家福", platform="douyin-9x16", projects_root=self.projects)
        self.root = self.projects / "demo"
        self.video = "reference/原片样本.mp4"
        (self.root / self.video).write_bytes(b"fake-video-content")

    def test_v21_full_save_reload_and_resave_consistency(self):
        saved = save_breakdown("demo", self.video, SAMPLE_BREAKDOWN_V21_JSON, projects_root=self.projects, model="antigravity")
        bd = saved["breakdown"]
        paths = breakdown_paths(self.root, self.video)
        self.assertTrue(paths["json"].is_file())
        self.assertTrue(paths["md"].is_file())
        self.assertEqual(SCHEMA_VERSION, bd["schema_version"])
        self.assertEqual("ready_for_review", bd["review_status"])
        self.assertTrue(bd["validation"]["structural_valid"])
        self.assertTrue(bd["validation"]["evidence_complete"])

        # Verify all 4 fixed core tables render cleanly with exact headers
        md = saved["markdown"]
        self.assertIn("## 表1｜爆款机制与剧情节拍表", md)
        self.assertIn("| 节拍编号 / 时间区间 / 关联原片镜号 | 剧情事件与信息增量 | 人物情绪 / 观众认知与情绪 | 留存机制与节奏 | 应继承的叙事功能 |", md)
        self.assertIn("## 表2｜逐镜视听拉片表", md)
        self.assertIn("| 镜号 / 起止时间码 / 时长 | 景别 / 机位 / 构图 / 运镜 | 画面与表演 | 对白与声音 | 剪辑与叙事作用 |", md)
        self.assertIn("## 表3｜原片故事要素清单", md)
        self.assertIn("| 要素编号 | 类别 | 原片要素 | 关键特征 | 剧情功能 | 证据镜号 / 时间码 |", md)
        self.assertIn("## 表4｜二创改编决策表", md)
        self.assertIn("| 决策编号 / 改编维度 | 原片设定及关联要素 | 具体改编选项 | AI 推荐及理由 | 创作者选择 | 联动调整 |", md)
        # AI recommendations must NOT appear as confirmed creator choice in Table 4
        self.assertIn("| 待确认 |", md)

        # Verify new V2.1 fields are retained after normalization
        self.assertEqual("长期默默付出被当成理所当然，连属于自己的节日都沦为背景板。", bd["core_diagnosis"]["core_pain_point"])
        self.assertEqual("期待建立与落空", bd["beats"][0]["retention_mechanisms"][0])
        self.assertEqual("母亲嘴角刚扬起又僵住，眼睑微垂", bd["shots"][0]["expression_micro_acting"])
        self.assertEqual("实际听辨", bd["shots"][0]["sound_evidence_source"])
        self.assertEqual(5, len(bd["visual_dna_and_subtraction"]["story_elements"]))
        self.assertEqual("旧碎花围裙", bd["visual_dna_and_subtraction"]["story_elements"][2]["name"])
        self.assertEqual(2, len(bd["adaptation_blueprint"]["directions"]))
        self.assertIn("综合首推", bd["adaptation_blueprint"]["directions"][0]["comparison"]["recommendation_summary"])
        self.assertEqual(4, len(bd["adaptation_blueprint"]["decision_menu"]))
        self.assertEqual("core_narrative_function", bd["adaptation_blueprint"]["decision_menu"][2]["attribute_type"])
        self.assertEqual("free_adaptation", bd["adaptation_blueprint"]["decision_menu"][3]["attribute_type"])

        # Reload and re-save: zero field loss & deterministic report_version (stable across non-substantive changes)
        loaded_json, loaded_md = load_breakdown(self.root, self.video)
        self.assertEqual(bd["report_version"], loaded_json["report_version"])
        self.assertEqual(md, loaded_md)
        non_substantive = copy.deepcopy(loaded_json)
        non_substantive["updated_at"] = "2099-01-01T00:00:00Z"
        non_substantive["model"] = "other-model-label"
        non_substantive["focus_note"] = "仅修改备注不影响正文"
        resaved = save_breakdown(
            "demo",
            self.video,
            non_substantive,
            projects_root=self.projects,
            model="other-model-label",
            review_status="confirmed",
        )
        self.assertEqual(bd["report_version"], resaved["breakdown"]["report_version"])
        self.assertEqual("confirmed", resaved["breakdown"]["review_status"])
        self.assertEqual(bd["beats"], resaved["breakdown"]["beats"])
        self.assertEqual(bd["shots"], resaved["breakdown"]["shots"])
        self.assertEqual(bd["visual_dna_and_subtraction"]["story_elements"], resaved["breakdown"]["visual_dna_and_subtraction"]["story_elements"])
        self.assertEqual(bd["adaptation_blueprint"]["decision_menu"], resaved["breakdown"]["adaptation_blueprint"]["decision_menu"])

        # Substantive edit (changing a beat) MUST advance report_version for downstream staleness detection
        substantive = copy.deepcopy(loaded_json)
        substantive["beats"][0]["plot_event"] = "母亲端出长寿面却被女儿推开。"
        resaved_changed = save_breakdown("demo", self.video, substantive, projects_root=self.projects, model="antigravity")
        self.assertNotEqual(bd["report_version"], resaved_changed["breakdown"]["report_version"])
        # Restore original for summary check
        save_breakdown("demo", self.video, loaded_json, projects_root=self.projects, model="antigravity")

        summaries = list_reference_breakdowns(self.root, [{"file": self.video, "name": "原片样本.mp4"}])
        self.assertEqual(5, summaries[self.video]["element_count"])
        self.assertEqual(4, summaries[self.video]["decision_count"])
        self.assertFalse(summaries[self.video]["markdown_diverged"])

    def test_dual_persistence_and_markdown_edit_divergence_warning(self):
        saved = save_breakdown("demo", self.video, SAMPLE_BREAKDOWN_JSON, projects_root=self.projects, model="antigravity")
        paths = breakdown_paths(self.root, self.video)
        self.assertTrue(paths["json"].is_file())
        self.assertTrue(paths["md"].is_file())
        self.assertEqual(1, len(saved["breakdown"]["adaptation_blueprint"]["directions"]))

        # Manual Markdown edit persists cleanly AND warns that JSON was not updated
        edited = save_breakdown_markdown("demo", self.video, "# 导演手动精修拉片\n关键反转在 12 秒。", projects_root=self.projects)
        self.assertIn("关键反转在 12 秒", edited["markdown"])
        self.assertTrue(edited["markdown_diverged"])
        self.assertEqual(MARKDOWN_EDIT_WARNING, edited["warning"])
        # Original JSON facts remain untouched
        reloaded, _ = load_breakdown(self.root, self.video)
        self.assertEqual(SAMPLE_BREAKDOWN_JSON["core_diagnosis"]["one_liner"], reloaded["core_diagnosis"]["one_liner"])

        summaries = list_reference_breakdowns(self.root, [{"file": self.video, "name": "原片样本.mp4"}])
        self.assertTrue(summaries[self.video]["markdown_diverged"])

        cleanup_breakdown(self.root, self.video)
        self.assertFalse(paths["json"].is_file())
        self.assertFalse(paths["md"].is_file())

    def test_legacy_v20_report_compatibility_without_fabrication(self):
        paths = breakdown_paths(self.root, self.video)
        paths["json"].parent.mkdir(parents=True, exist_ok=True)
        legacy_v20 = {
            "schema_version": "2.0",
            "source_file": self.video,
            "model": "legacy-agent",
            "updated_at": "2026-06-01T10:00:00Z",
            "transcript_source": "none",
            "core_diagnosis": {
                "one_liner": "旧版报告一句话片核。",
                "emotion_arc": "压抑→释放",
                "hook_3s": "开场门响",
                "twist_points": ["中段反转"],
                "ending_hook": "背影离开",
                "evidence_boundary": "仅抽帧",
            },
            "beats": [
                {"beat_id": "B01", "phase": "起势", "time_range": "00:00-00:05", "shot_ids": ["S01"], "function": "建立悬念", "pacing_note": "快切", "adaptable_slot": "可换场景"}
            ],
            "shots": [
                {"shot_id": "S01", "start_sec": 0.0, "end_sec": 5.0, "duration_sec": 5.0, "shot_size": "中景", "camera_angle_move": "固定", "visual_action": "推门进屋", "dialogue_or_caption": "[未提供]", "narrative_role": "起势"}
            ],
            "visual_dna_and_subtraction": {"lighting_and_color": "暖黄", "composition_and_texture": "颗粒", "editing_stats": {"shot_count": 1, "duration_sec": 5.0}, "ai_subtraction_advice": []},
            "adaptation_blueprint": {"keep_skeleton": ["门响钩子"], "swap_dimensions": ["场景"], "directions": []},
        }
        paths["json"].write_text(json.dumps(legacy_v20, ensure_ascii=False, indent=2), encoding="utf-8")

        loaded, md = load_breakdown(self.root, self.video)
        self.assertIsNotNone(loaded)
        self.assertTrue(is_legacy_breakdown(loaded))
        self.assertIn(LEGACY_UNANALYZED_MARK, md)
        self.assertIn("旧版报告一句话片核", md)
        self.assertIn("LEGACY_V20_FIELDS_MISSING", {i["code"] for i in loaded["validation"]["evidence_issues"]})

        summaries = list_reference_breakdowns(self.root, [{"file": self.video, "name": "原片样本.mp4"}])
        self.assertTrue(summaries[self.video]["is_legacy_v20"])
        self.assertEqual("2.0", summaries[self.video]["schema_version"])

    def test_honest_degradation_non_core_vs_core_missing_evidence(self):
        # 1. Missing non-core evidence (no audio listened, no transcript) -> graceful degradation to ready_for_review
        non_core = copy.deepcopy(SAMPLE_BREAKDOWN_V21_JSON)
        non_core["transcript_source"] = "none"
        non_core["core_diagnosis"]["evidence_coverage"].update({
            "audio_listened": "no",
            "subtitle_or_transcript_available": "no",
            "unconfirmed_items": ["环境音与配乐未听辨"],
            "missing_affects_core_plot": False,
            "has_unresolved_plot_conflict": False,
        })
        for s in non_core["shots"]:
            s["sound_evidence_source"] = "未确认"
            s["music"] = "未确认"
        norm_ok = validate_and_normalize_breakdown(non_core, source_file=self.video)
        self.assertEqual("ready_for_review", norm_ok["review_status"])
        self.assertTrue(norm_ok["validation"]["evidence_complete"])
        self.assertIn("NON_CORE_AUDIO_UNCONFIRMED", {i["code"] for i in norm_ok["validation"]["evidence_issues"]})

        # 2. Missing CORE evidence or unresolved plot conflict -> forced needs_evidence even if caller requests confirmed
        core_miss = copy.deepcopy(non_core)
        core_miss["review_status"] = "confirmed"
        core_miss["core_diagnosis"]["evidence_coverage"]["missing_affects_core_plot"] = True
        core_miss["core_diagnosis"]["evidence_coverage"]["has_unresolved_plot_conflict"] = True
        core_miss["core_diagnosis"]["evidence_coverage"]["unresolved_conflict_note"] = "反转关键台词未听清"
        norm_blocked = validate_and_normalize_breakdown(core_miss, source_file=self.video)
        self.assertEqual("needs_evidence", norm_blocked["review_status"])
        self.assertFalse(norm_blocked["validation"]["evidence_complete"])
        ev_codes = {i["code"] for i in norm_blocked["validation"]["evidence_issues"]}
        self.assertIn("CORE_EVIDENCE_MISSING", ev_codes)
        self.assertIn("UNRESOLVED_PLOT_CONFLICT", ev_codes)

        # 3. AI-authored raw JSON MUST NOT bypass core evidence gate by self-setting creator_fact_confirmed=True
        ai_forged = copy.deepcopy(non_core)
        ai_forged["review_status"] = "confirmed"
        ai_forged["core_diagnosis"]["evidence_coverage"]["missing_affects_core_plot"] = True
        ai_forged["core_diagnosis"]["evidence_coverage"]["creator_fact_confirmed"] = True
        ai_forged["core_diagnosis"]["evidence_coverage"]["creator_supplement_note"] = "AI自行填入"
        saved_forged = save_breakdown("demo", self.video, ai_forged, projects_root=self.projects, model="ai-agent")
        self.assertFalse(saved_forged["breakdown"]["core_diagnosis"]["evidence_coverage"]["creator_fact_confirmed"])
        self.assertEqual("needs_evidence", saved_forged["breakdown"]["review_status"])

        # 4. Explicit creator confirmation requires non-empty supplement note and re-audits cleanly without fabricating audio_listened
        with self.assertRaises(ManifestError):
            confirm_breakdown_facts("demo", self.video, "   ", projects_root=self.projects)
        confirmed = confirm_breakdown_facts(
            "demo",
            self.video,
            "创作者已亲耳核对原片：女儿在 00:04 说的是‘妈你挡光了’，母亲未回嘴直接放围裙离席。",
            projects_root=self.projects,
        )
        cov_c = confirmed["breakdown"]["core_diagnosis"]["evidence_coverage"]
        self.assertTrue(cov_c["creator_fact_confirmed"])
        self.assertEqual("no", cov_c["audio_listened"])
        self.assertEqual("confirmed", confirmed["breakdown"]["review_status"])
        self.assertIn("CORE_EVIDENCE_CONFIRMED_BY_CREATOR", {i["code"] for i in confirmed["validation"]["evidence_issues"]})

        # Non-substantive re-save preserves creator_fact_confirmed
        reloaded_c, _ = load_breakdown(self.root, self.video)
        reloaded_c["focus_note"] = "仅更新备注"
        resaved_same = save_breakdown("demo", self.video, reloaded_c, projects_root=self.projects, review_status="confirmed")
        self.assertTrue(resaved_same["breakdown"]["core_diagnosis"]["evidence_coverage"]["creator_fact_confirmed"])
        self.assertEqual("confirmed", resaved_same["breakdown"]["review_status"])

        # Substantive change to core facts invalidates creator_fact_confirmed and forces re-confirmation!
        mutated = copy.deepcopy(reloaded_c)
        mutated["beats"][0]["plot_event"] = "女儿直接把蛋糕推翻在地，两人大吵一架。"
        resaved_mut = save_breakdown("demo", self.video, mutated, projects_root=self.projects, review_status="confirmed")
        cov_m = resaved_mut["breakdown"]["core_diagnosis"]["evidence_coverage"]
        self.assertFalse(cov_m["creator_fact_confirmed"])
        self.assertTrue(cov_m["creator_fact_confirmation_invalidated"])
        self.assertEqual("needs_evidence", resaved_mut["breakdown"]["review_status"])
        mut_codes = {i["code"] for i in resaved_mut["validation"]["evidence_issues"]}
        self.assertIn("CORE_EVIDENCE_CONFIRMATION_STALE", mut_codes)
        self.assertIn("CORE_EVIDENCE_MISSING", mut_codes)

    def test_duplicate_ids_invalid_refs_and_invalid_time_intervals(self):
        broken = copy.deepcopy(SAMPLE_BREAKDOWN_V21_JSON)
        # Duplicate shot S01 + invalid shot time (end < start)
        broken["shots"].append({"shot_id": "S01", "start_sec": 10.0, "end_sec": 4.0, "duration_sec": -1.0, "visual_action": "重复镜号"})
        # Duplicate beat B01 + invalid time_range (start > end) + invalid shot ref S99
        broken["beats"].append({
            "beat_id": "B01",
            "phase": "推进",
            "time_range": "00:20-00:10",
            "shot_ids": ["S99"],
            "function": "测试异常",
        })
        # Duplicate element EL01 + invalid shot ref S88
        broken["visual_dna_and_subtraction"]["story_elements"].append({
            "element_id": "EL01",
            "category": "道具",
            "name": "重复要素",
            "evidence_shots": ["S88"],
        })
        # Duplicate decision AD01 + invalid element/beat/dep/option refs
        broken["adaptation_blueprint"]["decision_menu"].append({
            "decision_id": "AD01",
            "dimension": "道具",
            "original_setting": "测试",
            "linked_elements": ["EL99"],
            "linked_beats": ["B99"],
            "options": [{"option_id": "OPT-1", "label": "选项1"}],
            "ai_recommended_option": "OPT-999",
            "depends_on": ["AD99"],
        })

        norm = validate_and_normalize_breakdown(broken, source_file=self.video)
        self.assertFalse(norm["validation"]["structural_valid"])
        codes = {i["code"] for i in norm["validation"]["structural_issues"]}
        for expected in (
            "DUPLICATE_SHOT_ID",
            "DUPLICATE_BEAT_ID",
            "DUPLICATE_ELEMENT_ID",
            "DUPLICATE_DECISION_ID",
            "INVALID_SHOT_TIME",
            "INVALID_TIME_RANGE",
            "INVALID_SHOT_REF",
            "INVALID_ELEMENT_REF",
            "INVALID_BEAT_REF",
            "INVALID_OPTION_REF",
            "INVALID_DECISION_DEP",
        ):
            self.assertIn(expected, codes, f"Missing expected structural issue code: {expected}")

    def test_agent_handoff_and_llm_prompt_target_v21_without_prepare_ref(self):
        prompt = build_agent_breakdown_handoff("demo", "全家福", self.video, None)
        self.assertIn("save-breakdown", prompt)
        self.assertIn("demo", prompt)
        self.assertIn(self.video, prompt)
        self.assertIn("四张固定核心表", prompt)
        self.assertNotIn("prepare-ref", prompt)

        llm_prompt = build_breakdown_llm_prompt(
            {"title": "全家福", "platform": "douyin-9x16"},
            {"name": "抖音竖屏", "aspect_ratio": "9:16"},
            "仅画面",
            [{"shot_id": "S01", "start_sec": 0.0, "end_sec": 3.0, "duration_sec": 3.0}],
        )
        self.assertIn("story_elements", llm_prompt)
        self.assertIn("decision_menu", llm_prompt)
        self.assertIn("evidence_coverage", llm_prompt)

    def test_validate_requires_one_liner_and_checks_trusted_evidence_coverage(self):
        with self.assertRaises(ManifestError):
            validate_and_normalize_breakdown({"core_diagnosis": {}}, source_file=self.video)
        evidence = {
            "transcript_source": "user_srt",
            "shots": [
                {"shot_id": "S01", "start_sec": 0.0, "end_sec": 3.2, "duration_sec": 3.2, "frame_file": "reference/breakdown/x/frames/S01.jpg", "cue_text": "别回头"},
                {"shot_id": "S02", "start_sec": 3.2, "end_sec": 8.0, "duration_sec": 4.8, "frame_file": "reference/breakdown/x/frames/S02.jpg", "cue_text": ""},
            ],
            "editing_stats": {"shot_count": 2, "duration_sec": 8.0, "avg_shot_sec": 4.0, "fastest_shot_sec": 3.2, "longest_shot_sec": 4.8, "first_10s_shot_count": 2},
        }
        norm = validate_and_normalize_breakdown(
            {
                "core_diagnosis": {"one_liner": "测试片核"},
                "shots": [
                    {"shot_id": "S01", "shot_size": "特写", "visual_action": "捏紧扶手"},
                    {"shot_id": "S99", "shot_size": "全景", "visual_action": "多出的镜号"},
                ],
            },
            source_file=self.video,
            evidence=evidence,
        )
        self.assertEqual(2, len(norm["shots"]))
        self.assertEqual("reference/breakdown/x/frames/S01.jpg", norm["shots"][0]["frame_file"])
        self.assertIn("别回头", norm["shots"][0]["dialogue_or_caption"])
        self.assertIn("4.0", render_breakdown_markdown(norm))
        ev_stats = norm["validation"]["evidence_coverage_stats"]
        self.assertEqual(2, ev_stats["trusted_shot_count"])
        self.assertEqual(["S02"], ev_stats["missing_shot_ids"])
        self.assertEqual(["S99"], ev_stats["extra_shot_ids"])
        self.assertIn("EVIDENCE_SHOT_MISSING", {i["code"] for i in norm["validation"]["evidence_issues"]})
        self.assertIn("EVIDENCE_SHOT_EXTRA", {i["code"] for i in norm["validation"]["structural_issues"]})


if __name__ == "__main__":
    unittest.main()
