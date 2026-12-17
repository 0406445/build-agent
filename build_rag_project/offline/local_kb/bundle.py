"""本地 bundle 导出 / 推送到 RAG Studio 服务器。"""

from __future__ import annotations

import http.client
import json
import mimetypes
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

from . import store
from .ingest import unpack_embedding
from .search import status


def normalize_server(server: str) -> str:
    value = server.rstrip("/")
    if not value.endswith("/api"):
        value += "/api"
    return value


def _json_request(
    method: str,
    server: str,
    path: str,
    *,
    body: Any = None,
    api_key: str = "",
    timeout: float = 120.0,
) -> Any:
    url = normalize_server(server) + path
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["X-API-Key"] = api_key
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
            return json.loads(payload) if payload else None
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            detail = json.loads(payload).get("error", {})
        except Exception:
            detail = {}
        raise RuntimeError(
            f"HTTP {exc.code}: {detail.get('message') or payload[:300]}"
        ) from exc


def _post_files(
    server: str,
    path: str,
    files: list[Path],
    *,
    field: str = "files",
    params: dict[str, str] | None = None,
    api_key: str = "",
    timeout: float = 1800.0,
    filenames: list[str] | None = None,
) -> Any:
    boundary = f"----ragctl{uuid.uuid4().hex}"
    parts: list[tuple[bytes, Path]] = []
    for index, file_path in enumerate(files):
        name = (filenames[index] if filenames and index < len(filenames) else file_path.name).replace('"', "")
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        header = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode()
        parts.append((header, file_path))
    footer = f"--{boundary}--\r\n".encode()
    length = sum(len(header) + path.stat().st_size + 2 for header, path in parts) + len(footer)
    parsed = urllib.parse.urlparse(normalize_server(server))
    connection_class = (
        http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    )
    connection = connection_class(parsed.hostname, parsed.port, timeout=timeout)
    query = urllib.parse.urlencode(params or {})
    url_path = f"{parsed.path}{path}" + (f"?{query}" if query else "")
    try:
        connection.putrequest("POST", url_path)
        connection.putheader("Accept", "application/json")
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(length))
        if api_key:
            connection.putheader("X-API-Key", api_key)
        connection.endheaders()
        for header, file_path in parts:
            connection.send(header)
            with file_path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    connection.send(chunk)
            connection.send(b"\r\n")
        connection.send(footer)
        response = connection.getresponse()
        payload = response.read()
        if response.status >= 400:
            try:
                detail = json.loads(payload).get("error", {})
            except Exception:
                detail = {}
            raise RuntimeError(
                f"HTTP {response.status}: {detail.get('message') or payload[:300]}"
            )
        return json.loads(payload) if payload else None
    finally:
        connection.close()


def export_bundle(root: Path, out: Path, *, with_embeddings: bool = False) -> dict[str, Any]:
    conn = store.connect(root)
    try:
        kb = store.read_kb(root)
        documents = list(
            conn.execute(
                "SELECT d.*, s.path AS source_path, s.sha256, s.size, s.mime "
                "FROM document d JOIN source s ON s.id = d.source_id ORDER BY d.path"
            ).fetchall()
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            doc_lines: list[dict[str, Any]] = []
            chunk_lines: list[dict[str, Any]] = []
            for document in documents:
                source_path = root / document["source_path"]
                if source_path.is_file():
                    archive.write(source_path, document["source_path"])
                doc_lines.append(
                    {
                        "path": document["path"],
                        "filename": document["filename"],
                        "language": document["language"],
                        "cleaned_text": document["cleaned_text"],
                        "meta": json.loads(document["meta"] or "{}"),
                        "sha256": document["sha256"],
                        "size": document["size"],
                        "mime": document["mime"],
                        "source": document["source_path"],
                    }
                )
                chunks = conn.execute(
                    "SELECT * FROM chunk WHERE document_id = ? ORDER BY ordinal",
                    (document["id"],),
                ).fetchall()
                for chunk in chunks:
                    item = {
                        "path": document["path"],
                        "ordinal": chunk["ordinal"],
                        "heading": chunk["heading"],
                        "content": chunk["content"],
                        "tokens": chunk["tokens"],
                        "meta": json.loads(chunk["meta"] or "{}"),
                    }
                    if with_embeddings and chunk["embedding"]:
                        item["embedding"] = unpack_embedding(chunk["embedding"])
                    chunk_lines.append(item)
            manifest = {
                "schema_version": "1",
                "created_at": store.now(),
                "kb": {"name": kb.get("name", ""), "description": kb.get("description", "")},
                "embedding": kb.get("embedding", {}),
                "counts": {
                    "documents": len(doc_lines),
                    "chunks": len(chunk_lines),
                    "labels": 0,
                },
                "files": [
                    {
                        "path": line["source"],
                        "sha256": line["sha256"],
                        "size": line["size"],
                    }
                    for line in doc_lines
                ],
            }
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.writestr(
                "documents.jsonl",
                "\n".join(json.dumps(item, ensure_ascii=False) for item in doc_lines) + "\n",
            )
            archive.writestr(
                "chunks.jsonl",
                "\n".join(json.dumps(item, ensure_ascii=False) for item in chunk_lines) + "\n",
            )
            archive.writestr("labels.jsonl", "")
            return {
                "bundle": str(out),
                "bytes": out.stat().st_size,
                "documents": len(doc_lines),
                "chunks": len(chunk_lines),
                "with_embeddings": with_embeddings,
            }
    finally:
        conn.close()


def create_kb(server: str, name: str, description: str = "", api_key: str = "") -> dict[str, Any]:
    return _json_request(
        "POST",
        server,
        "/kbs",
        body={"name": name, "description": description},
        api_key=api_key,
    )


def _wait_job(server: str, job_id: str, api_key: str, timeout: float = 900.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = _json_request("GET", server, f"/jobs/{job_id}", api_key=api_key)
        if last.get("status") in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(1.0)
    return {**last, "status": "timeout"}


def push_bundle(
    root: Path,
    *,
    server: str,
    target_kb: str,
    api_key: str = "",
    dry_run: bool = False,
    prune: bool = False,
    with_embeddings: bool = False,
    wait: bool = True,
    bundle_path: Path | None = None,
) -> dict[str, Any]:
    bundle = bundle_path or root / "publish" / "kb.bundle.zip"
    export = export_bundle(root, bundle, with_embeddings=with_embeddings)
    params = {
        "mode": "bundle",
        "dry_run": "true" if dry_run else "false",
        "prune": "true" if prune else "false",
        "with_embeddings": "true" if with_embeddings else "false",
    }
    result = _post_files(
        server,
        f"/kbs/{target_kb}/imports",
        [bundle],
        field="file",
        params=params,
        api_key=api_key,
    )
    if result and result.get("job_id") and wait and not dry_run:
        result["job"] = _wait_job(server, str(result["job_id"]), api_key)
    return {"bundle": export, "import": result}


def push_source(
    root: Path,
    *,
    server: str,
    target_kb: str,
    api_key: str = "",
    wait: bool = True,
) -> dict[str, Any]:
    conn = store.connect(root)
    try:
        rows = list(conn.execute("SELECT path, filename FROM source ORDER BY added_at").fetchall())
    finally:
        conn.close()
    entries = [
        (root / row["path"], row["filename"])
        for row in rows
        if (root / row["path"]).is_file()
    ]
    uploaded: list[dict[str, Any]] = []
    for start in range(0, len(entries), 20):
        batch = entries[start : start + 20]
        result = _post_files(
            server,
            f"/kbs/{target_kb}/documents/batch",
            [item[0] for item in batch],
            field="files",
            api_key=api_key,
            filenames=[item[1] for item in batch],
        )
        uploaded.extend(result.get("documents", []) if result else [])
    jobs = []
    for document in uploaded:
        job = _json_request(
            "POST",
            server,
            f"/documents/{document['id']}/process",
            api_key=api_key,
        )
        jobs.append(job)
    if wait:
        for job in jobs:
            if job and job.get("job_id"):
                _wait_job(server, str(job["job_id"]), api_key)
    return {"uploaded": len(uploaded), "documents": uploaded, "jobs": jobs}


def push(
    root: Path,
    *,
    server: str,
    target_kb: str = "",
    create_name: str = "",
    mode: str = "bundle",
    api_key: str = "",
    dry_run: bool = False,
    prune: bool = False,
    with_embeddings: bool = False,
    wait: bool = True,
) -> dict[str, Any]:
    if not target_kb:
        if dry_run:
            raise ValueError("dry-run 需要 --target-kb；--create-kb 会真实创建 KB")
        if not create_name:
            raise ValueError("target_kb or create_name is required")
        created = create_kb(server, create_name, api_key=api_key)
        target_kb = str(created["id"])
    if mode == "source":
        result = push_source(
            root, server=server, target_kb=target_kb, api_key=api_key, wait=wait
        )
    else:
        result = push_bundle(
            root,
            server=server,
            target_kb=target_kb,
            api_key=api_key,
            dry_run=dry_run,
            prune=prune,
            with_embeddings=with_embeddings,
            wait=wait,
        )
    if not dry_run:
        kb = store.read_kb(root)
        kb["published"] = {
            "server": normalize_server(server),
            "kb_id": target_kb,
            "at": store.now(),
            "mode": mode,
        }
        store.write_kb(root, kb)
    return {"target_kb": target_kb, "result": result, "status": status(root)}
