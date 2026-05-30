# Drift Analysis — Training, Dataset & Results

## Overview

SentryAI uses a two-stage anomaly detection pipeline trained on the **CERT Insider Threat Dataset r1**. The first stage detects point anomalies (unusual feature values at a single point in time). The second stage, drift analysis, detects whether a user's behaviour has shifted away from the population norm — catching slow-burn insider threats that evade threshold-based rules.

---

## Dataset — CERT Insider Threat Dataset r1

**Source:** Carnegie Mellon University CERT Division via KiltHub
**Size:** ~83 MB (smallest release in the CERT series)
**Period:** January 2010 – November 2010 (~11 months)
**Users:** 1,000 synthetic employees
**Nature:** Entirely benign — r1 contains no malicious users, making it ideal as a normal-behaviour baseline

### Files Used

| File | Rows | Description |
|---|---|---|
| `logon.csv` | 849,579 | Login/logout events with timestamp, user, PC, activity type |
| `http.csv` | 3,451,665 | Web browsing events — URL, user, PC (no header row) |
| `device.csv` | 65,000+ | USB/removable device events (not used in current model) |

### Key Characteristics of r1
- All users follow normal 9–5 working patterns
- Failed logins: 0 (r1 has no brute-force activity)
- Sensitive URL access: rare (only coincidental keyword matches)
- Average logins per user: ~850 over 11 months
- Average HTTP events per user: ~3,450 over 11 months

---

## Feature Engineering

Each user is represented as a **13-dimensional feature vector** aggregated over their full history:

| # | Feature | Source | Description |
|---|---|---|---|
| 0 | `login_count` | logon.csv | Total successful logins |
| 1 | `failed_logins` | logon.csv | Failed login attempts (0 in r1) |
| 2 | `unique_ips` | logon.csv | Distinct PCs/IPs logged in from |
| 3 | `off_hours` | logon.csv | Logins outside 07:00–20:00 |
| 4 | `fail_rate` | derived | failed_logins / total logins |
| 5 | `file_count` | http.csv | Total file/URL accesses |
| 6 | `sensitive_count` | http.csv | Accesses matching sensitive keywords |
| 7 | `delete_count` | http.csv | Delete actions (0 in r1) |
| 8 | `sensitive_rate` | derived | sensitive_count / file_count |
| 9 | `cmd_count` | synthetic | Total commands executed |
| 10 | `suspicious_count` | synthetic | Commands matching suspicious patterns |
| 11 | `unique_commands` | synthetic | Distinct commands used |
| 12 | `suspicious_rate` | derived | suspicious_count / cmd_count |

> **Note:** Command features (9–12) are synthetically generated from login activity using a beta distribution (beta(0.5, 15)) for suspicious rate, simulating realistic low-frequency malicious command patterns. CERT r1 does not include command logs.

### Sensitive URL Keywords
`wikileaks, dropbox, salary, confidential, secret, password, credential, token, financial, job, linkedin, indeed, glassdoor, monster.com, spy, leak`

---

## Model Training

Training is performed inside the Docker container using `retrain_from_cert.py` to ensure sklearn version consistency (1.4.2).

### Stage 1 — Isolation Forest

```
IsolationForest(
    n_estimators = 300,
    contamination = 0.05,   # expect ~5% anomalous users
    max_features  = 1.0,
    random_state  = 42,
    n_jobs        = -1
)
```

- Input: `RobustScaler`-normalised 13-dim feature vectors
- Output: anomaly score (decision_function), normalised to 0–100 risk
- Scoring: `(hi - raw) / (hi - lo) × 100` — higher score = more anomalous
- Training time: ~0.4s on 1,000 users

### Stage 2 — Autoencoder (MLPRegressor)

```
MLPRegressor(
    hidden_layer_sizes = (32, 16, 6, 16, 32),   # bottleneck at 6
    activation         = 'relu',
    solver             = 'adam',
    learning_rate_init = 0.001,
    max_iter           = 500,
    early_stopping     = True,
    validation_fraction = 0.1
)
```

- Input: log1p-transformed → p99-clipped → `RobustScaler`-normalised features
- Trained as an autoencoder: input = output (reconstruction task)
- Anomaly score: percentile rank of reconstruction MSE vs training distribution
- Training time: ~0.7s on 1,000 users

### Ensemble Scoring

```
risk_score = 0.4 × IF_score + 0.6 × AE_score
```

The autoencoder receives higher weight (0.6) because it captures correlated feature patterns that the Isolation Forest misses.

---

## Drift Detection

Drift detection uses **population-based Z-scores** rather than individual time-series comparison. This works with the existing all-time feature aggregates without requiring daily snapshots.

### Method

For each feature `i`:
```
z_i = (user_value_i - population_median_i) / population_IQR_i
```

Where median and IQR come from the `RobustScaler` fitted on CERT r1 (`center_` and `scale_` attributes).

### Composite Drift Score

```
composite = Σ weight_i × max(0, z_i - threshold_i)
```

Scaled to 0–100 for display (alert threshold maps to 50).

### Per-Feature Thresholds and Weights

| Feature | Z-threshold | Weight | Rationale |
|---|---|---|---|
| login_count | 2.88 | 0.05 | High volume normal, low weight |
| failed_logins | 1.50 | 0.10 | Any failures significant |
| unique_ips | 1.50 | 0.08 | IP hopping is suspicious |
| off_hours | 2.65 | 0.10 | Off-hours activity important |
| fail_rate | 1.50 | 0.10 | Brute-force indicator |
| file_count | 12.91 | 0.05 | High variance, low weight |
| sensitive_count | 1.50 | 0.12 | High-value signal |
| delete_count | 1.50 | 0.08 | Deletion is suspicious |
| sensitive_rate | 1.50 | 0.12 | High-value signal |
| cmd_count | 4.07 | 0.03 | Synthetic, lower trust |
| suspicious_count | 2.60 | 0.08 | Direct indicator |
| unique_commands | 3.93 | 0.02 | Noisy, low weight |
| suspicious_rate | 2.26 | 0.07 | Direct indicator |

Thresholds derived at 5% false positive rate on CERT r1 (notebook: `cert_03_drift_analysis.ipynb`).

---

## Sanity Check Results

After retraining inside Docker (sklearn 1.4.2):

| User Type | Vector | Score | Result |
|---|---|---|---|
| Normal (population median) | median of all 13 features | **5.3 / 100** | PASS (< 50) |
| Bad (p95 suspicious indicators) | median counts + p95 fail/sensitive/suspicious rates | **77.6 / 100** | PASS (≥ 50) |

---

## Saved Model Files

All files saved to `models_trained/` (mounted at `/app/models` inside Docker):

| File | Contents |
|---|---|
| `if_model.pkl` | Trained IsolationForest (~2.4 MB) |
| `if_scaler.pkl` | RobustScaler for IF input |
| `if_bounds.npy` | [min, max] of training decision_function scores |
| `ae_model.pkl` | Trained MLPRegressor autoencoder |
| `ae_scaler.pkl` | RobustScaler for AE input |
| `ae_train_errors.npy` | Per-user MSE on training set (for percentile scoring) |
| `ae_p99.npy` | 13-dim feature p99 (for clipping in preprocessing) |
| `ae_error_p99.npy` | Scalar error p99 (scoring threshold reference) |
| `ae_count_idx.npy` | Indices of count features to log1p-transform |
| `drift_thresholds.json` | Per-feature Z-thresholds, weights, composite threshold |
| `drift_baseline_example.json` | Example baseline snapshot from notebook |
