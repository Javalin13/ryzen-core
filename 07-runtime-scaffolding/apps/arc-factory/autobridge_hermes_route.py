"""R05 native route producer for reviewed host integration; not an installer.

Only the trusted PRIME host may construct this binding, after checking the
installed interface and standing authorization. Never expose it as a model tool.
No adapter fallback, new session, synthetic Founder message or permission grant.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class StagedWake:
    cycle: str
    base: str
    blob: str
    digest: str
    prompt: str


class HermesRouteBinding:
    """Use Hermes' existing committed-route automation admission, not local simulation.

    runner, adapter, source and stage are host-owned, never event payload fields.
    stage must return the actual authorized, pinned native prompt or None; it
    must check current authority, route, freshness and the read-only canary scope.
    It must not dispatch. This review candidate does not install that hook.
    """
    def __init__(self, *, runner, adapter, source, stage):
        if getattr(adapter, 'gateway_runner', None) is not runner:
            raise ValueError('adapter/runner mismatch')
        if not getattr(adapter, 'supports_async_delivery', True):
            raise ValueError('push route required')
        self.runner, self.adapter, self.source, self.stage = runner, adapter, source, stage

    async def admit(self, mission):
        from gateway.session_automation import admit_route_wake
        if (getattr(self.adapter, 'gateway_runner', None) is not self.runner
                or getattr(self.runner, '_draining', False)
                or self.runner._is_session_running(self.runner._session_key_for_source(self.source))):
            return False
        if not (re.fullmatch(r'mission-[0-9a-f]{32}', mission.cycle)
                and re.fullmatch(r'[0-9a-f]{40}', mission.base)
                and re.fullmatch(r'[0-9a-f]{40}', mission.blob)
                and re.fullmatch(r'[0-9a-f]{64}', mission.digest)):
            raise ValueError('invalid pinned mission')
        staged = await self.stage(mission)
        if not isinstance(staged, StagedWake):
            return False
        if (staged.cycle, staged.base, staged.blob, staged.digest) != (
                mission.cycle, mission.base, mission.blob, mission.digest):
            raise ValueError('staged context differs from admitted claim')
        if not staged.prompt.strip() or len(staged.prompt) > 25000:
            raise ValueError('invalid native prompt')
        if staged.prompt.startswith('Founder authenticated Consume.'):
            raise ValueError('automatic origin must not claim manual authentication')
        # True here means committed to the existing native route FIFO only.
        # False or exception: no fallback. The claim owner must reconcile.
        return await admit_route_wake(
            self.runner, self.adapter, self.source, staged.prompt,
            'ryz3n-autowake', request_id=mission.cycle) is True
