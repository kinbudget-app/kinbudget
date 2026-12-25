"""Builds statement PDFs with invented data, in the bank's layout."""

import io
from dataclasses import dataclass, field

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

Row = tuple[str, str, int]  # dd/mm/yyyy, description, cents


def money(cents: int) -> str:
    whole, part = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole:,}".replace(",", ".") + f",{part:02d}"


@dataclass
class FakeStatement:
    number: int = 7
    period: tuple[str, str] = ("01/03/2026", "31/03/2026")
    opening: int = 100_000
    rows: list[Row] = field(default_factory=list)
    holds: list[Row] = field(default_factory=list)
    per_page: int = 20
    holds_split_at: int | None = None  # continue the holds on a new page after this many
    page_order: list[int] | None = None
    wrong_balance_at: int | None = None

    @property
    def closing(self) -> int:
        return self.opening + sum(row[2] for row in self.rows)

    def pdf(self) -> bytes:
        chunks = [
            self.rows[i : i + self.per_page] for i in range(0, len(self.rows) or 1, self.per_page)
        ]
        split = self.holds_split_at
        total = len(chunks) + 1 + (split is not None)
        pages: list[list[tuple[int, str]]] = [
            [
                (40, "FINANCIAL STATEMENT"),
                (40, f"Period {self.period[0]} - {self.period[1]}"),
                (40, f"Statement number {self.number}"),
                (40, "Reference currency EUR"),
                (400, f"Pág. 1/{total}"),
            ]
        ]
        balance, index = self.opening, 0
        for n, chunk in enumerate(chunks):
            english = n % 2 == 0
            page = [
                (
                    40,
                    "List of account transactions"
                    if english
                    else "Extrato de movimentos de contas à ordem",
                ),
            ]
            if n == 0:
                page.append((40, f"Opening balance {money(self.opening)}"))
            for day, description, cents in chunk:
                balance += cents
                shown = balance + (1 if index == self.wrong_balance_at else 0)
                page.append((40, f"{day} {day} {description} {money(cents)} {money(shown)}"))
                index += 1
            if n == len(chunks) - 1:
                page.append((40, f"Closing balance {money(self.closing)}"))
                if self.holds:
                    page.append((40, "Captive movements"))
                    page += [
                        (40, f"{d} {d} {text} {money(c)}") for d, text, c in self.holds[:split]
                    ]
            page.append((400, f"Pág. {n + 2}/{total}"))
            pages.append(page)

        if split is not None:
            page = [(40, "List of account transactions")]
            page += [(40, f"{d} {d} {text} {money(c)}") for d, text, c in self.holds[split:]]
            pages.append([*page, (400, f"Pág. {total}/{total}")])

        buffer = io.BytesIO()
        canvas = Canvas(buffer, pagesize=A4)
        for i in self.page_order or range(len(pages)):
            y = 800
            canvas.setFont("Helvetica", 9)
            for x, text in pages[i]:
                # Tight gaps like the bank's, which naive readers join together.
                canvas.drawString(x, y, text, wordSpace=-0.4)
                y -= 16
            canvas.showPage()
        canvas.save()
        return buffer.getvalue()


def march(**changes: object) -> FakeStatement:
    rows: list[Row] = [
        ("02/03/2026", "SEPA de EMPRESA FICTICIA LDA", 200_000),
        ("02/03/2026", "MERCADO AZUL", -3_045),
        ("03/03/2026", "CLINICA EXEMPLO", -1_900),
        ("03/03/2026", "CLINICA EXEMPLO", -1_900),  # genuinely bought twice
        ("05/03/2026", "LEVANTAMENTO ATM CENTRO", -10_000),
        ("09/03/2026", "Com. mensal Plano TESTE 2026/03", -480),
        ("12/03/2026", "Trf p/ PESSOA INVENTADA", -120_000),
        ("20/03/2026", "MERCADO AZUL", -7_512),
        ("30/03/2026", "MERCADO AZUL DEVOLUCAO", 1_000),
    ]
    values: dict[str, object] = {"rows": rows, "holds": [("30/03/2026", "Cativo a Débito", 94_336)]}
    return FakeStatement(**(values | changes))  # type: ignore[arg-type]
