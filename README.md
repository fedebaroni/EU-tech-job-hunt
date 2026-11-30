# Job Hunt Copilot (local template)

A local-only job-hunt control desk. It finds and tracks roles, builds evidence-grounded briefs and interview prep packs, and can assist with form prefill. It never submits an application, creates an account, or sends a recruiter message.

## Quick start

Prerequisite: Python 3.11+.

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    cp profile.example.yaml profile.yaml
    cp evidence.example.yaml evidence.yaml
    # Edit both private files with your details and only claims you can evidence.
    .venv/bin/python jh.py init
    .venv/bin/python jh.py dashboard --open

The dashboard binds only to `127.0.0.1`. Keep that command running; Ctrl-C stops it. `jh.py dashboard --static` writes a read-only `dashboard.html`; Scan and Prep meeting are deliberately disabled in that file view.

## Daily use

    .venv/bin/python jh.py scan
    .venv/bin/python jh.py status
    .venv/bin/python jh.py prep "company|normalised role"
    .venv/bin/python jh.py log-application "company|normalised role" --channel "ATS name"

Scan contacts the configured job sources only when you invoke it. `log-application` is the only action that changes a role to `applied`: making a CV, brief, or prep pack does not mean it was sent. The dashboard's scan error detail is local at `output/dashboard_scan.log`.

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

Prep meeting always creates `interview-prep/<job-id-stem>.html`. With the default configuration it is a posting-only pack and says why research was skipped. Its optional sidecar uses the exact same stem: `<job-id-stem>.research.json`.

Research is disabled by default. To deliberately enable it, set `research.enabled: true` in private `profile.yaml` and export the named environment variable, for example:

    export JOBHUNT_API_KEY='your key stays in the environment'
    .venv/bin/python jh.py prep --research "company|normalised role"

When enabled, the configured provider (OpenAI, Anthropic, or an OpenAI-compatible endpoint) receives the job posting/company data and the candidate summary plus strong evidence claims used to tailor interview angles. It may perform web search if `research.web_search` is true. The key is not written to config, cache, dashboard, or logs. Research JSON sidecars persist locally under `interview-prep/`; delete them to remove cached output. Provider facts are leads to verify, not facts to repeat uncritically.

## Documents and prefill

Document builders use the private `profile.yaml` name/contact details and only claims you can trace to `evidence.yaml`. The repository keeps the generic builder source, while rendered documents under `cv-variants/` are ignored by Git.

For an original CV design, start with the private source-design workflow in [`cv-variants/README.md`](cv-variants/README.md). It locally inspects a private original PDF, supports a human or agent recreating an editable ignored master, creates evidence-validated variants, and QA-checks exported PDFs. It does not claim to reconstruct arbitrary PDFs automatically. The generic builder below is a fallback template.

1. Copy the editable example for an application; use a descriptive, non-numeric filename:

       cp cv-variants/build_example.py cv-variants/build_acme.py

2. Edit `cv-variants/build_acme.py`: set `COMPANY` and `ROLE`, then replace `PAIRS`, the selected role blocks, and letter paragraphs with claims supported by `evidence.yaml`. The shared source/layout files are `cv-variants/build.py`, `cv-variants/app_shell.py`, and `cv-variants/letter_shell.py`; normally edit only your copied `build_acme.py`.

3. Run the copied builder from the repository root:

       .venv/bin/python cv-variants/build_acme.py

   With `candidate.name: Your Name` and `COMPANY = "Acme"`, it writes these files in `cv-variants/`:

       cv-variants/CV Your Name, Acme.html
       cv-variants/Cover letter Your Name, Acme.html
       cv-variants/Cover letter Your Name, Acme.md

4. Inspect the HTML, then export each HTML file to a PDF with a dedicated headless Chrome for Testing instance (replace `CHROME` with your installed Chrome for Testing binary):

       CHROME='/path/to/chrome-for-testing/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
       "$CHROME" --headless=new --disable-gpu --no-first-run --no-default-browser-check --user-data-dir="$TMPDIR/jh-cv-pdf" --no-pdf-header-footer --print-to-pdf="$PWD/cv-variants/CV Your Name, Acme.pdf" "file://$PWD/cv-variants/CV Your Name, Acme.html"
       "$CHROME" --headless=new --disable-gpu --no-first-run --no-default-browser-check --user-data-dir="$TMPDIR/jh-letter-pdf" --no-pdf-header-footer --print-to-pdf="$PWD/cv-variants/Cover letter Your Name, Acme.pdf" "file://$PWD/cv-variants/Cover letter Your Name, Acme.html"

   The PDF paths above are the exact files prefill matches. Review layout and every claim before using either document.

For prefill, first create matching CV and cover-letter PDFs as above, then set up the private per-application files:

    cp prefill/answers.example.py prefill/answers.py
    cp prefill/targets.example.yaml prefill/targets.yaml

Edit `prefill/answers.py` only with evidence-backed drafts, and edit `prefill/targets.yaml`. For each target, `key` selects a subset on the command line and `label` must exactly match the document filenames, for example `label: Acme` matches `CV Your Name, Acme.pdf` and `Cover letter Your Name, Acme.pdf`. The helper requires Chrome for Testing (not personal Chrome); install it, then run only the selected target(s):

    npx @puppeteer/browsers install chrome@stable --path ~/.hermes/browsers/cft
    .venv/bin/python prefill/prefill.py acme

The runner uses a dedicated Chrome-for-Testing profile, never a personal Chrome profile, and writes its local audit report to `prefill/prefill_report.json`. It fails closed when `guardrails.auto_submit` or `guardrails.create_accounts` is true; it never submits or creates an account and leaves salary, demographics, consent, and declared review fields blank. Inspect the open form and `prefill/prefill_report.json`, answer remaining questions, and submit personally only after a human review.

## Troubleshooting and privacy

- Missing config: copy the example files as above; private files are gitignored.
- Missing packages: activate the venv and rerun the install command.
- No provider key or disabled research: this is expected; use the posting-only pack or deliberately configure research.
- Port conflict: `jh.py dashboard --port 8766`.
- Static dashboard buttons: run `jh.py dashboard`, not `--static`.

Private configuration, evidence, SQLite state, generated documents, scan output, browser profiles, and key files are ignored by Git. External effects are limited to explicitly invoked job scans, optional deliberately enabled research, and prefill navigation to the targets you configure. No remote repository, deployment, account creation, or application submission is performed.
