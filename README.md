# Job Hunt Copilot (local template)

A local-only job-hunt control desk with a Netherlands/senior-product-manager preset, not a universal search. It finds and tracks roles, builds evidence-grounded briefs and interview prep packs, and can assist with form prefill. It never submits an application, creates an account, or sends a recruiter message. Review the preset for your market before scanning.

## Quick start: first shortlist

Supported: macOS or Linux with Python 3.11 or 3.12. Check `python3 --version` first. If it says 3.9 or 3.10, install Python 3.11/3.12 and use that binary. With `uv`, you can instead run `uv venv --python 3.12 .venv` then `uv pip install --python .venv/bin/python -r requirements.txt`.

From the repository root:

    python3.11 -m venv .venv                    # or python3.12
    .venv/bin/python -m pip install -r requirements.txt
    cp profile.example.yaml profile.yaml
    cp evidence.example.yaml evidence.yaml

In the private `profile.yaml`:

1. Replace `candidate.name` and `candidate.based_in`; state your actual `candidate.work_authorisation`. Replace the placeholder email before creating documents.
2. Review the preset search. It targets senior product roles in the Netherlands or remote from Europe. Edit `search.queries`, `search.titles_include`, and `geography.include_hints` / `exclude_hints` for your market. Queries fetch; titles and geography filter. For another country, a query can use `{term: "senior product manager", location: "Germany", remote: true, indeed_country: germany}`. Remote does not imply eligible to work from your country.
3. Set `search.target_confirmed: true` only after reviewing the search. Untouched presets cannot scan. Existing custom profiles without this field continue working.

    .venv/bin/python jh.py init             # fix any setup issues until it exits 0
    .venv/bin/python jh.py scan             # manual scan of Indeed and product boards
    .venv/bin/python jh.py status           # digest with URLs and eligibility notes
    .venv/bin/python jh.py dashboard --open # local interactive board; Ctrl-C stops it

The dashboard binds only to `127.0.0.1`. `jh.py dashboard --static` writes a read-only `dashboard.html`; Scan and Prep meeting are disabled in that file view. Incomplete configuration gets a setup checklist. The copied `evidence.yaml` contains only TODO prompts; you can scan without it, but need at least one truthful claim and proof before creating a brief, prep pack, CV, or letter. None of the examples describe you.

## Daily use

    .venv/bin/python jh.py scan
    .venv/bin/python jh.py status
    .venv/bin/python jh.py brief "company|normalised role"
    .venv/bin/python jh.py prep "company|normalised role"
    .venv/bin/python jh.py log-application "company|normalised role" --channel "ATS name"

Scan contacts the configured job sources only when invoked. Source errors with some results are reported as partial; zero rows with source errors exit nonzero. A role marked remote is not automatically eligible: the dashboard labels unclear eligibility, and those jobs are not auto-shortlisted. Confirm eligibility on the employer posting. `log-application` alone changes a role to `applied`: a document or prep pack is not a sent application. Scan errors are logged locally at `output/dashboard_scan.log` when started from the dashboard.

## LinkedIn guest-search safety budget

The template supports budgeted, logged-out LinkedIn discovery. It never uses an
account session, browser cookies, proxy pools, TLS/user-agent rotation, or the
LinkedIn MCP for collection.

The default policy in `profile.example.yaml` is enforced in code: 6 requests per
rolling 24 hours, 30 per rolling 7 days, 08:00-22:00 local time, 30-90 second
jittered gaps, four one-page queries, and stop-on-first-429. The dashboard shows
remaining budget and the next slot that renews.

LinkedIn discovers card-level data only. The intended next layer is employer ATS
enrichment, which supplies description, apply URL and liveness without consuming
LinkedIn budget. See `docs/linkedin-integration-design-v3.md`.

## Prep meeting and optional research

With at least one real claim and proof in `evidence.yaml`, Prep meeting creates `interview-prep/<job-id-stem>.html`. With research disabled it uses the posting plus your verified evidence and says why external research was skipped. It does not produce a candidate-specific pack from the untouched TODO examples. Its optional research sidecar uses the same stem: `<job-id-stem>.research.json`.

Research is disabled by default. To deliberately enable it, set `research.enabled: true` in private `profile.yaml` and export the named environment variable, for example:

    export JOBHUNT_API_KEY='your key stays in the environment'
    .venv/bin/python jh.py prep --research "company|normalised role"

When enabled, the configured provider (OpenAI, Anthropic, or an OpenAI-compatible endpoint) receives the job posting/company data and the candidate summary plus strong evidence claims used to tailor interview angles. It may perform web search if `research.web_search` is true. The key is not written to config, cache, dashboard, or logs. Research JSON sidecars persist locally under `interview-prep/`; delete them to remove cached output. Provider facts are leads to verify, not facts to repeat uncritically.

## Documents and prefill

Document builders use the private `profile.yaml` name/contact details and only claims you can trace to `evidence.yaml`. The repository keeps the generic builder source, while rendered documents under `cv-variants/` are ignored by Git.

For an original CV design, start with the private source-design workflow in [`cv-variants/README.md`](cv-variants/README.md). It locally inspects a private original PDF, supports a human or agent recreating an editable ignored master, creates evidence-validated variants, and QA-checks exported PDFs. It does not claim to reconstruct arbitrary PDFs automatically. The generic builder below is a fallback template.

1. Copy the generic builder for a specific application. The copy is ignored by Git; do not put personal history in tracked `cv-variants/build.py` or `app_shell.py`:

       cp cv-variants/build_example.py cv-variants/build_acme.py
       git check-ignore -v cv-variants/build_acme.py cv-variants/assets/profile-photo.png

2. Edit only `cv-variants/build_acme.py`: replace every TODO for identity, role blocks, education, skills, match pairs and letter paragraphs. Give every match pair a usable ID from `evidence.yaml`. The template refuses to write a CV or letter until its placeholders are gone and the candidate profile has a real email. The tracked `build.py`, `app_shell.py` and `letter_shell.py` are renderers, not personal CV sources.

3. Run the private builder from the repository root:

       .venv/bin/python cv-variants/build_acme.py

   With `candidate.name: Ada Example` and `COMPANY = "ExampleCo"`, it writes ignored files under `cv-variants/` named `CV Ada Example, ExampleCo.html`, `Cover letter Ada Example, ExampleCo.html`, and `Cover letter Ada Example, ExampleCo.md`. This is an illustration of naming, not candidate data to copy.

4. Inspect the HTML, then export each HTML file to a PDF with a dedicated headless Chrome for Testing instance (replace `CHROME` with your installed Chrome for Testing binary):

       CHROME='/path/to/chrome-for-testing/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
       "$CHROME" --headless=new --disable-gpu --no-first-run --no-default-browser-check --user-data-dir="$TMPDIR/jh-cv-pdf" --no-pdf-header-footer --print-to-pdf="$PWD/cv-variants/CV Ada Example, ExampleCo.pdf" "file://$PWD/cv-variants/CV Ada Example, ExampleCo.html"
       "$CHROME" --headless=new --disable-gpu --no-first-run --no-default-browser-check --user-data-dir="$TMPDIR/jh-letter-pdf" --no-pdf-header-footer --print-to-pdf="$PWD/cv-variants/Cover letter Ada Example, ExampleCo.pdf" "file://$PWD/cv-variants/Cover letter Ada Example, ExampleCo.html"

   The PDF paths above are the exact files prefill matches. Review layout and every claim before using either document.

For prefill, first create matching CV and cover-letter PDFs as above, then set up the private per-application files:

    cp prefill/answers.example.py prefill/answers.py
    cp prefill/targets.example.yaml prefill/targets.yaml

Edit `prefill/answers.py` only with evidence-backed drafts, and edit `prefill/targets.yaml`. For each target, `key` selects a subset on the command line; `label` must match the actual document filenames. With the example names above, `key: acme` and `label: ExampleCo` match `CV Ada Example, ExampleCo.pdf` and `Cover letter Ada Example, ExampleCo.pdf`. Substitute your real name and company everywhere. The helper requires Node.js/`npx` and Chrome for Testing (not personal Chrome); install it, then run only the selected target(s):

    npx @puppeteer/browsers install chrome@stable --path ~/.hermes/browsers/cft
    .venv/bin/python prefill/prefill.py acme

The runner uses a dedicated Chrome-for-Testing profile, never a personal Chrome profile, and writes its local audit report to `prefill/prefill_report.json`. It fails closed when `guardrails.auto_submit` or `guardrails.create_accounts` is true; it never submits or creates an account and leaves salary, demographics, consent, and declared review fields blank. Inspect the open form and `prefill/prefill_report.json`, answer remaining questions, and submit personally only after a human review.

## Agent skills

`skills/` holds four agent skills that teach a coding agent (Claude Code, Hermes Agent, or any agent that reads `SKILL.md` files) how to drive this repo. Each is a folder with a `SKILL.md` (YAML frontmatter with `name` and `description`, then instructions). The agent loads one when your request matches its description.

| Skill | What it does |
|---|---|
| `job-hunt-copilot` | Runs the pipeline: init, scan, status, brief, prep, log an application, dashboard, config changes. Start here. |
| `tech-job-hunt-eu` | Job source registry and collector debugging: zero-row sources, broken boards, adding a board. |
| `job-posting-liveness-verification` | Re-checks stored roles against the employer ATS, drops closed ones with evidence, swaps in direct apply links. |
| `resume-html-tailoring` | Recreates your CV PDF as an editable HTML master, tailors a variant per role from `evidence.yaml`, exports and QA-checks PDFs. |

All four obey the guardrails in `profile.yaml`: no auto-submit, no account creation, no claim without an `evidence.yaml` entry.

### Install

The skills use paths relative to the repo root, so the agent must run with this repo as its working directory (or you tell it where the repo is).

Claude Code, project-level (only active inside this repo):

    mkdir -p .claude/skills
    for s in skills/*/; do ln -s "../../$s" ".claude/skills/$(basename "$s")"; done

Claude Code, user-level (available everywhere):

    mkdir -p ~/.claude/skills
    for s in skills/*/; do ln -s "$PWD/$s" ~/.claude/skills/; done

Hermes Agent:

    mkdir -p ~/.hermes/skills/job-hunt
    for s in skills/*/; do ln -s "$PWD/$s" ~/.hermes/skills/job-hunt/; done

Symlinks keep the skills current with `git pull`. Copy the folders instead (`cp -R skills/* <target>/`) if you want a frozen version. Other agents: point them at `skills/<name>/SKILL.md` as instructions. Start a new agent session after installing so the skills are discovered.

### First run with an agent

1. Complete Quick start above through `jh.py init`: choose your identity, geography and search; the copied evidence file can remain TODO for discovery.
2. Open the agent in this repo and ask: "run the job hunt". It scans and reports source health, new roles and shortlisted roles.
3. Before asking for a brief, prep pack, CV or letter, add at least one defensible claim and proof to `evidence.yaml`. Then ask the agent to check that the employer's posting is still live and to prepare the documents. Review every claim and submit personally. Only then ask it to log the application.

## Local test and privacy checks

Optional test tooling: `.venv/bin/python -m pip install -r requirements-dev.txt` (or `uv pip install --python .venv/bin/python -r requirements-dev.txt`). For the browser smoke test, run `.venv/bin/python -m playwright install chromium`; this downloads a dedicated browser, not your personal Chrome profile. Then:

    .venv/bin/python -m pip check        # if using uv: uv pip check --python .venv/bin/python
    .venv/bin/python -m pytest tests -q
    .venv/bin/python test_budget.py
    .venv/bin/python test_ratelimit.py
    .venv/bin/python test_scan_budget.py

Before staging changes, inspect `git status --short` and verify `git check-ignore -v profile.yaml evidence.yaml cv-variants/build_acme.py cv-variants/assets/profile-photo.png cv-variants/source/original.pdf`. Private config, Python builders, photos, originals, rendered files and the SQLite database stay out of Git. The checked-in example skills are instructions, not personal data.

## Troubleshooting and privacy

- Missing config: copy the example files as above; private files are gitignored.
- Python 3.9 or 3.10: create `.venv` with Python 3.11/3.12 as shown above. The scraper package is `python-jobspy`, not the unrelated `jobspy` package.
- `jh.py init` exits 1: edit the named fields in private `profile.yaml`. It may list TODO evidence even when scanning is ready; briefs and documents remain blocked until you fill at least one claim and proof.
- Browser smoke test fails with "Executable doesn't exist": run `.venv/bin/python -m playwright install chromium` once.
- No provider key or disabled research: expected. The prep pack still uses the posting and your evidence, but cannot add company research.
- Port conflict: `jh.py dashboard --port 8766`.
- Static dashboard buttons: run `jh.py dashboard`, not `--static`.

Private configuration, evidence, SQLite state, copied builders, portraits, generated documents, scan output, browser profiles, and keys are ignored by Git. External effects are limited to manually invoked job scans, deliberately enabled research and prefill navigation to your configured targets. The program does not deploy, create accounts, or submit applications. This public repository has no repository-wide license file yet; ask the owner before assuming reuse or redistribution rights.
