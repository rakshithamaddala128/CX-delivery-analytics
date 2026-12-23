# Production readiness – cx-delivery-analytics

This is an offline analytics project (no web app, no users, no auth), so most web
guardrails don't apply. The ones that do:

| Guardrail | Status |
|---|---|
| `.gitignore` covers data/, .env*, keys, venv before first commit | Done |
| `.env.example` with placeholder values; real password only in `.env` | Done |
| DB password read from env, never printed; missing vars fail fast by name | Done (`src/db.py`, tested) |
| App connects as least-privilege user `olist_app` (NOSUPERUSER, NOCREATEDB, NOCREATEROLE), random 43-char password created by `scripts/setup_local_db.py`, stored only in git-ignored `.env` | Done |
| Parameterized / fixed SQL only (no user input in SQL; identifiers quoted; setup script passes the password as a parameter) | Done (all phases) |
| Pipeline rebuilds tables from raw CSVs (drops own tables each run) | Accepted: raw CSVs are the source of truth; only the `olist` DB is touched |
| Load runs in one transaction (all-or-nothing) | Done |
| Dependencies pinned (`requirements.txt`, `requirements-dev.txt`) | Done |
| Linter (ruff) | Done – clean |
| Dependency audit (pip-audit, runtime + dev incl. ipykernel/nbconvert), runs in CI on every push | Done – one accepted finding, see below (2026-12-22) |
| Secret scanner (gitleaks 8.30.1 pre-commit hook, `scripts/pre-commit-gitleaks.sh`; fails closed if gitleaks is missing) | Done |
| Tests: env validation, load-file parsing | Done (4 tests) |
| Tests for on-time flag, delivery days, estimate error, days late, days-late bins (run real SQL functions, rolled back) | Done (20 tests) |
| Tests for Mann-Whitney effect size (vs brute-force definition) | Done (7 tests) |
| Tests for haversine, delay split (incl. exact decomposition on real data), Pareto helper | Done (12 tests) |
| Tests for what-if arithmetic and route-based estimates | Done (7 tests) |
| Power BI export: star-schema check (unique keys, no orphan facts) runs on every export; unit-tested | Done (2 tests) |
| CI (GitHub Actions, `.github/workflows/ci.yml`): ruff, pytest (21 run, 31 DB tests skip), pip-audit, gitleaks full-history scan (binary checksum-verified); actions pinned to commit SHAs; read-only token | Done |
| GitHub repo settings: Dependabot alerts, branch protection on `main` | Pending – owner must enable in repo Settings |
| Power BI Project (`powerbi/`): generated as code; Microsoft `powerbi-report-authoring` CLI `validate` 0 errors/0 warnings; official JSON schemas pass; every visual field checked against the model; 6 tests. Data path is a placeholder parameter (no local path in git); Desktop's data cache (`.pbi/`) and `*.pbix` git-ignored | Done – opened in Power BI Desktop 2.161 (Dec 2026): loads without errors; all measures queried with DAX and match the check values; 3 pages screenshot-reviewed |
| Dataset licence respected (CC BY-NC-SA 4.0: non-commercial, attribute, raw data not committed) | Done (data/ ignored); attribution in README |

## Not applicable / accepted for this project

- **Notebook outputs are committed** so charts render on GitHub. They contain only aggregated
  results (no raw data, no credentials); checked before commit.
- **Accepted risk: CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9 in pillow 13.0.0** (pulled in by matplotlib).
  A crafted TIFF run through `ImageMath` divide/modulo can crash the process. No fixed release exists
  yet (2026-12-22). This project never opens outside images and never uses `ImageMath`; matplotlib
  only writes PNGs we draw. CI ignores this one ID only. **Action:** when a patched pillow ships, pin
  it in `requirements.txt` and remove the `--ignore-vuln` from `.github/workflows/ci.yml`.
