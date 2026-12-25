"""Checks statement PDFs and prints only counts and pass/fail, never their contents.

cd apps/api && uv run python ../../tools/check_statement.py ../../private/*.pdf
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/src"))

from kinbudget_api.importers.atlantico import AtlanticoImporter  # noqa: E402
from kinbudget_api.importers.base import StatementError, reconcile  # noqa: E402


def main(paths: list[str]) -> int:
    failed = 0
    for index, path in enumerate(paths, start=1):
        try:
            parsed = AtlanticoImporter().parse(Path(path).read_bytes())
        except StatementError as error:
            print(f"file {index}: FAIL - {error}")
            failed += 1
            continue
        problems = reconcile(parsed)
        print(
            f"file {index}: {'FAIL' if problems else 'PASS'} - "
            f"{len(parsed.lines)} transactions, {len(parsed.holds)} holds"
        )
        for problem in problems:
            print(f"  {problem}")
        failed += bool(problems)
    return 1 if failed or not paths else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
