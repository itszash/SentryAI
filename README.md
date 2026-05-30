# SentryAI — UEBA Insider Threat Detection

A User and Entity Behavior Analytics (UEBA) platform that detects insider threats by analysing auth logs, file access, and command execution patterns using an **Isolation Forest + Autoencoder ensemble** with **Behavioral Drift Analysis**.

---

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- Nothing else — all dependencies are containerised

---

## Quick Start

### 1. Unzip and enter the folder
```bash
unzip sentryai.zip
cd sentryai
```

### 2. Start all services
```bash
docker compose up --build
```

First run takes **3–5 minutes** to build images. Subsequent starts are instant — drop `--build`.

### 3. Open the app
| Service | URL |
|---|---|
| Web UI | http://localhost:3000 |
| Backend API | http://localhost:5001 |

### 4. Log in
| Field | Value |
|---|---|
| Email | `admin@company.com` |
| Password | `admin123` |

The admin account is created automatically on first startup.

### 5. Stop
```bash
docker compose down        # stop, keep database
docker compose down -v     # stop + wipe database (fresh start)
```

---

## What the App Does

SentryAI ingests CSV log files, builds a behavioural feature vector per user, and scores each user using two models trained on the **CERT Insider Threat Dataset r1** (1,000 users, 11 months of activity):

```
CSV Upload
    │
    ▼
Feature Vector (13 dimensions per user)
    ├── Auth:   login_count, failed_logins, unique_ips, off_hours, fail_rate
    ├── Files:  file_count, sensitive_count, delete_count, sensitive_rate
    └── Cmds:   cmd_count, suspicious_count, unique_commands, suspicious_rate
    │
    ▼
Isolation Forest (40%) + Autoencoder (60%)
    │
    ▼
Risk Score 0–100  →  Low / Medium / High / Critical
    │
    ▼
Drift Analysis — Z-score per feature vs CERT r1 population baseline
```

### Scoring
| Score | Severity | Meaning |
|---|---|---|
| 0–39 | Low | Normal behaviour |
| 40–59 | Medium | Mild anomaly, monitor |
| 60–79 | High | Significant anomaly |
| 80–100 | Critical | Immediate investigation |

### User Profile Tabs
Each monitored user has four tabs:
- **Activity Timeline** — chronological log of all events
- **Commands** — paginated command log with suspicious flags
- **Alerts** — all generated alerts with severity and type
- **Drift Analysis** — radar chart + per-feature Z-score breakdown vs population baseline

---

## Testing — Option A: Sample Data (Quick)

Pre-built CSV files are in `sample_data/`. They contain 7 synthetic users with realistic threat patterns.

**Upload order:**
1. Go to **Upload Data** (top nav)
2. Auth Logs → `sample_data/auth_logs.csv` → **Upload & Analyse**
3. File Access Logs → `sample_data/file_logs.csv` → **Upload & Analyse**
4. Command Logs → `sample_data/command_logs.csv` → **Upload & Analyse**

**Expected results:**

| User | Threat Pattern | Expected Severity |
|---|---|---|
| charlie | Brute force at 2am + credential files + reverse shell | Critical |
| frank | Off-hours multi-IP logins + sensitive files + C2 commands | Critical |
| diana | Bulk sensitive HR file access + deletions | High |
| alice | Normal engineer | Low |
| bob | Normal finance | Low |
| eve | Normal marketing | Low |
| grace | Normal engineer | Low |

---

## Testing — Option B: Drift Analysis (Full Test)

Test files are in `drift-testing/`. These test the **Behavioral Drift Analysis** feature specifically.

### Step 1 — Upload Auth Logs (both users)
1. Upload Data → Auth Logs → `drift-testing/normal_auth.csv` → **Upload & Analyse**
2. Upload Data → Auth Logs → `drift-testing/bob_auth.csv` → **Upload & Analyse**

### Step 2 — Upload File and Command Logs (bob only)
3. File Access Logs → `drift-testing/bob_files.csv` → **Upload & Analyse**
4. Command Logs → `drift-testing/bob_commands.csv` → **Upload & Analyse**

### Step 3 — Train Model
5. Go to **Dashboard** → click **Train Model** (top-right) → wait for confirmation message

### Step 4 — View Drift Analysis
6. Find **bob** in the Alerts table → click **View**
7. Click the **Drift Analysis** tab

**Expected results:**

| User | Drift Score | Status |
|---|---|---|
| bob | > 50 (red) | Significant Behavioral Drift — spikes on Failed Logins, Unique IPs, Off-Hours, Sensitive Files, Suspicious Commands |
| alice | < 10 (green) | Behavior Within Normal Range — flat radar chart |

### What the Drift Tab Shows
- **Composite Score (0–100):** Overall drift intensity vs CERT r1 population. Green < 25, Amber 25–50, Red ≥ 50.
- **Radar Chart:** 6 key security features normalised to 0–100 (value of 50 = at threshold, > 50 = drifted).
- **Feature Table:** All 13 features with Z-score (how many standard deviations from population median), threshold, and Drifted/Normal status.

---

## Dashboard — Train Model Button

The **Train Model** button (top-right on the Dashboard) retrains the Isolation Forest on all users currently in the database and rescores everyone. Use it after uploading new log data to refresh risk scores and generate new alerts.

Result message format: `Scored N users · N new alerts · model: isolation_forest+autoencoder`

---

## CSV Format Reference

Upload your own logs using these column formats. Only required fields are mandatory; optional fields enrich the data.

### Auth Logs
| Column | Required | Notes |
|---|---|---|
| `username` | Yes | Unique identifier for the user |
| `timestamp` | Yes | Format: `YYYY-MM-DD HH:MM:SS` |
| `event_type` | No | `login`, `logout`, `failed_login` |
| `source_ip` | No | IP address or hostname |
| `success` | No | `true` / `false` (default: true) |
| `email` | No | Populates user profile |
| `department` | No | Populates user profile |

### File Access Logs
| Column | Required | Notes |
|---|---|---|
| `username` | Yes | |
| `timestamp` | Yes | |
| `filename` | Yes | Full path or filename |
| `action` | No | `read`, `write`, `delete`, `copy` |

### Command Logs
| Column | Required | Notes |
|---|---|---|
| `username` | Yes | |
| `timestamp` | Yes | |
| `command` | Yes | Full command string |
| `hostname` | No | Machine name |

---

## Architecture

```
┌─────────┐          ┌────────────────┐         ┌──────────────┐
│ Browser │ ────────► │ Frontend       │         │ PostgreSQL   │
│         │           │ React + nginx  │         │ (port 5433)  │
└─────────┘           │ (port 3000)   │         └──────┬───────┘
                      └──────┬─────────┘                │
                             │ /api/* proxy              │
                      ┌──────▼─────────┐                │
                      │ Backend        │ ◄───────────────┘
                      │ Flask          │
                      │ (port 5001)    │
                      │                │
                      │ models_trained/│
                      │  if_model.pkl  │ ← Isolation Forest (CERT r1)
                      │  ae_model.pkl  │ ← Autoencoder (CERT r1)
                      │  if_scaler.pkl │ ← Population baseline for drift
                      └────────────────┘
```

---

## Project Structure

```
sentryai/
├── README.md                      ← This file
├── docker-compose.yml
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── run.py
│   ├── retrain_from_cert.py       ← Retrain models inside Docker (optional)
│   └── app/
│       ├── models.py              ← SQLAlchemy DB models (7 tables)
│       ├── processing.py          ← Feature vector builder + CSV ingestion
│       ├── scoring.py             ← IF + AE ensemble scoring
│       ├── autoencoder.py         ← Autoencoder inference (sklearn + PyTorch)
│       ├── drift.py               ← Behavioral drift Z-score analysis
│       ├── network.py             ← Network anomaly detection
│       └── routes/                ← Flask API blueprints
│
├── frontend/
│   ├── Dockerfile
│   ├── nginx.conf
│   └── src/
│       ├── pages/                 ← Login, Dashboard, Upload, UserDetail
│       ├── components/            ← Navbar, SummaryCard, AlertsTable
│       └── api.js                 ← Axios API client
│
├── models_trained/                ← Pre-trained models (auto-loaded by backend)
│   ├── if_model.pkl               ← Isolation Forest
│   ├── ae_model.pkl               ← Autoencoder (MLPRegressor)
│   ├── if_scaler.pkl              ← RobustScaler (population baseline)
│   ├── drift_thresholds.json      ← Per-feature Z-thresholds + weights
│   └── ...
│
├── sample_data/                   ← Quick-test CSV files (7 synthetic users)
│   ├── auth_logs.csv
│   ├── file_logs.csv
│   └── command_logs.csv
│
├── drift-testing/                 ← Drift analysis test CSV files
│   ├── normal_auth.csv            ← alice (normal)
│   ├── bob_auth.csv               ← bob (off-hours, failed logins)
│   ├── bob_files.csv              ← bob (sensitive files)
│   └── bob_commands.csv           ← bob (suspicious commands)
│
└── drift-analysis/                ← Documentation
    ├── 01_training_and_dataset.pdf
    ├── 02_integration.pdf
    └── 03_testing_guide.pdf
```

---

## API Quick Reference

All endpoints require `Authorization: Bearer <token>` except login.

```bash
# Get token
curl -X POST http://localhost:5001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@company.com","password":"admin123"}'

# Dashboard summary
curl http://localhost:5001/api/dashboard/summary \
  -H "Authorization: Bearer <token>"

# All alerts
curl http://localhost:5001/api/dashboard/alerts \
  -H "Authorization: Bearer <token>"

# Drift analysis for user ID 2
curl http://localhost:5001/api/users/2/drift \
  -H "Authorization: Bearer <token>"

# Retrain models
curl -X POST http://localhost:5001/api/model/train \
  -H "Authorization: Bearer <token>"
```

---

## Retraining Models (Optional)

The pre-trained models in `models_trained/` work out of the box. If you want to retrain from the CERT r1 dataset:

1. Place the CERT r1 files (`logon.csv`, `http.csv`) in `driftdataset/r1/`
2. Run:
```bash
docker compose exec backend python /app/retrain_from_cert.py
docker compose restart backend
```

Expected output:
```
Feature matrix: 1000 users × 13 features
Training Isolation Forest...  Done in 0.4s
Training Autoencoder...       Done in 0.7s
Normal: PASS  |  Bad: PASS
sklearn version: 1.4.2
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Port 3000 already in use | `docker compose down` then `docker compose up --build` |
| `docker compose` not found | Try `docker-compose` (older Docker Desktop) |
| Login fails on first start | Wait 10 seconds for DB seed to complete, then retry |
| Drift Analysis tab shows "Drift model not trained yet" | Click **Train Model** on the Dashboard |
| User profile shows "User not found" | Ensure models are trained — click **Train Model** |
| Changes not reflected after upload | Click **Train Model** to rescore all users |
