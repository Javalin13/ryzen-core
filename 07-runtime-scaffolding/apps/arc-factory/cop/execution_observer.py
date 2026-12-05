"""Advisory adapter for a trusted native execution boundary.
No raw tool arguments, results, Owner messages or credentials are persisted.
The host supplies a deterministic objective-specific evaluator.
"""
import hashlib
import json
from objective_ledger import Ledger

class ExecutionObserver:
    def __init__(self, ledger_path, evaluator):
        self.ledger_path = ledger_path
        self.evaluator = evaluator

    def observe(self, *, event, objective, strategy, observed_result):
        # Evaluator is host-owned, never a model-selected callback.
        outcome, sanitized_evidence = self.evaluator(objective, observed_result)
        encoded = json.dumps(sanitized_evidence, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()
        digest = hashlib.sha256(encoded).hexdigest()
        ledger = Ledger(self.ledger_path)
        try:
            ledger.record(event, objective, strategy, digest, outcome)
            return ledger.advise(objective, strategy)
        finally:
            ledger.close()
