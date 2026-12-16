"""R05 v0.1.10: offline selection contract; never performs native admission.

Based on the recovered native grant shape: plugins.entries.<name>.allow_tool_override = False.
Synthetic fixtures only. Not a deployment or recovery runbook.
"""
from copy import deepcopy
import unittest

NAME = "ryz3n-cache-controller"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def same(left, right):
    """Preserve unrelated types too (Python otherwise equates False and 0)."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return (all(isinstance(k, str) for k in left)
                and all(isinstance(k, str) for k in right)
                and left.keys() == right.keys()
                and all(same(v, right[k]) for k, v in left.items()))
    if isinstance(left, list):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    return left == right


def normalize(document, expected=None):
    need(expected in (None, "enable", "disable"), "invalid expectation")
    need(isinstance(document, dict), "configuration is not a mapping")
    doc = deepcopy(document)
    plugins = doc.setdefault("plugins", {})
    need(isinstance(plugins, dict), "plugins is not a mapping")
    for key in ("enabled", "disabled"):
        values = plugins.get(key, [])
        need(isinstance(values, list) and all(isinstance(x, str) for x in values),
             "invalid selection list")
        if expected is not None:
            required = int((key == "enabled") == (expected == "enable"))
            need(values.count(NAME) == required, "unexpected target selection")
        else:
            need(values.count(NAME) <= 1, "duplicate baseline target")
            if key == "enabled":
                need(NAME not in values, "baseline target is already enabled")
        others = sorted(x for x in values if x != NAME)
        if others:
            plugins[key] = others
        else:
            plugins.pop(key, None)
    entries = plugins.get("entries", {})
    need(isinstance(entries, dict), "invalid entries mapping")
    if NAME in entries:
        grant = entries.pop(NAME)
        need(isinstance(grant, dict) and set(grant) == {"allow_tool_override"}
             and grant["allow_tool_override"] is False, "unexpected target grant or settings")
    elif expected is not None:
        raise ValueError("explicit native tool-override denial missing")
    if entries:
        plugins["entries"] = entries
    else:
        plugins.pop("entries", None)
    if not plugins:
        doc.pop("plugins", None)
    return doc


def verify(before, after, phase):
    need(phase in ("enable", "disable"), "invalid phase")
    need(same(normalize(before), normalize(after, phase)), "unrelated config changed")


def baseline():
    return {"model": {"provider": "fixture", "flag": False},
            "plugins": {"enabled": ["other-a", "other-b"],
                        "entries": {"other-a": {"x": 1}}}}


def native_shape(before, phase):
    result = deepcopy(before)
    p = result.setdefault("plugins", {})
    for k in ("enabled", "disabled"):
        other = [x for x in p.get(k, []) if x != NAME]
        if (k == "enabled") == (phase == "enable"):
            other.append(NAME)
        p[k] = other
    p.setdefault("entries", {})[NAME] = {"allow_tool_override": False}
    return result


class SelectionContract(unittest.TestCase):
    def test_enable_disable_reenable(self):
        before = baseline()
        active = native_shape(before, "enable")
        disabled = native_shape(active, "disable")
        active_again = native_shape(disabled, "enable")
        for state, phase in ((active, "enable"), (disabled, "disable"),
                             (active_again, "enable")):
            verify(before, state, phase)
        verify(disabled, active_again, "enable")  # recovered baseline

    def test_selection_reordering(self):
        before = baseline()
        after = native_shape(before, "enable")
        after["plugins"]["enabled"].reverse()
        verify(before, after, "enable")

    def test_no_plugins_baseline(self):
        before = {}
        for phase in ("enable", "disable"):
            verify(before, native_shape(before, phase), phase)

    def test_wrong_phase_duplicate_conflict(self):
        for phase in ("enable", "disable"):
            before = baseline()
            after = native_shape(before, phase)
            with self.assertRaises(ValueError):
                verify(before, after, "disable" if phase == "enable" else "enable")
            selected = "enabled" if phase == "enable" else "disabled"
            opposite = "disabled" if phase == "enable" else "enabled"
            for key in (selected, opposite):
                bad = deepcopy(after)
                bad["plugins"][key].append(NAME)
                with self.assertRaises(ValueError):
                    verify(before, bad, phase)

    def test_exact_false_grant_only(self):
        before = baseline()
        for phase in ("enable", "disable"):
            for grant in (None, {}, False, {"allow_tool_override": True},
                          {"allow_tool_override": 0}, {"allow_tool_override": "false"},
                          {"allow_tool_override": False, "extra": False}):
                with self.subTest(phase=phase, grant=grant):
                    bad = native_shape(before, phase)
                    bad["plugins"]["entries"][NAME] = grant
                    with self.assertRaises(ValueError):
                        verify(before, bad, phase)

    def test_missing_grant(self):
        before = baseline()
        for phase in ("enable", "disable"):
            bad = native_shape(before, phase)
            del bad["plugins"]["entries"][NAME]
            with self.assertRaises(ValueError):
                verify(before, bad, phase)

    def test_unrelated_changes_refused(self):
        before = baseline()
        for phase in ("enable", "disable"):
            for mutate in (
                lambda d: d["model"].update(provider="changed"),
                lambda d: d["model"].update(flag=0),
                lambda d: d["plugins"]["entries"]["other-a"].update(x=True),
                lambda d: d["plugins"]["enabled"].append("new-plugin"),
                lambda d: d["plugins"].update(extra_setting=False),
                lambda d: d.update(unexpected={"grant": {NAME: False}}),
            ):
                bad = native_shape(before, phase)
                mutate(bad)
                with self.assertRaises(ValueError):
                    verify(before, bad, phase)

    def test_invalid_shapes(self):
        before = baseline()
        for key, value in (("enabled", None), ("disabled", "string"),
                           ("enabled", [2]), ("entries", [])):
            bad = native_shape(before, "enable")
            bad["plugins"][key] = value
            with self.assertRaises(ValueError):
                verify(before, bad, "enable")

    def test_unsafe_baseline(self):
        before = native_shape(baseline(), "enable")
        with self.assertRaises(ValueError):
            verify(before, native_shape(before, "disable"), "disable")
        before = baseline()
        before["plugins"]["entries"][NAME] = {"allow_tool_override": True}
        with self.assertRaises(ValueError):
            verify(before, native_shape(before, "enable"), "enable")

    def test_invalid_phase(self):
        before = baseline()
        with self.assertRaises(ValueError):
            verify(before, native_shape(before, "enable"), None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
