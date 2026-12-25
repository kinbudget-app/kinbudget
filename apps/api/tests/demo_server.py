"""Runs the real app on a fresh demo database filled with an invented household, for screenshots.

Everything here is made up: names, shops, amounts. The data goes in through the API, as a person
would add it: rules first, then one CSV statement per month, then a budget and utility bills.
"""

import csv
import io
import json
import os
import random
import shutil
import sys
from datetime import date
from pathlib import Path

API = Path(__file__).resolve().parents[1]
WEB = API.parent / "web"
WORK = WEB / "test-results" / "demo"
sys.path[:0] = [str(API / "src"), str(API)]
os.chdir(API)

shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
BASE = "postgresql+psycopg://kinbudget:kinbudget@localhost:5433/"
PASSWORD = "demo household password"
os.environ |= {
    "KINBUDGET_DATABASE_URL": BASE + "kinbudget_demo",
    "KINBUDGET_DATA_DIR": str(WORK / "data"),
    "KINBUDGET_WEB_DIR": str(WEB / "dist"),
    "KINBUDGET_COOKIE_SECURE": "false",
    "KINBUDGET_GMAIL_SERVICE_URL": "",
    "KINBUDGET_SETUP_PASSWORD": PASSWORD,
}

import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from kinbudget_api.main import app  # noqa: E402
from kinbudget_api.setup import main as setup  # noqa: E402

MONTHS = [(2026, m) for m in range(7, 13)]
LAST_DAY = {7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 23}  # December runs until the day before now
OPENING = 3_200_00
dice = random.Random(7)

# pattern, category, kind, merchant
RULES = [
    ("SALARY NORTE SOFTWARE", "Salary", "income", "Norte Software"),
    ("BONUS NORTE SOFTWARE", "Salary", "income", "Norte Software"),
    ("SALARY CLINICA SOL", "Salary", "income", "Clínica Sol"),
    ("RENT APT 3B", "Rent or mortgage", "expense", "Landlord"),
    ("LUZ AZUL", "Electricity", "expense", "Luz Azul"),
    ("AGUAS DO RIO", "Water", "expense", "Águas do Rio"),
    ("FIBRA NET", "Internet and phone", "expense", "Fibra Net"),
    ("GAS BOTIJA", "Bottled gas", "expense", "Gás Botija"),
    ("ESCOLA PEQUENOS", "School and nursery", "expense", "Escola Pequenos"),
    ("STREAMFLIX", "Subscriptions", "expense", "StreamFlix"),
    ("TUNEBOX", "Subscriptions", "expense", "TuneBox"),
    ("CLOUDBOX", "Subscriptions", "expense", "CloudBox"),
    ("GYM FIT", "Sport", "expense", "Gym Fit"),
    ("MERCADO AZUL", "Supermarket", "expense", "Mercado Azul"),
    ("PADARIA CENTRAL", "Bakery", "expense", "Padaria Central"),
    ("FRUTARIA", "Butcher and market", "expense", "Frutaria do Bairro"),
    ("TASCA DO PORTO", "Restaurants", "expense", "Tasca do Porto"),
    ("CAFE DA ESQUINA", "Coffee and snacks", "expense", "Café da Esquina"),
    ("COMBUSTIVEL", "Fuel", "expense", "Combustível Estrada"),
    ("FARMACIA SAUDE", "Pharmacy", "expense", "Farmácia Saúde"),
    ("METRO CARD", "Public transport", "expense", "Metro"),
    ("LOJA ELECTRO", "Electronics", "expense", "Loja Electro"),
    ("HOTEL MAR", "Travel", "expense", "Hotel Mar"),
    ("BRINQUEDOS", "Children's clothes and toys", "expense", "Brinquedos & Cia"),
]


def cents(low: float, high: float) -> int:
    return -dice.randint(round(low * 100), round(high * 100))


def month_rows(year: int, month: int) -> list[tuple[date, str, int]]:
    rows = [
        (1, "SALARY NORTE SOFTWARE LDA", 2_650_00),
        (1, "SALARY CLINICA SOL", 1_980_00),
        (2, "TRF RENT APT 3B", -950_00),
        (3, "GYM FIT CLUB", -34_90),
        (5, "SEPADD LUZ AZUL ENERGIA", cents(55, 95)),
        (8, "SEPADD AGUAS DO RIO", cents(22, 34)),
        (10, "SEPADD FIBRA NET", -39_99),
        (12, "ESCOLA PEQUENOS", -185_00),
        (15, "STREAMFLIX.COM", -14_99 if month >= 11 else -12_99),  # the price went up
        (15, "TUNEBOX", -10_99),
        (20, "METRO CARD", -40_00),
    ]
    if month >= 9:
        rows.append((18, "CLOUDBOX STORAGE", -2_99))  # a new subscription
    if month % 2 == 1:
        rows.append((14, "GAS BOTIJA 13KG", -29_50))
    for day in (4, 11, 18, 23):
        rows.append((day, "MERCADO AZUL", cents(68, 135)))
        rows.append((day + 1, "PADARIA CENTRAL", cents(6, 14)))
    for day in (7, 21):
        rows.append((day, "FRUTARIA DO BAIRRO", cents(14, 32)))
        rows.append((day + 2, "COMBUSTIVEL ESTRADA", cents(55, 72)))
    for day in (9, 22):
        rows.append((day, "TASCA DO PORTO", cents(28, 62)))
    for day in (6, 13, 19):
        rows.append((day, "CAFE DA ESQUINA", cents(3, 9)))
    rows.append((dice.randint(3, 20), "FARMACIA SAUDE", cents(9, 40)))
    rows += {
        8: [(16, "HOTEL MAR ALGARVE", -420_00)],
        10: [(17, "LOJA ELECTRO", -349_00)],
        12: [(12, "BRINQUEDOS & CIA", -85_00), (19, "BONUS NORTE SOFTWARE", 1_200_00)],
    }.get(month, [])
    last = LAST_DAY[month]
    return sorted((date(year, month, min(day, last)), text_, amount) for day, text_, amount in rows)


def csv_text(rows: list[tuple[date, str, int]], opening: int) -> tuple[str, int]:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["Date", "Description", "Amount", "Balance"])
    balance = opening
    for day, description, amount in rows:
        balance += amount
        writer.writerow([f"{day:%d/%m/%Y}", description, money(amount), money(balance)])
    return out.getvalue(), balance


def money(value: int) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}{abs(value) // 100},{abs(value) % 100:02d}"


def ok(answer: object, status: int = 200) -> dict:
    assert answer.status_code == status, answer.text  # type: ignore[attr-defined]
    return answer.json() if answer.content else {}  # type: ignore[attr-defined]


def fill() -> None:
    api = TestClient(app)
    ok(api.post("/api/auth/login", json={"username": "family", "password": PASSWORD}))
    bank = next(a for a in ok(api.get("/api/accounts")) if a["type"] == "bank")
    ok(api.put(f"/api/accounts/{bank['id']}", json={"name": "Everyday account"}))
    ok(api.post("/api/utilities", json={"name": "Bottled gas", "unit": "kg"}), 201)

    category = {c["name"]: c["id"] for c in ok(api.get("/api/categories"))}
    for pattern, name, kind, merchant in RULES:
        body = {
            "pattern": pattern,
            "category_id": category[name],
            "kind": kind,
            "merchant": merchant,
            "priority": 10,
        }
        ok(api.post("/api/rules", json=body), 201)

    mapping = {
        "delimiter": ";", "date": 0, "description": [1], "amounts": "amount", "amount": 2,
        "balance": 3, "date_format": "%d/%m/%Y", "decimal": ",",
    }  # fmt: skip
    balance = OPENING
    electricity: list[tuple[int, int, int]] = []
    for year, month in MONTHS:
        rows = month_rows(year, month)
        electricity += [(month, -a, 0) for _, d, a in rows if "LUZ AZUL" in d]
        content, balance = csv_text(rows, balance)
        draft = ok(
            api.post(
                "/api/statements/csv",
                data={"account_id": str(bank["id"]), "mapping": json.dumps(mapping)},
                files={"file": (f"statement-{year}-{month:02d}.csv", content, "text/csv")},
            ),
            201,
        )
        ok(api.post(f"/api/statements/{draft['id']}/commit"))

    ok(api.patch("/api/accounts/cash", json={"opening_cents": 120_00}))
    for day, amount in ((f"2026-12-{d:02d}", a) for d, a in ((6, -18_40), (13, -24_10))):
        body = {
            "account": "cash",
            "date": day,
            "amount_cents": amount,
            "description": "Feira",
            "kind": "expense",
            "category_id": category["Butcher and market"],
        }
        ok(api.post("/api/transactions", json=body), 201)

    for month in ("2026-11", "2026-12"):
        ok(api.post(f"/api/envelopes/{month}/fill-from-history"))

    # Electricity bills for the payments above. The December one is not in yet.
    for month, total, _ in electricity[:-1]:
        used = 180_000 + dice.randint(0, 80_000) + (40_000 if month >= 11 else 0)
        end = {7: 31, 8: 31, 9: 30, 10: 31, 11: 30}[month - 1] if month > 7 else 30
        start = f"2026-{month - 1:02d}-01" if month > 7 else "2026-06-01"
        bill = {
            "utility": "electricity",
            "provider": "Luz Azul",
            "period_start": start,
            "period_end": f"{start[:8]}{end}",
            "consumption_milli": used,
            "unit": "kwh",
            "total_cents": total,
        }
        ok(api.post("/api/bills", data={"bills": json.dumps([bill])}), 201)
    gas = next(u for u in ok(api.get("/api/utilities")) if u["name"] == "Bottled gas")
    for start, end in (("2026-07-14", "2026-09-13"), ("2026-09-14", "2026-11-13")):
        bill = {
            "custom_utility_id": gas["id"],
            "provider": "Gás Botija",
            "period_start": start,
            "period_end": end,
            "consumption_milli": 13_000,
            "unit": "kg",
            "total_cents": 29_50,
        }
        ok(api.post("/api/bills", data={"bills": json.dumps([bill])}), 201)


with create_engine(BASE + "kinbudget", isolation_level="AUTOCOMMIT").connect() as connection:
    connection.execute(text("DROP DATABASE IF EXISTS kinbudget_demo WITH (FORCE)"))
    connection.execute(text("CREATE DATABASE kinbudget_demo"))
command.upgrade(Config("alembic.ini"), "head")
setup()
fill()
uvicorn.run("kinbudget_api.main:app", port=8023, log_level="warning")
