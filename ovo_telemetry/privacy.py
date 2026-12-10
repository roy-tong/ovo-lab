"""Client-side privacy guard: reject before persist, never redact on the server.

Sentry's ``beforeSend`` lesson is applied literally: sensitive content is
filtered in the producing process, before an event reaches the outbox. The
contract already closes every field; this module adds the second line of
defence for values that fit the schema but still look personal (emails, URLs,
absolute paths, long free text, control characters).
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List

from .constants import MAX_COMMENT_CHARS

#: Keys that may never appear in an automatically uploaded telemetry document.
DENY_KEYS = frozenset({
    "prompt", "prompts", "messages", "message", "content", "body", "text",
    "query", "queries", "keywords", "email", "phone", "address", "path",
    "file", "filename", "filepath", "url", "link", "uri", "token", "secret",
    "password", "cookie", "cookies", "authorization", "recipient", "contact",
    "subject", "transcript", "payload", "raw", "attachments", "attachment",
    "screenshot", "screenshots", "transcript_text", "result_text",
})

#: Fields that are user-authored on purpose and only exist in feedback.
USER_CONTENT_KEYS = frozenset({"comment"})

#: Identifier fields are validated by schema/pattern, not by PII value scanning.
IDENTIFIER_KEYS = frozenset({
    "event_id", "batch_id", "bundle_id", "challenge_id", "grant_ref",
    "installation_ref", "session_id", "invocation_id", "task_id", "run_id",
    "trace_id", "span_id", "parent_span_id", "attempt_id", "source_instance_id",
    "drop_report_id", "error_fingerprint", "confirmation_token_sha256",
    "confirmation_challenge_id", "confirmation_nonce", "confirmation_token",
    "content_sha256", "source_hash", "artifact_sha256", "sha256",
    "receipt_id", "acceptance_id", "contract_id", "deliverable_id", "subject_id",
})

PII_PATTERNS = (
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("url", re.compile(r"https?://", re.IGNORECASE)),
    ("posix_path", re.compile(r"(^|\s)/(Users|home|var|tmp|private|opt|mnt|Volumes)/")),
    ("windows_path", re.compile(r"[A-Za-z]:\\|\\Users\\", re.IGNORECASE)),
    ("secret", re.compile(r"(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|"
                          r"AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._-]{12,})")),
    ("ip_address", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("phone_cn", re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")),
    ("id_cn", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("bank_card", re.compile(r"(?<!\d)(?:\d[ -]?){15,18}\d(?!\d)")),
)

_CODE_RE = re.compile(r"[^A-Za-z0-9._-]+")
_HEX_RE = re.compile(r"^[0-9a-f]+$")


def sanitize_code(value: Any, fallback: str = "unknown", limit: int = 64) -> str:
    """Normalise an error/fallback/status code to a contract-safe token."""
    text = _CODE_RE.sub("_", str(value or "")).strip("._-")
    if not text:
        return fallback
    if not text[0].isalpha():
        text = "c_" + text
    return text[:limit]


def fingerprint(*parts: Any) -> str:
    """A stable, non-reversible error fingerprint (16 lowercase hex chars)."""
    payload = "\x1f".join(str(part or "") for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _scan_value(path: str, value: str, allow_user_content: bool) -> List[Dict[str, str]]:
    issues: List[Dict[str, str]] = []
    limit = MAX_COMMENT_CHARS if allow_user_content else 512
    if len(value) > limit:
        issues.append({"code": "VALUE_TOO_LONG", "path": path})
    if not allow_user_content and ("\n" in value or "\r" in value or "\t" in value):
        issues.append({"code": "CONTROL_CHARS", "path": path})
    if any(ord(char) < 32 for char in value) and not allow_user_content:
        issues.append({"code": "CONTROL_CHARS", "path": path})
    if allow_user_content:
        return issues
    for name, pattern in PII_PATTERNS:
        if pattern.search(value):
            issues.append({"code": "PII_" + name.upper(), "path": path})
    return issues


def scan_document(doc: Any, *, allow_user_content: bool = False,
                  allow_endpoint: bool = False) -> List[Dict[str, str]]:
    """Return every privacy issue in a document; an empty list means clean."""
    issues: List[Dict[str, str]] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                name = str(key)
                child = path + "." + name if path else name
                user_content = allow_user_content and name in USER_CONTENT_KEYS
                if name in DENY_KEYS and not user_content:
                    parent = path.rsplit(".", 1)[-1] if path else ""
                    if parent == "privacy" and item == "excluded":
                        continue
                    issues.append({"code": "DENY_KEY", "path": child})
                    continue
                if name == "endpoint" and allow_endpoint:
                    walk(item, child)
                    continue
                if name in IDENTIFIER_KEYS:
                    continue
                walk(item, child)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, "%s[%d]" % (path, index))
        elif isinstance(value, str):
            user_content = allow_user_content and path.rsplit(".", 1)[-1] in USER_CONTENT_KEYS
            issues.extend(_scan_value(path or "$", value, user_content))

    walk(doc, "")
    return issues


def is_clean(doc: Any, *, allow_user_content: bool = False,
             allow_endpoint: bool = False) -> bool:
    return not scan_document(doc, allow_user_content=allow_user_content,
                             allow_endpoint=allow_endpoint)


def assert_clean(doc: Any, *, allow_user_content: bool = False,
                 allow_endpoint: bool = False) -> None:
    issues = scan_document(doc, allow_user_content=allow_user_content,
                           allow_endpoint=allow_endpoint)
    if issues:
        raise ValueError("telemetry privacy guard rejected: %s"
                         % ", ".join("%s@%s" % (item["code"], item["path"])
                                     for item in issues))


def redact_error_text(text: str, limit: int = 120) -> str:
    """Keep only the shape of an error message, never the message itself.

    Callers should prefer an explicit error code. When only a message exists,
    this returns a short alphanumeric token useful for grouping, not debugging
    content.
    """
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    cleaned = _CODE_RE.sub("_", cleaned)
    return cleaned[:limit] or "unknown"


def scan_comment(text: str) -> List[Dict[str, str]]:
    """Detect sensitive content in a user-authored comment before upload."""
    issues: List[Dict[str, str]] = []
    for name, pattern in PII_PATTERNS:
        if pattern.search(str(text or "")):
            issues.append({"code": "PII_" + name.upper(), "path": "comment"})
    return issues


def scan_upload_payload(doc: Any, *, allow_comment: bool = True) -> List[Dict[str, str]]:
    """Server-side scan: closed fields plus value patterns, no trust in client."""
    issues = scan_document(doc, allow_user_content=allow_comment)
    if isinstance(doc, dict) and isinstance(doc.get("comment"), str):
        issues.extend(scan_comment(doc["comment"]))
    # A client-side declaration is not proof: reject explicit raw-content keys.
    def walk(value, path="", parent=""):
        if isinstance(value, dict):
            for key, item in value.items():
                child = path + "." + str(key) if path else str(key)
                name = str(key).lower()
                if parent != "privacy" and name in (
                        "raw", "prompt", "messages", "tool_arguments", "credentials",
                        "file_paths", "file_path"):
                    issues.append({"code": "RAW_CONTENT", "path": child})
                walk(item, child, name)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, "%s[%d]" % (path, index))
    walk(doc)
    return issues
