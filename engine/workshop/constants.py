from __future__ import annotations

import threading


DRAFT_WRITE_LOCK = threading.RLock()


WORKSHOP_DIR = "script_workshop"


STATE_REL = f"{WORKSHOP_DIR}/state.json"


VERSIONS_REL = f"{WORKSHOP_DIR}/versions"


MAX_TEXT = 192 * 1024


CHINESE_NUMS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


ENTRY_A_SEMANTIC_DIMENSIONS: list[dict[str, str]] = [
    {"id": "opening_hook", "label": "开场是否建立明确的异常、冲突或悬念"},
    {"id": "mechanism_transfer", "label": "原片值得继承的叙事机制是否得到有效迁移"},
    {"id": "emotion_climax", "label": "情绪是否自然递进，高潮及情绪释放是否成立"},
    {"id": "character_motivation", "label": "角色行为是否符合其身份、关系及动机"},
    {"id": "plot_causality", "label": "关键事件、信息揭示、反转及结局是否因果自洽"},
    {"id": "original_expression", "label": "新故事是否具备独立的情节、对白及表达"},
    {"id": "config_adherence", "label": "是否遵守创作者已经确认的改编配置与联动关系"},
    {"id": "ai_producibility", "label": "是否符合 AI 制片能力、对白字数与高危动作要求"},
    {"id": "platform_fit", "label": "故事时长、节奏切分与平台画幅表达是否适配"},
]

# G1-04: unified pre-lock comprehensive check covers both adaptation linkage & screenplay quality in 1 pass.
UNIFIED_PRELOCK_REVIEW_MODE = "unified_prelock_v2"


MECHANICAL_CHECK_DISCLAIMER = (
    "机械检查仅核验结构完整性、编号引用、改编配置确认状态与锁本阶段边界，不等同于剧本故事优秀；"
    "剧作质量须结合 AI 9 维语义验收与创作者人工审阅。"
)


SEMANTIC_REVIEW_DISCLAIMER = (
    "AI 语义质量验收仅供参考，不等同于创作者最终批准，也不构成法律意义上的原创性认证。"
)
