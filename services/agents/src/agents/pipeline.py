"""Match-level agent pipeline: rules, explain/verify, translation, state and recap.

Coordination is only through the Store and the bus (requirement 4.2). The pipeline
is restartable: documents are idempotent, ids are seeded from the Store and work
items carry leases. LLM stages go through the circuit breaker and release their
work item on failure instead of dropping it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import validate as contracts

from receipts_common.bus import EventBus
from receipts_common.io import ContractViolation
from receipts_common.llm import LLMError
from receipts_common.store import DocumentStore
from receipts_common.telemetry import stage_span

from .ids import ClaimIdAllocator
from .recap import RecapEditor
from .recovery import CircuitBreaker, CircuitOpenError, WorkQueue
from .rules import RulesAnalyst
from .spans import agent_span
from .state import build_match_state
from .translator import TranslationOutcome, Translator
from .verifier import Verifier
from .workflow import Abandonment, AgentWorkflow, WorkflowResult


@dataclass(slots=True)
class PipelineRun:
    claims: list[dict] = field(default_factory=list)
    verdicts: list[dict] = field(default_factory=list)
    abandonments: list[Abandonment] = field(default_factory=list)
    translations: list[TranslationOutcome] = field(default_factory=list)
    recap_claims: list[dict] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    state: dict | None = None
    recap: dict | None = None
    timings_ms: dict[str, list[float]] = field(default_factory=dict)

    def record_timing(self, stage: str, elapsed_ms: float) -> None:
        self.timings_ms.setdefault(stage, []).append(elapsed_ms)


class AgentPipeline:
    def __init__(
        self,
        store: DocumentStore,
        bus: EventBus,
        verifier: Verifier,
        *,
        ids: ClaimIdAllocator | None = None,
        narrator=None,
        translator: Translator | None = None,
        recap_editor: RecapEditor | None = None,
        breaker: CircuitBreaker | None = None,
        work_queue: WorkQueue | None = None,
        max_workers: int = 1,
    ) -> None:
        self.store = store
        self.bus = bus
        self.ids = ids or ClaimIdAllocator()
        self.verifier = verifier
        self.narrator = narrator
        self.translator = translator
        self.recap_editor = recap_editor
        self.breaker = breaker
        self.work_queue = work_queue
        self.max_workers = max_workers
        self.workflow = AgentWorkflow(
            store,
            bus,
            verifier,
            narrator=narrator,
            ids=self.ids,
            breaker=breaker,
            work_queue=work_queue,
        )

    # ------------------------------------------------------------------ run
    def run(
        self,
        events: list[dict],
        snapshots: list[dict],
        *,
        as_of_seq: int | None = None,
        profiles: list[dict] | None = None,
        languages: tuple[str, ...] = ("sw", "fr"),
        recap_lang: str = "en",
        recap_profile_id: str | None = None,
        recap_proposal: dict | None = None,
        threshold_notices: list[dict] | None = None,
        extra_claims: list[dict] | None = None,
        build_recap: bool = True,
        whole_match_snapshot=None,
    ) -> PipelineRun:
        self._validate_inputs(events, snapshots)
        as_of_seq = as_of_seq or len(events)
        if not 1 <= as_of_seq <= len(events):
            raise ValueError("as_of_seq must be inside the stream")
        run = PipelineRun()

        with stage_span("interpret", match_id=events[0]["match_id"]):
            rule_claims = RulesAnalyst(self.ids).claims(
                events, snapshots=snapshots, threshold_notices=threshold_notices
            )

        results: list[WorkflowResult] = []
        rule_ids = {claim["claim_id"] for claim in rule_claims}
        to_process = rule_claims + list(extra_claims or [])
        if self.max_workers > 1 and len(to_process) > 1:
            started = time.perf_counter()
            results = self.workflow.process_claims(
                to_process, events, snapshots, max_workers=self.max_workers
            )
            run.record_timing("concurrent", (time.perf_counter() - started) * 1000)
        else:
            for claim in to_process:
                started = time.perf_counter()
                result = self.workflow.process_claim(claim, events, snapshots)
                elapsed = (time.perf_counter() - started) * 1000
                # Bucket by origin, not verdict count: only first-attempt rules claims
                # are the fast path; rules rewrites and analyst claims are not.
                if claim["claim_id"] in rule_ids:
                    bucket = "fast" if len(result.verdicts) == 1 else "rewrite"
                else:
                    bucket = "narrative"
                run.record_timing(bucket, elapsed)
                results.append(result)
        for result in results:
            run.claims.extend(result.claims)
            run.verdicts.extend(result.verdicts)
            if result.abandoned:
                run.abandonments.append(result.abandonment)
            if result.pending:
                run.pending.append(result.error or "pending")

        verified = self._latest_verified_claims()
        if self.translator is not None:
            for claim in verified:
                current = claim
                for lang in languages:
                    if any(r["lang"] == lang for r in current["renderings"]):
                        continue
                    started = time.perf_counter()
                    try:
                        with agent_span(
                            "translate",
                            match_id=current["match_id"],
                            claim_id=current["claim_id"],
                        ):
                            outcome = self.translator.translate(
                                current,
                                lang,
                                verifier=self.verifier,
                                events=events,
                                snapshots=snapshots,
                                attempt_offset=self._max_attempt(current),
                                breaker=self.breaker,
                            )
                    except CircuitOpenError:
                        run.pending.append(f"translation {claim['claim_id']} {lang}: circuit open")
                        continue
                    except LLMError as exc:
                        run.pending.append(
                            f"translation {claim['claim_id']} {lang}: {exc}"
                        )
                        continue
                    run.record_timing("translate", (time.perf_counter() - started) * 1000)
                    run.translations.append(outcome)
                    if outcome.accepted is not None:
                        current = outcome.claim

        if recap_proposal is not None:
            if self.recap_editor is None:
                raise ValueError("recap_proposal needs a recap editor")
            started = time.perf_counter()
            try:
                with agent_span(
                    "recap_claim",
                    match_id=events[0]["match_id"],
                ):
                    claim = self.recap_editor.propose_claim(
                        recap_proposal,
                        verifier=self.verifier,
                        events=events,
                        snapshots=snapshots,
                        attempt=1,
                    )
            except CircuitOpenError:
                claim = None
                run.pending.append("recap claim: circuit open")
            run.record_timing("recap_claim", (time.perf_counter() - started) * 1000)
            if claim is not None:
                run.recap_claims.append(claim)
            else:
                run.pending.append("recap claim was not verified")

        if build_recap:
            run.state = build_match_state(
                events,
                snapshots,
                self.store.list_documents("claims", events[0]["match_id"]),
                self.store.list_documents("verdicts", events[0]["match_id"]),
                as_of_seq,
                whole_match_snapshot=whole_match_snapshot,
            )
            if (
                self.recap_editor is not None
                and run.state["status"] in {"half_time", "full_time"}
            ):
                started = time.perf_counter()
                try:
                    with agent_span("recap", match_id=events[0]["match_id"]):
                        run.recap = self.recap_editor.build(
                            run.state,
                            events=events,
                            profiles=profiles,
                            lang=recap_lang,
                            profile_id=recap_profile_id,
                        )
                except CircuitOpenError:
                    run.recap = None
                    run.pending.append("recap: circuit open")
                run.record_timing("recap", (time.perf_counter() - started) * 1000)
                if run.recap is None and not any(
                    error.startswith("recap") for error in run.pending
                ):
                    run.pending.append("recap editor produced no valid recap")
        run.claims = _unique(run.claims, "claim_id")
        run.verdicts = _unique(run.verdicts, "verdict_id")
        return run

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _validate_inputs(events: list[dict], snapshots: list[dict]) -> None:
        if not events:
            raise ValueError("the pipeline needs the event stream")
        errors: list[str] = []
        for event in events:
            errors.extend(contracts.validate_event(event))
        for snapshot in snapshots:
            errors.extend(contracts.validate_snapshot(snapshot))
        if errors:
            raise ContractViolation("documents", errors)
        errors = contracts.check_event_stream(events)
        if errors:
            raise ContractViolation("events", errors)

    def _latest_verified_claims(self) -> list[dict]:
        claims = self.store.list_documents("claims")
        verdicts = self.store.list_documents("verdicts")
        superseded = {c["supersedes"] for c in claims if "supersedes" in c}
        latest: dict[str, dict] = {}
        for verdict in verdicts:
            current = latest.get(verdict["claim_id"])
            if current is None or (verdict["attempt"], verdict["verdict_id"]) > (
                current["attempt"],
                current["verdict_id"],
            ):
                latest[verdict["claim_id"]] = verdict
        return [
            claim
            for claim in claims
            if latest.get(claim["claim_id"], {}).get("status") == "verified"
            and claim["claim_id"] not in superseded
        ]

    def _max_attempt(self, claim: dict) -> int:
        attempts = [
            verdict["attempt"]
            for verdict in self.store.list_documents(
                "verdicts", claim["match_id"]
            )
            if verdict["claim_id"] == claim["claim_id"]
        ]
        return max(attempts, default=0)

def _unique(documents: list[dict], key: str) -> list[dict]:
    seen: dict[str, dict] = {}
    for document in documents:
        seen[document[key]] = document
    return list(seen.values())
