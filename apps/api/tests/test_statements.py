from fastapi.testclient import TestClient

from tests.helpers import add, balances, listing, manual, one, upload
from tests.pdfs import march


def april(**changes: object) -> object:
    values: dict[str, object] = {
        "number": 8,
        "period": ("01/04/2026", "30/04/2026"),
        "opening": march().closing,
        "rows": [("10/04/2026", "MERCADO AZUL", -2_000)],
        "holds": [],
    }
    return march(**(values | changes))


def test_nothing_counts_until_commit(api: TestClient) -> None:
    draft = upload(api, march())
    assert draft["status"] == "draft" and draft["problems"] == [] and draft["line_count"] == 9
    assert listing(api)["total"] == 0
    assert balances(api)["bank"] is None
    api.post(f"/api/statements/{draft['id']}/commit")
    assert listing(api, account="bank")["total"] == 9
    assert balances(api)["bank"] == march().closing


def test_holds_are_shown_but_never_counted(api: TestClient) -> None:
    detail = add(api, march())
    assert [h["amount_cents"] for h in detail["holds"]] == [94_336]
    assert listing(api, q="Cativo")["total"] == 0


def test_identical_purchases_on_one_day_both_survive(api: TestClient) -> None:
    add(api, march())
    assert listing(api, q="CLINICA")["total"] == 2


def test_unreconciled_statement_cannot_be_committed(api: TestClient) -> None:
    draft = upload(api, march(wrong_balance_at=3))
    assert draft["problems"]
    assert api.post(f"/api/statements/{draft['id']}/commit").status_code == 409
    assert listing(api)["total"] == 0


def test_same_file_and_same_month_are_rejected(api: TestClient) -> None:
    add(api, march())
    upload(api, march(), status=409)
    upload(api, march(per_page=4), status=409)  # a different file for the same statement
    assert listing(api, account="bank")["total"] == 9


def test_overlapping_statement_cannot_be_committed(api: TestClient) -> None:
    add(api, march())
    other = upload(api, april(period=("15/03/2026", "30/04/2026")))  # type: ignore[arg-type]
    answer = api.post(f"/api/statements/{other['id']}/commit")
    assert answer.status_code == 409 and "overlaps" in answer.json()["detail"]


def test_consecutive_months_connect(api: TestClient) -> None:
    add(api, march())
    assert add(api, april())["warnings"] == []  # type: ignore[arg-type]
    assert api.get("/api/statements").json()["missing"] == []


def test_missing_month_is_reported(api: TestClient) -> None:
    add(api, march())
    rows = [("04/05/2026", "MERCADO AZUL", -100)]
    may = april(number=9, period=("01/05/2026", "31/05/2026"), rows=rows)
    assert "gap" in add(api, may)["warnings"][0]  # type: ignore[arg-type]
    missing = api.get("/api/statements").json()["missing"]
    assert missing == [{"account_id": 1, "start": "2026-04-01", "end": "2026-04-30"}]


def test_revert_and_commit_again(api: TestClient) -> None:
    item = add(api, march())
    withdrawal = one(api, "LEVANTAMENTO")
    assert withdrawal["kind"] == "transfer" and balances(api)["cash"] == 10_000
    reverted = api.post(f"/api/statements/{item['id']}/revert").json()
    assert reverted["status"] == "reverted" and reverted["line_count"] == 9
    assert listing(api)["total"] == 0 and balances(api)["cash"] == 0
    assert api.post(f"/api/statements/{item['id']}/commit").status_code == 200
    assert listing(api, account="bank")["total"] == 9


def test_discard_removes_the_file_and_allows_a_new_upload(api: TestClient) -> None:
    draft = upload(api, march())
    assert api.get(f"/api/statements/{draft['id']}/file").content.startswith(b"%PDF")
    assert api.delete(f"/api/statements/{draft['id']}").status_code == 204
    upload(api, march())


def test_committed_statement_cannot_be_discarded(api: TestClient) -> None:
    item = add(api, march())
    assert api.delete(f"/api/statements/{item['id']}").status_code == 409
    assert api.get(f"/api/statements/{item['id']}/file").status_code == 200


def test_other_files_are_rejected(api: TestClient) -> None:
    answer = api.post("/api/statements", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert answer.status_code == 422


def test_manual_entry_is_offered_then_merged(api: TestClient) -> None:
    entry = manual(
        api,
        account="bank",
        date="2026-03-19",
        amount_cents=-7_512,
        notes="weekly shop",
        payment_method="mb_way",
    )
    add(api, march())
    spending = listing(api)["spending_cents"]
    [match] = api.get("/api/matches").json()
    assert match["manual"]["id"] == entry["id"] and len(match["candidates"]) == 1
    body = {"manual_id": entry["id"], "imported_id": match["candidates"][0]["id"]}
    merged = api.post("/api/matches/merge", json=body).json()
    assert merged["notes"] == "weekly shop" and merged["payment_method"] == "mb_way"
    assert merged["status"] == "confirmed" and merged["date"] == "2026-03-20"
    assert listing(api)["spending_cents"] == spending - 7_512
    assert api.get("/api/matches").json() == []


def test_manual_entry_can_be_kept_separate(api: TestClient) -> None:
    entry = manual(api, account="bank", date="2026-03-19", amount_cents=-7_512)
    add(api, march())
    api.post(f"/api/matches/{entry['id']}/keep")
    assert api.get("/api/matches").json() == []
    assert listing(api)["total"] == 11  # nine bank rows, one manual, one cash side
