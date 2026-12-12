from decimal import Decimal

import pytest

from sxbet_public_volume import fetch_market_volume, SXBetError

HASH = "0x" + "a" * 64


def row(trade_id, outcome_one, stake="1500000"):
    return {
        "tradeId": trade_id,
        "marketHash": HASH,
        "isBettingOutcomeOne": outcome_one,
        "isParlay": False,
        "totalStake": stake,
        "teamOneName": "Player A",
        "teamTwoName": "Player B",
    }


def test_aggregates_both_binary_outcomes_and_deduplicates():
    pages = [
        {"status": "success", "data": {"trades": [row("t1", True), row("t2", False)], "nextKey": "page-2"}},
        {"status": "success", "data": {"trades": [row("t2", False), row("t3", True, "2000000")]}}
    ]
    calls = []

    def fake(params):
        calls.append(params)
        return pages[len(calls) - 1]

    result = fetch_market_volume(HASH, "Player A", "Player B", request_fn=fake)
    assert result.outcome_one_usdc == Decimal("3.5")
    assert result.outcome_two_usdc == Decimal("1.5")
    assert result.total_usdc == Decimal("5.0")
    assert result.trade_count == 3
    assert result.pages == 2
    assert calls[1]["nextKey"] == "page-2"


def test_rejects_market_mismatch():
    def fake(_):
        return {"status": "success", "data": {"trades": [dict(row("t1", True), marketHash="0x" + "b" * 64)]}}

    with pytest.raises(SXBetError, match="marketHash mismatch"):
        fetch_market_volume(HASH, "Player A", "Player B", request_fn=fake)


def test_rejects_missing_trade_id():
    def fake(_):
        r = row("t1", True)
        r.pop("tradeId")
        return {"status": "success", "data": {"trades": [r]}}

    with pytest.raises(SXBetError, match="no tradeId"):
        fetch_market_volume(HASH, "Player A", "Player B", request_fn=fake)


def test_rejects_incomplete_pagination():
    def fake(_):
        return {"status": "success", "data": {"trades": [], "nextKey": "more"}}

    with pytest.raises(SXBetError, match="exceeded max_pages"):
        fetch_market_volume(HASH, "Player A", "Player B", max_pages=1, request_fn=fake)
