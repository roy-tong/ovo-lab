"""Shared external I/O runtime for OVO Lab products.

Consolidates horizontal browser transport (``ovo_runtime.browser``), loopback
Chrome DevTools Protocol transport (``ovo_runtime.cdp``) and bounded read-only
acquisition (``ovo_runtime.acquisition``) so Askovo, Growovo, Verovo and Folovo
share one audited implementation while keeping product-specific authorization,
quotas and domain semantics separate.
"""
from __future__ import annotations

from . import acquisition, browser, cdp

__all__ = ["acquisition", "browser", "cdp"]
