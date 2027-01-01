# Federated learning (Phase 5)

Code: `engine/federated/`. Scripts: `scripts/phase5/`. Runbook: `docs/phase-5-runbook.md`.

## What is federated

The Phase 4 autoencoder on the personal-deviation input (62 columns, 34,766 weights with the default settings). Each organisation holds its own user-days.
Per round: the server sends the global weights; each organisation trains `local-epochs` epochs (Adam, learning rate 1e-3, batch 512)
on its own training days and returns its weights and its number of days; the server forms the average weighted by those numbers
(`FedAvg`). After every round the organisations also report the global model's error on their own validation days; the server
averages these (weighted by days) and the round with the lowest value is kept.

## Modules

| File | Role |
|---|---|
| `client.py` | `OrgClient`: handles Flower `train` and `evaluate` messages for one organisation. Keeps its data private; returns weights and numbers only. The model object persists between rounds so its shuffling differs each round. |
| `strategy.py` | `TrackingFedAvg`: Flower's `FedAvg`, plus a memory of every round's global weights. |
| `simulation.py` | `LocalGrid` (in-process Flower `Grid`), the privacy guard, the communication log, `run_federated`. |
| `personalise.py` | `fine_tune` (small learning rate, early stopping on the organisation's validation days, keeps the global model unless the fine-tuned one has a lower validation error) and `validation_threshold`. |
| `compare.py` | `org_percentile`, `relative_to_threshold`, `summarise`: the equal-budget and deployable evaluation views. |

## What is Flower and what is ours

Flower's: the strategy (`flwr.serverapp.strategy.FedAvg`), `Message`, `RecordDict`, `ArrayRecord`, `MetricRecord`, `ConfigRecord`, the
weighting by `num-examples`, the round loop (`Strategy.start`). Ours: the organisations' training code, and the `Grid` that delivers
messages in memory (Flower's other options are a network deployment or the Ray-based simulator).

## Privacy guard

`LocalGrid` checks every message in both directions:

- allowed records: server to organisation `arrays`, `config` (only `server-round` and `local-epochs`); organisation to server
  `arrays`, `metrics`;
- `arrays` must be float32, have exactly the shapes of the model's weights, and be encoded without extra bytes;
- metrics must be among `num-examples`, `train_loss`, `eval_loss`, each a finite number (`num-examples` a whole number from 1 to
  100 million, the losses not negative);
- each organisation receives its own copy of the server's message, so one organisation's code cannot alter what another receives.

A violation raises `PrivacyViolation` (tested with an extra table, a wrong-shaped array, a float64 array, hidden trailing bytes, an
unknown or huge metric, and a tampered config). The guard is a sanity check of the code path and of the code that was
written. It is not a security proof: it does not show that weights cannot leak information about the data (see limits).

## Evaluation

Scores of local, federated, fine-tuned and centralised models are on different scales. See `compare.py` for the two views:
equal budget (per-organisation percentile, pooled) and deployable (per-organisation threshold from validation days).
`engine.evaluation.metrics.evaluate_detector` gained an optional fixed `threshold`.

## Limits

IID-ish organisations (slices of one company), a handful of insiders, no network behaviour, no privacy attack, no differential
privacy or secure aggregation, fixed hyper-parameters (not tuned for the federated case).
