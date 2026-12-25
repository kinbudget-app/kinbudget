import json
from typing import Any

from fastapi.testclient import TestClient

from kinbudget_api.config import get_settings
from tests.helpers import add, listing
from tests.pdfs import march

PDF = b"%PDF-1.4 invented invoice"


def bill(**changes: Any) -> dict[str, Any]:
    return {
        "utility": "electricity",
        "provider": "Luz Azul",
        "period_start": "2026-01-01",
        "period_end": "2026-01-31",
        "consumption_milli": 250_000,
        "unit": "kwh",
        "total_cents": 4_250,
    } | changes


FEBRUARY = {"period_start": "2026-02-01", "period_end": "2026-02-28"}


def create(
    api: TestClient, *bills: dict[str, Any], pdf: bytes | None = None, status: int = 201
) -> Any:
    answer = api.post(
        "/api/bills",
        data={"bills": json.dumps(bills)},
        files={"file": ("bill.pdf", pdf, "application/pdf")} if pdf else None,
    )
    assert answer.status_code == status, answer.text
    return answer.json()


def stored() -> int:
    return len(list(get_settings().data_dir.rglob("*.pdf")))


def test_compares_with_the_previous_bill(api: TestClient) -> None:
    create(api, bill())
    create(api, bill(**FEBRUARY, consumption_milli=300_000, total_cents=5_500, estimated=True))
    newest, oldest = api.get("/api/bills").json()
    assert oldest["change"] is None
    assert (newest["days"], newest["cost_per_day_cents"]) == (28, 196)
    assert newest["unit_price_millicents"] == 18_333
    change = newest["change"]
    assert (change["cost"], change["consumption"], change["unit_price"]) == (294, 200, 78)
    assert (change["consumption_effect_cents"], change["price_effect_cents"]) == (850, 400)
    # February is shorter, so each day went up by more than the bill did.
    assert (change["cost_per_day"], change["consumption_per_day"]) == (433, 329)
    assert listing(api)["total"] == 0  # a bill is not spending


def test_no_percentage_without_something_to_compare(api: TestClient) -> None:
    create(api, bill(consumption_milli=0))
    create(api, bill(**FEBRUARY))
    newest = api.get("/api/bills").json()[0]
    assert newest["change"]["consumption"] is None
    assert newest["change"]["unit_price"] is None
    assert newest["change"]["price_effect_cents"] is None
    assert newest["change"]["cost"] == 0


def test_utilities_are_compared_separately(api: TestClient) -> None:
    create(api, bill())
    create(api, bill(utility="water", unit="m3", consumption_milli=8_000, **FEBRUARY))
    assert [b["change"] for b in api.get("/api/bills").json()] == [None, None]


def test_the_same_days_are_not_billed_twice(api: TestClient) -> None:
    create(api, bill())
    create(api, bill(period_start="2026-01-15", period_end="2026-02-14"), status=409)
    create(api, bill(period_start="2026-01-31", period_end="2026-02-28"))  # one shared day is fine


def test_rejects_what_does_not_add_up(api: TestClient) -> None:
    create(api, bill(energy_cents=3_000, fixed_cents=500, tax_cents=700), status=422)
    create(api, bill(utility="water"), status=422)  # water is not sold in kWh
    create(api, bill(period_end="2025-12-31"), status=422)
    create(api, bill(energy_cents=3_000, fixed_cents=500, tax_cents=750))


def test_one_invoice_for_two_bills(api: TestClient) -> None:
    gas = bill(utility="gas", consumption_milli=40_000, total_cents=1_900)
    first, second = create(api, bill(), gas, pdf=PDF)
    assert first["has_file"] and second["has_file"] and stored() == 1
    assert api.get(f"/api/bills/{first['id']}/file").content == PDF
    assert api.delete(f"/api/bills/{first['id']}").status_code == 204
    assert stored() == 1  # the other bill still uses it
    assert api.delete(f"/api/bills/{second['id']}").status_code == 204
    assert stored() == 0


def test_a_failed_invoice_saves_nothing(api: TestClient) -> None:
    create(api, bill())
    water = bill(utility="water", unit="m3")
    create(api, water, bill(), pdf=PDF, status=409)
    assert len(api.get("/api/bills").json()) == 1
    create(api, water, pdf=b"not a pdf", status=409)


def test_edit_and_replace_the_file(api: TestClient) -> None:
    [item] = create(api, bill(), pdf=PDF)
    answer = api.put(f"/api/bills/{item['id']}", json=bill(total_cents=4_300))
    assert answer.status_code == 200 and answer.json()[0]["total_cents"] == 4_300
    new = PDF + b" corrected"
    files = {"file": ("b.pdf", new, "application/pdf")}
    assert api.put(f"/api/bills/{item['id']}/file", files=files).status_code == 200
    assert api.get(f"/api/bills/{item['id']}/file").content == new
    assert stored() == 1


def test_needs_a_login(anonymous: TestClient) -> None:
    assert anonymous.get("/api/bills").status_code == 401


def test_household_providers_are_recognised_and_galp_is_fuel(api: TestClient) -> None:
    providers = ["ENDESA", "EPAL", "VERDAI", "VODAFONEPT", "DIGI", "PETROGAL", "GALP"]
    add(api, march(rows=[("02/03/2026", f"SEPADD {name} TESTE", -1_000) for name in providers]))
    names = {c["id"]: c["name"] for c in api.get("/api/categories").json()}
    found = {
        item["description"].split()[1]: (names[item["category_id"]], item["merchant"])
        for item in listing(api)["items"]
    }
    assert found == {
        "ENDESA": ("Electricity", "Endesa"),
        "EPAL": ("Water", "EPAL"),
        "VERDAI": ("Water heating", "Verdai"),
        "VODAFONEPT": ("Internet and phone", "Vodafone"),
        "DIGI": ("Internet and phone", "Digi"),
        "PETROGAL": ("Gas", "Petrogal"),
        "GALP": ("Fuel", None),
    }


# Custom utilities


def category(api: TestClient, name: str) -> int:
    return next(c["id"] for c in api.get("/api/categories").json() if c["name"] == name)


def add_utility(api: TestClient, status: int = 201, **fields: Any) -> Any:
    answer = api.post("/api/utilities", json={"name": "Heating oil", "unit": "l"} | fields)
    assert answer.status_code == status, answer.text
    return answer.json()


def test_a_custom_utility_gets_its_own_category(api: TestClient) -> None:
    oil = add_utility(api, name="  Heating   oil ")
    assert (oil["name"], oil["unit"], oil["bills"]) == ("Heating oil", "l", 0)
    made = next(c for c in api.get("/api/categories").json() if c["id"] == oil["category_id"])
    assert made["parent_id"] == category(api, "Utilities") and made["non_discretionary"]
    assert api.get("/api/utilities").json() == [oil]


def test_a_custom_utility_can_show_an_existing_category(api: TestClient) -> None:
    condo = category(api, "Condominium")
    fees = add_utility(api, name="Condo fees", unit=None, category_id=condo)
    assert fees["category_id"] == condo
    add_utility(api, name="Building", category_id=condo, status=409)  # one utility per category
    add_utility(api, name="condo FEES", status=409)  # names are not shared either
    add_utility(api, name="Water", status=409)  # the Water category is already there
    add_utility(api, name="Pay", category_id=category(api, "Salary"), status=409)
    # The category cannot go while a utility shows it.
    assert api.delete(f"/api/categories/{condo}").status_code == 409


def test_custom_bills_are_compared_in_their_own_unit(api: TestClient) -> None:
    oil = add_utility(api)
    first = bill(utility=None, custom_utility_id=oil["id"], unit="l", consumption_milli=500_000)
    create(api, first)
    create(api, first | FEBRUARY | {"total_cents": 5_100})
    create(api, bill(**FEBRUARY))  # electricity in the same days is a different series
    custom = [b for b in api.get("/api/bills").json() if b["custom_utility_id"] == oil["id"]]
    assert [b["change"] is None for b in custom] == [False, True]
    assert custom[0]["change"]["cost"] == 200
    create(api, first | {"period_start": "2026-01-20"}, status=409)  # already billed
    create(api, first | {"unit": "kg"}, status=409)  # oil is in litres
    create(api, first | {"utility": "gas"}, status=422)  # not both
    create(api, bill(unit="l"), status=422)  # built-in utilities keep kWh and m³
    assert api.get("/api/utilities").json()[0]["bills"] == 2


def test_payments_only_utilities_take_no_bills(api: TestClient) -> None:
    waste = add_utility(api, name="Waste collection", unit=None)
    create(api, bill(utility=None, custom_utility_id=waste["id"]), status=409)


def test_edit_and_delete_a_custom_utility(api: TestClient) -> None:
    oil = add_utility(api)
    path = f"/api/utilities/{oil['id']}"
    edited = {"name": "Heating oil", "unit": "kg", "category_id": oil["category_id"]}
    assert api.put(path, json=edited).json()["unit"] == "kg"
    [item] = create(api, bill(utility=None, custom_utility_id=oil["id"], unit="kg"))
    # The unit stays while bills use it, and the utility stays while it has bills.
    assert api.put(path, json=edited | {"unit": "l"}).status_code == 409
    assert api.delete(path).status_code == 409
    assert api.delete(f"/api/bills/{item['id']}").status_code == 204
    assert api.delete(path).status_code == 204
    assert api.get("/api/utilities").json() == []
    assert oil["category_id"] in {c["id"] for c in api.get("/api/categories").json()}
