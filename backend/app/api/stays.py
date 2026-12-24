"""The stay endpoints (Phase 7 Part E; API contract 7.4 to 7.9). Any signed-in user may read.

    GET /stays                      the patient list (search, filters, sort, paging)
    GET /stays/{id}                 header, current predictions and scores
    GET /stays/{id}/vitals          vital-sign series          GET /stays/{id}/labs    lab series
    GET /stays/{id}/risk            full explanation of one prediction
    GET /stays/{id}/predictions     prediction history (no explanations)

Everything is filtered by the stay's clock (docs/api_contract.md section 4): a record that is later than "now" does not exist as far
as these endpoints are concerned.
"""
from typing import Literal, Optional, Union

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.api.errors import ApiError
from backend.app.api.helpers import StayId, audit_view, not_found, percent, stay_view_or_404
from backend.app.db import models as m
from backend.app.db.session import get_db
from backend.app.schemas import reading as r
from backend.app.services import clock, model_info, series
from backend.app.services.stay_views import AVAILABLE, NOT_APPLICABLE, PredLite, StayView, load_views, news2_band

router = APIRouter(prefix="/stays", tags=["stays"])
TaskName = Literal["deterioration", "readmission"]
SORT_FIELDS = ("deterioration_risk", "open_alerts", "hours_in_icu", "patient_id")
PENDING_TEXT = "Calculated at ICU discharge."
DIED_TEXT = "The patient died in the ICU, so a readmission cannot happen."


# ------------------------------------------------------------------ building blocks
def _brief_deterioration(view: StayView) -> Optional[r.DeteriorationBrief]:
    d = view.deterioration
    if d is None:
        return None
    return r.DeteriorationBrief(risk=round(d.risk, 4), risk_percent=d.risk_percent, band=d.band, above_alert_threshold=d.above_alert_threshold,
                                delta_percent_points=view.delta_percent_points, made_at=clock.iso(d.made_at),
                                hours_since_icu_admit=round(d.hours_since_icu_admit, 1))


def _brief_readmission(view: StayView) -> Optional[r.ReadmissionBrief]:
    status = view.readmission_status
    if status is None:
        return None
    if status == AVAILABLE:
        return r.ReadmissionBrief(status=status, risk_percent=view.readmission.risk_percent, flag=view.readmission.flag)
    return r.ReadmissionBrief(status=status, risk_percent=None, flag=None)


def _brief_news2(view: StayView) -> Optional[r.News2Brief]:
    return None if view.news2 is None else r.News2Brief(value=view.news2, band=news2_band(view.news2))


def row_from_view(view: StayView) -> r.StayRow:
    s = view.stay
    return r.StayRow(stay_id=s.stay_id, patient_id=s.patient_id, stay_number=s.stay_number, n_stays=view.n_stays,
                     age=view.patient.age, sex=view.patient.sex, care_unit=s.care_unit, status=view.status, source=s.source,
                     hours_in_icu=view.hours_in_icu, deterioration=_brief_deterioration(view),
                     readmission=_brief_readmission(view), news2=_brief_news2(view), open_alerts=view.open_alerts)


def _band_note(db: Session, prediction_id: int) -> Optional[str]:
    explanation = db.scalar(select(m.Prediction.explanation).where(m.Prediction.prediction_id == prediction_id))
    return (explanation or {}).get("band_note")


def _current(db: Session, task: str, pred: PredLite, delta: Optional[float]) -> dict:
    """The fields shared by the stay page's deterioration and (available) readmission objects."""
    return dict(prediction_id=pred.prediction_id, task=task, made_at=clock.iso(pred.made_at),
                hours_since_icu_admit=round(pred.hours_since_icu_admit, 1), risk=round(pred.risk, 4), risk_percent=pred.risk_percent,
                average_risk_percent=model_info.average_risk_percent(task), band=pred.band,
                band_note=model_info.with_flag_note(task, _band_note(db, pred.prediction_id)), above_alert_threshold=pred.above_alert_threshold, flag=pred.flag,
                delta_percent_points=delta, model_source=pred.model_source)


def _readmission_detail(db: Session, view: StayView) -> Optional[Union[r.ReadmissionAvailable, r.ReadmissionMessage]]:
    status = view.readmission_status
    if status is None:
        return None
    if status == AVAILABLE:
        return r.ReadmissionAvailable(**_current(db, "readmission", view.readmission, None))
    return r.ReadmissionMessage(status=status, message=DIED_TEXT if status == NOT_APPLICABLE else PENDING_TEXT)


def _scores(view: StayView) -> Optional[r.Scores]:
    source = view.score_source
    if source is None:                       # started, but no prediction yet (the first comes at hour 6): nothing to show
        return r.Scores(news2=None, mews=None)
    at = clock.iso(source.made_at)
    return r.Scores(news2=None if source.news2 is None else r.News2Score(value=source.news2, band=news2_band(source.news2), computed_at=at),
                    mews=None if source.mews is None else r.MewsScore(value=source.mews, computed_at=at))


def _replay_step(db: Session) -> int:
    state = db.get(m.ReplayState, 1)
    return 0 if state is None else state.replay_step


# ------------------------------------------------------------------ GET /stays
def _sort_value(view: StayView, field: str):
    if field == "deterioration_risk":
        return None if view.deterioration is None else view.deterioration.risk
    if field == "open_alerts":
        return view.open_alerts
    if field == "hours_in_icu":
        return view.hours_in_icu
    return view.stay.patient_id


def parse_sort(sort: str) -> tuple[str, bool]:
    """'-deterioration_risk' -> ('deterioration_risk', descending). Anything else is a 422."""
    descending = sort.startswith("-")
    field = sort[1:] if descending else sort
    if field not in SORT_FIELDS:
        raise ApiError(422, f"sort must be one of {', '.join(SORT_FIELDS)}, optionally with a minus sign in front.", code="validation_error",
                       details=[{"field": "sort", "problem": "not_allowed", "allowed": list(SORT_FIELDS)}])
    return field, descending


@router.get("", response_model=r.StayPage)
def list_stays(q: Optional[str] = Query(None, pattern=r"^\d{1,19}$", description="patient id, starts with"),
               status: Optional[Literal["not_started", "in_icu", "discharged"]] = None,
               band: Optional[Literal["Low", "Moderate", "High"]] = Query(None, description="current deterioration band"),
               care_unit: Optional[str] = Query(None, max_length=80),
               alerts_open: Optional[bool] = Query(None, description="true: only stays with open alerts"),
               sort: str = Query("-deterioration_risk", description=f"one of {', '.join(SORT_FIELDS)}; a minus sign means descending"),
               page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               db: Session = Depends(get_db), _user: m.User = Depends(get_current_user)):
    field, descending = parse_sort(sort)
    views = load_views(db)
    if q:
        views = [v for v in views if str(v.stay.patient_id).startswith(q)]
    if status:
        views = [v for v in views if v.status == status]
    if band:
        views = [v for v in views if v.deterioration is not None and v.deterioration.band == band]
    if care_unit:
        views = [v for v in views if v.stay.care_unit == care_unit]
    if alerts_open:
        views = [v for v in views if v.open_alerts > 0]
    # Stays without a value (no prediction yet, or discharged) go last in both directions; ties keep the stay-id order.
    valued = [v for v in views if _sort_value(v, field) is not None]
    missing = [v for v in views if _sort_value(v, field) is None]
    valued.sort(key=lambda v: _sort_value(v, field), reverse=descending)       # sorted() is stable: equal values keep stay-id order
    ordered = valued + missing
    start = (page - 1) * page_size
    return r.StayPage(items=[row_from_view(v) for v in ordered[start:start + page_size]], page=page, page_size=page_size, total=len(ordered))


# ------------------------------------------------------------------ GET /stays/{id}
def stay_header(db: Session, view: StayView) -> r.StayHeader:
    """The stay's header as the stay page shows it (also used by the discharge answer)."""
    s, dataset = view.stay, view.stay.source == "dataset_replay"
    return r.StayHeader(stay_id=s.stay_id, patient_id=s.patient_id, stay_number=s.stay_number, n_stays=view.n_stays,
                        age=view.patient.age, sex=view.patient.sex, care_unit=s.care_unit, status=view.status, source=s.source,
                        intime=clock.iso(s.intime), outtime=clock.iso(s.outtime) if view.status == clock.DISCHARGED else None,
                        hours_in_icu=view.hours_in_icu, as_of=clock.iso(view.now),
                        replay_time=clock.iso(s.replay_time) if dataset else None, replay_step=_replay_step(db) if dataset else None)


@router.get("/{stay_id}", response_model=r.StayDetail)
def stay_detail(stay_id: int = StayId, db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    view = stay_view_or_404(db, user, stay_id)
    s = view.stay
    started = view.status != clock.NOT_STARTED
    siblings = sorted((v for v in load_views(db, db.scalars(select(m.Stay.stay_id).where(
        m.Stay.patient_id == s.patient_id, m.Stay.stay_id != s.stay_id)).all())), key=lambda v: v.stay.stay_number)
    det = view.deterioration
    result = r.StayDetail(stay=stay_header(db, view), other_stays=[r.OtherStay(stay_id=v.stay.stay_id, stay_number=v.stay.stay_number, status=v.status)
                                                                    for v in siblings],
                          deterioration=r.PredictionCurrent(**_current(db, "deterioration", det, view.delta_percent_points)) if det else None,
                          readmission=_readmission_detail(db, view), scores=_scores(view) if started else None)
    audit_view(db, user, f"stay:{stay_id}")
    return result


# ------------------------------------------------------------------ vitals and labs
@router.get("/{stay_id}/vitals", response_model=r.VitalsOut)
def stay_vitals(stay_id: int = StayId, hours: str = Query("48", description="a number of hours (above 0, up to 240) or 'all'"),
                db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    shown, window = series.parse_window(hours, "48")
    view = stay_view_or_404(db, user, stay_id)
    result = r.VitalsOut(stay_id=stay_id, window_hours=shown, as_of=clock.iso(view.now),
                         series=series.vitals_series(db, view.stay, view.now, window), flags=series.device_flags(db, view.stay, view.now))
    audit_view(db, user, f"stay:{stay_id}")
    return result


@router.get("/{stay_id}/labs", response_model=r.LabsOut)
def stay_labs(stay_id: int = StayId, hours: str = Query("all", description="a number of hours (above 0, up to 240) or 'all'"),
              db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    shown, window = series.parse_window(hours, "all")
    view = stay_view_or_404(db, user, stay_id)
    result = r.LabsOut(stay_id=stay_id, window_hours=shown, as_of=clock.iso(view.now),
                       series=series.labs_series(db, view.stay, view.now, window))
    audit_view(db, user, f"stay:{stay_id}")
    return result


# ------------------------------------------------------------------ risk explanation and history
def _visible_predictions(task: str, stay_id: int):
    """A query for the stay's predictions that its clock has already reached (needs the join with Stay)."""
    return (select(m.Prediction).join(m.Stay, m.Stay.stay_id == m.Prediction.stay_id)
            .where(m.Prediction.stay_id == stay_id, clock.visible_prediction_filter(task)))


def _why_missing(view: StayView, task: str, wanted_id: Optional[int]) -> str:
    if wanted_id is not None:
        return "Prediction not found."
    if view.status == clock.NOT_STARTED:
        return "The stay has not started yet."
    if task == "readmission":
        return DIED_TEXT if view.readmission_status == NOT_APPLICABLE else "Readmission risk is calculated at ICU discharge."
    return "No deterioration prediction is available yet (the first one is made 6 hours after ICU admission)."


@router.get("/{stay_id}/risk", response_model=r.RiskOut)
def stay_risk(task: TaskName = Query(..., description="deterioration or readmission"),
              prediction_id: Optional[int] = Query(None, ge=1, le=9_223_372_036_854_775_807, description="an earlier prediction of this stay"),
              stay_id: int = StayId, db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    view = stay_view_or_404(db, user, stay_id)
    query = _visible_predictions(task, stay_id)
    query = query.where(m.Prediction.prediction_id == prediction_id) if prediction_id is not None else query.order_by(m.Prediction.made_at.desc())
    pred = db.scalars(query.limit(1)).first()
    if pred is None:
        raise not_found(db, user, f"stay:{stay_id}", _why_missing(view, task, prediction_id))
    ex = pred.explanation
    result = r.RiskOut(
        prediction_id=pred.prediction_id, task=task, made_at=clock.iso(pred.made_at), hours_since_icu_admit=round(pred.hours_since_icu_admit, 1),
        risk=round(pred.risk, 4), risk_percent=percent(pred.risk), average_risk_percent=model_info.average_risk_percent(task), band=pred.band,
        band_note=model_info.with_flag_note(task, ex.get("band_note")), above_alert_threshold=pred.above_alert_threshold,
        flag=(("Flagged" if pred.above_alert_threshold else "Not flagged") if task == "readmission" else None),
        model_source=pred.model_source, raw_score=pred.raw_score, base_score=ex["base_score"], factors=ex["factors"], groups=ex["groups"],
        rest=ex["rest"], narrative=ex["narrative"], reading_guide=ex["reading_guide"], warnings=ex["warnings"],
        model_info=model_info.model_info(task))
    audit_view(db, user, f"stay:{stay_id}")
    return result


@router.get("/{stay_id}/predictions", response_model=r.HistoryOut)
def stay_predictions(task: TaskName = Query("deterioration"), stay_id: int = StayId, db: Session = Depends(get_db),
                     user: m.User = Depends(get_current_user)):
    stay_view_or_404(db, user, stay_id)
    p = m.Prediction
    rows = db.execute(select(p.prediction_id, p.made_at, p.hours_since_icu_admit, p.risk, p.band, p.above_alert_threshold, p.news2,
                             p.model_source).join(m.Stay, m.Stay.stay_id == p.stay_id)
                      .where(p.stay_id == stay_id, clock.visible_prediction_filter(task)).order_by(p.made_at.desc())).all()
    items = [r.HistoryItem(prediction_id=x.prediction_id, made_at=clock.iso(x.made_at), hours_since_icu_admit=round(x.hours_since_icu_admit, 1),
                           risk_percent=percent(x.risk), band=x.band,
                           flag=(("Flagged" if x.above_alert_threshold else "Not flagged") if task == "readmission" else None),
                           above_alert_threshold=x.above_alert_threshold, news2=x.news2, model_source=x.model_source) for x in rows]
    audit_view(db, user, f"stay:{stay_id}")
    return r.HistoryOut(stay_id=stay_id, task=task, items=items)
