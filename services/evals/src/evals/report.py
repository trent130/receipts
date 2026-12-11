"""Generate the reproducible eval report."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .harness import HarnessRun
from .mutator.operators import OPERATORS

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
}


def deterministic_operator(name: str) -> bool:
    return name in DETERMINISTIC_OPERATORS


def _rate(value) -> str:
    return f"{value.value:.3f} ({value.numerator}/{value.denominator})"


def _run_lines(run: HarnessRun, level: int) -> list[str]:
    h = "#" * level
    lines = [
        f"- Set: `{run.set_id}`",
        f"- Set version: `{run.set_version}`",
        f"- Verifier version: `{run.verifier_version}`",
        f"- Split: `{run.split}`",
    ]
    if run.freeze_note:
        lines.append(f"- Freeze note: {run.freeze_note}")
    overall = run.metrics["overall"]["overall"]
    lines.extend(
        [
            "",
            f"{h} Summary",
            "",
            f"- Catch rate: {_rate(overall.catch_rate)}",
            f"- False-reject rate: {_rate(overall.false_reject_rate)}",
            f"- Precision: {_rate(overall.precision)}",
            f"- Attribution: {_rate(overall.attribution)}",
            f"- Rewrite success: {_rate(overall.rewrite)}",
            "",
            f"{h} Per-operator Results",
            "",
            ("| Operator | Class | Catch rate | 95% CI | False-reject rate | Rewrite success |"),
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for operator, values in sorted(run.metrics["operator"].items()):
        value = values["overall"]
        if operator in OPERATORS:
            operator_class = (
                "deterministic-class" if deterministic_operator(operator) else "judge-class"
            )
        else:
            operator_class = "clean"
        interval = f"{value.catch_interval[0]:.3f}-{value.catch_interval[1]:.3f}"
        lines.append(
            f"| {operator} | {operator_class} "
            f"| {value.catch_rate.value:.3f} | {interval} "
            f"| {value.false_reject_rate.value:.3f} | {value.rewrite.value:.3f} |"
        )
    lines.extend(["", f"{h} Failures", ""])
    if not run.failures:
        lines.append("No failures.")
    else:
        for failure in run.failures:
            lines.append(
                f"- `{failure.label_id}` / `{failure.claim_id}`: expected "
                f"{failure.expected['status']}, observed {failure.observed['status']}"
            )
    return lines


def write_report(run: HarnessRun | Sequence[HarnessRun], path: str | Path) -> Path:
    runs = [run] if isinstance(run, HarnessRun) else list(run)
    if not runs:
        raise ValueError("write_report needs at least one run")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Verifier evaluation report", ""]
    for item in runs:
        if len(runs) > 1:
            lines.extend([f"## Split `{item.split}`", ""])
        lines.extend(_run_lines(item, 3 if len(runs) > 1 else 2))
        lines.append("")
    judge_class = sorted(set(OPERATORS) - DETERMINISTIC_OPERATORS)
    lines.extend(
        [
            "## Operator classes",
            "",
            "Deterministic-class (the deterministic layer can catch them): "
            + ", ".join(f"`{name}`" for name in sorted(DETERMINISTIC_OPERATORS)),
            "",
            "Judge-class (a model has to catch them): "
            + ", ".join(f"`{name}`" for name in judge_class),
            "",
        ]
    )
    target.write_text("\n".join(lines), encoding="utf-8")
    return target
