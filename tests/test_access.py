"""Step 6.1: the access policy, tested without a database."""
import pytest

from semantic import catalog
from semantic.access import AccessDenied, Principal, allowed_measures, check_query, visible

CAT = catalog.load()

SALES = Principal("mika", "Mika", "sales", frozenset({"jobs"}), sees_people=False)
FINANCE = Principal("hana", "Hana", "finance", frozenset({"billing", "job_financials", "labor"}), False)
ANALYST = Principal("umesh", "Umesh", "analyst", frozenset(CAT.models), sees_people=True)


def test_role_can_query_its_own_models():
    check_query(SALES, CAT, ["contract_value", "on_time_ship_pct"], by=["machine_type"])
    check_query(FINANCE, CAT, ["labor_cost"], by=["team"])


def test_role_is_refused_other_models():
    with pytest.raises(AccessDenied, match="labor_cost"):
        check_query(SALES, CAT, ["labor_cost"])


def test_one_forbidden_measure_refuses_the_whole_request():
    with pytest.raises(AccessDenied):
        check_query(SALES, CAT, ["job_count", "projected_margin_pct"])


def test_people_detail_needs_a_role_that_sees_people():
    with pytest.raises(AccessDenied, match="employee_name"):
        check_query(FINANCE, CAT, ["labor_cost"], by=["employee_name"])
    with pytest.raises(AccessDenied, match="employee_name"):
        check_query(FINANCE, CAT, ["labor_cost"], where={"employee_name": "Amanda Lopez"})
    check_query(ANALYST, CAT, ["labor_hours"], by=["employee_name"])


def test_unknown_measure_is_refused_before_any_sql():
    with pytest.raises(KeyError):
        check_query(ANALYST, CAT, ["salary_of_everyone"])


def test_allowed_measures_follow_models():
    names = allowed_measures(SALES, CAT)
    assert "contract_value" in names and "labor_cost" not in names
    assert len(allowed_measures(ANALYST, CAT)) == len(CAT.measures)


def test_search_results_are_filtered_by_role():
    assert visible(SALES, CAT, {"kind": "measure", "ref": "contract_value"})
    assert not visible(SALES, CAT, {"kind": "measure", "ref": "po_spend"})
    assert visible(SALES, CAT, {"kind": "job", "ref": "J-26026"})
    assert not visible(FINANCE, CAT, {"kind": "job", "ref": "J-26026"})
