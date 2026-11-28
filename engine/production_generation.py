"""Quote one exact darkroom asset, run it once and collect the provider's result."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from .channels.dreamina_cli import JimengError, call_jimeng
from .ingest import ingest_bytes
from .linter import lint_manifest
from .manifest import (MANIFEST_LOCK, ManifestError, load_manifest, phase4_status, project_dir,
                       resolve_approved_unit_file, sandbox_path, set_video_review, validate_unit_id)
from .media import IMAGE_EXTS, is_plain, valid_component
from .registry import load_platforms
from .video_linter import lint_video_text, parse_video_document, resolve_binding_target


ACTIVE = {"submitting", "running", "uncertain"}
MODELS = {"seedream-5.5": "seedream_5.5", "seedance-2.5": "Seedance_2.5",
          "seedance-2.0": "seedance2.0_vision"}


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _database(root, kind, target):
    if kind == "image":
        if not isinstance(target, str) or validate_unit_id(target) != target:
            raise ManifestError("请选择已登记的静帧。")
    elif (kind != "video" or not isinstance(target, str)
          or not re.fullmatch(r"E[0-9]{2,5}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", target)
          or not valid_component(target.split("/")[1])):
        raise ManifestError("请选择一个已登记的静帧或视频片段。")
    # On Windows resolving a newly created SQLite file can clash with another
    # connection's exclusive startup lock. Validate its parent and literal name.
    path = sandbox_path(root, ".production") / (_digest([kind, target]) + ".sqlite3")
    if not is_plain(path):
        raise ManifestError("任务账本路径包含链接，无法读写。")
    return path


@contextmanager
def _transaction(path):
    path.parent.mkdir(exist_ok=True)
    try:
        with closing(sqlite3.connect(path, timeout=4)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            yield db
    except sqlite3.OperationalError as exc:
        raise ManifestError("这项生成操作正在处理，请稍后刷新。") from exc


def _last(db):
    row = db.execute("SELECT body FROM orders ORDER BY rowid DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else {"status": "idle"}


def _save(db, record):
    db.execute("INSERT INTO orders VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
               (record["quote_id"], json.dumps(record, ensure_ascii=False)))


def _public(record):
    return {field: record[field] for field in
            ("status", "quote_id", "model", "credits", "balance", "file", "message", "deducted")
            if field in record}


def generation_status(slug, kind, target, projects_root=None):
    path = _database(project_dir(slug, projects_root), kind, target)
    if not path.is_file():
        return {"status": "idle"}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='orders'").fetchone():
            return {"status": "idle"}
        return _public(_last(db))


def _binding(root):
    try:
        config = json.loads(sandbox_path(root, ".jimeng/config.json").read_text(encoding="utf-8-sig"))
        space = config["space"]
        project = str(config["projectId"])
        team = str(space["team_id"])
        if not project.isascii() or not project.isdigit() or not team.isascii() or not team.isdigit():
            raise ValueError
        if space.get("api_origin", "https://jimeng.jianying.com") != "https://jimeng.jianying.com":
            raise ValueError
        return {"project": project, "team": team, "scope": space.get("account_scope", "")}
    except (KeyError, TypeError, OSError, ValueError):
        raise ManifestError("请先为本剧目创建或绑定即梦正式画布。") from None


def _model(id_):
    if id_ not in MODELS:
        raise ManifestError(f"当前即梦通道未接入所选模型 {id_}，请先选择受支持的生成模型。")
    return MODELS[id_]


def _image_spec(root, manifest, target):
    unit = manifest.get("units", {}).get(target)
    if not unit or unit.get("layer") not in {"entity", "hero", "shot"}:
        raise ManifestError("请先准备此静帧。")
    errors = [f for f in lint_manifest(manifest, project_root=root, mode="ready", unit_ids={target})
              if f.level == "P0"]
    if errors:
        raise ManifestError("静帧尚未通过机械检查：" + errors[0].message)
    refs = list(unit.get("refs") or [])
    for dep in set(unit.get("depends_on") or []) | set(refs):
        if resolve_approved_unit_file(manifest, dep, root)[2]:
            raise ManifestError(f"请先通过并定稿依赖素材 {dep}。")
    prompt = unit["prompt"]
    labels = re.findall(r"\{\{([^{}]+)\}\}", prompt)
    if labels and re.search(r"图\s*[1-9]", prompt):
        raise ManifestError("静帧提示词混用了参考图编号与即梦别名。")
    # Named refs written by the director bind by explicit unit ID or title.
    # An arbitrary alias order is not enough evidence to bind people's faces.
    media = []
    for i, uid in enumerate(refs, 1):
        referenced, rel, _ = resolve_approved_unit_file(manifest, uid, root)
        alias = f"参考{i}"
        if labels:
            names = {uid, referenced.get("title"), alias, f"图{i}", f"参考图{i}"}
            entity = manifest.get("entities", {}).get(referenced.get("entity_group"), {}).get(referenced.get("entity_id"), {})
            names.add(entity.get("name"))
            matches = {label for label in labels if label in names}
            if len(matches) != 1:
                raise ManifestError(f"请在提示词中用双花括号标明 {uid} 的参考别名。")
            alias = matches.pop()
        media.append(("--ref", alias, rel))
    if labels and set(labels) != {alias for _, alias, _ in media}:
        raise ManifestError("即梦别名与本次定稿参考图不一致。")
    if not labels:
        def substitute(match):
            index = int(match[1])
            if index > len(media):
                raise ManifestError("提示词引用了不存在的参考图编号。")
            return "{{" + media[index - 1][1] + "}}"
        prompt = re.sub(r"图\s*([1-9][0-9]*)", substitute, prompt)
    node_type = {"actors": "role", "spaces": "scene"}.get(unit.get("entity_group"), "image")
    if not unit.get("aspect_ratio") or not unit.get("resolution"):
        raise ManifestError("请先为此静帧确定画幅和分辨率。")
    return {"type": node_type, "model": _model(unit.get("model") or manifest["project"]["default_image_model"]),
            "title": unit.get("title") or target, "prompt": prompt, "media": media,
            "params": {"ratio": unit["aspect_ratio"], "resolution": unit["resolution"]}}


def _video_spec(root, manifest, target):
    episode, segment = target.split("/")
    if (manifest.get("video_reviews", {}).get(target) or {}).get("status") == "revise":
        raise ManifestError("此片段标记为剪辑微调，请先在放映厅按批注处理。如需重新生成，请选择重拍。")
    act = episode[1:]
    ready, blockers = phase4_status(manifest, root, act)
    if not ready:
        raise ManifestError("本幕尚有待定稿的关键帧或底座：" + "、".join(blockers[:4]))
    script = sandbox_path(root, "shots/" + episode + ".md")
    if not script.is_file():
        raise ManifestError("请先完成本幕动态编导。")
    text = script.read_text(encoding="utf-8-sig")
    lint = lint_video_text(text, project_root=root, manifest=manifest, act=act)
    if lint["p0"]:
        raise ManifestError("视频提示词未通过机械检查：" + next(
            item["message"] for item in lint["findings"] if item["level"] == "P0"))
    sections = [s for s in parse_video_document(text)["segments"] if s["id"] == segment]
    if len(sections) != 1 or not sections[0]["table"] or not sections[0]["binding"]:
        raise ManifestError("视频片段尚未就绪，请检查动态编导稿。")
    item = sections[0]
    duration = item["table"]["duration_sec"]
    if not duration.is_integer():
        raise ManifestError("即梦视频时长需要整秒。")
    binding = item["binding"]
    inputs = [(flag, "", binding[k]) for flag, k in (("--first-frame", "first_frame"), ("--last-frame", "last_frame"))
              if binding.get(k)]
    inputs.extend(("--ref", ref.get("alias") or "", ref["target"]) for ref in binding.get("refs", []))
    media = []
    for flag, alias, source in inputs:
        _, rel, error = resolve_binding_target(source, root, manifest)
        if error or not rel or not (rel.startswith("assets/generated/") or rel.startswith("assets/audio/")):
            raise ManifestError("片段引用的静帧或干声不再可用，请重新检查。")
        media.append((flag, alias, rel))
    platform = load_platforms().get(manifest["project"]["platform"], {})
    model = _model(lint["model"])
    header = text[:400].lower()
    if model == "Seedance_2.5" and "seedance_2.5_flash" in header:
        model = "Seedance_2.5_flash"
    if model == "seedance2.0_vision" and "fast" in header:
        model = "seedance2.0_fast_vision"
    return {"type": "video", "model": model, "title": target, "prompt": item["body"], "media": media,
            "params": {"ratio": platform.get("aspect_ratio", "16:9"), "resolution": "720p",
                       "duration": int(duration), "generateAudio": "true"}}


def _spec(root, kind, target):
    from .production_prepare import require_semantic_approval
    manifest = load_manifest(root.name, root.parent)
    if not manifest["project"].get("script_locked"):
        raise ManifestError("请先审阅剧本并确认锁本。")
    if kind == "image":
        spec = _image_spec(root, manifest, target)
        stage = {"entity": "bases", "shot": "shots", "hero": "hero"}[manifest["units"][target]["layer"]]
        require_semantic_approval(root.name, stage, target, root.parent)
    else:
        spec = _video_spec(root, manifest, target)
        require_semantic_approval(root.name, "video", target.split("/")[0][1:], root.parent)
    # Bind the actual bytes as well as approved IDs so replacement in place
    # invalidates a quote even if an upstream filename stayed the same.
    spec["hashes"] = [_file_hash(sandbox_path(root, rel)) for _, _, rel in spec["media"]]
    spec["created"] = manifest["project"]["created_at"]
    return spec


def _configure(root, binding, key, spec, directory):
    prompt = directory / "prompt.md"
    prompt.write_text(spec["prompt"], encoding="utf-8")
    args = ["node", "create", "--key", key, "--type", spec["type"], "--model", spec["model"],
            "--name", spec["title"], "--prompt-file", str(prompt)]
    for flag, alias, rel in spec["media"]:
        value = "file:" + str(sandbox_path(root, rel))
        args.extend([flag, alias + "=" + value if alias else value])
    for field, value in spec["params"].items():
        args.extend(["--param", f"{field}={value}"])
    data = call_jimeng(root, binding, args)
    if not isinstance(data, dict) or not data.get("nodeId"):
        raise ManifestError("即梦尚未返回可报价的节点。")
    return str(data["nodeId"])


def _node_config(root, record):
    data = call_jimeng(root, record["binding"], ["node", "get", "--key", record["key"], "--full"])
    if not isinstance(data, dict) or str(data.get("nodeId")) != record["node"] or not data.get("config"):
        raise ManifestError("画布节点已变化，请重新报价。")
    if (data.get("state") or {}).get("status") in {"submitted", "running", "succeeded"}:
        raise ManifestError("该画布节点已有生成任务，请检查即梦任务后重新报价。")
    return _digest(data["config"])


def _price(root, record):
    data = call_jimeng(root, record["binding"], ["credit", "estimate", "--node-id", record["node"]])
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or len(items) != 1:
        raise ManifestError("即梦没有给出本次节点的单项报价。")
    item = items[0]
    if not isinstance(item, dict) or item.get("priceStatus") != "available" or data.get("unknownCount", 0):
        raise ManifestError("即梦暂未给出确定价格，请稍后重新报价。")
    if str(item.get("nodeId") or record["node"]) != record["node"]:
        raise ManifestError("即梦报价未对应这次生成节点。")
    price, balance = item.get("estimatedCredits"), data.get("balance")
    if any(type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in (price, balance)):
        raise ManifestError("即梦没有返回完整的价格和余额。")
    return price, balance


def quote_generation(slug, kind, target, projects_root=None):
    root = project_dir(slug, projects_root)
    with _transaction(_database(root, kind, target)) as db:
        previous = _last(db)
        if previous["status"] in ACTIVE:
            return _public(previous)
        binding, spec = _binding(root), _spec(root, kind, target)
        signature = _digest(spec)
        if (previous["status"] == "quoted" and previous["binding"] == binding
                and previous["signature"] == signature):
            try:
                unchanged = _node_config(root, previous) == previous["remote_config"]
            except ManifestError:
                unchanged = False
            if unchanged:
                price, balance = _price(root, previous)
                if price == previous["credits"]:
                    previous["balance"] = balance
                    _save(db, previous)
                    return _public(previous)
        order = uuid.uuid4().hex
        folder = sandbox_path(root, ".production/" + order)
        folder.mkdir()
        key = "darkroom/" + target.replace("/", "-") + "-" + order[:12]
        node = _configure(root, binding, key, spec, folder)
        record = {"status": "quoted", "quote_id": order, "binding": binding, "key": key,
                  "node": node, "model": spec["model"], "signature": signature,
                  "created": spec["created"], "kind": kind, "target": target}
        record["remote_config"] = _node_config(root, record)
        record["credits"], record["balance"] = _price(root, record)
        _save(db, record)
        return _public(record)


def confirm_generation(slug, kind, target, quote_id, projects_root=None):
    root = project_dir(slug, projects_root)
    path = _database(root, kind, target)
    if not isinstance(quote_id, str) or not re.fullmatch(r"[a-f0-9]{32}", quote_id) or not path.is_file():
        raise ManifestError("请先取得本次生成的报价并确认积分。")
    with _transaction(path) as db:
        record = _last(db)
        if record.get("quote_id") != quote_id:
            raise ManifestError("这份报价已失效，请查看最新报价。")
        if record["status"] != "quoted":
            return _public(record)
        if _binding(root) != record["binding"] or _digest(_spec(root, kind, target)) != record["signature"]:
            raise ManifestError("画布、素材或制作内容已变化，请重新报价。")
        if _node_config(root, record) != record["remote_config"]:
            raise ManifestError("即梦画布上的生成设置已修改，请重新报价。")
        price, balance = _price(root, record)
        if price != record["credits"]:
            raise ManifestError("即梦实时报价已变化，请取得新报价再确认。")
        if price > balance:
            raise ManifestError("即梦积分余额不足，请检查余额后重新报价。")
        record.update(status="submitting", balance=balance, message="报价已确认，正在向即梦提交。")
        _save(db, record)

    # Durable at-most-once barrier: after this commit all recovery uses node
    # result, including after a crashed server or lost acknowledgement.
    try:
        data = call_jimeng(root, record["binding"], ["node", "run", "--node-id", record["node"]])
        result = _one_result(data)
        status = result.get("status")
        if status == "failed":
            updates = {"status": "failed", "message": "即梦反馈生成失败，重试需重新报价。"}
        elif status in {"submitted", "running", "succeeded"}:
            updates = {"status": "running", "message": "即梦已接单，正在等待或下载素材。"}
        else:
            raise ManifestError("提交状态待核实。")
        if result.get("runId"):
            updates["run"] = str(result["runId"])
    except ManifestError as exc:
        if isinstance(exc, JimengError) and exc.code == "SUBMIT_REJECTED":
            updates = {"status": "failed", "message": "即梦明确拒绝提交，本次未扣费。请检查生成设置后重新报价。"}
        else:
            updates = {"status": "uncertain", "message": "即梦提交回执不明确，正在查询同一节点。"}
    with _transaction(path) as db:
        current = _last(db)
        if current.get("quote_id") == quote_id and current["status"] in {"submitting", "uncertain"}:
            current.update(updates)
            _save(db, current)
        return _public(current)


def _one_result(data):
    if isinstance(data, dict) and isinstance(data.get("status"), str):
        return data
    items = data
    if isinstance(data, dict):
        items = data.get("items") or data.get("results")
    if isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict):
        return items[0]
    raise ManifestError("即梦还未返回此节点的确切结果。")


def _publish_video(root, target, asset, order, slug, projects_root):
    destination = sandbox_path(root, "out/" + target + ".mp4")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if asset.suffix.lower() != ".mp4":
        raise ManifestError("即梦返回的视频格式无法用于本片粗剪。")
    if destination.is_file() and _file_hash(destination) == _file_hash(asset):
        return destination.relative_to(root).as_posix()
    if destination.is_file():
        backup = sandbox_path(root, "out/" + target.split("/")[0] + "/old/" +
                              destination.stem + "-" + order + ".mp4")
        backup.parent.mkdir(exist_ok=True)
        if not backup.is_file():
            shutil.copy2(destination, backup)
    # Invalidate the previous approval before replacing the file so a crash
    # can never transfer it to an unseen new version.
    set_video_review(slug, target, "pending", projects_root=projects_root)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".part", delete=False) as temp:
        staged = Path(temp.name)
    try:
        shutil.copyfile(asset, staged)
        os.replace(staged, destination)
    finally:
        staged.unlink(missing_ok=True)
    return destination.relative_to(root).as_posix()


def _collect(root, record, result, output, projects_root):
    rel = result.get("localPath")
    if not rel and isinstance(result.get("localPaths"), list) and len(result["localPaths"]) == 1:
        rel = result["localPaths"][0]
    if not isinstance(rel, str) or not rel:
        raise ManifestError("即梦生成已完成，下载仍待确认。")
    asset = (root / rel).resolve()
    if asset.parent != output or not asset.is_file() or not asset.stat().st_size:
        raise ManifestError("生成文件还未完整下载，请稍后查询。")
    kind, target = record["kind"], record["target"]
    with MANIFEST_LOCK:
        try:
            still_current = _digest(_spec(root, kind, target)) == record["signature"]
        except ManifestError:
            still_current = False
        if not still_current:
            record.update(status="failed", message="素材已下载，但制作依据已变化。原结果保留在即梦画布。")
            return
        if kind == "image":
            if asset.suffix.lower() not in IMAGE_EXTS:
                raise ManifestError("即梦返回的静帧格式无法入账。")
            entry = ingest_bytes(root.name, target, asset.read_bytes(), asset.name, projects_root=projects_root,
                                 channel="jimeng-novel", submit_id=record.get("run") or record["node"])
            file = entry["record"]["file"]
        else:
            file = _publish_video(root, target, asset, record["quote_id"], root.name, projects_root)
    record.update(status="done", file=file, message="素材已入账，请在暗房中审阅。")


def poll_generation(slug, kind, target, projects_root=None, *, expected_id=None):
    root = project_dir(slug, projects_root)
    path = _database(root, kind, target)
    if not path.exists():
        return {"status": "idle"}
    with _transaction(path) as db:
        record = _last(db)
        if expected_id and record.get("quote_id") != expected_id:
            raise ManifestError("此记录已经由新的生成任务取代。")
        if record["status"] not in ACTIVE:
            return _public(record)
        if _binding(root) != record["binding"]:
            raise ManifestError("画布绑定已经改变，请恢复原绑定以查询这项已提交的任务。")
        output = sandbox_path(root, ".production/" + record["quote_id"] + "/download")
        output.mkdir(exist_ok=True)
        try:
            data = call_jimeng(root, record["binding"], ["node", "result", "--node-id", record["node"],
                                                         "--out", str(output)])
            result = _one_result(data)
            if result.get("runId") and record.get("run") and str(result["runId"]) != record["run"]:
                raise ManifestError("画布运行记录已变化，请核实本次原始任务。")
            if result.get("runId"):
                record["run"] = str(result["runId"])
            if isinstance(result.get("credits"), dict):
                record["deducted"] = result["credits"].get("deducted")
            if result.get("status") == "succeeded":
                _collect(root, record, result, output, projects_root)
            elif result.get("status") == "failed":
                record.update(status="failed", message="即梦反馈生成失败。如需重做，请重新报价。")
            elif result.get("status") in {"submitted", "running"}:
                record.update(status="running", message="即梦正在生成，完成后会回到暗房。")
            else:
                record.update(status="uncertain", message="仍在核实原节点状态，请稍后再查。")
        except (ManifestError, OSError) as exc:
            record.update(status="uncertain", message=str(exc) if isinstance(exc, ManifestError)
                          else "本机文件暂时不可用，请稍后再查。")
        _save(db, record)
        return _public(record)
