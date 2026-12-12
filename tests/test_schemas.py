"""Schema sanity — defaults, serialization round-trip."""

from __future__ import annotations

from datetime import datetime, timezone

from models.schemas import FundamentalSnapshot, ScanResult, ThematicCandidate, TrackedStock


def test_snapshot_round_trip():
    snap = FundamentalSnapshot(ticker="NVDA", as_of=datetime.now(timezone.utc), pe=45.2)
    dumped = snap.model_dump_json()
    restored = FundamentalSnapshot.model_validate_json(dumped)
    assert restored.ticker == "NVDA"
    assert restored.pe == 45.2
    assert restored.sources == []


def test_tracked_defaults():
    t = TrackedStock(ticker="PLTR", added_at=datetime.now(timezone.utc))
    assert "earnings" in t.alert_on
    assert t.last_update is None


def test_scan_result_holds_candidates():
    cand = ThematicCandidate(
        ticker="RKLB", theme="space", sector="Aerospace", thesis="Neutron 2026"
    )
    res = ScanResult(theme="space", ran_at=datetime.now(timezone.utc), candidates=[cand])
    assert res.candidates[0].confidence == "medium"
    assert res.candidates[0].ticker == "RKLB"
