from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_ROOT = REPO_ROOT / "registry"


class RegistryError(ValueError):
    pass


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"Cannot load registry card {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RegistryError(f"Registry card must contain an object: {path}")
    return data


def validate_model_patterns(card: dict[str, Any], source: str = "") -> None:
    model_id = str(card.get("id") or source or "<unknown>")
    for bucket in ("hard_forbidden_patterns", "soft_warning_patterns"):
        for rule in card.get(bucket, []) or []:
            pattern = str(rule.get("pattern", ""))
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                rule_id = rule.get("rule_id", bucket)
                raise RegistryError(f"Invalid regex in model '{model_id}' rule '{rule_id}': {exc}") from exc


def load_models(root: Path | None = None) -> dict[str, dict[str, Any]]:
    model_root = (root or REGISTRY_ROOT) / "models"
    cards: dict[str, dict[str, Any]] = {}
    if not model_root.exists():
        return cards
    for rules_path in sorted(model_root.glob("*/rules.json")):
        card = _load_json(rules_path)
        model_id = str(card.get("id") or rules_path.parent.name)
        if model_id in cards:
            raise RegistryError(f"Duplicate model id: {model_id}")
        validate_model_patterns(card, str(rules_path))
        card["_path"] = str(rules_path)
        card["guide"] = str(rules_path.with_name("guide.md"))
        cards[model_id] = card
    return cards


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

