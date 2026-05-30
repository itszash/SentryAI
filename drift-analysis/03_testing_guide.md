# Drift Analysis — Testing Guide

## Prerequisites

- Docker containers running: `docker compose up -d`
- Access to SentryAI at `http://localhost:3000`
- Login: `admin@company.com` / `admin123`
- Test CSV files in `drift-testing/`

---

## Test Files

| File | User | Purpose |
|---|---|---|
| `drift-testing/normal_auth.csv` | alice | 5 daytime logins, single IP, all successful — represents normal behaviour |
| `drift-testing/bob_auth.csv` | bob | 7 off-hours logins, 6 different IPs, 5 failed — represents auth anomaly |
| `drift-testing/bob_files.csv` | bob | 5 file accesses, all matching sensitive keywords |
| `drift-testing/bob_commands.csv` | bob | 5 commands, all matching suspicious patterns |

---

## Step-by-Step Test

### Step 1 — Upload Auth Logs

1. Go to **Upload Data** (top nav)
2. Under **Auth Logs** → Choose file → select `drift-testing/normal_auth.csv` → **Upload & Analyse**
3. Under **Auth Logs** → Choose file → select `drift-testing/bob_auth.csv` → **Upload & Analyse**

### Step 2 — Upload File Access Logs

4. Under **File Access Logs** → Choose file → select `drift-testing/bob_files.csv` → **Upload & Analyse**

### Step 3 — Upload Command Logs

5. Under **Command Logs** → Choose file → select `drift-testing/bob_commands.csv` → **Upload & Analyse**

### Step 4 — Train the Model

6. Go to **Dashboard** (top nav)
7. Click **Train Model** button (top-right of the page)
8. Wait for the result message: `Scored N users · N new alerts · model: isolation_forest+autoencoder`

### Step 5 — View Results

9. On the Dashboard, find **bob** in the Alerts table (should show CRITICAL — Suspicious Command Execution)
10. Click **View** next to bob
11. Click the **Drift Analysis** tab

---

## Expected Results

### bob — Anomalous User

| Feature | Value Uploaded | Expected Z-score | Expected Status |
|---|---|---|---|
| `failed_logins` | 5 failures | ~5.0σ | Drifted |
| `unique_ips` | 6 distinct IPs | ~2.0σ | Drifted |
| `off_hours` | all 7 logins off-hours | high | Drifted |
| `sensitive_rate` | 5/5 = 100% sensitive | high | Drifted |
| `suspicious_rate` | 5/5 = 100% suspicious | high | Drifted |

**Composite score:** > 50 (significant drift)
**Status label:** "Significant Behavioral Drift Detected"
**Radar chart:** Spikes on all 6 security features

### alice — Normal User

| Feature | Value Uploaded | Expected Z-score | Expected Status |
|---|---|---|---|
| `failed_logins` | 0 | 0.0σ | Normal |
| `unique_ips` | 1 IP | low/negative | Normal |
| `off_hours` | 0 (all 09:00–09:20) | negative | Normal |
| `sensitive_rate` | 0 | 0.0σ | Normal |
| `suspicious_rate` | 0 | 0.0σ | Normal |

**Composite score:** < 10
**Status label:** "Behavior Within Normal Range"
**Radar chart:** Flat — all values near or at center

---

## Understanding the Drift Tab UI

```
┌─────────────────────────────────────────────────────┐
│  Behavioral Drift Analysis                          │
│                                                     │
│   75.2          ⚠ Significant Behavioral Drift     │
│  Drift Score    5 of 13 features exceed thresholds  │
│  / 100          Scores vs CERT r1 population        │
│                                                     │
│  [Radar Chart — 6 security features]                │
│   • Each axis = one feature                         │
│   • 50 on axis = at threshold (expected max normal) │
│   • Values > 50 = drifted beyond threshold          │
│                                                     │
│  [Feature Table — all 13 features]                  │
│   Feature        Z-Score    Threshold   Status      │
│   Failed Logins  +5.00σ     ±1.5σ      Drifted     │
│   Unique IPs     +2.00σ     ±1.5σ      Drifted     │
│   ...                                               │
└─────────────────────────────────────────────────────┘
```

### Score Interpretation

| Composite Score | Colour | Meaning |
|---|---|---|
| 0 – 24 | Green | Normal — behaviour consistent with population |
| 25 – 49 | Amber | Mild drift — worth monitoring |
| 50 – 100 | Red | Significant drift — investigate |

### Z-Score Interpretation

- **Negative Z-score** (shown grey): user is below population average — not a threat signal
- **Positive Z-score, below threshold**: slightly elevated but within normal range
- **Positive Z-score, above threshold** (shown red): feature has drifted beyond expected normal

---

## API Testing (Optional)

Test the drift endpoint directly with curl:

```bash
# 1. Get JWT token
TOKEN=$(curl -s -X POST http://localhost:5001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@company.com","password":"admin123"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")

# 2. Get drift analysis for a user (replace 2 with actual user ID)
curl -s http://localhost:5001/api/users/2/drift \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

Expected response fields:
- `available: true` — model and data exist
- `composite_score` — 0–100 drift intensity
- `is_drifted` — true if composite ≥ alert_composite_threshold (10.0 raw)
- `drifted_count` — number of features over threshold
- `features` — all 13 features with z_score, threshold, drifted, normalized
- `radar` — 6-point array for recharts RadarChart

---

## Retraining Models

If you need to retrain from the CERT r1 dataset (e.g. after clearing the Docker volume):

```bash
docker compose exec backend python /app/retrain_from_cert.py
docker compose restart backend
```

Expected output:
```
Feature matrix: 1000 users × 13 features
Training Isolation Forest...   Done in 0.4s
Training Autoencoder...        Done in 0.7s

Sanity check (data-derived vectors):
  Normal user (median)        → ensemble risk: 5.3   PASS
  Bad user   (p95 suspicious) → ensemble risk: 77.6  PASS

sklearn version: 1.4.2
Retraining complete — no more InconsistentVersionWarning.
```

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Drift tab shows "Drift model not trained yet" | `if_scaler.pkl` missing | Run retrain script or click Train Model |
| Drift tab shows "No activity data" | User has no uploaded logs | Upload CSV files for that user |
| User profile shows "User not found" | `/drift` endpoint crashing | Check Docker logs: `docker compose logs backend` |
| All Z-scores near 0 for suspicious features | Features have near-zero IQR in training set | Expected — scale_ defaults to 1.0, so raw value = Z-score |
| Normal user showing high drift score | Feature values much higher than CERT r1 average | CERT r1 averages are yearly aggregates (~850 logins, ~3450 files per user) |
