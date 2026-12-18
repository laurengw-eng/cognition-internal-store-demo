# Persona checks

Automated checks for the demo, from three users' points of view: an employee (role `member`), a manager (`manager`), and the People team (`people_team`). Each check reads the rules in [DECISIONS.md](../DECISIONS.md) section 8 and the endpoint table in [README.md](../README.md).

| Check | What it does | How to run |
|---|---|---|
| Role matrix | Calls every API endpoint as each persona and fails if the role check disagrees with the documents | `pytest tests/test_personas.py` |
| Field checks | Looks for cost, names and emails that a persona should not see | `pytest tests/test_personas.py` |
| Static audit | Every `/api` call in `web/app.js` exists in the API; every menu link resolves; every page loads; phase-two phrases are absent | `python checks/audit_static.py` |

The full suite runs with `pytest` from the repo root, as before.

## What the checks do not cover

- They do not drive a browser. The front-end walk-through was done by reading `web/app.js`, not by clicking every page as each persona.
- They cannot judge design or copy. Placeholder text is listed in the findings, not caught by a check.
- The hosted demo on Vercel is not checked. It runs a different build (see FINDINGS).

Findings and their status are in [FINDINGS.md](FINDINGS.md).
