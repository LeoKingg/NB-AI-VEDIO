from __future__ import annotations

import functools
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .storage import REPO_ROOT

_MODELS_CACHE: dict[tuple[str, tuple[tuple[str, int, int], ...]], dict[str, dict[str, Any]]] = {}
_COMMON_CACHE: dict[tuple[str, int, int], list[dict[str, Any]]] = {}

STYLE_MATRIX_MODEL_RE = re.compile(
    r"主力生图[^\n]*?\b(nano-banana-3|seedream-5\.5|nano-banana-2\.1|chatgpt-image)\b",
    re.IGNORECASE,
)
KNOWN_MODEL_SLUG_RE = re.compile(r"\b(?:nano-banana-3|nano-banana-2\.1|seedream-5\.5|seedance-2\.5|seedance-2\.0|chatgpt-image)\b", re.IGNORECASE)
REGISTRY_ROOT = REPO_ROOT / "registry"


class RegistryError(ValueError):
    pass


def style_matrix_model(root: Path) -> str | None:
    path = root / "00_style_matrix.md"
    if not path.is_file():
        return None
    match = STYLE_MATRIX_MODEL_RE.search(path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1).lower() if match else None


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"Cannot load registry card {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RegistryError(f"Registry card must contain an object: {path}")
    return data


def rule_patterns(rule: dict[str, Any]) -> list[str]:
    patterns = rule.get("all_patterns", [])
    if not isinstance(patterns, list) or ("all_patterns" in rule and not patterns):
        raise RegistryError(f"Expected nonempty all_patterns in rule {rule.get('rule_id')!r}")
    if "pattern" in rule:
        patterns = [rule["pattern"], *patterns]
    if not patterns or not all(isinstance(p, str) and p for p in patterns):
        raise RegistryError(f"Missing regex in rule {rule.get('rule_id')!r}")
    return patterns


@functools.lru_cache(maxsize=512)
def compile_pattern(expression: str) -> re.Pattern[str]:
    return re.compile(expression, re.IGNORECASE)


def compiled_rule_patterns(rule: dict[str, Any]) -> list[re.Pattern[str]]:
    return [compile_pattern(expr) for expr in rule_patterns(rule)]


def validate_model_patterns(card: dict[str, Any], source: str = "") -> None:
    model_id = str(card.get("id") or source or "<unknown>")
    for bucket in ("hard_forbidden_patterns", "soft_warning_patterns"):
        for rule in card.get(bucket, []) or []:
            try:
                for expression in rule_patterns(rule):
                    compile_pattern(expression)
            except re.error as exc:
                rule_id = rule.get("rule_id", bucket)
                raise RegistryError(f"Invalid regex in model '{model_id}' rule '{rule_id}': {exc}") from exc


def load_common_advisories(root: Path | None = None) -> list[dict[str, Any]]:
    path = (root or REGISTRY_ROOT) / "common_advisories.json"
    if not path.is_file():
        path = REGISTRY_ROOT / "common_advisories.json"
        if not path.is_file():
            return []
    st = path.stat()
    cache_key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _COMMON_CACHE.get(cache_key)
    if cached is not None:
        return [dict(item) for item in cached]
    rules = _load_json(path)
    validate_model_patterns(rules, str(path))
    advisories = list(rules.get("soft_warning_patterns", []))
    _COMMON_CACHE[cache_key] = advisories
    return [dict(item) for item in advisories]


def load_models(root: Path | None = None) -> dict[str, dict[str, Any]]:
    model_root = (root or REGISTRY_ROOT) / "models"
    if not model_root.exists():
        return {}
    rule_paths = sorted(model_root.glob("*/rules.json"))
    sig = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in rule_paths)
    cache_key = (str(model_root.resolve()), sig)
    cached = _MODELS_CACHE.get(cache_key)
    if cached is not None:
        return {k: dict(v) for k, v in cached.items()}
    cards: dict[str, dict[str, Any]] = {}
    for rules_path in rule_paths:
        card = _load_json(rules_path)
        model_id = str(card.get("id") or rules_path.parent.name)
        if model_id in cards:
            raise RegistryError(f"Duplicate model id: {model_id}")
        validate_model_patterns(card, str(rules_path))
        card["_path"] = str(rules_path)
        card["guide"] = str(rules_path.with_name("guide.md"))
        cards[model_id] = card
    _MODELS_CACHE[cache_key] = cards
    return {k: dict(v) for k, v in cards.items()}


def load_platforms(root: Path | None = None) -> dict[str, dict[str, Any]]:
    platform_root = (root or REGISTRY_ROOT) / "platforms"
    cards: dict[str, dict[str, Any]] = {}
    if not platform_root.exists():
        return cards
    for path in sorted(platform_root.glob("*.json")):
        card = _load_json(path)
        platform_id = str(card.get("id") or path.stem)
        if platform_id in cards:
            raise RegistryError(f"Duplicate platform id: {platform_id}")
        cards[platform_id] = card
    return cards


def load_treatment_archetypes(root: Path | None = None) -> dict[str, dict[str, Any]]:
    path = (root or REGISTRY_ROOT) / "treatments" / "archetypes.json"
    if not path.is_file():
        path = REGISTRY_ROOT / "treatments" / "archetypes.json"
        if not path.is_file():
            return {}
    payload = _load_json(path)
    raw_items = payload.get("archetypes")
    if not isinstance(raw_items, list):
        raise RegistryError(f"Invalid archetypes list in {path}")
    archetypes: dict[str, dict[str, Any]] = {}
    for item in raw_items:
        if not isinstance(item, dict) or not str(item.get("id") or "").strip():
            raise RegistryError(f"Archetype entry missing id in {path}")
        aid = str(item["id"]).strip()
        if aid in archetypes:
            raise RegistryError(f"Duplicate archetype id: {aid}")
        archetypes[aid] = item
    return archetypes


def freshness_issues(root: Path | None = None, today: date | None = None) -> list[dict[str, Any]]:
    today = today or datetime.now(timezone.utc).date()
    cards = [*load_models(root).values(), *load_platforms(root).values()]
    issues: list[dict[str, Any]] = []
    for card in cards:
        cid = card.get("id")
        raw = card.get("last_verified")
        raw_days = card.get("stale_after_days")
        if not raw or not str(raw).strip():
            issues.append({"id": cid, "level": "P1", "message": "missing last_verified date"})
            continue
        try:
            days = int(raw_days) if raw_days is not None else 0
        except (TypeError, ValueError):
            days = 0
        if days <= 0:
            issues.append({"id": cid, "level": "P1", "message": "missing or invalid stale_after_days"})
            continue
        try:
            verified = date.fromisoformat(str(raw).strip())
        except ValueError:
            issues.append({"id": cid, "level": "P1", "message": "invalid last_verified date"})
            continue
        age = (today - verified).days
        if age < 0:
            issues.append({"id": cid, "level": "P1", "age_days": age, "message": "last_verified date is in the future"})
        elif age > days:
            issues.append({"id": cid, "level": "P1", "age_days": age, "message": "registry card is stale"})
    return issues

