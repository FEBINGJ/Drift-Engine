"""What the dashboard may say about each model: its average risk and its honest cross-validated performance (Phase 7 Part E).

Everything is read from the result files written in Phases 5 and 6 (reports/tables/*.json), never typed in here, so the screens cannot
drift away from the results. Plain JSON, no machine-learning library needed. When a file is missing the numbers are simply None.
"""
import json
from functools import lru_cache
from typing import Optional

from ml.config import PROJECT_ROOT

TABLES = PROJECT_ROOT / "reports" / "tables"
TRAINED_ON = "MIMIC-IV Clinical Database Demo 2.2, 100 patients"
MODEL_NAME, FEATURE_SET = "XGBoost", "C"
FALLBACK_VERDICT = "Model performance details are not available."


def _read(name: str) -> dict:
    path = TABLES / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@lru_cache
def _results() -> dict:
    return _read("part_c_results.json")


@lru_cache
def _bands() -> dict:
    return _read("phase6_bands.json")


@lru_cache
def _part_a() -> dict:
    return _read("part_a_results.json")


def reset_cache() -> None:
    _results.cache_clear()
    _bands.cache_clear()
    _part_a.cache_clear()


def average_risk_percent(task: str) -> Optional[float]:
    """The share of cases with the event in the training data, as a percent with one decimal."""
    prevalence = _bands().get(task, {}).get("prevalence")
    return None if prevalence is None else round(100 * prevalence, 1)


def flag_note(task: str) -> Optional[str]:
    """What the readmission cut-off means, with the measured precision. None for deterioration (it has its own band notes) or when the files are missing.

    The precision is the 10-repeat cross-validated precision of the saved model's alert rule (reports/tables/part_a_results.json, xgboost/C);
    the average is the share of readmitted stays (phase6_bands.json). Nothing is typed in here, so the sentence cannot drift from the results.
    """
    if task != "readmission":
        return None
    precision = _part_a().get(task, {}).get("configs", {}).get("xgboost/C", {}).get("precision")
    average = average_risk_percent(task)
    if not precision or average is None:
        return None
    return (f"Above the cut-off means the model's score passed the screening cut-off; it does not mean this patient will be readmitted. "
            f"In cross-validation about {100 * precision['mean']:.0f}% of stays above the cut-off were readmitted "
            f"(95% range {100 * precision['ci_low']:.0f}% to {100 * precision['ci_high']:.0f}%), against {average:.1f}% of all stays.")


def with_flag_note(task: str, note: Optional[str]) -> Optional[str]:
    """`note` (the stored band note) followed by the cut-off sentence for readmission; unchanged for every other case."""
    extra = flag_note(task)
    if not extra:
        return note
    return f"{note} {extra}" if note else extra


def verdict(task: str) -> str:
    """One honest sentence about the model against the bedside scores, worked out from the saved paired comparisons."""
    pairs = _results().get(task, {}).get("pairs", {})
    gaps = [pairs.get(f"xgboost minus {score}") for score in ("news2", "mews")]
    if not all(gaps):
        return FALLBACK_VERDICT
    if all(g["auroc_ci"][0] <= 0 <= g["auroc_ci"][1] for g in gaps):
        return ("No clear winner: in cross-validation the model could not be told apart from NEWS2 or MEWS "
                "(the bedside scores had a higher average AUROC, but the difference is within the margin of error).")
    if all(g["auroc_ci"][0] > 0 for g in gaps):
        return "In cross-validation the model scored higher than both NEWS2 and MEWS."
    return "In cross-validation the model scored lower than NEWS2 or MEWS."


def model_info(task: str) -> dict:
    model = _results().get(task, {}).get("models", {}).get("xgboost", {})
    ci = model.get("auroc_ci")
    return dict(model=MODEL_NAME, feature_set=FEATURE_SET, trained_on=TRAINED_ON,
                cv_auroc=None if model.get("auroc") is None else round(model["auroc"], 3),
                cv_auroc_ci=None if not ci else [round(ci[0], 2), round(ci[1], 2)], verdict=verdict(task))
