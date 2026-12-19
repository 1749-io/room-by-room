"""Localhost HTTP server for the live Room by Room House Studio.

Strictly binds to ``127.0.0.1`` using the Python standard library only.
"""

from __future__ import annotations

import json
import mimetypes
import re
import threading
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from room_by_room import house_revisions as revisions
from room_by_room import units as units_mod
from room_by_room.studio.render import render_studio_html
from room_by_room.studio.snapshot import collect_house_snapshot

HOST = "127.0.0.1"
MAX_POST_BYTES = 64 * 1024

EXTRA_MIME_TYPES: dict[str, str] = {
    ".svg": "image/svg+xml; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".gltf": "model/gltf+json",
    ".glb": "model/gltf-binary",
    ".csv": "text/csv; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


class PathSecurityError(ValueError):
    """Raised when a requested file path attempts traversal or escapes target_dir."""


def _resolve_safe_file(root: Path, raw_rel: str) -> Path:
    """Validate and resolve a house-relative file path strictly inside ``root``."""
    if not raw_rel:
        raise PathSecurityError("Empty file path")

    decoded = unquote(raw_rel)
    for candidate in (raw_rel, decoded):
        if "\x00" in candidate or "\\" in candidate:
            raise PathSecurityError("Backslash or null byte in file path")
        if candidate.startswith("/") or re.match(r"^[A-Za-z]:", candidate):
            raise PathSecurityError("Absolute path is not permitted")

    parts = decoded.split("/")
    if any(part in {"", ".", ".."} or ":" in part or any(ord(ch) < 32 for ch in part) for part in parts):
        raise PathSecurityError("Path traversal segment rejected")

    root_resolved = root.resolve()
    current = root_resolved
    for part in parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise PathSecurityError("Symlinks cannot be served")

    resolved = current.resolve()
    if resolved == root_resolved or not resolved.is_relative_to(root_resolved):
        raise PathSecurityError("Resolved path escapes project root")
    return resolved


def _clean_md_cell(text: str) -> str:
    return " ".join(text.replace("|", "/").splitlines()).strip()


def _record_homeowner_answer(
    root: Path,
    *,
    reply: str,
    topic: str = "",
    revision: str = "",
    affects: str = "",
) -> dict[str, Any]:
    """Record a homeowner reply in decisions.md and, where eligible, handover-answers."""
    clean_reply = reply.strip()
    if not clean_reply:
        raise ValueError("Supply a non-empty homeowner reply.")

    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    revision_answer_rel: str | None = None

    if (root / "project.json").is_file() and revision.strip():
        try:
            rev_id = revisions.revision_id(revision.strip())
            has_record = (revisions.record_dir(root, rev_id) / "record.json").is_file()
            has_preview = (root / revisions.WORK / rev_id / "decision-preview.json").is_file()
            ans_target = revisions.answer_path(root, rev_id)
            if (has_record or has_preview) and not ans_target.is_file():
                saved_path = revisions.record_answer(root, rev_id, clean_reply)
                revision_answer_rel = saved_path.resolve().relative_to(root.resolve()).as_posix()
        except (OSError, ValueError):
            revision_answer_rel = None

    decisions_file = root / "decisions.md"
    if not decisions_file.is_file():
        house_title = root.name.replace("-", " ").title()
        if (root / "project.json").is_file():
            try:
                house_title = json.loads((root / "project.json").read_text(encoding="utf-8-sig")).get("name") or house_title
            except (OSError, ValueError):
                pass
        header = (
            f"# {house_title} decisions\n\n"
            "| Date | Decision or open question | Why it matters | Affected rooms or items | Owner and next action |\n"
            "| --- | --- | --- | --- | --- |\n"
        )
        decisions_file.write_text(header, encoding="utf-8", newline="\n")

    existing = decisions_file.read_text(encoding="utf-8-sig")
    sep = "" if existing.endswith("\n") else "\n"
    clean_topic = _clean_md_cell(topic) or "Homeowner reply"
    if revision.strip():
        clean_topic = f"{clean_topic} ({_clean_md_cell(revision)})"
    clean_affects = _clean_md_cell(affects) or "Project review"
    row = f"| {today} | Homeowner reply: {_clean_md_cell(clean_reply)} | {clean_topic} | {clean_affects} | Recorded via Room by Room Studio |\n"
    decisions_file.write_text(existing + sep + row, encoding="utf-8", newline="\n")

    return {
        "recorded_at": now.isoformat(),
        "decisions_file": "decisions.md",
        "revision_answer_file": revision_answer_rel,
    }


class StudioHTTPServer(ThreadingHTTPServer):
    """Thread-safe localhost HTTP server hosting a single Studio directory."""

    daemon_threads = True

    def __init__(
        self,
        target_dir: Path,
        port: int = 0,
        units: str | None = None,
        *,
        quiet: bool = True,
    ) -> None:
        self.target_dir = Path(target_dir).expanduser().resolve()
        self.units = units_mod.normalise_units(units) if units is not None else None
        self.quiet = quiet
        self.write_lock = threading.Lock()
        # Validate target directory eagerly so callers fail fast on invalid paths.
        collect_house_snapshot(self.target_dir, units=self.units)
        super().__init__((HOST, int(port)), StudioRequestHandler)

    @property
    def base_url(self) -> str:
        return f"http://{HOST}:{self.server_port}"


class StudioRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for Studio UI, JSON snapshot, safe files and replies."""

    server: StudioHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if not getattr(self.server, "quiet", True):
            super().log_message(format, *args)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8")

    def _units_from_query(self, query: str) -> str | None:
        params = parse_qs(query, keep_blank_values=False)
        raw = params.get("units", [None])[0]
        if raw is None:
            return self.server.units
        try:
            return units_mod.normalise_units(raw)
        except ValueError:
            return self.server.units

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        route = parsed.path

        if route in {"/", "/index.html"}:
            try:
                snapshot = collect_house_snapshot(self.server.target_dir, units=self._units_from_query(parsed.query))
                html_doc = render_studio_html(snapshot, live=True)
            except (OSError, ValueError) as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return
            self._send_bytes(HTTPStatus.OK, html_doc.encode("utf-8"), "text/html; charset=utf-8")
            return

        if route == "/api/snapshot":
            try:
                snapshot = collect_house_snapshot(self.server.target_dir, units=self._units_from_query(parsed.query))
            except (OSError, ValueError) as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, snapshot)
            return

        if route.startswith("/files/"):
            rel_part = route[len("/files/") :]
            try:
                resolved = _resolve_safe_file(self.server.target_dir, rel_part)
            except PathSecurityError as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return

            if not resolved.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found"})
                return

            try:
                content = resolved.read_bytes()
            except OSError:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "File could not be read"})
                return

            suffix = resolved.suffix.lower()
            ctype = EXTRA_MIME_TYPES.get(suffix) or mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
            self._send_bytes(HTTPStatus.OK, content, ctype)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {route}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        if parsed.path != "/api/answer":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {parsed.path}"})
            return

        raw_len = self.headers.get("Content-Length")
        try:
            length = int(raw_len) if raw_len is not None else -1
        except ValueError:
            length = -1
        if length <= 0:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Request body is required."})
            return
        if length > MAX_POST_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Request body is too large."})
            return

        raw_body = self.rfile.read(length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body."})
            return

        if not isinstance(payload, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Expected a JSON object."})
            return

        reply = payload.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'reply' must be a non-empty string."})
            return

        topic = payload.get("topic") if isinstance(payload.get("topic"), str) else ""
        revision = payload.get("revision") if isinstance(payload.get("revision"), str) else ""
        affects = payload.get("affects") if isinstance(payload.get("affects"), str) else ""

        with self.server.write_lock:
            try:
                receipt = _record_homeowner_answer(
                    self.server.target_dir,
                    reply=reply,
                    topic=topic,
                    revision=revision,
                    affects=affects,
                )
                fresh = collect_house_snapshot(self.server.target_dir, units=self.server.units)
            except (OSError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

        self._send_json(HTTPStatus.OK, {"ok": True, **receipt, "snapshot": fresh})


def create_server(
    target_dir: Path,
    port: int = 0,
    units: str | None = None,
    *,
    quiet: bool = True,
) -> StudioHTTPServer:
    """Create a localhost-only Studio HTTP server (pass ``port=0`` for an ephemeral port)."""
    return StudioHTTPServer(target_dir=target_dir, port=port, units=units, quiet=quiet)


def serve_house_studio(
    target_dir: Path,
    *,
    port: int = 8749,
    units: str | None = None,
    open_browser: bool = False,
) -> None:
    """Serve the live visual House Studio on ``127.0.0.1`` until interrupted."""
    server = create_server(target_dir, port=port, units=units, quiet=False)
    url = server.base_url
    print(f"Room by Room House Studio running at {url} (Press Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
