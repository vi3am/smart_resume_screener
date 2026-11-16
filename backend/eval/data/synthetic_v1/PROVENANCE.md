# Synthetic dataset provenance

Version: `synthetic-it-roles-v1`.

All five job descriptions and 30 resume profiles in this directory were
authored as fictional evaluation examples for the Smart Resume Screener
project. No real candidate records, names, addresses, phone numbers, email
addresses, or employer records were used. Resume IDs (`SYN-001` through
`SYN-030`) are arbitrary identifiers and do not represent people.

Profiles were drafted across five broad technical tracks (backend, frontend,
analytics, IT support, and applied ML) with deliberately varied seniority,
education, evidence type, and completeness. Some examples emphasize transferable
experience or keyword ambiguity. Others include missing dates or education,
projects without employment, aliases, and different section order or compact
formatting. The validator checks IDs, exact normalized duplicates, detectable
personal data patterns, and complete job/profile pair coverage. These checks
do not prove semantic uniqueness; a person should inspect the content before
confirming `candidate_set_reviewed`.

`labels.csv` is a blank review template. No labels, rationales, reviewer IDs, or
review dates were authored by the agent. The project owner should make each
decision from the rubric without looking at model scores. The generated split
places the first two synthetic jobs in dev and the remaining three in test;
historical job `p3` is explicitly excluded. No evaluation has been run on this
dataset. The split is small and cannot establish broad generalization.
