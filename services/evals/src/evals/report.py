"""Generate the reproducible eval report."""

from __future__ import annotations

from pathlib import Path

from .harness import HarnessRun

DETERMINISTIC_OPERATORS = {
    "perturb_value",
    "swap_player",
    "swap_team",
    "shift_window",
    "flip_comparison",
    "flip_trend",
    "drop_primary_evidence",
    "redirect_evidence",
    "cite_future_event",
    "fabricate_evidence_id",
    "reverse_causal_order",
    "invent_causal_link",
}


def deterministic_operator(name: str) -> bool:
    return name in DETERMINISTIC_OPERATORS


def write_report(run: HarnessRun, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Verifier evaluation report",
        "",
        f"- Set: `{run.set_id}`",
        f"- Set version: `{run.set_version}`",
        f"- Verifier version: `{run.verifier_version}`",
        f"- Split: `{run.split}`",
        "",
        "## Summary",
        "",
    ]
    overall = run.metrics["overall"]["overall"]
    lines.extend(
        [
            (
                f"- Catch rate: {overall.catch_rate.value:.3f} "
                f"({overall.catch_rate.numerator}/{overall.catch_rate.denominator})"
            ),
            (
                f"- False-reject rate: {overall.false_reject_rate.value:.3f} "
                f"({overall.false_reject_rate.numerator}/"
                f"{overall.false_reject_rate.denominator})"
            ),
            f"- Precision: {overall.precision.value:.3f}",
            "",
            "## Per-operator Results",
            "",
            "| Operator | Class | Catch rate | False-reject rate | Rewrite success |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
    )
    for operator, values in sorted(run.metrics["operator"].items()):
        value = values["overall"]
        operator_class = (
            "deterministic-class" if deterministic_operator(operator) else "judge-class"
        )
        lines.append(
            f"| {operator} | {operator_class} "
            f"| {value.catch_rate.value:.3f} | {value.false_reject_rate.value:.3f} "
            f"| {value.rewrite.value:.3f} |"
        )
    lines.extend(["", "## Failures", ""])
    if not run.failures:
        lines.append("No failures.")
    else:
        for failure in run.failures:
            lines.append(
                f"- `{failure.label_id}` / `{failure.claim_id}`: expected "
                f"{failure.expected['status']}, observed {failure.observed['status']}"
            )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
