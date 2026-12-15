"""Offline regression for the existing RYZ3N cache observer, no native/plugin activation."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "12-arc-productization/runtime-plugins/ryz3n-cache-controller/__init__.py"
SPEC = importlib.util.spec_from_file_location("r05_existing_observer", SOURCE)
observer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(observer)


class ObserverRecoveryTests(unittest.TestCase):
    def test_partial_usage_stays_unknown(self):
        actual = observer._usage({"canonical_usage": {"input_tokens": 100}})
        self.assertEqual(actual["input_tokens"], 100)
        self.assertEqual(actual["usage_measurement_status"], "partial")
        for key in ("output_tokens", "cached_input_tokens", "cache_write_tokens",
                    "uncached_input_tokens", "total_tokens",
                    "provider_cache_read_ratio", "provider_cache_write_ratio"):
            self.assertIsNone(actual[key], key)
        self.assertEqual(actual["usage_total_source"], "unavailable")

    def test_reported_zero_not_overwritten(self):
        actual = observer._usage({"canonical_usage": {
            "input_tokens": 100, "output_tokens": 0, "cache_read_tokens": 0,
            "cache_write_tokens": 0, "total_tokens": 0,
            "prompt_tokens_details": {"cached_tokens": 40, "cache_write_tokens": 12}}})
        for key in ("output_tokens", "cached_input_tokens", "cache_write_tokens",
                    "total_tokens", "provider_cache_read_ratio", "provider_cache_write_ratio"):
            self.assertEqual(actual[key], 0, key)
        self.assertEqual(actual["usage_total_source"], "reported")
        self.assertEqual(actual["uncached_input_tokens"], 100)

    def test_derived_total_and_nested_cache(self):
        actual = observer._usage({"usage": {"prompt_tokens": 100, "completion_tokens": 20,
                    "prompt_tokens_details": {"cached_tokens": 30, "cache_write_tokens": 0}}})
        self.assertEqual(actual["total_tokens"], 120)
        self.assertEqual(actual["usage_total_source"], "derived_input_plus_output")
        self.assertEqual(actual["cached_input_tokens"], 30)
        self.assertEqual(actual["cache_write_tokens"], 0)
        self.assertEqual(actual["uncached_input_tokens"], 70)
        self.assertEqual(actual["provider_cache_read_ratio"], .3)
        self.assertEqual(actual["usage_measurement_status"], "complete")

    def test_unknown_and_malformed_usage(self):
        for kwargs in ({}, {"canonical_usage": {}}, {"canonical_usage": {
                "input_tokens": True, "output_tokens": -1, "cache_read_tokens": 2.5,
                "cache_write_tokens": "not-a-number"}}):
            with self.subTest(kwargs=kwargs):
                actual = observer._usage(kwargs)
                self.assertEqual(actual["usage_measurement_status"], "unavailable")
                self.assertIsNone(actual["total_tokens"])
                self.assertIsNone(actual["input_tokens"])
                self.assertIsNone(actual["output_tokens"])

    def test_no_mixing_normalized_and_raw(self):
        actual = observer._usage({"canonical_usage": {}, "usage": {"input_tokens": 10}})
        self.assertEqual(actual["usage_measurement_source"], "canonical_usage")
        self.assertIsNone(actual["input_tokens"])

    def test_ambiguous_cache_subtraction(self):
        actual = observer._usage({"usage": {"input_tokens": 10, "cache_read_tokens": 20}})
        self.assertIsNone(actual["uncached_input_tokens"])

    def test_arc_identity(self):
        for home, expected in (("/home/prime/.hermes", "prime"),
                               ("/home/prime/.hermes/profiles/cargo", "cargo"),
                               ("/home/prime/.hermes/profiles/narc", "narc"),
                               ("/home/prime/.hermes/profiles/vonda", "vonda"),
                               ("/home/prime/.hermes/profiles/violet", "unknown"),
                               ("/home/other/.hermes", "unknown"),
                               ("/home/prime/.hermes/profiles/cargo-other", "unknown")):
            with self.subTest(home=home), patch.dict(os.environ, {"HERMES_HOME": home, "RYZ3N_ARC_ID": ""}):
                self.assertEqual(observer._arc_id(), expected)
        with patch.dict(os.environ, {"HERMES_HOME": "/unknown", "RYZ3N_ARC_ID": "fixture"}):
            self.assertEqual(observer._arc_id(), "fixture")

    def test_append_existing_bytes_and_no_raw_markers(self):
        hooks = {}
        class Context:
            def register_hook(self, name, handler):
                hooks[name] = handler
        observer.register(Context())
        self.assertEqual(set(hooks), {"pre_api_request", "post_api_request", "api_request_error"})
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {
                "HERMES_HOME": home, "RYZ3N_ARC_ID": "fixture"}):
            path = Path(home) / "ryz3n-telemetry/cache-controller-shadow.jsonl"
            path.parent.mkdir()
            historical = b'{"fixture":"old","output_tokens":0}\n'
            path.write_bytes(historical)
            common = {"api_request_id": "test-001", "provider": "offline", "model": "fixture",
                      "session_id": "PRIVATE-SESSION-MARKER",
                      "request_messages": [{"role": "user", "content": "PRIVATE-PROMPT-MARKER"}]}
            hooks["pre_api_request"](**common)
            hooks["post_api_request"](**common, canonical_usage={"input_tokens": 100})
            failed = dict(common, api_request_id="test-002")
            hooks["pre_api_request"](**failed)
            hooks["api_request_error"](**failed, status_code=429)
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(historical))
            self.assertNotIn(b"PRIVATE-PROMPT-MARKER", raw)
            self.assertNotIn(b"PRIVATE-SESSION-MARKER", raw)
            events = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(len(events), 5)
            self.assertEqual(events[2]["input_tokens"], 100)
            self.assertIsNone(events[2]["output_tokens"])
            self.assertEqual(events[4]["provider_error_class"], "rate_limited")
            self.assertIsNone(events[4]["total_tokens"])
            self.assertEqual(observer._ACTIVE, 0)


    def test_native_structured_error_and_retry(self):
        # Shape from installed api_request_hooks.py, not a provider invocation.
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {
                "HERMES_HOME": home, "RYZ3N_ARC_ID": "fixture"}):
            common = {"api_request_id": "native-error", "task_id": "fixture-task",
                      "turn_id": "fixture-turn", "session_id": "fixture-session",
                      "provider": "offline", "model": "fixture", "api_mode": "chat_completions",
                      "request": {"body": {"tools": []}}}
            observer.on_pre_api_request(**common, retry_count=1)
            observer.on_api_request_error(**common, error={
                "type": "APITimeoutError", "message": "PRIVATE-ERROR-MARKER"},
                retry_count=2, status_code=None)
            next_call = dict(common, api_request_id="native-success")
            observer.on_pre_api_request(**next_call, retry_count=2)
            observer.on_post_api_request(**next_call, usage={"prompt_tokens": 100,
                    "completion_tokens": 20, "prompt_tokens_details": {"cached_tokens": 0}})
            path = Path(home) / "ryz3n-telemetry/cache-controller-shadow.jsonl"
            raw = path.read_text()
            events = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(len(events), 4)
            self.assertEqual(events[1]["provider_error_class"], "timeout")
            self.assertEqual(events[1]["retry_count"], 2)
            self.assertEqual(events[1]["pre_request_retry_count"], 1)
            self.assertEqual(events[3]["retry_count"], 2)
            self.assertEqual(events[3]["request_id"], "native-success")
            self.assertEqual(events[3]["usage_measurement_source"], "usage")
            self.assertEqual(events[3]["input_tokens"], 100)
            self.assertEqual(events[3]["cached_input_tokens"], 0)
            self.assertIsNone(events[3]["cache_write_tokens"])
            self.assertNotIn("PRIVATE-ERROR-MARKER", raw)
            self.assertEqual(observer._ACTIVE, 0)

    def test_native_rate_limit_status_normalization(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {
                "HERMES_HOME": home, "RYZ3N_ARC_ID": "fixture"}):
            common = {"api_request_id": "native-429"}
            observer.on_pre_api_request(**common)
            observer.on_api_request_error(**common, status_code="429",
                error={"type": "RateLimitError", "message": "PRIVATE-ERROR-MARKER"})
            path = Path(home) / "ryz3n-telemetry/cache-controller-shadow.jsonl"
            raw = path.read_text()
            event = json.loads(raw.splitlines()[-1])
            self.assertTrue(event["rate_limit_event"])
            self.assertEqual(event["provider_error_class"], "rate_limited")
            self.assertNotIn("PRIVATE-ERROR-MARKER", raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
