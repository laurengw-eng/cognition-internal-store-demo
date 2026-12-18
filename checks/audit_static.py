"""Static audit of the demo: run with the backend's Python, from the repo root.

Checks, without a browser:
1. Every /api path the front end calls exists in the API's OpenAPI schema.
2. Every page the menus link to exists in web/.
3. Every page in web/ loads (HTTP 200) through the app.
4. Phrases the documents keep out of phase one are not in the front end (see FINDINGS in checks/README.md).

Exit status 1 when a check fails. Findings the documents leave open print as NOTE and do not fail.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

WEB = ROOT / "web"
PHASE_TWO_PHRASES = {
    "team budget": "phase two (owner, 18 Dec): no team budget in the shop UI",
    "payment": "phase two: no payments",
    "confirm and send": "phase two: People team confirm-and-send step",
}
NOTES = {
    "Suggested substitute": "NOTE: substitute suggestions shown on out-of-stock sizes; owner's 18 Dec brief said phase two, DECISIONS says 'rule is to confirm'",
    "budget ledger": "NOTE: spend is read from the budget ledger; DECISIONS section 11 covers it, the phase-two brief said no team budget",
}


def main() -> int:
    failures: list[str] = []
    notes: list[str] = []
    app = create_app("sqlite://", Settings(database_url="sqlite://", warehouse_webhook_secret="t", onboarding_webhook_secret="o"))
    client = TestClient(app)
    spec = client.get("/openapi.json").json()
    routes = set()
    for path in spec["paths"]:
        routes.add(re.sub(r"\{[^}]+\}", "{}", path))

    js = (WEB / "app.js").read_text(encoding="utf-8")
    called = set(re.findall(r'api\("(/[^"?]*)', js))
    for path in sorted(called):
        if path.startswith("/"):
            full = "/api" + path
            shape = re.sub(r"\{[^}]+\}", "{}", full)
            # Concatenated paths such as "/cart/" + id are shown as a prefix; accept a prefix match.
            if not any(r == shape or (path.endswith("/") and r.startswith(full.rstrip("/"))) or r.startswith(full) for r in routes):
                failures.append(f"app.js calls {full}, which is not in the API")

    menu_pages = re.findall(r'href: "([a-z-]+\.html)"', js)
    for page in sorted(set(menu_pages)):
        if not (WEB / page).exists():
            failures.append(f"menu links to {page}, which is missing in web/")

    for page in sorted(p.name for p in WEB.glob("*.html")):
        status = client.get(f"/{page}").status_code
        if status != 200:
            failures.append(f"{page} returns {status}")

    text_sources = {p.name: p.read_text(encoding="utf-8") for p in list(WEB.glob("*.html")) + [WEB / "app.js"]}
    for name, text in text_sources.items():
        for phrase, why in PHASE_TWO_PHRASES.items():
            if phrase in text.lower():
                failures.append(f"{name} contains '{phrase}' ({why})")
        for phrase, note in NOTES.items():
            if phrase.lower() in text.lower():
                notes.append(f"{name}: {note}")

    for line in notes:
        print("NOTE", line)
    for line in failures:
        print("FAIL", line)
    print(f"{len(failures)} failure(s), {len(notes)} note(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
