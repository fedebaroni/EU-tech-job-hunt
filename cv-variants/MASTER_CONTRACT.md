# Private master CV contract

`master_cv.html` is your private, authoritative editable design. Create it with:

    cp cv-variants/master_cv.template.html cv-variants/master_cv.html

Examine your private original PDF and intake brief, then deliberately recreate its visual design in this ignored file. The intake tool does not and cannot guarantee recreation of arbitrary or scanned PDFs.

## Invariants

- Preserve the master CSS, layout, accessibility structure, and stable `data-cv-section` selectors when tailoring.
- Use `lang`, semantic headings, and meaningful `alt` text for every source image.
- Tailoring changes only explicit selector content and writes a distinct variant; it never overwrites the master.
- Every factual claim and metric must trace to private root `evidence.yaml`. Do not invent claims, alter facts, hide text, or use ATS manipulation.
- Treat master design changes as deliberate changes: export and run QA again after changing layout, assets, or print CSS.
- The visible optional match summary belongs in `data-cv-section="match-summary"`; it is not hidden keyword stuffing.

Role specs use a `replacements` mapping. Each key is exactly `[data-cv-section="section-name"]`; each value has only `html` and `evidence_ids`. `required_markers` is a list of visible strings that must appear in the completed variant. See `role-spec.example.yaml`.
