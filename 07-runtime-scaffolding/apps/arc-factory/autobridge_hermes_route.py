"""R05 native route producer for reviewed host integration; not an installer.

Only the trusted PRIME host may construct this binding, after checking the
installed interface and standing authorization. Never expose it as a model tool.
No adapter fallback, new session, synthetic Founder message or permission grant.
"""
import asyncio
from dataclasses import dataclass
import re

from autobridge_native_ingress import NativeWakeClaims, QualificationPlan, deliver_once, observe_master_wake
from autobridge_wake import ConsumeWake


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
    def __init__(self, *, runner, adapter, source, stage, commit_guard=None):
        if getattr(adapter, 'gateway_runner', None) is not runner:
            raise ValueError('adapter/runner mismatch')
        if not getattr(adapter, 'supports_async_delivery', True):
            raise ValueError('push route required')
        self.runner, self.adapter, self.source, self.stage = runner, adapter, source, stage
        if commit_guard is not None and not callable(commit_guard):
            raise TypeError('host commit guard required')
        self.commit_guard = commit_guard

    def _available(self):
        return (getattr(self.adapter, 'gateway_runner', None) is self.runner
                and getattr(self.adapter, 'supports_async_delivery', False) is True
                and not getattr(self.runner, '_draining', False)
                and not self.runner._is_session_running(
                    self.runner._session_key_for_source(self.source)))

    async def prepare(self, mission):
        if not self._available():
            return None
        if not (re.fullmatch(r'mission-[0-9a-f]{32}', mission.cycle)
                and re.fullmatch(r'[0-9a-f]{40}', mission.base)
                and re.fullmatch(r'[0-9a-f]{40}', mission.blob)
                and re.fullmatch(r'[0-9a-f]{64}', mission.digest)):
            raise ValueError('invalid pinned mission')
        staged = await self.stage(mission)
        if not isinstance(staged, StagedWake):
            return None
        if (staged.cycle, staged.base, staged.blob, staged.digest) != (
                mission.cycle, mission.base, mission.blob, mission.digest):
            raise ValueError('staged context differs from admitted claim')
        if not staged.prompt.strip() or len(staged.prompt) > 25000:
            raise ValueError('invalid native prompt')
        if staged.prompt.startswith('Founder authenticated Consume.'):
            raise ValueError('automatic origin must not claim manual authentication')
        return staged

    async def _admit_prepared(self, mission, staged):
        from gateway.session_automation import AdmissionReplay, admit_route_wake
        if not self._available():
            return False
        if (staged.cycle, staged.base, staged.blob, staged.digest) != (
                mission.cycle, mission.base, mission.blob, mission.digest):
            raise ValueError('prepared context differs from admitted claim')
        # True here means committed to the existing native route FIFO only.
        # False or exception: no fallback. The claim owner must reconcile.
        replay = AdmissionReplay()
        if self.commit_guard is not None:
            # Consumed only by the reviewed native automation write hook.
            replay.ryz3n_commit_guard = lambda: self.commit_guard(mission)
        admitted = await admit_route_wake(
            self.runner, self.adapter, self.source, staged.prompt,
            'ryz3n-autowake', request_id=mission.cycle, replay=replay)
        # Native transactional stamp distinguishes a new admission from a
        # replay or unknown acknowledgement. An existing row requires
        # reconciliation, not another execution or a completion claim.
        return admitted is True and replay.created is True

    async def admit(self, mission):
        """Compatibility path; trusted caller must already own the claim."""
        staged = await self.prepare(mission)
        if staged is None:
            return False
        return await self._admit_prepared(mission, staged)

    async def reserve_and_admit(self, claims, wake, current, previous_active_digest,
                                *, authenticated, actionable, is_ancestor,
                                observed_wake_blob, observed_wake_active_digest):
        """Connect the existing durable claim to native Hermes admission.

        Only the trusted host may call this entrypoint. Git observations and
        authority facts must be independently established by the host, never
        copied from a notification or model response. Both manual and automatic
        ingress must share the same database before live use. The stage callback
        must verify current standing authority, stop controls and exact pinned
        prompt; this library is not itself that policy or a live registration.
        """
        if not isinstance(claims, NativeWakeClaims):
            raise TypeError("shared NativeWakeClaims required")
        if authenticated is not True or actionable is not True:
            raise PermissionError("wake not authorized/actionable")
        if not self._available():
            return "route_unavailable"
        mission = claims.reserve(
            wake, current, previous_active_digest,
            authenticated=authenticated, actionable=actionable,
            is_ancestor=is_ancestor, observed_wake_blob=observed_wake_blob,
            observed_wake_active_digest=observed_wake_active_digest)
        return await self._deliver_claim(claims, mission)

    async def admit_canonical(self, claims, repo, wake, previous_active_digest,
                              *, authenticated, approved_blob, extract_active,
                              reauthorize, qualification=None):
        """Host-owned automatic ingress; manual uses shared reservation separately.

        reauthorize is the existing host's async current authority/stop/scope
        check, not an authorization assertion taken from an event or prompt.
        """
        if not isinstance(wake, ConsumeWake):
            raise ValueError("automatic route requires an authenticated wake envelope")
        if not isinstance(qualification, QualificationPlan) or self.commit_guard is None:
            raise PermissionError("canonical automatic admission requires reviewed qualification and native commit guard")
        if not callable(reauthorize):
            raise TypeError("current host authorization check required")
        if not isinstance(claims, NativeWakeClaims):
            raise TypeError("shared NativeWakeClaims required")
        if not self._available():
            return "route_unavailable"
        mission = await asyncio.to_thread(
            claims.reserve_canonical, repo, wake, previous_active_digest,
            authenticated=authenticated, approved_blob=approved_blob,
            extract_active=extract_active, qualification=qualification)
        if mission is not None and not await asyncio.to_thread(claims.owns_qualification, qualification, mission):
            raise PermissionError("canonical automatic claim is not owned by qualification")

        async def revalidate(pinned):
            # Repeat the actual Git observation after staging, not a cached
            # boolean. An unrelated receipt/history commit may advance HEAD,
            # but an exact reviewed directive and active digest must remain.
            _, current, _ = await asyncio.to_thread(
                observe_master_wake, repo, wake, authenticated=authenticated,
                approved_blob=approved_blob, extract_active=extract_active)
            if current.blob != pinned.blob or current.active_digest != pinned.digest:
                return False
            return await reauthorize(pinned) is True

        return await self._deliver_claim(claims, mission, revalidate=revalidate)

    async def _deliver_claim(self, claims, mission, *, revalidate=None):
        staged = None

        async def stage_and_authorize(pinned):
            nonlocal staged
            staged = await self.prepare(pinned)
            return staged is not None

        async def native_admit(pinned):
            if revalidate is not None and await revalidate(pinned) is not True:
                return False
            return await self._admit_prepared(pinned, staged)

        return await deliver_once(claims, mission,
                                  stage_and_authorize=stage_and_authorize,
                                  native_admit=native_admit)
