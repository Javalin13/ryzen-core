"""Hermes session-policy upgrade: shared candidate, no runtime side effects.

A new toolset cannot be applied to a session with a different frozen launch
policy. Only an explicit pre-query toolset mismatch permits a new attempt.
Existing sessions and memory are retained; recall across sessions is a separate
acceptance gate. Never retry a possibly executed user request here.
"""
RESUME_POLICY_REFUSAL = (
    "Resume retains gateway session policy; creation overrides are unsupported on resume."
)


def requires_new_session(returncode: int, stderr: str, resumed: bool) -> bool:
    return (
        returncode != 0
        and resumed
        and RESUME_POLICY_REFUSAL in stderr
        and "--toolsets" in stderr
    )
