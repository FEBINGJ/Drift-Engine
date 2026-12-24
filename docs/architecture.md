# Architecture

## Layers

1. **Ingestion**: CSV upload, REST API, adapters. Every source is converted to the common event format.
2. **Storage**: events, user profiles, alerts, organisations (PostgreSQL).
3. **Feature engine**: per-user daily summaries (counts per event type, time-of-day pattern, new devices or IPs,
   failure rate, after-hours share).
4. **Baseline and drift engine**: learns each user's normal, scores deviation, compares with the peer group.
5. **Risk and explanation**: 0 to 100 risk score, plus the top behaviours that changed.
6. **Alert and action service**: alerts, notifications, Safe / Suspicious / Lock, callbacks.
7. **Feedback loop**: admin verdicts tune thresholds.
8. **Admin dashboard**.

## Two scoring layers

- **Layer 1, personal baseline**: each user's normal per behaviour, and how far recent days deviate.
  This supplies the contributing factors.
- **Layer 2, risk model**: looks at all deviations together and outputs the risk score. Main model: federated
  autoencoder (reconstruction error is the score, per-feature error gives the factors).
  Baselines: Isolation Forest, XGBoost.

## Peer-group check

Compare each user's drift with their peer group (same class or department). If everyone shifts in exam week,
that is harmless population-wide drift. If only one user shifts, it is suspicious.

## Federated learning

Stays local: raw events, personal baselines, alerts. Shared: model weights only.
Each organisation fine-tunes the global model locally and keeps its own alert threshold.

## Independence rule

`engine/` never imports from `backend/`.
