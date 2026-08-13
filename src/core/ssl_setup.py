"""Force Python's stdlib ``ssl`` to verify against certifi's bundled CAs.

Why this module exists
----------------------
On a Windows venv, Python's ``ssl`` module ships with an empty/default CA
trust store. ``requests`` / ``urllib3`` / yfinance / curl_cffi all rely on
that store to validate HTTPS certificates — so Yahoo Finance's cert chain
fails with::

    SSL: CERTIFICATE_VERIFY_FAILED
    certificate verify failed: unable to get local issuer certificate

Setting ``SSL_CERT_FILE`` / ``REQUESTS_CA_BUNDLE`` env vars helps in some
codepaths, but ``ssl`` caches its default context in ``ssl._create_default_https_context``,
which is read at module-import time and ignored thereafter. The robust fix
is to swap ``ssl.create_default_context`` for a function that points at
certifi's bundle. This module does exactly that; importing it once at
process start fixes every subsequent HTTPS call.

Use
---
At the very top of any module that calls out to HTTPS APIs::

    from src.core.ssl_setup import install_certificate_authority  # noqa: F401

or call ``install_certificate_authority()`` explicitly. Idempotent.
"""

from __future__ import annotations

import os
import ssl

import certifi


_INSTALLED = False


def install_certificate_authority() -> str:
    """Point Python's stdlib ssl at certifi's bundle and return the bundle path.

    Safe to call multiple times — only the first call has any effect. Sets the
    usual env vars (``SSL_CERT_FILE``, ``CURL_CA_BUNDLE``, ``REQUESTS_CA_BUNDLE``)
    for downstream libraries that consult them, and replaces
    ``ssl.create_default_context`` so the stdlib also trusts the bundle.

    Returns the absolute path to the CA bundle.
    """
    global _INSTALLED
    cert_path = certifi.where()

    # 1. Env vars for libraries that consult them (curl_cffi, requests, etc.)
    os.environ.setdefault("SSL_CERT_FILE", cert_path)
    os.environ.setdefault("CURL_CA_BUNDLE", cert_path)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", cert_path)

    if not _INSTALLED:
        # 2. Override ssl.create_default_context so the stdlib itself trusts certifi.
        original = ssl.create_default_context

        def _patched_create_default_context(*args, **kwargs):
            # If the caller explicitly disabled verification, leave it alone.
            if "cafile" in kwargs or kwargs.get("purpose") is not None:
                return original(*args, **kwargs)
            return original(cafile=cert_path)

        ssl.create_default_context = _patched_create_default_context
        _INSTALLED = True

    return cert_path


# Auto-install when imported, so callers can simply write
# `import src.core.ssl_setup  # noqa` at module top.
install_certificate_authority()
