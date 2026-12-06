# Project Health Scoring Methodology (`src/health_scoring/`)

## 1. Design Principles

1. **Deterministic & Repeatable:** All dimension scores and overall health scores are calculated purely via explicit mathematical rules in `src/health_scoring/health_calculator.py` — **never guessed by an LLM**.
2. **Transparent & Explainable:** Every `HealthAssessment` stores its exact formula string, per-dimension contribution factors, active vs deduplicated counts, and missing-information caveats.
3. **Safe Missing-Data Handling:** Missing evidence never silently defaults to "100% healthy" or "zero risk." Missing dimensions receive `status="insufficient_data"` (`score=None`).

---

## 2. Dimension Definitions (0–100 Scale)

### Dimension 1: Scope Clarity (`calculate_scope_clarity`, default weight `0.40`)
Evaluated from `ScopeExtractionResult` (`status == "completed"`):
- **Primary Project Goals present:** `+25.0`
- **Secondary Objectives present:** `+10.0`
- **Deliverables identified:** `+20.0`
- **Milestones documented:** `+20.0` if any milestone has start/end dates; `+10.0` if milestones exist without dates
- **Explicit Ownership Coverage:** `+15.0 * (explicitly_assigned / total_responsibilities)`
- **Timeline Ambiguity Clarity:** `+10.0 * (unambiguous_timelines / total_timelines)`
- **Missing Scope Info Penalty:** `-min(25.0, len(missing_information) * 5.0)`
- **Final Score:** Clamped to `[0.0, 100.0]`, rounded to 1 decimal place (`higher = clearer scope`).

### Dimension 2: Timeline Risk (`calculate_timeline_risk`, default weight `0.40`)
Evaluated from `RiskForecastResult` (with optional `ScopeExtractionResult` milestone delay count). Note that if `delivery_forecast.outlook == "Insufficient Information"`, this dimension returns `insufficient_data` rather than guessing zero risk.
- **Delivery Outlook Base Risk:**
  - `On Track`: `+10.0`
  - `At Risk`: `+40.0`
  - `Delayed`: `+65.0`
- **Schedule Risk Severity Impact:** Sum of severity weights (`Low=3.0`, `Medium=7.0`, `High=12.0`, `Critical=18.0`), capped at `+35.0`.
- **Unresolved Dependency Gaps:** `+min(15.0, len(dependency_gaps) * 5.0)`
- **Explicit Missed/Slipped Deadlines:** `+min(15.0, len(explicit_missed_or_slipped_deadlines) * 5.0)`
- **Delayed Scope Milestones:** `+min(10.0, delayed_milestones * 5.0)`
- **Final Timeline Risk Score:** Clamped to `[0.0, 100.0]` (`higher = greater schedule risk`).
- **Normalized Positive Health Contribution:** `100.0 - timeline_risk_score`.

### Dimension 3: Blocker Count (`count_project_blockers`, default weight `0.20`)
Evaluated from `BlockerActionResult`:
- **Blocker Deduplication:** Similar unresolved blockers (`SequenceMatcher >= 0.82` over normalized title + related task) are merged so cross-document mentions are not double-counted.
- **Blocked Tasks Included:** Action items with `status == "Blocked"` that do not duplicate an already counted blocker are added to `total_blockers`.
- **Pending Decisions Excluded:** Pending/unclear approvals are counted separately (`pending_decision_count`) and not conflated with technical blockers.
- **Health Formula:** `blocker_health = max(0.0, 100.0 - total_blockers * penalty_per_item)` (default `penalty_per_item = 15.0`).

---

## 3. Overall Health Score & Category Mapping

When all three dimensions are calculated:
$$\text{Overall Health} = (0.40 \times \text{Scope Clarity}) + (0.40 \times (100 - \text{Timeline Risk})) + (0.20 \times \text{Blocker Health})$$

- **Partial Assessment Rule:** If 1 or 2 dimensions are calculated (`is_partial_assessment = True`), weights are re-normalized across available dimensions only so missing dimensions are excluded cleanly rather than treated as `0` or `100`.
- **Insufficient Data Rule:** If 0 dimensions have valid data, `overall_health_score = None` and `health_category = "Insufficient Data"`.

| Score Range | Health Category |
| :--- | :--- |
| `80.0 - 100.0` | **Healthy** |
| `60.0 - 79.9` | **Needs Attention** |
| `40.0 - 59.9` | **At Risk** |
| `0.0 - 39.9` | **Critical** |
| `None` | **Insufficient Data** |

*(Thresholds and weights are configurable in `.env` and validated at startup in `src/config.py` so the three weights sum to `1.0`.)*

---

## 4. Worked Sample Calculation (Sample Corpus Benchmark)

For the integrated Atlas Portal Modernization sample corpus verified in automated tests (`test_end_to_end_milestone3_pipeline_validation_and_persistence`):
- **Scope Clarity:** Goals (`+25`) + Objectives (`+10`) + Deliverables (`+20`) + Dated Milestones (`+20`) + 2/3 Ownership (`+10`) + 1/2 Clear Timelines (`+5`) − 2 Missing Info (`-10`) = **`80.0 / 100`**
- **Timeline Risk:** `Delayed` base (`+65`) + Risks (`Critical 18 + Medium 7 = +25`) + 1 Gap (`+5`) + 1 Slipped (`+5`) + 1 Delayed Milestone (`+5`) = clamped **`100.0 / 100`** -> Timeline Health = **`0.0 / 100`**
- **Blocker Count:** 2 unique open blockers (`100 - 2 * 15 = 70.0`) -> **`70.0 / 100`**
- **Overall Health Score:** $(0.40 \times 80.0) + (0.40 \times 0.0) + (0.20 \times 70.0) = 32.0 + 0.0 + 14.0 =$ **`46.0 / 100` (`At Risk`)**.

---

## 5. Recalculation & Historical Persistence (`refresh_project_health`)

`_build_input_signature` computes a deterministic SHA-256 fingerprint over:
1. All indexed document IDs and SHA-256 file hashes in ChromaDB;
2. Latest Milestone 2 agent `run_id`, `executed_at`, `processing_status`, and a SHA-256 `output_hash` of `structured_output`;
3. Active health weights, blocker penalty, and category thresholds.

If the signature matches the latest saved row in `health_assessments` (and `force_recalculate=False`), the stored assessment is returned without redundant writes. Whenever documents or Milestone 2 findings change, a new historical row is appended automatically so trends remain visible in the **Project Health History** table.
