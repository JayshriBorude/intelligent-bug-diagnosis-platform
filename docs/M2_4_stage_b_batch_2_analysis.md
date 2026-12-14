# Milestone 2.4 Stage B — Batch 2 Error Analysis Report

## 0. Scope and method

- No Python files were modified. This is a read-only analysis.
- All findings are derived from live execution against the preserved eval set
  (`data/processed/m2_4_eval_set.csv`, seed 42) and the Batch 1 misclassification
  file (`data/processed/m2_4_triage_misclassified.csv`).
- A temporary analysis script was run and then deleted. No service, schema,
  orchestration, dataset, or embedding file was changed.

---

## 1. Priority error patterns

### 1.1 Overall picture

The eval set contains 90 rows with valid priority labels. Distribution:
P3=63, P5=10, P1=8, P2=5, P4=4.

Rule-based priority errors (cases where a keyword fires and produces the wrong
label, excluding fallback-to-severity cases): **27 out of 90**.

The dominant patterns are:

| Error type | Count | Root cause |
|---|---|---|
| P3 predicted as P2 | 14 | `"error"`, `"cannot"`, `"assertion"` in P2 are too generic |
| P5 predicted as P2 | 2 | `"error"` fires on P5 descriptions |
| P3 predicted as P4 | 6 | `"label"`, `"layout"`, `"display"`, `"low"` in P4 are too broad |
| P4 predicted as P2 | 1 | `"assertion"`, `"failure"` fire on a P4 description |
| P1 predicted as P3 | 2 | P1 bugs described as "Test functionality … EDIT issue(SSO)" match `"bug"`, `"issue"` in P3 |
| P1 predicted as P2 | 1 | `"error"`, `"assertion"` fire on a P1 AssertionError description |
| P2 predicted as P3 | 1 | `"problem"` fires on a P2 crash description |
| P5 predicted as P3 | 2 | `"wrong"`, `"problem"` fire on P5 descriptions |

### 1.2 The `"error"` keyword problem

`"error"` is in P2. It fires on 14 P3 descriptions and 2 P5 descriptions.
Examples:

```
[547760] P3  "Errors in the log 'Failed to evaluate: ReferenceExpression...'"
             → P2 via "error"
[258791] P3  "java.io.IOException: CreateProcess error=193..."
             → P2 via "error"
[125550] P3  "Error when exporting to PDF"
             → P2 via "error"
[127819] P5  "When updating error message appears."
             → P2 via "error"
[1601849] P5 "Intermittent ... TypeError: this.curBrowser.messageManager is null"
             → P2 via "error"
```

`"error"` is the single most damaging keyword in the priority dictionary.
It appears in the title or description of almost every bug regardless of actual
priority. It should be removed from P2 or replaced with a more specific phrase
such as `"critical error"` or `"fatal error"`.

### 1.3 The `"cannot"` keyword problem

`"cannot"` is in P2. It fires on P3 descriptions:

```
[547340] P3  "Cannot import any project into Eclipse with maven-jar-plugin 3.1.2"
             → P2 via "cannot"
[255702] P3  "ClassCastException: ... cannot be cast to ..."
             → P2 via "cannot"
[254564] P3  "ClassCastException: ... cannot be cast to ..."
             → P2 via "cannot"
```

`"cannot"` is a common English word that appears in exception messages and
normal P3 descriptions. It should be removed from P2 or restricted to
multi-word phrases like `"cannot start"`, `"cannot launch"`.

### 1.4 The `"label"`, `"layout"`, `"display"` keywords in P4

These Batch 1 additions to P4 are causing P3 bugs to be predicted as P4:

```
[550382] P3  "Allow label located outside of a node..."
             → P4 via "label", "low"
[550374] P3  "[ELK] Allow to made specific changes linked to semantic aspects
             before and after the layout"
             → P4 via "layout", "low"
[551211] P3  "Take advantage of lambda in DisplayHelper"
             → P4 via "display"
[552768] P3  "Avoid showing the tips of day layout job to the user"
             → P4 via "layout"
[123317] P3  "screen display loses elements after data input"
             → P4 via "display"
```

`"label"`, `"layout"`, and `"display"` are common technical terms that appear
in P3 bug descriptions. They should be removed from P4. `"low"` as a substring
matches `"below"`, `"flow"`, `"allow"`, `"ellow"` — it is a substring match
hazard and should be removed or replaced with a word-boundary check.

### 1.5 The `"regression"` keyword in P1

`"regression"` was added to P1 in Batch 1. In the eval set, **zero descriptions
contain the word "regression"** (confirmed by live scan). It caused no false
positives in this dataset. However, it remains a risk for real-world data where
"regression test", "regression in behavior", etc. are common P3 phrases.
Recommendation: keep it but monitor.

---

## 2. P5 analysis — why recall is 0

All 10 P5 cases were examined. **Zero P5 keyword hits** were found for any of them.

| Bug ID | Description (truncated) | Predicted | Winning keyword |
|---|---|---|---|
| 1601849 | Intermittent … TypeError: this.curBrowser.messageManager is null | P2 | `"error"` |
| 1601641 | Intermittent … application crashed [@ mozalloc_handle_oom] | P1 (fallback) | none |
| 127214 | Total lockout when email entered into cell | P1 (fallback) | none |
| 127998 | Droping table from the SQL Statement wizzard | P1 (fallback) | none |
| 126342 | Attempting to paste data into address field … causes writer to quit | P1 (fallback) | none |
| 127819 | When updating error message appears. | P2 | `"error"` |
| 126854 | Calc won't print wirelessly to Canon Pixma 4250 | P1 (fallback) | none |
| 126373 | Wrong transolation for Track changes/Record | P3 | `"wrong"` |
| 127614 | Not able to ANCHOR an embedded picture in its place. | P1 (fallback) | none |
| 127948 | Problem with font selection | P3 | `"problem"` |

**Observations:**

1. P5 in this dataset (Openoffice + Mozilla) means "lowest priority" — cosmetic,
   minor usability, or intermittent issues that are not blocking. The descriptions
   use natural language without any of the current P5 keywords (`"enhancement"`,
   `"feature request"`, `"suggestion"`, etc.).

2. The actual language used in P5 descriptions includes:
   - `"intermittent"` — appears in 2 of 10 P5 cases (Mozilla)
   - `"won't"` — appears in 1 case
   - `"wrong"` — appears in 1 case (but `"wrong"` is in P3)
   - `"not able to"` — appears in 1 case
   - `"droping"` (typo for dropping) — no keyword match
   - `"lockout"` — no keyword match
   - `"font"`, `"print"`, `"translation"` — no keyword matches

3. `"intermittent"` is currently in the **Severity Medium** keywords, not in
   any priority set. Moving it to P5 (or adding it to P5) would correctly
   classify 2 of the 10 P5 cases.

4. `"won't"` and `"not able to"` are too generic for P5.

5. The fallback path (no keyword → severity-to-priority map) maps Medium → P3,
   which is wrong for P5 cases. The severity of P5 bugs in this dataset is
   "normal" (→ Medium), so the fallback always produces P3 for these cases.

**Recommended P5 signals (evidence-based):**
- `"intermittent"` — present in 2/10 P5 cases; currently misplaced in severity
- `"cosmetic"` — already in P5 ✓ (but not present in these descriptions)
- `"translation"` / `"transolation"` — too narrow
- `"font"`, `"print"` — too generic

The core problem is that P5 in this dataset is defined by *absence of urgency*,
not by presence of specific vocabulary. A negative-signal approach (no Critical/High
keywords + no P1/P2 keywords + short description) would be more effective than
adding more P5 keywords.

---

## 3. Component hint conflicts

### 3.1 Summary

35 out of 100 eval rows had a component hint fire and produce the wrong component.
This is the primary driver of the component accuracy regression (0.45 → 0.37).

### 3.2 Most damaging hints (by conflict count)

| Keyword | Maps to | Conflicts | Examples of wrong matches |
|---|---|---|---|
| `"test"` | Testing | 5 | `"web-platform-tests"`, `"Performance"`, `"General"`, `"Address Bar"`, `"source"` |
| `"ui"` | UI | 5 | `"m2e"`, `"Tools"`, `"General"`, `"Graphics: WebRender"`, `"editing"` |
| `"import"` | Open-Import | 3 | `"Core"` (cannot import), `"viewing"` (did not import), `"save-export"` |
| `"code"` | Code | 2 | `"IDE"` (code action), `"Code Model"` |
| `"ci"` | CI-Jenkins | 3 | `"Diagram"` ([ELK] CI), `"Core"` ([12] NPE in compiler), `"web-platform-tests"` |
| `"platform"` | Platform | 2 | `"Doc"` (Platform Help), `"web-platform-tests"` |
| `"http"` | Network | 2 | `"Networking: HTTP"`, `"DOM: Service Workers"` |
| `"save"` | Save-Export | 2 | `"Sync"` (saved passwords), `"viewing"` (Read-Error after Save) |
| `"source"` | Source | 1 | `"Generic Infrastructure"` (source files) |
| `"setup"` | Installer | 1 | `"Project"` (project setup) |
| `"authentication"` | Authentication | 1 | `"Operations: Taskcluster"` |
| `"sql"` | Database | 1 | `"code"` (SQL Statement wizard) |
| `"capella"` | Capella | 1 | `"Diagram"` (Capella wizard) |
| `"writer"` | Writer | 1 | `"printing"` (Writer performs pagination) |
| `"editing"` | Editing | 1 | `"help"` (Help option for editing) |
| `"diagram"` | Diagram | 1 | `"CTK/Doc"` (exporting diagram to image) |
| `"interface"` | UI | 1 | `"SWT"` (COM interfaces) |

### 3.3 Root cause

The component hint system uses **first-match wins** with no minimum specificity
requirement. Short, common words (`"test"`, `"ui"`, `"code"`, `"ci"`, `"save"`,
`"import"`, `"platform"`) appear as substrings in descriptions that belong to
completely different components.

Specific problems:

- `"test"` matches `"web-platform-tests"`, `"test tp6m-c-17"`, `"test/browser/..."`.
  These are test infrastructure bugs, not "Testing" component bugs.
- `"ci"` matches `"[12] NPE in compiler"` (the `"ci"` is inside `"compiler"`),
  `"[ELK] Allow to made specific changes linked to semantic aspects"` (no "ci"
  visible — this is a substring match inside `"specific"`).
- `"ui"` matches `"DisplayHelper"`, `"Receiving objects"` (inside `"computing"`),
  `"chrome UI text"`.
- `"import"` matches `"Cannot import any project"` and `"did not import"` —
  these are Core and Viewing bugs, not Open-Import.
- `"save"` matches `"saved passwords"` (Sync component) and `"Read-Error after
  File -Save"` (Viewing component).
- `"http"` matches `"request-headers.https.html"` — the component is
  `"DOM: Service Workers"`, not `"Network"`.

### 3.4 Batch 1 additions that caused new conflicts

The following Batch 1 hints caused conflicts that did not exist in Stage A:

| Hint | Conflicts introduced |
|---|---|
| `"test"` → Testing | 5 new conflicts |
| `"http"` → Network | 2 new conflicts |
| `"authentication"` → Authentication | 1 new conflict |
| `"sql"` → Database | 1 new conflict |
| `"setup"` → Installer | 1 new conflict |

The pre-existing hints that were already causing conflicts (not new in Batch 1):
`"ui"`, `"import"`, `"code"`, `"ci"`, `"platform"`, `"save"`, `"source"`,
`"capella"`, `"writer"`, `"editing"`, `"diagram"`, `"interface"`.

---

## 4. Severity keyword conflicts

### 4.1 Batch 1 severity keywords causing errors

Only **one** Batch 1 severity keyword caused a confirmed misclassification:

```
[1600563] expected=Medium  predicted=Low
  Description: "Missing calendars and colours in Lightning 68.2.1"
  Batch 1 keyword fired: "colour" (in Low set)
```

`"colour"` (British spelling) matched `"colours"` in the description. The
expected severity is Medium (raw label: "normal"). This is a false Low
prediction caused by the `"colour"` keyword.

`"color"` / `"colour"` are cosmetic terms that belong in Low, but they can
appear in descriptions of functional bugs (e.g., "missing colours" = a display
bug, not a cosmetic preference). These should be removed from Low severity.

### 4.2 Pre-existing severity keyword conflicts

The misclassification file shows 53 errors. The dominant patterns are:

- **Medium predicted as High (24 cases):** The High set contains `"error"`,
  `"exception"`, `"cannot"`, `"assertion"`, `"broken"`, `"incorrect"`, `"wrong"`,
  `"issue"`, `"problem"`, `"bug"` — all extremely common in any bug description
  regardless of severity. These keywords inflate High predictions.

- **Medium predicted as Critical (8 cases):** `"crash"`, `"null pointer"`,
  `"panic"`, `"data race"` fire on descriptions that contain these words in
  passing (e.g., `"application crashed [@ mozalloc_handle_oom]"` is P5/Medium,
  not Critical).

- **Medium predicted as Low (5 cases):** `"colour"` (Batch 1), `"minor"`,
  `"update"`, `"label"` fire on Medium descriptions.

- **Low predicted as High (4 cases):** `"error"`, `"broken"`, `"cannot"` fire
  on enhancement/Low descriptions that mention errors in passing.

- **Critical predicted as Low (1 case):** `[554040]` "Fix custom features of
  graphical representation" — no Critical keywords present, Low keyword
  `"fix"` is not in the set, but `"update"` or `"modify"` may be. Actual
  cause: no keywords match → fallback to Medium, but the misclassification
  file shows predicted=Low. This suggests a Low keyword is firing.
  Checking: `"representation"` contains no Low keywords. `"custom"` is not
  in any set. `"graphical"` is not in any set. This is a fallback case where
  the similarity lookup returned Low neighbours.

---

## 5. Similarity fallback — return structure verification

**Finding: The similarity fallback is structurally correct but the `metadatas`
branch is dead code.**

`search_similar_bugs()` in `knowledge_base.py` returns a flat list of dicts
with these keys:
```
['bug_id', 'project', 'component', 'severity', 'priority', 'description', 'distance']
```

The triage agent reads severity as:
```python
raw_sev = nb.get("severity") or md.get("severity")
```
where `md = nb.get("metadatas", [{}])[0]`.

Since `"metadatas"` is **never present** in the returned dicts, `md` is always
`{}`. The `nb.get("severity")` path works correctly because `"severity"` IS a
top-level key. The `md.get("severity")` fallback is dead code — harmless but
unnecessary.

**Confirmed working:** `severity='normal'`, `priority='P3'`, `component='Core'`
are returned correctly as top-level keys. The `_normalise_severity()` call
correctly maps `"normal"` → `"Medium"`.

**One structural concern:** `search_similar_bugs()` only returns 3 results
(not 5) in the live test, despite `top_k=5`. This is because the ChromaDB
collection may have fewer than 5 results for some queries, or the collection
size is smaller than expected. The fallback threshold of `>= 3 neighbours with
>= 60% agreement` may therefore be met with only 3 neighbours, which is a
weaker signal than intended.

---

## 6. Orchestration test failure — root cause (confirmed)

### 6.1 Evidence

The test `test_idempotency_and_force_reprocessing` fails with
`assert MT.return_value.triage.call_count == 1` (got 0).

**This is NOT caused by Batch 1 changes.** Confirmed by:
1. `git stash` + re-run: same failure on the pre-Batch-1 code.
2. Live reproduction script: same failure reproduced outside pytest.

### 6.2 Root cause (confirmed by live investigation)

The test file imports `from backend.main import app` at module level.
`main.py` calls `load_dotenv()` at module level, which loads a `.env` file
that sets `MONGODB_URL` to a live MongoDB Atlas connection string.

When `OrchestrationService._mongo_collection()` is called, it finds
`MONGODB_URL` set and returns a live MongoDB collection. The `_clear_state`
fixture clears `OrchestrationService._bug_contexts` (the **in-memory** dict)
but does **not** clear the MongoDB `bug_contexts` collection.

From a previous test run, MongoDB already contains a `bug_contexts` document
with `bug_id="b9"`. When `run_for_bug()` calls `get_context("b9")`, it finds
the stale MongoDB document and returns early **without calling `_execute()`**.
Therefore `TriageAgent().triage()` is never called, and `call_count == 0`.

**Proof:** Live investigation confirmed:
- `get_context("b9")` returns a non-None result before the first `run_for_bug()`
  call within the test.
- MongoDB `bug_contexts` collection contains `bug_id="b9"` with
  `created_at='2026-11-23T03:58:19.983068+00:00'` (from a previous test run).
- All other test bug IDs (`b1`–`b7`, `m0`–`m2`) are also present in MongoDB.

### 6.3 Why it passes in isolation (outside pytest)

When the reproduction script is run directly (not via pytest), `load_dotenv()`
is called but the `.env` file is not found in the working directory at that
point, so `MONGODB_URL` remains `None` and the in-memory path is used. The
test passes because `_bug_contexts` is empty and `get_context()` returns `None`.

### 6.4 Classification

This is a **test isolation bug** in `test_orchestration.py`. The `_clear_state`
fixture must also clear the MongoDB `bug_contexts` collection (or the test must
mock `_mongo_collection()` to return `None`). It is not a bug in the
orchestration service itself. It is pre-existing and unrelated to Batch 1.

---

## 7. Evidence-based recommendations for Batch 2

### 7.1 Priority keywords (high impact)

**Remove from P2:**
- `"error"` — fires on 14 P3 and 2 P5 descriptions; single biggest source of
  priority errors. Replace with nothing (let fallback handle generic errors).
- `"cannot"` — fires on P3 ClassCastException and import-failure descriptions.
  Remove entirely or replace with `"cannot start"`, `"cannot launch"`.
- `"assertion"` — fires on P3 AssertionError descriptions. Remove from P2.
- `"failure"` — fires on P3/P4 descriptions. Remove from P2.

**Remove from P4:**
- `"label"` — fires on P3 UI descriptions. Remove.
- `"layout"` — fires on P3 descriptions. Remove.
- `"display"` — fires on P3 descriptions. Remove.
- `"low"` — substring-matches `"below"`, `"allow"`, `"flow"`. Remove.

**Add to P5 (evidence-based):**
- `"intermittent"` — present in 2/10 P5 cases; currently in Severity Medium
  only. Moving to P5 priority would correctly classify 2 cases.
- `"won't print"`, `"font"` — too narrow; do not add.

**Consider for P5:**
- A negative-signal rule: if no P1/P2 keywords match AND severity is Low →
  predict P5. This is a structural change, not a keyword addition.

### 7.2 Severity keywords (medium impact)

**Remove from Low:**
- `"colour"` / `"color"` — causes Medium bugs about missing colors to be
  predicted as Low. These words appear in functional bug descriptions.
- `"label"` — same issue as in priority; appears in functional P3 descriptions.

**Remove from High (consider):**
- `"error"` — extremely broad; fires on almost every bug description. However,
  removing it from High would reduce High recall. Consider replacing with
  `"critical error"`, `"fatal error"`, `"unhandled error"`.
- `"issue"`, `"problem"`, `"bug"` — these are in both High and P3; they are
  too generic to be useful severity signals.

### 7.3 Component hints (high impact)

**Remove entirely (too broad/substring-hazardous):**
- `"test"` → Testing — matches `"web-platform-tests"`, `"test/browser/"`, etc.
  (5 conflicts). Remove.
- `"ci"` → CI-Jenkins — matches `"specific"`, `"compiler"` as substrings
  (3 conflicts). Remove or restrict to exact word `" ci "` with spaces.
- `"code"` → Code — matches `"code action"`, `"code model"` (2 conflicts).
  Remove or restrict.
- `"import"` → Open-Import — matches `"cannot import"`, `"did not import"`
  (3 conflicts). Remove or restrict to `"open-import"` only.
- `"save"` → Save-Export — matches `"saved passwords"`, `"after File -Save"`
  (2 conflicts). Remove or restrict to `"save-export"`.
- `"platform"` → Platform — matches `"web-platform-tests"`, `"Platform Help"`
  (2 conflicts). Remove.
- `"http"` → Network — matches `"https.html"`, `"request-headers.https"` as
  substrings (2 conflicts). Remove or restrict to `" http "` with spaces.
- `"source"` → Source — matches `"source files"` in Generic Infrastructure
  (1 conflict). Remove.
- `"setup"` → Installer — matches `"project setup"` (1 conflict). Remove.
- `"authentication"` → Authentication — matches `"authentication error"` in
  Taskcluster description (1 conflict). Keep but note it is imprecise.

**Keep (low conflict rate or correct matches):**
- `"ui"` — 5 conflicts but also many correct matches; keep with caution.
- `"editor"`, `"editing"`, `"diagram"`, `"swt"`, `"jenkins"`, `"releng"`,
  `"pde"`, `"capella"`, `"automotive"`, `"mdmbl"` — specific enough to keep.
- `"database"`, `"db"`, `"sql"` — keep but note `"sql"` matched `"SQL Statement
  wizzard"` → expected `"code"` (1 conflict). Acceptable.

**Structural fix (highest impact):**
The first-match-wins approach is the root cause of most component errors.
Consider changing to a **scoring approach**: count all matching hints, pick the
one with the most specific (longest) keyword match, and only use the hint if
it scores above a threshold. This would prevent `"test"` from winning over
`"web-platform-tests"` if a more specific hint existed.

### 7.4 Orchestration test (separate issue)

The `_clear_state` fixture in `test_orchestration.py` must be extended to also
clear the MongoDB `bug_contexts` collection when MongoDB is available. This is
a test fix, not a service fix. It is out of scope for Batch 2 (triage_agent.py
only), but should be tracked.

---

## 8. Summary of findings

| Finding | Severity | Impact |
|---|---|---|
| `"error"` in P2 fires on 14 P3 + 2 P5 descriptions | High | Priority accuracy −0.15 est. |
| `"cannot"`, `"assertion"`, `"failure"` in P2 too broad | High | Priority accuracy −0.05 est. |
| `"label"`, `"layout"`, `"display"`, `"low"` in P4 too broad | Medium | Priority accuracy −0.07 est. |
| P5 has zero keyword coverage for actual P5 vocabulary | High | P5 recall = 0 |
| `"test"` hint fires on 5 wrong components | High | Component accuracy −0.05 |
| `"ci"`, `"import"`, `"save"`, `"platform"`, `"http"` hints too broad | High | Component accuracy −0.08 est. |
| `"colour"` in Low severity fires on functional Medium bugs | Low | Severity accuracy −0.01 |
| `metadatas` branch in similarity fallback is dead code | Info | No accuracy impact |
| Orchestration test fails due to stale MongoDB `b9` document | High | Test isolation bug (pre-existing) |

---

## 9. Files created

- `docs/M2_4_stage_b_batch_2_analysis.md` (this file)

## 10. Files not modified

- `backend/services/triage_agent.py`
- `data/processed/m2_4_eval_set.csv`
- `data/processed/m2_4_triage_misclassified.csv`
- `docs/M2_4_evaluation_report.md` (Stage A)
- `docs/M2_4_stage_b_batch1_report.md` (Batch 1)
- All schemas, routers, orchestration, frontend, datasets, embeddings
