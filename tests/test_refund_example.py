"""The refund example's shop must be as strict as a real payment provider."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

SHOP = Path(__file__).parents[1] / "examples" / "refunds" / "shop.py"


def test_the_shop_never_pays_twice_or_too_much(tmp_path: Path) -> None:
    shop = SimpleNamespace(**runpy.run_path(str(SHOP)))
    shop.refund.__globals__["DATABASE"] = tmp_path / "shop.db"
    for _ in range(2):
        shop.refund("A-1001", 6000, idempotency_key="k")
    assert shop.find_order("A-1001")["refunded_cents"] == 6000
    for order, cents in (("A-1001", 500), ("missing", 1)):
        with pytest.raises(shop.RefundDeclined):
            shop.refund(order, cents, idempotency_key="other")
    assert shop.find_order("missing") is None
