from __future__ import annotations

import json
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
        cards[platform_id] = card
    return cards


def freshness_issues(root: Path | None = None, today: date | None = None) -> list[dict[str, Any]]:
    today = today or datetime.now(timezone.utc).date()
    cards = [*load_models(root).values(), *load_platforms(root).values()]
    issues: list[dict[str, Any]] = []
    for card in cards:
        raw = card.get("last_verified")
        days = int(card.get("stale_after_days", 0) or 0)
        if not raw or days <= 0:
            continue
        try:
            verified = date.fromisoformat(str(raw))
        except ValueError:
            issues.append({"id": card.get("id"), "level": "P1", "message": "invalid last_verified date"})
            continue
        age = (today - verified).days
        if age > days:
            issues.append({"id": card.get("id"), "level": "P1", "age_days": age, "message": "registry card is stale"})
    return issues

