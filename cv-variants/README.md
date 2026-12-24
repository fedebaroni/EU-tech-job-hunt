# Private source-design CV workflow

The tracked generic builder (`build.py` and `build_example.py`) is a fallback template. It does not recreate an original PDF design. This workflow keeps sensitive originals and generated documents private while helping you recreate your own design as editable HTML.

## Local-only macOS path

1. Create a fresh environment from the repository root with Python 3.11 or 3.12 (not the macOS system Python 3.9):

       python3.11 -m venv .venv
       .venv/bin/python -m pip install -r requirements.txt

   Alternatively: `uv venv --python 3.12 .venv` and `uv pip install --python .venv/bin/python -r requirements.txt`. See the root README for the first-run profile setup.

2. Create private folders and put your original CV PDF and optional truthful metadata there. These paths are Git ignored:

       mkdir -p cv-variants/source/roles cv-variants/variants cv-variants/qa
       # Copy your original only to cv-variants/source/original.pdf

   An original CV can contain sensitive personal data. Before adding anything, run `git check-ignore -v cv-variants/source/original.pdf cv-variants/master_cv.html cv-variants/build_acme.py cv-variants/assets/profile-photo.png` and inspect `git status --short`. All private content belongs in ignored paths, including any copied builder; never replace the tracked `build.py` or `app_shell.py` renderer with your history.

3. Inspect the PDF locally (no OCR, network, browser, or external service):

       .venv/bin/python cv-variants/pdf_intake.py inspect --input cv-variants/source/original.pdf --output-dir cv-variants/source/intake

   Inspect `design-brief.json`, page PNGs, and extracted assets. If the text layer is missing/scanned, manually transcribe it or choose OCR separately; intake does not claim a reconstruction.

4. Create the ignored, editable master and deliberately recreate the source design using the brief:

       cp cv-variants/master_cv.template.html cv-variants/master_cv.html

   Follow `MASTER_CONTRACT.md`. A human or agent may recreate design after inspection, but no tooling guarantees arbitrary-PDF visual fidelity.

5. Copy `evidence.example.yaml` to ignored root `evidence.yaml` and add only evidence-backed entries. Copy `role-spec.example.yaml` into ignored `cv-variants/source/roles/` and use its documented stable-selector, content, evidence-ID, and marker schema. Do not put a real employer or job description in the tracked example.

6. Generate a distinct HTML variant:

       .venv/bin/python cv-variants/tailor_master.py --master cv-variants/master_cv.html --role-spec cv-variants/source/roles/role.yaml --evidence evidence.yaml --output cv-variants/variants/role.html

   Export the HTML manually with a dedicated Chrome for Testing binary and profile, never personal Chrome. For example, set `CHROME` to your Chrome for Testing binary and run:

       "$CHROME" --headless=new --disable-gpu --no-first-run --no-default-browser-check --user-data-dir="$TMPDIR/jh-cv-cft" --no-pdf-header-footer --print-to-pdf="$PWD/cv-variants/variants/role.pdf" "file://$PWD/cv-variants/variants/role.html"

7. QA the resulting PDF offline and manually compare its renders with the source. Review every claim before use:

       .venv/bin/python cv-variants/pdf_qa.py --pdf cv-variants/variants/role.pdf --output-dir cv-variants/qa/role --expected-size a4 --require-marker "Match summary"

The QA report detects stated expectations, marker presence, em/en dashes, and geometry risk warnings; it cannot prove visual correctness. `agent-prompts/recreate-master-cv.md` is a reusable prompt for a local agent.
