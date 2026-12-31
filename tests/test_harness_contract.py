import unittest

from harness_contract import InvalidTrace, replay


def event(step, agent="worker", **fields):
    return dict(ticket="T", watcher="observer", aligned=True, watcher_read_only=True,
                step=step, agent=agent, **fields)


def mission(channel="cli"):
    job = dict(plan="p", phase=1, operation="op", policy="v1")
    return [
        event("S0", channel=channel, authenticated=True, persisted=True, deduplicated=True,
              repo="sample", branch="topic", base="a", diff_ref="d", docs_ref="m"),
        event("S1", observed="old", desired="new", scope="file", criteria="test"),
        event("S2a", "light", metaprompt="query"),
        event("S2b", cache="local", vector_verified=True),
        event("S3", cache="external", sanitized=True),
        event("S4", "author", plan="p", provider="A", model="x", phases=1,
              research="r", rollback="restore"),
        event("S5", "critic", plan="p", provider="B", model="y", decision="PASS", consensus=True),
        event("DISPATCH", **job, authorized=True, approval_valid=True, hard_allowed=True, resources=True),
        event("S6", **job, authorized=True, approval_valid=True, hard_allowed=True, in_scope=True, revision="b"),
        event("S7", "tester", **job, revision="b", tests=8, clean=True, edge=True,
              regression=True, criteria_met=True, human_gate_met=True, decision="PASS"),
        event("S8", revision="b", integrated="c", postcheck=True, authorized=True,
              deployment_gate_met=True, decision="PASS"),
        event("DELIVER", integrated="c", report="summary", receipt="id", delivery_verified=True),
        event("CLOSE", integrated="c", docs_updated=True, remote_closed=True),
    ]


class Contract(unittest.TestCase):
    def test_channels_and_resume_at_every_boundary(self):
        for channel in ("cli", "garden", "telegram"):
            events = mission(channel)
            for i in range(len(events)):
                trace = replay("T", events[:i])
                self.assertEqual(trace.step, events[i]["step"])
                for e in events[i:]:
                    trace.accept(e)
                self.assertEqual(trace.step, "CLOSED")

    def test_missing_phase_or_watcher(self):
        events = mission()
        for i in range(len(events)):
            with self.assertRaises(InvalidTrace):
                replay("T", events[:i] + [dict(events[i], aligned=False)])
            if i < len(events)-1:
                with self.assertRaises(InvalidTrace):
                    replay("T", events[:i] + events[i+1:])
        self.assertEqual(replay("T", events[:-1]).step, "CLOSE")

    def test_mutations_rejected(self):
        for index, changes in enumerate([
            dict(ticket="other", authenticated=False, persisted=False, deduplicated=False),
            dict(scope=""), dict(metaprompt=""), dict(agent="light", vector_verified=False),
            dict(cache="local", sanitized=False), dict(phases=0),
            dict(consensus=False, agent="author", provider="a", model="X", plan="stale", decision=""),
            dict(hard_allowed=False, approval_valid=False, resources=False, authorized=False),
            dict(policy="v2", authorized=False, operation="wrong", in_scope=False),
            dict(agent="worker", tests=0, human_gate_met=False, edge=False, revision="stale"),
            dict(postcheck=False, deployment_gate_met=False),
            dict(delivery_verified=False, receipt=""), dict(remote_closed=False)]):
            for key, value in changes.items():
                with self.subTest(index=index, key=key), self.assertRaises(InvalidTrace):
                    events = mission()
                    events[index][key] = value
                    replay("T", events)

    def test_review_then_escalation(self):
        events = mission()
        trace = replay("T", events[:5])
        for i in range(3):
            trace.accept(dict(events[5], plan=str(i)))
            trace.accept(dict(events[6], plan=str(i), decision="REVIEW", findings="gap"))
        self.assertEqual(trace.step, "ESCALATE")
        trace.accept(event("ESCALATE", strategy="new evidence", escalation_recorded=True))
        self.assertEqual(trace.step, "S4")
        with self.assertRaises(InvalidTrace):
            trace.accept(dict(events[5], plan="0"))

    def test_duplicate_after_failed_verification(self):
        events = mission()
        trace = replay("T", events[:9])
        trace.accept(dict(events[9], decision="REVIEW", findings="boundary"))
        with self.assertRaises(InvalidTrace):
            trace.accept(events[7])

    def test_multiple_phases(self):
        events = mission()
        events[5]["phases"] = 2
        events[10:10] = [dict(e, phase=2, operation="second") for e in events[7:10]]
        self.assertEqual(replay("T", events).step, "CLOSED")

    def test_failed_integration(self):
        events = mission()
        trace = replay("T", events[:10])
        trace.accept(dict(events[10], decision="FAIL", postcheck=False))
        with self.assertRaises(InvalidTrace):
            trace.accept(events[11])
        trace.accept(event("RECOVER", restored=True, verified=True))
        self.assertEqual(trace.step, "S4")
