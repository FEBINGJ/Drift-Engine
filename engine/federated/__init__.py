"""Federated learning (Phase 5): each organisation trains the autoencoder on its own data; only weights are shared.

simulation   LocalGrid (an in-process stand-in for Flower's network), the privacy guard, the communication log, run_federated
client       OrgClient: one organisation's training and evaluation, written as Flower message handlers
strategy     FedAvg (Flower's own strategy) with the per-round global model remembered
personalise  local fine-tuning of the global model, and an organisation's alert threshold from its own validation days
compare      the local-only / federated / centralised comparison on the same test days
"""
