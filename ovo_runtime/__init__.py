"""Shared external I/O runtime for OVO Lab products.

Consolidates horizontal browser transport (``ovo_runtime.transport``,
``ovo_runtime.cdp``), execution control (``ovo_runtime.authorization``,
``ovo_runtime.lease``, ``ovo_runtime.audit``), scoped capability sessions
(``ovo_runtime.browser``) and bounded read-only acquisition
(``ovo_runtime.acquisition``).
"""
from __future__ import annotations

from . import acquisition, audit, authorization, browser, cdp, lease, transport
from .audit import AuditLedger
from .authorization import AuthorizationGrant, GrantError, RevocationRegistry, script_sha256
from .lease import SiteLease, SiteLeaseError, SiteLeaseManager

__all__ = [
    "acquisition", "audit", "authorization", "browser", "cdp", "lease", "transport",
    "AuditLedger", "AuthorizationGrant", "GrantError", "RevocationRegistry", "script_sha256",
    "SiteLease", "SiteLeaseError", "SiteLeaseManager",
]
