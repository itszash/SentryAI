# Drift Analysis — Software Integration

## Architecture Overview

```
CERT r1 Dataset
      │
      ▼
retrain_from_cert.py  ──►  models_trained/
      │                         │
      │                    Docker volume mount
      │                    ./models_trained:/app/models
      │                         │
      ▼                         ▼
  (training)            Flask Backend
                              │
                         drift.py  ◄──  if_scaler.pkl
                              │         drift_thresholds.json
                         /api/users/:id/drift
                              │
                         React Frontend
                         UserDetail.jsx
                         Drift Analysis Tab
```

---

## Backend

### 1. `backend/app/drift.py`

Core drift computation module. Loaded lazily on first request.

**Key function: `compute_drift(feature_vector)`**

Input: 13-dim feature vector (raw counts, same format as `build_feature_vector()`)

Process:
1. Load `if_scaler.pkl` — the `RobustScaler` fitted on CERT r1 training data
2. Load `drift_thresholds.json` — per-feature Z-thresholds and weights
3. For each feature, compute: `z = (user_value - scaler.center_[i]) / scaler.scale_[i]`
4. Only positive drift counted: `z_pos = max(0, z)`
5. Composite: `Σ weight_i × max(0, z_pos_i - threshold_i)`
6. Scale to 0–100 for display (alert threshold = 50)

Output dict:
```python
{
    'composite_score': float,      # 0–100 drift intensity
    'is_drifted': bool,            # composite >= alert_composite_threshold
    'drifted_count': int,          # features exceeding threshold
    'features': [                  # one entry per feature
        {
            'name': str,
            'label': str,          # human-readable label
            'z_score': float,      # signed Z-score
            'threshold': float,    # threshold for this feature
            'drifted': bool,
            'normalized': float,   # 0–100 for display (50 = at threshold)
        }
    ],
    'radar': [                     # 6 security-critical features for RadarChart
        {'feature': str, 'value': float, 'fullMark': 100}
    ]
}
```

**Radar features** (6 most security-relevant):
`failed_logins, unique_ips, off_hours, sensitive_count, suspicious_count, suspicious_rate`

---

### 2. `backend/app/routes/users.py` — New Endpoint

```
GET /api/users/:id/drift
Authorization: Bearer <JWT>
```

Response when data available:
```json
{
    "available": true,
    "composite_score": 75.2,
    "is_drifted": true,
    "drifted_count": 4,
    "features": [...],
    "radar": [...]
}
```

Response when unavailable:
```json
{
    "available": false,
    "reason": "No activity data for this user"
}
```

Possible unavailable reasons:
- User has no uploaded activity (all feature values are 0)
- IF scaler not yet trained (`if_scaler.pkl` does not exist)

The endpoint calls `build_feature_vector(user_id)` from `processing.py`, which aggregates all-time counts from `auth_logs`, `file_logs`, and `command_logs` tables.

---

### 3. `backend/app/processing.py` — Feature Vector

`build_feature_vector(user_id)` produces the raw 13-dim vector from the database. This is the same function used by both anomaly scoring (`scoring.py`) and drift analysis (`drift.py`), ensuring consistency.

```python
[login_count, failed_logins, unique_ips, off_hours, fail_rate,
 file_count, sensitive_count, delete_count, sensitive_rate,
 cmd_count, suspicious_count, unique_commands, suspicious_rate]
```

---

### 4. `backend/app/scoring.py` — Ensemble Scoring

The anomaly risk score (0–100) used on the dashboard is a weighted ensemble:

```python
risk = 0.4 × IF_score + 0.6 × AE_score
```

- **IF score**: normalised decision_function using `if_bounds.npy`
- **AE score**: percentile rank of reconstruction MSE vs `ae_train_errors.npy`
- `POST /api/model/train` retrains both models and rescores all users

---

### 5. `backend/app/autoencoder.py`

Handles AE model loading and inference. Supports two backends:
- **sklearn MLPRegressor** — trained by `retrain_from_cert.py` (production)
- **PyTorch AEWrapper** — exported by `cert_02_training.ipynb` (notebook)

Detection is automatic via `type(model).__name__`. PyTorch classes are registered on `__main__` before `joblib.load()` to allow pickle unpickling.

**Preprocessing pipeline** (must match training exactly):
1. `log1p` transform on count features (indices 0,1,2,3,5,6,7,9,10,11)
2. Clip to `ae_p99.npy` (13-dim feature p99 from training)
3. `RobustScaler` transform using `ae_scaler.pkl`

---

### 6. `backend/retrain_from_cert.py`

Self-contained retraining script that runs inside the Docker container, ensuring the saved model files use the exact same sklearn version (1.4.2) as the backend.

```bash
docker compose exec backend python /app/retrain_from_cert.py
```

Important: saves two separate p99 files to avoid a prior bug where a scalar error p99 was overwriting the 13-dim feature p99 used for preprocessing clipping:
- `ae_p99.npy` → 13-dim feature p99 (for `_preprocess()` clipping)
- `ae_error_p99.npy` → scalar error p99 (scoring threshold reference)

---

## Frontend

### 1. `frontend/src/pages/UserDetail.jsx`

**New state:**
```js
const [drift, setDrift] = useState(null)
```

**Added to initial `Promise.all`:**
```js
api.get(`/users/${id}/drift`)
```

**New tab button:**
```jsx
{tab === 'drift' && 'Drift Analysis'}
```

**Drift tab content:**
- Composite score badge (green < 25, amber 25–50, red ≥ 50)
- Status line: "Significant Behavioral Drift Detected" or "Behavior Within Normal Range"
- `RadarChart` from recharts — 6 security features, normalized 0–100 (50 = threshold)
- Full feature table — all 13 features with Z-score, threshold, Drifted/Normal badge

**Recharts imports added:**
```js
import {
  ...,
  RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
} from 'recharts'
```

---

### 2. `frontend/src/pages/Dashboard.jsx`

**Train Model button** added to page header (top-right):
- Calls `POST /api/model/train`
- Shows inline result: "Scored N users · N new alerts · model: ..."
- Refreshes summary cards on success
- Disabled + "Training…" label while in progress

---

## Data Flow — End to End

```
User uploads CSV
      │
      ▼
POST /api/upload/{auth|file|command}
      │
      ▼
ingest_*_logs() → inserts into auth_logs / file_logs / command_logs
      │
      ▼
Train Model button → POST /api/model/train
      │
      ▼
build_feature_vector() for each monitored_user
      │
      ├──► IsolationForest.decision_function() → IF risk score
      ├──► ae_anomaly_score() → AE risk score
      ├──► 0.4×IF + 0.6×AE → combined risk
      └──► Alert created if risk ≥ 40
      │
      ▼
User opens profile → GET /api/users/:id/drift
      │
      ▼
build_feature_vector() → compute_drift()
      │
      ▼
Z-scores vs CERT r1 population baseline
      │
      ▼
Drift tab: RadarChart + feature table
```

---

## Key Design Decisions

| Decision | Rationale |
|---|---|
| Population Z-score rather than individual time-series | App stores all-time aggregates, not daily snapshots. Population baseline is immediately available from the scaler. |
| RobustScaler center/scale as baseline | Already computed during IF training. Median + IQR is resistant to the outliers in the training set. |
| Only positive drift counted (`max(0, z)`) | Anomalous users are outliers in the high direction. Low-activity users are not threats. |
| Separate ae_p99.npy and ae_error_p99.npy | Previously a single file caused preprocessing corruption — scalar error threshold overwrote 13-dim feature clip array. |
| numpy `bool_` cast to Python `bool` | Flask's `jsonify` cannot serialise numpy booleans — all boolean fields explicitly cast. |
