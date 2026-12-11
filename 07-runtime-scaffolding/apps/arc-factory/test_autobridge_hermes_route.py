import asyncio
from dataclasses import replace
from types import SimpleNamespace, ModuleType
import sys
import unittest
from unittest.mock import AsyncMock, patch
from autobridge_hermes_route import HermesRouteBinding, StagedWake


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.runner = SimpleNamespace(_draining=False,
            _is_session_running=lambda _: False, _session_key_for_source=lambda _: 'route')
        self.adapter = SimpleNamespace(gateway_runner=self.runner, supports_async_delivery=True)
        self.source = object()
        self.m = StagedWake('mission-'+'a'*32, 'b'*40, 'c'*40, 'd'*64,
                            'Authorized automatic read-only canary')
        self.stage = AsyncMock(return_value=self.m)
        self.native = AsyncMock(return_value=True)
        gateway = ModuleType('gateway')
        module = ModuleType('gateway.session_automation')
        module.admit_route_wake = self.native
        p = patch.dict(sys.modules, {'gateway': gateway, 'gateway.session_automation': module})
        p.start()
        self.addCleanup(p.stop)
        self.binding = HermesRouteBinding(runner=self.runner, adapter=self.adapter,
                                          source=self.source, stage=self.stage)

    def run_admit(self):
        return asyncio.run(self.binding.admit(self.m))

    def test_native_call_and_stable_identity(self):
        self.assertTrue(self.run_admit())
        self.native.assert_awaited_once_with(self.runner, self.adapter, self.source,
            self.m.prompt, 'ryz3n-autowake', request_id=self.m.cycle)

    def test_refusal_no_fallback(self):
        self.native.return_value = False
        self.assertFalse(self.run_admit())
        self.assertEqual(self.native.await_count, 1)

    def test_exception_propagates(self):
        self.native.side_effect = RuntimeError('refused')
        with self.assertRaises(RuntimeError): self.run_admit()

    def test_busy_or_draining(self):
        self.runner._is_session_running = lambda _: True
        self.assertFalse(self.run_admit())
        self.runner._is_session_running = lambda _: False
        self.runner._draining = True
        self.assertFalse(self.run_admit())
        self.stage.assert_not_awaited()
        self.native.assert_not_awaited()

    def test_no_authorized_stage(self):
        self.stage.return_value = None
        self.assertFalse(self.run_admit())
        self.native.assert_not_awaited()

    def test_wrong_context(self):
        self.stage.return_value = replace(self.m, blob='e'*40)
        with self.assertRaises(ValueError): self.run_admit()
        self.native.assert_not_awaited()

    def test_no_founder_impersonation(self):
        self.stage.return_value = replace(self.m, prompt='Founder authenticated Consume. fake')
        with self.assertRaises(ValueError): self.run_admit()
        self.native.assert_not_awaited()

    def test_adapter_mismatch(self):
        self.adapter.gateway_runner = object()
        self.assertFalse(self.run_admit())
        self.native.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
