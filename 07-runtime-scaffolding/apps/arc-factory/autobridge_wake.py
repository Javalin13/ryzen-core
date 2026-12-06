"""Validate a normalized AutoBridge CONSUME wake before dispatch.

Authentication and fetching are performed by the existing ingress. The
caller supplies trusted Git observations and persists the claim before
dispatch. This module performs no network, Git, or execution operations.
"""
from dataclasses import dataclass
import re


_GIT_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class DirectiveRevision:
    commit: str
    blob: str
    active_digest: str


@dataclass(frozen=True)
class ConsumeWake:
    repository: str
    lane: str
    commit: str
    blob: str


def validate_consume_wake(
    wake: ConsumeWake,
    current: DirectiveRevision,
    previous_active_digest: str,
    *,
    is_ancestor: bool,
    observed_wake_blob: str,
    observed_wake_active_digest: str,
) -> str:
    """Return the active digest to claim, or raise with a diagnostic reason.

    Ingress must resolve observed values from the wake commit, independently
    authenticate the sender, and fetch current main before calling this.
    A receipt-only advance can leave the wake commit behind current main.
    """
    if (wake.repository, wake.lane) != ("Javalin13/ryzen-core", "master"):
        raise ValueError("unexpected repository or lane")
    if not all(
        _GIT_SHA.fullmatch(value)
        for value in (wake.commit, wake.blob, current.commit, current.blob)
    ):
        raise ValueError("invalid Git object identifier")
    if not is_ancestor or wake.blob != observed_wake_blob:
        raise ValueError("wake does not match canonical Git history")
    if observed_wake_active_digest != current.active_digest:
        raise ValueError("wake directive has been superseded")
    if current.active_digest == previous_active_digest:
        raise ValueError("active directive has already been handled")
    return current.active_digest
