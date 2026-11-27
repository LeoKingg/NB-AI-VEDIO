from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .manifest import known_asset_ids
from .registry import REGISTRY_ROOT, load_models


PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME)\b|\[待填[^\]]*\]|\{\{[^}]+\}\}", re.IGNORECASE)
ENGLISH_RE = re.compile(r"[A-Za-z]{3,}")


@dataclass(frozen=True)
class Finding:
    level: str
    rule_id: str
    message: str
    unit_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def lint_manifest(data: dict[str, Any], registry_root=None, project_root: Path | None = None) -> list[Finding]:
    findings: list[Finding] = []
    if not data.get("project", {}).get("script_locked"):
        findings.append(Finding("P0", "ENG-SCRIPT-LOCK", "Script is not locked"))
    models = load_models(registry_root or REGISTRY_ROOT)
    known = known_asset_ids(data)
    for unit_id, unit in data.get("units", {}).items():
        prompt = str(unit.get("prompt") or "")
        model_id = str(unit.get("model") or data.get("project", {}).get("default_image_model", ""))
        card = models.get(model_id)
        if not card:
            findings.append(Finding("P0", "ENG-MODEL", f"Unknown model: {model_id}", unit_id))
            continue
        if PLACEHOLDER_RE.search(prompt):
            findings.append(Finding("P0", "ENG-TODO", "Prompt contains an unfinished placeholder", unit_id))
        refs = unit.get("refs", []) or []
        max_refs = int(card.get("capabilities", {}).get("max_refs", 0) or 0)
        if max_refs and len(refs) > max_refs:
            findings.append(Finding("P0", "ENG-MAX-REFS", f"Reference count {len(refs)} exceeds {max_refs}", unit_id))
        for ref in refs:
            if ref not in known:
                findings.append(Finding("P0", "ENG-MISSING-REF", f"Unknown reference: {ref}", unit_id))
                continue
            referenced = data.get("units", {}).get(ref)
            if referenced is not None:
                approved = referenced.get("approved_version")
                record = next((item for item in referenced.get("versions", []) if item.get("version") == approved), None)
                if not approved or record is None:
                    findings.append(Finding("P0", "ENG-REF-NOT-APPROVED", f"Reference has no approved version: {ref}", unit_id))
                elif project_root is not None:
                    relative = record.get("file")
                    target = (project_root / str(relative)).resolve() if relative else None
                    base = project_root.resolve()
                    if target is None or (target != base and base not in target.parents) or not target.is_file():
                        findings.append(Finding("P0", "ENG-REF-NOT-ON-DISK", f"Approved reference file is missing: {ref}", unit_id))
        for prop_id, state_id in (unit.get("state_tags") or {}).items():
            states = data.get("entities", {}).get("props", {}).get(prop_id, {}).get("states", {})
            if state_id not in states:
                findings.append(Finding("P0", "ENG-STATE", f"Unknown state {prop_id}:{state_id}", unit_id))
        requires_cn = bool(card.get("capabilities", {}).get("require_cn_translation_when_en"))
        if requires_cn and ENGLISH_RE.search(prompt) and not str(unit.get("prompt_cn") or "").strip():
            findings.append(Finding("P0", "ENG-BILINGUAL", "English prompt requires a Chinese translation", unit_id))
        for rule in card.get("hard_forbidden_patterns", []):
            try:
                matched = re.search(str(rule.get("pattern", "")), prompt, re.IGNORECASE)
            except re.error:
                matched = None
            if matched and rule.get("rule_id") != "ENG-TODO":
                findings.append(Finding("P0", str(rule.get("rule_id", "MODEL-HARD")), str(rule.get("message", "Model rule violation")), unit_id))
        for rule in card.get("soft_warning_patterns", []):
            try:
                matched = re.search(str(rule.get("pattern", "")), prompt, re.IGNORECASE)
            except re.error:
                matched = None
            if matched:
                findings.append(Finding("P1", str(rule.get("rule_id", "MODEL-SOFT")), str(rule.get("message", "Model advisory")), unit_id))
    return findings


def summary(findings: list[Finding]) -> dict[str, Any]:
    p0 = sum(item.level == "P0" for item in findings)
    p1 = sum(item.level == "P1" for item in findings)
    return {"status": "PASS" if p0 == 0 else "FAIL", "p0": p0, "p1": p1, "findings": [item.to_dict() for item in findings]}

