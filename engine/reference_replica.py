"""Compatibility API for reference adaptation."""
from .adaptation_config import (
    DECISION_ACTIONS,
    DIALOGUE_POLICIES,
    DIALOGUE_RULES,
    PROFILES,
    REPLICA_FILE,
    SCHEMA_VERSION,
    apply_direction_to_selections,
    build_agent_replica_handoff,
    clean_adaptation_text,
    cleanup_replica_for_source,
    compute_replica_config_version,
    create_replica,
    disable_replica,
    get_replica,
    replica_prompt_context,
    run_mechanical_linkage_check,
    save_linkage_review,
    save_replica_config,
)
from .services import replica_action
from .adaptation_checks import LINKAGE_SEMANTIC_DIMENSIONS
