"""Factory candidate: build a native Hermes remote MCP entry from reviewed inputs.
No network calls, account grants, credentials, installs or runtime writes.
The trusted provisioner supplies a reviewed catalog entry, not arbitrary model input.
"""
import re
from urllib.parse import urlsplit


def prepare_remote_entry(reviewed, approved_tools):
    """Prepare a disabled, least-privilege OAuth entry for a single Owner profile.

    Endpoint and tool review, network egress policy, isolated profile, account
    consent, discovery and actual activation must be enforced by the caller.
    An HTTPS syntax check alone does not validate the destination.
    """
    if set(reviewed) != {"name", "url", "tools"}:
        raise ValueError("reviewed catalog entry required")
    name = reviewed["name"]
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name):
        raise ValueError("invalid connection name")
    url = reviewed["url"]
    if not isinstance(url, str) or any(c.isspace() for c in url):
        raise ValueError("invalid endpoint")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.port not in (None, 443)):
        raise ValueError("reviewed HTTPS endpoint required; no inline credentials")
    available = reviewed["tools"]
    if not isinstance(available, list) or not isinstance(approved_tools, list):
        raise ValueError("explicit tool lists required")
    for items in (available, approved_tools):
        if not items or any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", x) for x in items):
            raise ValueError("explicit non-wildcard tools required")
    if not set(approved_tools).issubset(available):
        raise ValueError("tool not in reviewed catalog")
    return name, {
        "url": url,
        "auth": "oauth",
        "enabled": False,
        "ssl_verify": True,
        "trust": "untrusted",
        "tools": {"include": sorted(set(approved_tools)), "resources": False, "prompts": False},
        "sampling": {"enabled": False},
        "elicitation": {"enabled": False},
        "events": False,
    }
