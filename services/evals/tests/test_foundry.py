from __future__ import annotations

from evals.foundry import mirror_results


def test_foundry_mirror_is_best_effort() -> None:
    def failing_upload(rows: list[dict]) -> str:
        raise RuntimeError("preview API unavailable")

    result = mirror_results([{"label_id": "lb_0000001"}], uploader=failing_upload)
    assert result.ok is False
    assert "preview API unavailable" in (result.error or "")
