import { describe, expect, it } from "vitest";
import type { StayRow } from "@/api/types";
import { alertText, bandTone, deteriorationBadge, flagLabel, flagTone, news2Tone, readmissionBadge, timesAverage } from "./risk";

const base: StayRow = {
  stay_id: 1, patient_id: 1, stay_number: 1, n_stays: 1, age: 70, sex: "F", care_unit: "MICU", status: "in_icu", source: "dataset_replay",
  hours_in_icu: 30, deterioration: null, readmission: null, news2: null, open_alerts: 0,
};

describe("tones", () => {
  it("maps bands, flags and NEWS2 bands", () => {
    expect(bandTone("High")).toBe("High");
    expect(flagTone("Flagged")).toBe("Flagged");
    expect(flagTone("Not flagged")).toBe("Clear");
    expect(news2Tone("Medium")).toBe("Moderate");
  });
});

describe("deteriorationBadge", () => {
  it("shows the band and percent when there is a prediction", () => {
    const row: StayRow = { ...base, deterioration: { risk: 0.06, risk_percent: 6, band: "High", above_alert_threshold: true, delta_percent_points: 1, made_at: "x", hours_since_icu_admit: 30 } };
    expect(deteriorationBadge(row).badge).toMatchObject({ tone: "High", label: "High", percent: 6 });
  });
  it("explains an empty cell by the stay's status", () => {
    expect(deteriorationBadge(base)).toEqual({ badge: null, empty: "First prediction at hour 6" });
    expect(deteriorationBadge({ ...base, status: "discharged" }).empty).toBe("Stay ended");
    expect(deteriorationBadge({ ...base, status: "not_started" }).empty).toBe("Not started");
  });
});

describe("readmissionBadge", () => {
  it("is pending until discharge and not applicable after an ICU death", () => {
    expect(readmissionBadge(base).label).toBe("Pending");
    expect(readmissionBadge({ ...base, readmission: { status: "pending", risk_percent: null, flag: null } }).label).toBe("Pending");
    expect(readmissionBadge({ ...base, readmission: { status: "not_applicable", risk_percent: null, flag: null } }).label).toBe("Not applicable");
  });
  it("shows the flag and percent when available", () => {
    const b = readmissionBadge({ ...base, readmission: { status: "available", risk_percent: 33.2, flag: "Flagged" } });
    expect(b).toMatchObject({ tone: "Flagged", label: "Above cut-off", percent: 33.2 });
    expect(b.title).toMatch(/not a prediction/);
  });
});

describe("timesAverage", () => {
  it("says how many times the average", () => {
    expect(timesAverage(9.3, 4.4)).toBe("2.1× the average");
  });
  it("says 'about the average' within 5 percent", () => {
    expect(timesAverage(4.5, 4.4)).toBe("about the average");
  });
  it("is null when the average is unknown or zero", () => {
    expect(timesAverage(5, null)).toBeNull();
    expect(timesAverage(5, 0)).toBeNull();
  });
});

describe("readmission wording", () => {
  it("says Above / Below cut-off on screen while the API keeps Flagged / Not flagged", () => {
    expect(flagLabel("Flagged")).toBe("Above cut-off");
    expect(flagLabel("Not flagged")).toBe("Below cut-off");
  });
  it("shows Below cut-off for a stay that is not flagged, with no tooltip", () => {
    const row: StayRow = { ...base, status: "discharged", readmission: { status: "available", risk_percent: 9.1, flag: "Not flagged" } };
    expect(readmissionBadge(row)).toMatchObject({ tone: "Clear", label: "Below cut-off", percent: 9.1, title: undefined });
  });
  it("words a readmission alert the same way whatever text was stored", () => {
    const old = { alert_type: "readmission_flag", message: "Readmission risk flagged at ICU discharge (21.0%).", risk_percent: 21 };
    expect(alertText(old)).toBe("Readmission score above the screening cut-off at ICU discharge (21.0%).");
    const det = { alert_type: "deterioration_high", message: "Deterioration risk entered the High band (6.2%).", risk_percent: 6.2 };
    expect(alertText(det)).toBe(det.message);
  });
});
