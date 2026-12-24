"""The endpoints for new ("live") patients (Phase 7 Part F; API contract D12, D13, 7.13 and 7.14). Clinician or admin.

    POST /patients                  add a patient (one call: patient + stay + first measurements + first prediction + alert)
    POST /stays/{id}/vitals         add vital signs to a live stay      -> new prediction
    POST /stays/{id}/labs           add lab results to a live stay      -> new prediction
    POST /stays/{id}/discharge      end a live stay                     -> readmission risk

Every call is ONE database transaction: the rows, the prediction, the alert and the audit row are saved together at the end, or (on any
refusal or error) not at all. A stay from the demo dataset answers 409 to the three stay calls.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import require_role
from backend.app.api.errors import ApiError
from backend.app.api.helpers import StayId, record, refuse
from backend.app.api.alerts import alert_out
from backend.app.api.stays import stay_header
from backend.app.db import models as m
from backend.app.db.session import get_db
from backend.app.schemas import reading as r
from backend.app.schemas.actions import (DischargeIn, DischargeOut, LabsEntryIn, MeasurementResult, NewPatientBrief, NewPatientIn, NewPatientOut,
                                         NewStayBrief, VitalsEntryIn)
from backend.app.services import clock, live_stays, model_info
from backend.app.services.stay_views import load_view

router = APIRouter(tags=["live patients"])
CLINICIAN = require_role("clinician", "admin")


def _band_text(prediction: m.Prediction) -> str:
    return (prediction.explanation or {}).get("band_note") or ""


def _current(prediction: m.Prediction, delta) -> r.PredictionCurrent:
    return r.PredictionCurrent(
        prediction_id=prediction.prediction_id, task="deterioration", made_at=clock.iso(prediction.made_at),
        hours_since_icu_admit=round(prediction.hours_since_icu_admit, 1), risk=round(prediction.risk, 4), risk_percent=round(100 * prediction.risk, 1),
        average_risk_percent=model_info.average_risk_percent("deterioration"), band=prediction.band, band_note=_band_text(prediction),
        above_alert_threshold=prediction.above_alert_threshold, flag=None, delta_percent_points=delta, model_source=prediction.model_source)


def _measurement_result(db: Session, stay: m.Stay, outcome: live_stays.Outcome) -> dict:
    return dict(deterioration=_current(outcome.prediction, outcome.delta_percent_points), warnings=outcome.warnings,
                alert=None if outcome.alert is None else alert_out(outcome.alert, stay.patient_id, None))


@router.post("/patients", response_model=NewPatientOut, status_code=201)
def add_patient(body: NewPatientIn, db: Session = Depends(get_db), user: m.User = Depends(CLINICIAN)):
    basic = body.basic
    try:
        patient, stay, outcome = live_stays.create_patient(db, age=basic.age, sex=basic.sex, care_unit=basic.care_unit,
                                                           admission_time=basic.admission_time, vitals=body.vitals, labs=body.labs)
    except ApiError as err:
        raise refuse(db, user, "patient.create", None, err)
    record(db, user, "patient.create", f"patient:{patient.patient_id}")
    return NewPatientOut(patient=NewPatientBrief(patient_id=patient.patient_id, age=patient.age, sex=patient.sex),
                         stay=NewStayBrief(stay_id=stay.stay_id, stay_number=stay.stay_number, status=clock.IN_ICU, source=stay.source,
                                           care_unit=stay.care_unit, intime=clock.iso(stay.intime)),
                         **_measurement_result(db, stay, outcome))


@router.post("/stays/{stay_id}/vitals", response_model=MeasurementResult, status_code=201)
def add_vitals(body: VitalsEntryIn, stay_id: int = StayId, db: Session = Depends(get_db), user: m.User = Depends(CLINICIAN)):
    try:
        stay, outcome = live_stays.record_vitals(db, stay_id, body.time, body.vitals)
    except ApiError as err:
        raise refuse(db, user, "measurement.create", f"stay:{stay_id}", err)
    record(db, user, "measurement.create", f"stay:{stay_id}")
    return MeasurementResult(**_measurement_result(db, stay, outcome))


@router.post("/stays/{stay_id}/labs", response_model=MeasurementResult, status_code=201)
def add_labs(body: LabsEntryIn, stay_id: int = StayId, db: Session = Depends(get_db), user: m.User = Depends(CLINICIAN)):
    try:
        stay, outcome = live_stays.record_labs(db, stay_id, body.time, body.labs)
    except ApiError as err:
        raise refuse(db, user, "measurement.create", f"stay:{stay_id}", err)
    record(db, user, "measurement.create", f"stay:{stay_id}")
    return MeasurementResult(**_measurement_result(db, stay, outcome))


@router.post("/stays/{stay_id}/discharge", response_model=DischargeOut, status_code=201)
def discharge(body: DischargeIn, stay_id: int = StayId, db: Session = Depends(get_db), user: m.User = Depends(CLINICIAN)):
    try:
        stay, prediction, alert, warnings = live_stays.discharge(db, stay_id, body.time)
    except ApiError as err:
        raise refuse(db, user, "stay.discharge", f"stay:{stay_id}", err)
    view = load_view(db, stay_id)
    result = DischargeOut(
        stay=stay_header(db, view),
        readmission=r.ReadmissionAvailable(
            prediction_id=prediction.prediction_id, task="readmission", made_at=clock.iso(prediction.made_at),
            hours_since_icu_admit=round(prediction.hours_since_icu_admit, 1), risk=round(prediction.risk, 4), risk_percent=round(100 * prediction.risk, 1),
            average_risk_percent=model_info.average_risk_percent("readmission"), band=None, band_note=model_info.with_flag_note("readmission", _band_text(prediction)),
            above_alert_threshold=prediction.above_alert_threshold, flag="Flagged" if prediction.above_alert_threshold else "Not flagged",
            delta_percent_points=None, model_source=prediction.model_source),
        warnings=warnings, alert=None if alert is None else alert_out(alert, stay.patient_id, None))
    record(db, user, "stay.discharge", f"stay:{stay_id}")
    return result
