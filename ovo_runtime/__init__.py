"""Shared external I/O runtime for OVO Lab products.

Consolidates horizontal browser transport (``ovo_runtime.browser``), loopback
Chrome DevTools Protocol transport (``ovo_runtime.cdp``), explicit write
authorization (``ovo_runtime.authorization``), cross-process site leases
(``ovo_runtime.lease``) and bounded read-only acquisition
(``ovo_runtime.acquisition``) so Askovo, Growovo, Verovo and Folovo share one
audited implementation while keeping product-specific authorization, quotas and
domain semantics separate.
"""
from __future__ import annotations

from . import acquisition, authorization, browser, cdp, lease
from .authorization import AuthorizationGrant, GrantError, script_sha256
from .lease import SiteLease, SiteLeaseError, SiteLeaseManager

__all__ = [
    "acquisition", "authorization", "browser", "cdp", "lease",
    "AuthorizationGrant", "GrantError", "script_sha256",
    "SiteLease", "SiteLeaseError", "SiteLeaseManager",
]
