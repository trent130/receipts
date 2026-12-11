"""Bus runner that waits for causal dependencies before verifying."""

from __future__ import annotations

from receipts_common.bus import LocalEventBus
from receipts_common.io import ValidatingReader

from .service import RewriteLimitReached, Verifier


class VerifierRunner:
    def __init__(self, verifier: Verifier, bus: LocalEventBus) -> None:
        self.verifier = verifier
        self.bus = bus
        self.reader = ValidatingReader(bus.subscribe("claims", "verifier"), "claims")
        self.pending: dict[str, dict] = {}
        self.dead_letters: dict[str, str] = {}

    def run_once(self) -> int:
        consumed = 0
        while True:
            record = self.reader.read(timeout=0)
            if record is None:
                break
            consumed += 1
            claim = record.doc
            self.verifier.claims[claim["claim_id"]] = claim
            self.pending[claim["claim_id"]] = claim
        return self._retry_pending()

    def _dependency_verified(self, claim_id: str) -> bool:
        if any(key[0] == claim_id for key in self.verifier._verdicts):
            return True
        if self.verifier.store is not None:
            return self.verifier.store.latest_verdict(claim_id) is not None
        return False

    def _retry_pending(self) -> int:
        changed = 0
        while True:
            ready = [
                claim
                for claim in self.pending.values()
                if all(self._dependency_verified(dependency) for dependency in claim["depends_on"])
            ]
            ready.sort(key=lambda claim: len(claim["depends_on"]))
            if not ready:
                return changed
            progressed = False
            for claim in ready:
                if claim["depends_on"]:
                    for dependency in claim["depends_on"]:
                        dep_claim = self.verifier.claims[dependency]
                        if not self._dependency_verified(dependency):
                            self.verifier.check(dep_claim)
                try:
                    verdict = self.verifier.check(claim)
                except RewriteLimitReached as exc:
                    self.dead_letters[claim["claim_id"]] = str(exc)
                    self.pending.pop(claim["claim_id"], None)
                    progressed = True
                    continue
                if verdict is not None:
                    self.pending.pop(claim["claim_id"], None)
                    changed += 1
                    progressed = True
            if not progressed:
                return changed
