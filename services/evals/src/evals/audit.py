"""Cross-check a built eval set's expected codes against the deterministic layer."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import validate as contracts


def attribution_errors(labels: list[dict], streams: dict[str, list[dict]]) -> list[str]:
    """A generated corrupted label must provoke exactly the deterministic findings it expects.

    ``validate.py --eval`` checks that every expected deterministic code is seen. It does
    not check the converse: a label expecting a judge-class code while the deterministic
    layer already sees a different failure (a future leak, a broken causal order or a
    missing evidence id) would be mislabelled. That poisons catch and false-reject rates.
    """
    per_match: dict[str, list[dict]] = defaultdict(list)
    for label in labels:
        per_match[label["claim"]["match_id"]].append(label["claim"])
    findings: dict[str, list[str]] = defaultdict(list)
    for match, claims in per_match.items():
        if match not in streams:
            continue
        for finding in contracts.check_claims(claims, streams[match]):
            findings[finding.split(":")[0]].append(finding)
    errors: list[str] = []
    for label in labels:
        if label["origin"] != "generated_corrupted":
            continue
        expected = set(label["expected"]["failure_codes"])
        claim_findings = findings.get(label["claim"]["claim_id"], [])
        for code, needle in contracts.DETERMINISTIC_CODES.items():
            seen = any(needle in finding for finding in claim_findings)
            if code in expected and not seen:
                errors.append(
                    f"{label['label_id']}: expects {code} but the deterministic layer "
                    "does not see it"
                )
            elif code not in expected and seen:
                errors.append(
                    f"{label['label_id']}: does not expect {code} but the deterministic "
                    "layer sees it"
                )
    return errors


def check_attribution(manifest_path: str | Path) -> list[str]:
    _manifest, labels, streams, errors = contracts.load_eval_set(manifest_path)
    if errors:
        return [f"manifest: {error}" for error in errors]
    return attribution_errors(labels, streams)
