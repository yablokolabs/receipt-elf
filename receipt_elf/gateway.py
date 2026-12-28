"""Tiny client for the Sprites connector gateway.

Credentials never live on the Sprite: every call goes to
http://sprite.internal/v1/gateway/<provider>/<connection>/..., and the
gateway attaches the key held by Fly.io.
"""
import json
import urllib.error
import urllib.request

GATEWAY_LIST = "http://sprite.internal/v1/gateway/list"
_bases = {}


def base(provider: str) -> str:
    if not _bases:
        with urllib.request.urlopen(GATEWAY_LIST, timeout=30) as r:
            data = json.load(r)
        for c in data.get("connections", []):
            _bases.setdefault(c["provider"], c["gateway_base_url"])
    if provider not in _bases:
        raise RuntimeError(f"connector '{provider}' is not available to this Sprite")
    return _bases[provider]


def call(provider, path, *, method="GET", body=None, headers=None, raw=False, timeout=120):
    url = base(provider) + path
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        else:
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read()
            return payload if raw else (json.loads(payload) if payload else {})
    except urllib.error.HTTPError as e:
        detail = e.read()[:1500].decode(errors="replace")
        raise RuntimeError(f"{provider} {method} {path} -> HTTP {e.code}: {detail}") from None
