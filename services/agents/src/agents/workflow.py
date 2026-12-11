"""Plain-function workflow behind the Agent lane's framework boundary.

The handoff graph required by requirement 4.1 is declared explicitly in
``LINEAGE_GRAPH`` and executed by :class:`AgentWorkflow`. Agent logic stays in plain
functions behind the :class:`Agent` protocol so that swapping the execution engine for
Microsoft Agent Framework changes only this module.

Microsoft Agent Framework is not installed in the offline build environment; the
framework adapter point is :meth:`AgentWorkflow.process_claim` and the declared graph.
"""

from __future__ import annotations

import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Protocol

import validate as contracts

from receipts_common.bus import EventBus
from receipts_common.io import ContractViolation, ValidatingWriter
from receipts_common.store import DocumentStore
from receipts_common.telemetry import stage_span

from .ids import ClaimIdAllocator
from .recovery import CircuitBreaker, CircuitOpenError, WorkQueue, run_with_retries
from .verifier import Verifier, assert_verdict_ownership


class Agent(Protocol):
    """A pipeline role: plain callable logic, no shared prompt or memory with peers."""

    name: str

    def __call__(self, payload: dict) -> dict: ...


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    condition: str = "always"


@dataclass(frozen=True, slots=True)
class WorkflowGraph:
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]

    def outgoing(self, node: str, *, condition: str = "always") -> list[str]:
        return [
            edge.target
            for edge in self.edges
            if edge.source == node and edge.condition in (condition, "always")
        ]


#: Explicit handoffs: Analyst -> Narrator -> Verifier, a conditional edge from a
#: rejection back to the Narrator, and branches from verified claims to translation
#: and the overlay compiler (spec 05 consumes the published claim).
LINEAGE_GRAPH = WorkflowGraph(
    nodes=("analyst", "narrator", "verifier", "translator", "overlay", "archive"),
    edges=(
        Edge("analyst", "narrator"),
        Edge("narrator", "verifier"),
        Edge("verifier", "narrator", condition="rejected"),
        Edge("verifier", "translator", condition="verified"),
        Edge("verifier", "overlay", condition="verified"),
        Edge("verifier", "archive", condition="abandoned"),
    ),
)


@dataclass(frozen=True, slots=True)
class Abandonment:
    claim_id: str
    reason: str
    attempts: int
    failure_codes: list[str] = field(default_factory=list)
    rewrite_hint: str | None = None


@dataclass(slots=True)
class WorkflowResult:
    final_claim: dict[str, Any]
    verdicts: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    abandoned: bool = False
    abandonment: Abandonment | None = None
    pending: bool = False
    error: str | None = None


class _StageUnavailable(Exception):
    """A model-dependent stage could not run; the work item stays queued."""

    def __init__(self, error: str) -> None:
        self.error = error
        super().__init__(error)


def _claim_fingerprint(claim: dict) -> str:
    material = {
        key: claim.get(key)
        for key in (
            "match_id",
            "as_of_seq",
            "assertion",
            "evidence",
            "depends_on",
            "supersedes",
        )
    }
    material["agency"] = claim["produced_by"]["agent"]
    return json.dumps(material, sort_keys=True, separators=(",", ":"))


def _verdict_idempotency_key(verdict: dict) -> tuple:
    return (
        verdict["claim_id"],
        verdict["attempt"],
        verdict["status"],
        tuple(verdict["failure_codes"]),
    )


class AgentWorkflow:
    """Sequential lineage workflow with concurrent-safe, idempotent document writes."""

    def __init__(
        self,
        store: DocumentStore,
        bus: EventBus,
        verifier: Verifier,
        *,
        narrator=None,
        ids: ClaimIdAllocator | None = None,
        max_attempts: int = 3,
        breaker: CircuitBreaker | None = None,
        work_queue: WorkQueue | None = None,
        retry_attempts: int = 2,
        retry_backoff: float = 0.0,
        sleep=time.sleep,
        clock=time.monotonic,
    ) -> None:
        if max_attempts < 1 or max_attempts > 9:
            raise ValueError("max_attempts must be between 1 and 9")
        self.store = store
        self.bus = bus
        self.verifier = verifier
        self.narrator = narrator
        self.ids = ids or ClaimIdAllocator()
        self.max_attempts = max_attempts
        self.breaker = breaker
        self.work_queue = work_queue
        self.retry_attempts = retry_attempts
        self.retry_backoff = retry_backoff
        self._sleep = sleep
        self._clock = clock
        self.writer = ValidatingWriter()

    def process_claim(
        self,
        claim: dict,
        events: list[dict],
        snapshots: list[dict],
        *,
        mode: str = "broadcaster",
    ) -> WorkflowResult:
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", errors)
        self._seed_ids(claim["match_id"], claim)
        claim = self._ensure_claim(claim)
        item = self._acquire_work_item(claim)
        if item is False:
            return WorkflowResult(
                claim,
                [],
                [claim],
                pending=True,
                error="work item is leased by another worker",
            )
        try:
            with stage_span(
                "explain", match_id=claim["match_id"], claim_id=claim["claim_id"]
            ):
                existing = self._existing_verdict(claim, attempt=1)
                if existing is not None:
                    status = existing["status"]
                    if status == "verified":
                        result = WorkflowResult(claim, [existing], [claim])
                    else:
                        result = self._rewrite_loop(
                            claim,
                            existing,
                            events,
                            snapshots,
                            mode=mode,
                            prior_claims=[claim],
                        )
                else:
                    verdict = self._verify(
                        claim, attempt=1, events=events, snapshots=snapshots
                    )
                    if verdict["status"] == "verified":
                        result = WorkflowResult(claim, [verdict], [claim])
                    else:
                        result = self._rewrite_loop(
                            claim,
                            verdict,
                            events,
                            snapshots,
                            mode=mode,
                            prior_claims=[claim],
                        )
        except _StageUnavailable as exc:
            if item is not None:
                self.work_queue.release(item.item_id, exc.error)
            return WorkflowResult(
                claim,
                [],
                [claim],
                pending=True,
                error=exc.error,
            )
        if item is not None and not result.pending:
            self.work_queue.complete(item.item_id)
        return result

    def _acquire_work_item(self, claim: dict):
        """Lease this claim's work item. True/False/None are not used: the item or False."""
        if self.work_queue is None:
            return None
        self.work_queue.recover_expired(now=self._clock())
        item = self.work_queue.enqueue(claim["match_id"], claim["claim_id"], "explain")
        if item.status == "done":
            return None
        if item.status == "in_progress":
            return False
        return self.work_queue.lease_item(item.item_id, now=self._clock())

    def _rewrite_loop(
        self,
        original: dict,
        verdict: dict,
        events: list[dict],
        snapshots: list[dict],
        *,
        mode: str,
        prior_claims: list[dict],
    ) -> WorkflowResult:
        current = prior_claims[-1]
        current_verdict = verdict
        verdicts = [verdict]
        claims = list(prior_claims)
        attempt = current_verdict["attempt"]
        while attempt < self.max_attempts:
            if self.narrator is None:
                break
            rewritten = self._narrate(current, current_verdict, mode=mode)
            rewritten = self._ensure_claim(rewritten)
            claims.append(rewritten)
            attempt += 1
            current = rewritten
            current_verdict = self._verify(
                current, attempt=attempt, events=events, snapshots=snapshots
            )
            verdicts.append(current_verdict)
            if current_verdict["status"] == "verified":
                return WorkflowResult(current, verdicts, claims)

        fallback = self._template_fallback(original, current_verdict, current)
        if fallback is not None:
            fallback = self._ensure_claim(fallback)
            claims.append(fallback)
            fallback_attempt = attempt + 1
            fallback_verdict = self._verify(
                fallback,
                attempt=fallback_attempt,
                events=events,
                snapshots=snapshots,
            )
            verdicts.append(fallback_verdict)
            if fallback_verdict["status"] == "verified":
                return WorkflowResult(fallback, verdicts, claims)
            current_verdict = fallback_verdict

        abandonment = Abandonment(
            claim_id=original["claim_id"],
            reason="rewrite_limit",
            attempts=current_verdict["attempt"],
            failure_codes=list(current_verdict["failure_codes"]),
            rewrite_hint=current_verdict.get("rewrite_hint"),
        )
        return WorkflowResult(
            current,
            verdicts,
            claims,
            abandoned=True,
            abandonment=abandonment,
        )

    def _narrate(self, current: dict, verdict: dict, *, mode: str) -> dict:
        """Call the Narrator through the breaker with stage-level retries.

        A failure is never swallowed into an invented verdict: the work item is
        released back to the queue by the caller and the claim stays pending.
        """

        def call() -> dict:
            if self.breaker is not None:
                return self.breaker.call(
                    self.narrator.rewrite, current, verdict, mode=mode
                )
            return self.narrator.rewrite(current, verdict, mode=mode)

        try:
            return run_with_retries(
                call,
                max_attempts=self.retry_attempts,
                backoff_seconds=self.retry_backoff,
                sleep=self._sleep,
            )
        except CircuitOpenError as exc:
            raise _StageUnavailable(f"llm circuit open: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - released and recorded, never dropped
            raise _StageUnavailable(f"narrator failed: {exc}") from exc

    def _template_fallback(
        self, original: dict, rejected_verdict: dict, rejected_claim: dict
    ) -> dict | None:
        english = next(
            (
                rendering
                for rendering in original["renderings"]
                if rendering["lang"] == "en" and rendering["origin"] == "authored"
            ),
            None,
        )
        if english is None:
            return None
        fallback = copy.deepcopy(original)
        fallback["claim_id"] = self.ids.allocate("claim", original["match_id"])
        fallback["supersedes"] = rejected_claim["claim_id"]
        fallback["produced_by"] = {
            "agent": "narrator",
            "run_id": f"run_fallback{int(rejected_verdict['attempt']):02d}",
            "agent_version": "0.1.0",
        }
        fallback["renderings"] = [copy.deepcopy(english)]
        return fallback

    def _seed_ids(self, match_id: str, *claims: dict) -> None:
        """Never re-issue an id that is already stored or supplied (restart safety)."""
        for doc in self.store.list_documents("claims", match_id):
            self.ids.observe("claim", match_id, doc["claim_id"])
        for doc in self.store.list_documents("verdicts", match_id):
            self.ids.observe("verdict", match_id, doc["verdict_id"])
        for claim in claims:
            self.ids.observe("claim", match_id, claim["claim_id"])

    def _existing_verdict(self, claim: dict, *, attempt: int) -> dict | None:
        for verdict in self.store.list_documents("verdicts", claim["match_id"]):
            if verdict["claim_id"] == claim["claim_id"] and verdict["attempt"] == attempt:
                return copy.deepcopy(verdict)
        return None

    def _ensure_claim(self, claim: dict) -> dict:
        fingerprint = _claim_fingerprint(claim)
        for stored in self.store.list_documents("claims", claim["match_id"]):
            if _claim_fingerprint(stored) == fingerprint:
                return copy.deepcopy(stored)
        errors = contracts.validate_claim(claim)
        if errors:
            raise ContractViolation("claims", errors)
        self.writer.append(self.store, "claims", claim)
        self.writer.publish(self.bus, "claims", claim["match_id"], claim)
        return copy.deepcopy(claim)

    def _verify(
        self,
        claim: dict,
        *,
        attempt: int,
        events: list[dict],
        snapshots: list[dict],
    ) -> dict:
        with stage_span("verify", match_id=claim["match_id"], claim_id=claim["claim_id"]):
            verdict = self.verifier.verify(
                claim,
                attempt=attempt,
                events=events,
                snapshots=snapshots,
            )
        errors = contracts.validate_verdict(verdict)
        if errors:
            raise ContractViolation("verdicts", errors)
        assert_verdict_ownership(claim, verdict)
        if verdict["status"] == "rejected" and not verdict.get("rewrite_hint"):
            raise ValueError("rejected verdict must include rewrite_hint")
        existing = self._existing_verdict(claim, attempt=attempt)
        if existing is not None:
            if _verdict_idempotency_key(existing) != _verdict_idempotency_key(verdict):
                raise ValueError("conflicting duplicate verdict for the same claim attempt")
            return existing
        self.writer.append(self.store, "verdicts", verdict)
        self.writer.publish(self.bus, "verdicts", claim["match_id"], verdict)
        return copy.deepcopy(verdict)

    def process_claims(
        self,
        claims: list[dict],
        events: list[dict],
        snapshots: list[dict],
        *,
        mode: str = "broadcaster",
        max_workers: int = 4,
    ) -> list[WorkflowResult]:
        """Process independent lineages concurrently, keeping one lineage strictly ordered.

        Each claim is one lineage and is handled start to finish by one worker, so its
        attempts can never interleave. Results are returned in the input order, which
        keeps the caller's view deterministic even though execution is concurrent.
        """
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        if max_workers == 1 or len(claims) <= 1:
            return [
                self.process_claim(claim, events, snapshots, mode=mode) for claim in claims
            ]
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(self.process_claim, claim, events, snapshots, mode=mode)
                for claim in claims
            ]
            return [future.result() for future in futures]
