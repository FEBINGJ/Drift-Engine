"""The readmission cut-off sentence (Option A of the flag change): what it says, where its numbers come from, and where it is NOT added."""
from backend.app.services import model_info


def _fake(monkeypatch, precision=None, prevalence=0.164):
    configs = {} if precision is None else {"xgboost/C": {"precision": precision}}
    monkeypatch.setattr(model_info, "_part_a", lambda: {"readmission": {"configs": configs}})
    monkeypatch.setattr(model_info, "_bands", lambda: {"readmission": {"prevalence": prevalence}})


def test_note_quotes_the_stored_precision_and_the_average(monkeypatch):
    _fake(monkeypatch, precision={"mean": 0.164, "ci_low": 0.066, "ci_high": 0.261})
    note = model_info.flag_note("readmission")
    assert "about 16% of stays above the cut-off were readmitted" in note
    assert "95% range 7% to 26%" in note and "against 16.4% of all stays" in note
    assert "does not mean this patient will be readmitted" in note


def test_other_tasks_and_missing_files_get_no_note(monkeypatch):
    _fake(monkeypatch, precision={"mean": 0.164, "ci_low": 0.066, "ci_high": 0.261})
    assert model_info.flag_note("deterioration") is None
    _fake(monkeypatch, precision=None)                       # file without the xgboost/C entry
    assert model_info.flag_note("readmission") is None


def test_with_flag_note_keeps_the_stored_note_and_adds_the_sentence(monkeypatch):
    _fake(monkeypatch, precision={"mean": 0.164, "ci_low": 0.066, "ci_high": 0.261})
    out = model_info.with_flag_note("readmission", "Risk bands are not shown for this model.")
    assert out.startswith("Risk bands are not shown for this model. Above the cut-off")
    assert model_info.with_flag_note("readmission", None).startswith("Above the cut-off")
    assert model_info.with_flag_note("deterioration", "In cross-validation, 5.6% had the event.") == "In cross-validation, 5.6% had the event."


def test_real_result_files_give_a_note():
    model_info.reset_cache()
    note = model_info.flag_note("readmission")
    assert note and "of all stays" in note
