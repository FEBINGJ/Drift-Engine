# Problem statement

Organisations such as colleges, companies and institutions give accounts and credentials to many users,
but each system logs activity in its own way, and few can tell when an account starts behaving differently
from its owner's normal pattern. A stolen credential, a shared login, or an insider misusing access still
looks authorised. Fixed rules miss gradual changes, flag harmless ones, and detect late.

Organisations lack a **platform-independent, privacy-conscious way** to learn each user's normal behaviour,
detect abnormal drift early, and give administrators clear, explainable alerts they can act on.

## Proposed solution

A standalone **behaviour drift detection engine** with an admin dashboard. Any organisation sends user
activity events in one standard format. The engine learns each user's normal, detects drift from it,
produces a risk score with contributing factors, and alerts that organisation's admin. The admin marks
Safe or Suspicious, and can trigger a lock through the client's own system.

The engine cannot lock accounts by itself. When the admin presses Lock, it sends a callback (webhook or API
call) to the client's system, which performs the lock.

## Method

The risk model is trained with federated learning: each organisation trains on its own data and shares only
model weights with an aggregator (FedAvg). Federated model: a PyTorch autoencoder trained on normal behaviour.
Isolation Forest and XGBoost are kept as comparison baselines.
