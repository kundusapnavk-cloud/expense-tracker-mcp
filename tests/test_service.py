import pytest

from expense_tracker.repository import SQLiteExpenseRepository
from expense_tracker.service import ExpenseService

U = "local"


@pytest.fixture
def svc():
    return ExpenseService(SQLiteExpenseRepository(":memory:"))


def test_add_and_list(svc):
    e = svc.add(U, 450, "Food", "2026-11-01", "lunch")
    assert e["amount"] == 450.0 and e["category"] == "food"
    result = svc.list_expenses(U)
    assert result["count"] == 1 and result["total"] == 450.0


def test_money_has_no_float_error(svc):
    svc.add(U, 0.1, "food", "2026-11-01")
    svc.add(U, 0.2, "food", "2026-11-01")
    assert svc.list_expenses(U)["total"] == 0.3  # 0.1 + 0.2 != 0.3 with floats


@pytest.mark.parametrize("amount", [0, -5, "abc"])
def test_rejects_bad_amount(svc, amount):
    with pytest.raises(ValueError):
        svc.add(U, amount, "food")


def test_rejects_bad_category_and_date(svc):
    with pytest.raises(ValueError, match="Unknown category"):
        svc.add(U, 10, "crypto")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        svc.add(U, 10, "food", "01/11/2026")


def test_summarize_by_category_and_month(svc):
    svc.add(U, 100, "food", "2026-10-05")
    svc.add(U, 200, "food", "2026-11-05")
    svc.add(U, 50, "transport", "2026-11-06")
    by_cat = svc.summarize(U, "2026-11-01", "2026-11-30")
    assert by_cat["grand_total"] == 250.0
    assert by_cat["groups"][0] == {"category": "food", "total": 200.0, "count": 1}
    by_month = svc.summarize(U, "2026-10-01", "2026-11-30", "month")
    assert {g["month"] for g in by_month["groups"]} == {"2026-10", "2026-11"}


def test_update_and_delete(svc):
    e = svc.add(U, 100, "food", "2026-11-01")
    assert svc.update(U, e["id"], amount=120)["amount"] == 120.0
    assert svc.delete(U, e["id"])["deleted"] is True
    with pytest.raises(ValueError, match="not found"):
        svc.delete(U, e["id"])


def test_users_are_isolated(svc):
    e = svc.add("alice", 100, "food")
    assert svc.list_expenses("bob")["count"] == 0
    with pytest.raises(ValueError):
        svc.delete("bob", e["id"])
