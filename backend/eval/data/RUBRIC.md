# Labelling rubric

## Dataset status

`labels.csv` contains 60 complete binary labels, but none has a recorded
rationale. Git history records relabelling for p2 and p3, but does not establish
complete blind review or make the active labels independently auditable. The
original AI-assisted first pass is preserved separately in
`labels_ai_first_pass.csv` and is not used to calculate evaluation metrics.
Validation fails while any `[AI-DRAFT]` notes remain and warns if active labels
are marked `[AI-REVIEWED]`; AI-reviewed labels are not human ground truth. Use
`python -m eval.label --review` to re-decide every label without seeing its
current value and record a fresh reason. The available uploads do not provide
20 independent, usable CVs:
`cv_02.txt` and `cv_08.txt` are placeholder templates, `cv_06.txt`, `cv_19.txt`,
and `cv_20.txt` are very short samples, and some other files appear to be
variants of the same candidate (`cv_03`/`cv_17`/`cv_18` and
`cv_11`/`cv_15`/`cv_16`). Do not report ranking metrics as a valid evaluation
until the candidate set and all labels have been reviewed.

Label 1 (relevant) if a recruiter would shortlist this CV for an interview for the posting:
- it shows work, internship or substantial project experience in the posting's own domain, and
- it shows roughly half or more of the required skills, stated directly or by a clear equivalent.

Label 0 otherwise.

Rules:
- Minimum years and education are guidance, not hard cut-offs. Judge the overall fit.
- Ignore name, gender, photo, layout and writing polish.
- Label from the anonymized CV text and the posting only. Never look at any model score while labelling.
- Add a short reason for every label in the `notes` column, including the main evidence for positive and negative decisions. Borderline cases: decide by "would I interview this person?" and record why.
- Single labeller (the student); a second labeller is out of scope and is listed as a limitation.
- A `1` means the CV belongs in the interview shortlist; `0` means it does not.
  This gives the reference ranking two relevance groups. It does not define an
  exact human ordering among candidates with the same label.
- Evaluate whether relevant CVs appear early with P@3, P@5, and RR/MRR. Keep
  each method's top-five IDs and human labels in the report for direct
  prediction/reference comparison.
- During review, hide the current label to reduce anchoring. Use `s reason` to retain the label and add a new reason.