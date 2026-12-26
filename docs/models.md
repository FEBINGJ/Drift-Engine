# Models (Phase 4)

Code: `engine/models/`. Scripts: `scripts/phase4/`. Runbook: `docs/phase-4-runbook.md`.

## Inputs (`representation.py`)

Both are built from the active user-days that Phase 3 scores (`scored == 1`), so every model and the Phase 3 engine are judged
on the same days.

| Input | Columns | Meaning |
|---|---|---|
| raw | one per behaviour feature (31 for CERT, 27 for Workspace) | `log(1 + x)` for counts, sizes and rare events; then `(x - mean) / spread` using **training days only**; clipped to ±10; missing becomes 0 |
| personal | spike block + drift block (62 for CERT) | the Phase 3 per-feature deviation from the user's own baseline, peer-adjusted, direction rule applied (only increases count; `first_logon_hour` both ways), capped at 10, divided by 10, then square-rooted |

`build_frame(features, cfg, profile)` runs the Phase 3 steps up to the per-feature numbers and keeps them. A test proves that
grouping them the Phase 3 way reproduces Phase 3's `spike_raw` exactly, and another that they have no look-ahead.

## Split (`splits.py`)

`make_split(dates, test_frac=0.4, val_frac=0.15)`: one calendar cutoff for everybody. Train, then validation (early stopping),
then test. Dates compare as ISO text.

## Autoencoder (`autoencoder.py`)

`n -> 128 -> 64 -> 16 -> 64 -> 128 -> n`, ReLU between layers (none on the 16-number summary or the output), MSE, Adam (lr 1e-3, weight decay 1e-5), batch 512, up to 100
epochs, stop after 10 epochs without a better validation loss and restore the best epoch. Fixed seeds: the same seed gives the same
model (tested). Score = mean squared reconstruction error.

Federated hooks used by Phase 5: `get_parameters()` (list of numpy arrays), `set_parameters(list)` (checks the shapes),
`fit(X, X_val, epochs=local_epochs, init_params=global_weights)`. `save` / `load` keep the config with the weights.

## Explanations (`explain.py`)

The score splits exactly into the input columns. Columns are summed into the Phase 3 families; `top_factors` returns the top 3
families with at least 5% of the error as JSON (for the personal input only the part where the day was higher than expected counts): `feature, group, signal, share, value, expected`. `expected` is what the model
rebuilt: "what a day like this would normally look like".

## Baselines (`baselines.py`)

- **Isolation Forest**: 200 trees, `max_samples = min(4096, rows)`, unsupervised.
- **XGBoost**: 300 trees, depth 4, learning rate 0.05, positives weighted by `neg/pos` (at most 200). Trained on training-period
  days only. Raises a clear error when the training period has fewer than 10 malicious days.

## Evaluation

`engine/evaluation/metrics.py` (unchanged from Phase 3): day AUC, average precision, and alert-level results at an alert budget.
Phase 4 evaluates on the test days only; delay is measured from the first window day inside the test period.

## Not done here (later phases)

Federated training and personalisation (Phase 5), percentile risk and the admin-facing alert objects (Phase 7), SHAP for the
tree models (optional, Phase 9), the local / federated / centralised comparison (Phase 9).
