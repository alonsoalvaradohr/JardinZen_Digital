"""HH-01: replay a single change ticket's evidence. Never authorizes effects."""
from dataclasses import dataclass, field


class InvalidTrace(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise InvalidTrace(reason)


@dataclass
class Trace:
    ticket: str
    step: str = "S0"
    actors: dict = field(default_factory=dict)
    operations: set = field(default_factory=set)
    plans: set = field(default_factory=set)
    plan: str = ""
    revision: str = ""
    cache_a: str = ""
    policy: str = ""
    operation: str = ""
    integrated: str = ""
    phase: int = 1
    total: int = 0
    rounds: int = 0

    def accept(self, event):
        """Apply one durable event. Replay the accepted prefix after interruption."""
        def value(key):
            v = event.get(key)
            require(isinstance(v, str) and v.strip(), key)
            return v.strip()

        def check(*keys):
            for key in keys:
                require(event.get(key) is True, key)

        require(isinstance(event, dict), "event")
        require(value("ticket") == self.ticket, "ticket")
        require(self.step != "CLOSED" and value("step") == self.step, "order")
        check("aligned", "watcher_read_only")
        watcher = value("watcher").casefold()
        actor = value("agent").casefold()
        require(watcher == self.actors.get("watcher", watcher) and actor != watcher, "watcher")
        s = self.step
        if s == "S0":
            require(value("channel") in {"telegram", "garden", "cli"}, "channel")
            check("authenticated", "persisted", "deduplicated")
            for key in ("repo", "branch", "base", "diff_ref", "docs_ref"):
                value(key)
            self.actors["watcher"] = watcher
            self.step = "S1"
        elif s == "S1":
            for key in ("observed", "desired", "scope", "criteria"):
                value(key)
            self.step = "S2a"
        elif s == "S2a":
            value("metaprompt")
            self.actors["scout"] = actor
            self.step = "S2b"
        elif s == "S2b":
            require(actor != self.actors["scout"], "second agent")
            check("vector_verified")
            self.cache_a = value("cache")
            self.step = "S3"
        elif s == "S3":
            check("sanitized")
            require(value("cache") != self.cache_a, "separate caches")
            self.step = "S4"
        elif s == "S4":
            plan = value("plan")
            total = event.get("phases")
            require(type(total) is int and total > 0, "phases")
            require(plan not in self.plans, "stale plan")
            value("research")
            value("rollback")
            self.actors.update(author=actor, provider=value("provider"), model=value("model"))
            self.plan, self.total, self.phase = plan, total, 1
            self.plans.add(plan)
            self.step = "S5"
        elif s == "S5":
            require(value("plan") == self.plan, "plan")
            require(actor != self.actors["author"], "self review")
            for key in ("provider", "model"):
                require(value(key).casefold() != self.actors[key].casefold(), key)
            if value("decision") == "REVIEW":
                value("findings")
                self.rounds += 1
                self.step = "ESCALATE" if self.rounds >= 3 else "S4"
            else:
                require(value("decision") == "PASS", "decision")
                check("consensus")
                self.actors["reviewer"] = actor
                self.rounds = 0
                self.step = "DISPATCH"
        elif s == "ESCALATE":
            value("strategy")
            check("escalation_recorded")
            self.rounds, self.step = 0, "S4"
        elif s in {"DISPATCH", "S6", "S7"}:
            require(value("plan") == self.plan, "plan")
            require(type(event.get("phase")) is int and event["phase"] == self.phase, "phase")
            op = value("operation")
            if s == "DISPATCH":
                check("authorized", "resources", "approval_valid", "hard_allowed")
                require(op not in self.operations, "duplicate dispatch")
                self.policy = value("policy")
                self.operations.add(op)
                self.operation, self.step = op, "S6"
            else:
                require(op == self.operation and value("policy") == self.policy, "dispatch")
                if s == "S6":
                    check("authorized", "in_scope", "approval_valid", "hard_allowed")
                    require(actor != self.actors["reviewer"], "plan reviewer executing")
                    self.revision = value("revision")
                    self.actors["executor"] = actor
                    self.step = "S7"
                else:
                    require(actor not in (self.actors["executor"], self.actors["reviewer"],
                                          self.actors["author"]), "independent verification")
                    require(value("revision") == self.revision, "revision")
                    decision = value("decision")
                    if decision in ("REVIEW", "REPLAN"):
                        value("findings")
                        self.step = "DISPATCH" if decision == "REVIEW" else "S4"
                        return
                    require(decision == "PASS", "decision")
                    tests = event.get("tests")
                    require(type(tests) is int and tests > 0, "tests")
                    check("clean", "edge", "regression", "criteria_met", "human_gate_met")
                    if self.phase < self.total:
                        self.phase += 1
                        self.step = "DISPATCH"
                    else:
                        self.step = "S8"
        elif s == "S8":
            require(value("revision") == self.revision, "revision")
            check("authorized")
            integrated = value("integrated")
            decision = value("decision")
            require(decision in ("PASS", "FAIL"), "decision")
            if decision == "FAIL":
                self.step = "RECOVER"
            else:
                check("postcheck", "deployment_gate_met")
                self.integrated, self.step = integrated, "DELIVER"
        elif s == "RECOVER":
            check("restored", "verified")
            self.step = "S4"
        elif s == "DELIVER":
            require(value("integrated") == self.integrated, "integrated")
            value("report")
            value("receipt")
            check("delivery_verified")
            self.step = "CLOSE"
        elif s == "CLOSE":
            require(value("integrated") == self.integrated, "integrated")
            check("remote_closed", "docs_updated")
            self.step = "CLOSED"
        else:
            raise InvalidTrace("unknown step")


def replay(ticket, events):
    trace = Trace(ticket)
    for event in events:
        trace.accept(event)
    return trace
