"""Learned risk models (Phase 4): PyTorch autoencoder (main model) and Isolation Forest / XGBoost (comparison).

representation  turns feature tables into the two model inputs ("raw" and "personal")
splits          the time-based train / validation / test split
autoencoder     the PyTorch autoencoder (torch is imported only when a model is built)
baselines       Isolation Forest and XGBoost (scikit-learn / xgboost are imported only when used)
explain         per-family contributing factors from the autoencoder's reconstruction error
"""
