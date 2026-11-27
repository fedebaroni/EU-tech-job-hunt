#!/usr/bin/env python3
"""Pre-fill configured job applications in a dedicated browser, then stop.

HARD RULES (profile.yaml guardrails plus the user's instruction):
  - NEVER submit. Nothing matching submit / send / apply is clicked once a form
    is open, and Enter is never pressed inside a form. The user reviews and sends.
  - NEVER create an account or log in.
  - Leaves the browser open so the filled state survives for review.
  - Fills facts from evidence.yaml plus the drafted answers in answers.py.
  - Never auto-answers demographic questions, consent checkboxes, salary,
    notice period, or anything listed in answers.LEAVE_BLANK.

Usage:
    python3 prefill.py                      # configured targets, browser stays open
    python3 prefill.py acme                 # named target subset
    PF_EXIT=1 python3 prefill.py acme       # fill, report, close (for testing)
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

HOME = Path.home()
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core  # noqa: E402

from answers import ANSWERS, CHOICES, LEAVE_BLANK  # noqa: E402

CV_DIR = ROOT / "cv-variants"
OUT = Path(__file__).resolve().parent
TARGETS_PATH = OUT / "targets.yaml"


def find_chrome_for_testing() -> Path | None:
    """Newest installed Chrome for Testing, so no version is hardcoded.

    Install one with:
        npx @puppeteer/browsers install chrome@stable --path ~/.hermes/browsers/cft
    """
    override = os.environ.get("PF_CHROME")
    if override:
        return Path(override)
    base = HOME / ".hermes/browsers/cft"
    if not base.exists():
        return None
    found = sorted(base.glob("*/chrome-*/Google Chrome for Testing.app/Contents/"
                             "MacOS/Google Chrome for Testing"))
    found += sorted(base.glob("*/chrome-*/chrome"))          # linux layout
    return found[-1] if found else None


CFT = find_chrome_for_testing()
# One profile per concurrent run: a Chromium profile can only be opened by one
# instance, so a second pre-fill while an earlier reviewed browser is still open
# needs PF_PROFILE=<suffix> to avoid locking out (or killing) that session.
# NEVER point this at a personal Chrome profile.
USER_DATA = HOME / (".hermes/browsers/cft-profile-jobhunt" + (
    "-" + os.environ["PF_PROFILE"] if os.environ.get("PF_PROFILE") else ""))


def _identity() -> dict:
    """Form identity, derived from profile.yaml. Nothing personal is hardcoded."""
    c = core.candidate()
    parts = c["name"].split()
    city = (c["based_in"].split(",")[0] or "").strip()
    return {
        "first_name": parts[0] if parts else "",
        "last_name": " ".join(parts[1:]) if len(parts) > 1 else "",
        "full_name": c["name"],
        "email": c["email"],
        "phone": c["phone"],
        "city": city,
        "country": c["based_in"].split(",")[-1].strip(),
        "location": c["based_in"],
        "linkedin": c["linkedin"],
    }


PROFILE = _identity()


def load_targets() -> list[tuple[str, str, str]]:
    """The postings to pre-fill, from prefill/targets.yaml.

    These are per-application state rather than engine behaviour, so they are
    gitignored. Shape:

        - key: acme            # what you type on the command line
          label: Acme          # matches "CV <Name>, Acme.pdf"
          url: https://job-boards.greenhouse.io/acme/jobs/123
    """
    if not TARGETS_PATH.exists():
        return []
    raw = yaml.safe_load(TARGETS_PATH.read_text(encoding="utf-8")) or []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        key, label, url = item.get("key"), item.get("label"), item.get("url")
        if key and label and url:
            out.append((str(key), str(label), str(url)))
    return out


JOBS = load_targets()

# Identity rules are safe even when the label is phrased as a question.
SAFE_RULES = [
    (r"\b(first|given)\s*name\b|^voornaam", "first_name"),
    (r"\b(last|family|sur)\s*name\b|^achternaam", "last_name"),
    (r"\b(full|your)\s*name\b|^name$|^naam", "full_name"),
    (r"e-?mail", "email"),
    (r"phone|mobile|telephone|telefoon", "phone"),
    (r"linked\s*-?in", "linkedin"),
]
# Place rules: only when the label is NOT a question, so a city never lands in
# "Do you have the right to work ...?" or "Which pronoun is right for you?".
PLACE_RULES = [
    (r"^\s*(city|town)\b|woonplaats|location \(city\)", "city"),
    (r"^\s*country\b|country of residence|^\s*land\b", "country"),
    (r"^\s*location\b|current residence|^\s*address|^\s*adres", "location"),
]

JS_CONTROLS = """
() => {
  const vis = el => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    if (el.type === 'file') return true;
    // Many ATSs (Teamtailor) collapse the real radio/checkbox to zero size and show a
    // styled label instead, so size is not a usable visibility test for them.
    if (el.type === 'radio' || el.type === 'checkbox') return true;
    const r = el.getBoundingClientRect();
    return r.width > 0 || r.height > 0;
  };
  const labelOf = el => {
    let t = '';
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = l.innerText; }
    if (!t) { const l = el.closest('label'); if (l) t = l.innerText; }
    if (!t) t = el.getAttribute('aria-label') || '';
    if (!t && el.getAttribute('aria-labelledby')) {
      const r = document.getElementById(el.getAttribute('aria-labelledby')); if (r) t = r.innerText;
    }
    if (!t) {
      let p = el.parentElement, h = 0;
      while (p && h < 4 && !t) {
        const c = p.querySelector('label, legend, .ashby-application-form-question-title, .application-label');
        if (c) t = c.innerText;
        p = p.parentElement; h++;
      }
    }
    if (!t) {
      // Looser pass for ATSs that render the question as plain markup (Breezy).
      let p = el.parentElement, h = 0;
      while (p && h < 5 && !t) {
        const c = p.querySelector('.question, .form-label, h3, h4, p');
        if (c && (c.innerText || '').trim().length > 12) t = c.innerText;
        p = p.parentElement; h++;
      }
    }
    if (!t) t = el.getAttribute('placeholder') || el.getAttribute('name') || '';
    return t.replace(/\\s+/g, ' ').trim().slice(0, 200);
  };
  const out = [];
  let i = 0;
  document.querySelectorAll('input, textarea, select').forEach(el => {
    const type = (el.type || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset'].includes(type)) return;
    if (!vis(el)) return;
    el.setAttribute('data-pf', 'pf' + i);
    const label = labelOf(el);
    const combo = el.getAttribute('role') === 'combobox'
      || el.getAttribute('aria-haspopup') === 'listbox'
      || !!el.getAttribute('aria-expanded')
      || (el.getAttribute('autocomplete') === 'off' && !!el.getAttribute('aria-controls'));
    let near = '';
    let q = el.parentElement, h = 0;
    while (q && h < 5) { near = (q.innerText || '').replace(/\\s+/g, ' ').slice(0, 220); if (near.length > 25) break; q = q.parentElement; h++; }
    const opts = el.tagName === 'SELECT'
      ? Array.from(el.options).map(o => o.textContent.trim()).filter(Boolean).slice(0, 14) : [];
    out.push({ pf: 'pf' + i, tag: el.tagName.toLowerCase(), type, label,
               name: el.getAttribute('name') || '', combo,
               required: !!(el.required || el.getAttribute('aria-required') === 'true' || /\\*/.test(label)),
               options: opts, near, value: (el.value || '').slice(0, 80),
               checked: !!el.checked });
    i++;
  });
  return out;
}
"""

JS_SET = """
([sel, val]) => {
  const el = document.querySelector(sel);
  if (!el) return false;
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
  setter.call(el, val);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
}
"""


def letter_text(label):
    md = (CV_DIR / core.letter_filename(label, "md")).read_text(encoding="utf-8")
    body = []
    skip = {"---", f"# {core.candidate_name()}"}
    for line in md.splitlines():
        if line.strip() in skip:
            continue
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"_(.+?)_", r"\1", line)
        line = re.sub(r"^#+\s*", "", line)
        body.append(line)
    return "\n".join(body).strip()


def set_value(page, pf, value):
    sel = f'[data-pf="{pf}"]'
    try:
        page.locator(sel).fill(value, timeout=6000)
        return True
    except Exception:
        try:
            return bool(page.evaluate(JS_SET, [sel, value]))
        except Exception:
            return False


def pick_option(page, pf, answer):
    """Choose an option in a select or listbox combobox. Never presses Enter."""
    sel = f'[data-pf="{pf}"]'
    loc = page.locator(sel)
    try:
        if page.evaluate("(s) => document.querySelector(s)?.tagName === 'SELECT'", sel):
            try:
                loc.select_option(label=answer, timeout=4000)
                return True
            except Exception:
                opts = page.evaluate(
                    "(s) => Array.from(document.querySelector(s).options).map(o => o.textContent.trim())", sel)
                for o in opts:
                    if o and o.lower().startswith(answer.lower()[:12]):
                        loc.select_option(label=o, timeout=4000)
                        return True
                return False
        loc.click(timeout=4000)
        page.wait_for_timeout(400)
        set_value(page, pf, answer)
        page.wait_for_timeout(900)
        opt = page.locator('[role="option"]').filter(
            has_text=re.compile(rf"^\s*{re.escape(answer)}\s*$", re.I)).first
        if opt.count() and opt.is_visible():
            opt.click(timeout=3000)
            return True
    except Exception:
        return False
    return False


def upload_files(page, label, out):
    """Upload CV then cover letter, re-querying between writes (React re-renders)."""
    cv = CV_DIR / core.cv_filename(label, "pdf")
    cl = CV_DIR / core.letter_filename(label, "pdf")
    done = {"cv": False, "cl": False}
    for attempt in range(4):
        info = page.evaluate("""
        () => Array.from(document.querySelectorAll('input[type=file]')).map((el, i) => {
          el.setAttribute('data-pff', 'pff' + i);
          let near = '';
          let q = el.parentElement, h = 0;
          while (q && h < 6) { near = (q.innerText || '').replace(/\\s+/g, ' ').slice(0, 200); if (near.length > 10) break; q = q.parentElement; h++; }
          const lab = el.id ? (document.querySelector(`label[for="${CSS.escape(el.id)}"]`)?.innerText || '') : '';
          return { pff: 'pff' + i,
                   text: ((lab + ' ' + near + ' ' + (el.getAttribute('name') || '')).toLowerCase()),
                   filled: !!(el.files && el.files.length > 0) };
        })""")
        progressed = False
        for f in info:
            if f["filled"]:
                continue
            is_cl = bool(re.search(r"cover\s*letter|motivat", f["text"]))
            is_cv = bool(re.search(r"resum|\bcv\b|curriculum", f["text"]))
            if is_cl and not done["cl"]:
                target, key = cl, "cl"
            elif is_cv and not done["cv"]:
                target, key = cv, "cv"
            elif not done["cv"] and not is_cl:
                target, key = cv, "cv"
            elif not done["cl"]:
                target, key = cl, "cl"
            else:
                continue
            if not target.exists():
                continue
            try:
                page.locator(f'[data-pff="{f["pff"]}"]').set_input_files(str(target), timeout=8000)
                page.wait_for_timeout(1800)
                done[key] = True
                progressed = True
                out.append(("uploaded", f"{'cover letter' if key == 'cl' else 'CV'}: {target.name}", "fact"))
            except Exception as exc:
                if attempt == 3:
                    out.append(("needs_you", f"file upload failed for {target.name}: {str(exc)[:70]}", "error"))
        if done["cv"] and done["cl"]:
            break
        if not progressed and attempt >= 1:
            break
        page.wait_for_timeout(1200)
    return done


def accept_cookies(page):
    for pat in ("Accept all", "Accept All", "Accept", "Agree", "Allow all", "I agree", "Akkoord"):
        try:
            btn = page.get_by_role("button", name=re.compile(rf"^{pat}$", re.I)).first
            if btn.count() and btn.is_visible():
                btn.click(timeout=2500)
                page.wait_for_timeout(600)
                return pat
        except Exception:
            continue
    return None


def open_form(page, log):
    try:
        controls = page.evaluate(JS_CONTROLS)
    except Exception:
        controls = []
    if any(c["type"] in ("text", "email", "tel") for c in controls):
        return
    for name in ("Apply for this job", "Apply now", "Apply", "Solliciteer"):
        for role in ("link", "button"):
            try:
                el = page.get_by_role(role, name=re.compile(rf"^{name}$", re.I)).first
                if el.count() and el.is_visible():
                    el.click(timeout=4000)
                    page.wait_for_load_state("domcontentloaded")
                    page.wait_for_timeout(2500)
                    log.append(f"opened form via {role} '{name}'")
                    return
            except Exception:
                continue


def process(page, key, label, log):
    results = []
    seen = set()
    answered_groups = set()   # radio/checkbox groups already answered: skip their siblings
    controls = page.evaluate(JS_CONTROLS)
    custom = ANSWERS.get(key, [])
    blanks = LEAVE_BLANK.get(key, {})
    log.append(f"{len(controls)} controls seen")

    for c in controls:
        lab = c["label"].lower()
        # Radio and checkbox options repeat the same label across groups ("Yes"), so the
        # dedupe key has to include the field name or a later group gets skipped.
        lab_key = ((lab, c["type"], c["name"]) if c["type"] in ("radio", "checkbox")
                   else (lab, c["type"]))
        # A radio or checkbox always carries a value attribute, so "has a value" would
        # wrongly mark every option as already answered. Judge those by checked state.
        already = (c.get("checked", False) if c["type"] in ("radio", "checkbox")
                   else bool(c["value"].strip()))
        if c["type"] == "file" or already or lab_key in seen:
            continue

        hit_blank = next((v for k, v in blanks.items() if k.lower() in lab), None)
        if hit_blank:
            results.append(("needs_you", f"[{c['type']}{' REQUIRED' if c['required'] else ''}] "
                                         f"{c['label'][:95]} -> left blank on purpose: {hit_blank}", "blank"))
            seen.add(lab_key)
            continue

        ans = next(((a, kind) for rx, a, kind in custom if re.search(rx, lab, re.I)), None)
        if ans:
            value, kind = ans
            ok = False
            if c["tag"] == "select" or c["combo"]:
                ok = pick_option(page, c["pf"], value)
            if not ok:
                ok = set_value(page, c["pf"], value)
            bucket = {"fact": "filled", "draft": "drafts", "check": "confirm"}[kind] if ok else "needs_you"
            text = (f"{c['label'][:80]} -> {value[:110]}" if ok
                    else f"[{c['type']}] {c['label'][:95]} -> could not fill automatically, answer ready: {value[:60]}")
            results.append((bucket, text, kind))
            seen.add(lab_key)
            continue

        if c["tag"] == "textarea" and re.search(r"cover\s*letter|motivat", lab):
            if set_value(page, c["pf"], letter_text(label)):
                results.append(("filled", f"cover letter text pasted -> {c['label'][:60]}", "fact"))
                seen.add(lab_key)
                continue

        if c["type"] in ("radio", "checkbox"):
            pick = next((kind for name_rx, opt_rx, kind in CHOICES.get(key, [])
                         if re.search(name_rx, c["name"], re.I)
                         and re.search(opt_rx, c["label"].strip(), re.I)), None)
            # Never tick consent, privacy or demographic boxes, whatever the config says.
            if pick and not re.search(r"consent|privacy|policy|gdpr|gender|ethnic|disab|veteran", lab):
                try:
                    box = page.locator(f'[data-pf="{c["pf"]}"]')
                    try:
                        box.check(timeout=4000)
                    except Exception:
                        # Zero-sized input behind a styled label: force it, then fall back
                        # to clicking the label itself. Still a click, never a submit.
                        try:
                            box.check(timeout=3000, force=True)
                        except Exception:
                            eid = page.evaluate('(s) => document.querySelector(s)?.id || ""',
                                                f'[data-pf="{c["pf"]}"]')
                            if not eid:
                                raise
                            page.locator(f'label[for="{eid}"]').first.click(timeout=4000)
                    if not page.evaluate('(s) => !!document.querySelector(s)?.checked',
                                         f'[data-pf="{c["pf"]}"]'):
                        raise RuntimeError("tick did not register")
                    results.append(("filled", f"{c['label'][:70]} ticked", pick))
                    seen.add(lab_key)
                    if c["name"]:
                        answered_groups.add(c["name"])
                    continue
                except Exception as exc:
                    results.append(("needs_you", f"[choice] {c['label'][:70]} -> tick it yourself: "
                                                 f"{str(exc)[:60]}", "choice"))
                    seen.add(lab_key)
                    continue

        if c["type"] in ("radio", "checkbox") and c["name"] in answered_groups:
            seen.add(lab_key)      # sibling of a group already answered above
            continue

        if c["tag"] == "select" or c["type"] in ("radio", "checkbox") or c["combo"]:
            results.append(("needs_you", f"[choice{' REQUIRED' if c['required'] else ''}] {c['label'][:95]}"
                                         + (f" | options: {' / '.join(c['options'][:8])}" if c["options"] else ""), "choice"))
            seen.add(lab_key)
            continue

        if c["tag"] == "textarea":
            results.append(("needs_you", f"[open question{' REQUIRED' if c['required'] else ''}] {c['label'][:110]}", "open"))
            seen.add(lab_key)
            continue

        if c["type"] in ("text", "email", "tel", "url", "search"):
            if re.search(r"^search$|site search", lab):
                continue
            value = None
            for pat, pkey in SAFE_RULES:
                if re.search(pat, lab) or re.search(pat, c["name"].lower()):
                    value = PROFILE[pkey]
                    break
            if value is None and "?" not in c["label"]:
                for pat, pkey in PLACE_RULES:
                    if re.search(pat, lab) or re.search(pat, c["name"].lower()):
                        value = PROFILE[pkey]
                        break
            if value is None:
                results.append(("needs_you", f"[{c['type']}{' REQUIRED' if c['required'] else ''}] {c['label'][:110]}", "unknown"))
                seen.add(lab_key)
                continue
            if set_value(page, c["pf"], value):
                results.append(("filled", f"{c['label'][:60]} = {value}", "fact"))
                if value in (PROFILE["location"], PROFILE["city"]):
                    page.wait_for_timeout(1200)
                    try:
                        opt = page.locator('[role="option"], .select__option, li[id*="option"]').first
                        if opt.count() and opt.is_visible():
                            opt.click(timeout=2500)
                    except Exception:
                        pass
            seen.add(lab_key)

    upload_files(page, label, results)
    out = {"filled": [], "uploaded": [], "drafts": [], "confirm": [], "needs_you": []}
    for bucket, text, _kind in results:
        out.setdefault(bucket, []).append(text)
    return out


def main():
    guardrails = core.load_profile().get("guardrails") or {}
    if guardrails.get("auto_submit") or guardrails.get("create_accounts"):
        print("refusing to navigate: profile guardrails must set auto_submit and create_accounts to false")
        return
    print("REVIEW AND SUBMIT YOURSELF: this helper never submits or creates accounts.")
    if not JOBS:
        print(f"no postings configured. Create {TARGETS_PATH.name} next to this script:\n"
              "  - key: acme\n"
              "    label: Acme            # must match 'CV <Your Name>, Acme.pdf'\n"
              "    url: https://job-boards.greenhouse.io/acme/jobs/123\n"
              f"See {TARGETS_PATH.with_suffix('.example.yaml').name} for a worked example.")
        return
    if not CFT or not Path(CFT).exists():
        print("Chrome for Testing not found. Install it with:\n"
              "  npx @puppeteer/browsers install chrome@stable --path ~/.hermes/browsers/cft\n"
              "or point PF_CHROME at a binary. A dedicated browser is used on purpose, "
              "never your personal Chrome profile.")
        return

    wanted = set(sys.argv[1:])
    jobs = [j for j in JOBS if not wanted or j[0] in wanted]
    if not jobs:
        print(f"no posting matched {sorted(wanted)}. Known keys: "
              f"{', '.join(j[0] for j in JOBS)}")
        return
    report = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "submitted_anything": False, "jobs": []}
    report_path = OUT / "prefill_report.json"

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA),
            executable_path=str(CFT),
            headless=False,
            no_viewport=True,
            args=["--window-size=1500,1000", "--no-first-run", "--no-default-browser-check"],
        )
        first = True
        for key, label, url in jobs:
            log = []
            page = ctx.pages[0] if first else ctx.new_page()
            first = False
            entry = {"key": key, "company": label, "url": url}
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=70000)
                page.wait_for_timeout(3500)
                ck = accept_cookies(page)
                if ck:
                    log.append(f"cookie banner: {ck}")
                open_form(page, log)
                page.wait_for_timeout(1200)
                res = process(page, key, label, log)
                entry.update(res, log=log, final_url=page.url, title=page.title()[:120])
                print(f"[{key}] filled={len(res['filled'])} uploaded={len(res['uploaded'])} "
                      f"drafts={len(res['drafts'])} confirm={len(res['confirm'])} needs={len(res['needs_you'])}")
            except Exception as exc:
                entry.update(error=str(exc)[:300], log=log)
                print(f"[{key}] ERROR {str(exc)[:140]}")
            report["jobs"].append(entry)
            report_path.write_text(json.dumps(report, indent=1), encoding="utf-8")

        report["done"] = True
        report_path.write_text(json.dumps(report, indent=1), encoding="utf-8")
        print("REPORT WRITTEN. Nothing was submitted. Browser stays open for review.")
        if os.environ.get("PF_EXIT"):
            ctx.close()
            return
        try:
            while ctx.pages:
                time.sleep(20)
        except Exception:
            pass


if __name__ == "__main__":
    main()
