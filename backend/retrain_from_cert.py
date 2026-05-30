"""
Retrain IF + Autoencoder from CERT r1 data inside the Docker container.
Run with: docker compose exec backend python /app/retrain_from_cert.py

Models are saved to /app/models/ using the container's exact sklearn version,
eliminating InconsistentVersionWarning on load.
"""
import os, time
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler
from sklearn.neural_network import MLPRegressor

CERT_DIR   = '/app/driftdataset/r1'
MODEL_DIR  = '/app/models'
os.makedirs(MODEL_DIR, exist_ok=True)

FEATURE_NAMES = [
    'login_count', 'failed_logins', 'unique_ips', 'off_hours', 'fail_rate',
    'file_count', 'sensitive_count', 'delete_count', 'sensitive_rate',
    'cmd_count', 'suspicious_count', 'unique_commands', 'suspicious_rate'
]
COUNT_IDX = [0, 1, 2, 3, 5, 6, 7, 9, 10, 11]

SENSITIVE_KEYWORDS = [
    'wikileaks', 'dropbox', 'salary', 'confidential', 'secret', 'password',
    'credential', 'token', 'financial', 'job', 'linkedin', 'indeed',
    'glassdoor', 'monster.com', 'spy', 'leak',
]


# ── 1. Load CERT r1 ──────────────────────────────────────────────────────────

print('Loading logon.csv...')
logon = pd.read_csv(os.path.join(CERT_DIR, 'logon.csv'))
logon.columns = ['id', 'date', 'user', 'pc', 'activity']
logon['user'] = logon['user'].str.replace(r'^DTAA/', '', regex=True)
logon['date'] = pd.to_datetime(logon['date'], format='%m/%d/%Y %H:%M:%S')
logon['hour'] = logon['date'].dt.hour
logon['is_logon'] = logon['activity'] == 'Logon'

print('Loading http.csv...')
http = pd.read_csv(os.path.join(CERT_DIR, 'http.csv'), header=None,
                   names=['id', 'date', 'user', 'pc', 'url'], on_bad_lines='skip')
http['user'] = http['user'].str.replace(r'^DTAA/', '', regex=True)
http['date'] = pd.to_datetime(http['date'], format='%m/%d/%Y %H:%M:%S', errors='coerce')
http = http.dropna(subset=['date', 'user', 'url'])
http['is_sensitive'] = http['url'].apply(
    lambda u: any(kw in str(u).lower() for kw in SENSITIVE_KEYWORDS)
)

print(f'  logon: {len(logon):,} rows | http: {len(http):,} rows')


# ── 2. Build feature vectors ─────────────────────────────────────────────────

auth_agg = logon[logon.is_logon].groupby('user').agg(
    login_count=('id', 'count'),
    unique_ips=('pc', 'nunique'),
    off_hours=('hour', lambda h: ((h < 7) | (h > 20)).sum()),
).reset_index()
auth_agg['failed_logins'] = 0
auth_agg['fail_rate']     = 0.0

http_agg = http.groupby('user').agg(
    file_count=('id', 'count'),
    sensitive_count=('is_sensitive', 'sum'),
).reset_index()
http_agg['delete_count']   = 0
http_agg['sensitive_rate'] = http_agg['sensitive_count'] / http_agg['file_count'].clip(lower=1)

all_users = sorted(set(logon.user.unique()) | set(http.user.unique()))
feat = pd.DataFrame({'user': all_users})
feat = feat.merge(auth_agg, on='user', how='left').merge(http_agg, on='user', how='left').fillna(0)

# Synthetic command features (normal distribution)
rng = np.random.default_rng(42)
n = len(feat)
base_cmd = (feat['login_count'].values * rng.uniform(0.5, 3.0, n)).astype(int).clip(min=1)
feat['cmd_count']        = base_cmd
feat['suspicious_count'] = (base_cmd * rng.beta(0.5, 15, n)).astype(int)
feat['unique_commands']  = (base_cmd * rng.uniform(0.3, 0.8, n)).astype(int).clip(min=1)
feat['suspicious_rate']  = feat['suspicious_count'] / feat['cmd_count'].clip(lower=1)

X = feat[FEATURE_NAMES].values.astype(float)
print(f'Feature matrix: {X.shape[0]} users × {X.shape[1]} features')


# ── 3. Train Isolation Forest ────────────────────────────────────────────────

print('\nTraining Isolation Forest...')
t0 = time.time()
scaler_if = RobustScaler()
X_scaled  = scaler_if.fit_transform(X)

if_model = IsolationForest(
    n_estimators=300,
    contamination=0.05,
    max_features=1.0,
    random_state=42,
    n_jobs=-1
)
if_model.fit(X_scaled)

raw_scores = if_model.decision_function(X_scaled)
bounds     = np.array([raw_scores.min(), raw_scores.max()])

joblib.dump(if_model,  os.path.join(MODEL_DIR, 'if_model.pkl'))
joblib.dump(scaler_if, os.path.join(MODEL_DIR, 'if_scaler.pkl'))
np.save(os.path.join(MODEL_DIR, 'if_bounds.npy'), bounds)
print(f'  Done in {time.time()-t0:.1f}s | bounds [{bounds[0]:.4f}, {bounds[1]:.4f}]')


# ── 4. Train Autoencoder (MLPRegressor) ─────────────────────────────────────

print('\nTraining Autoencoder (MLPRegressor)...')
t0 = time.time()

X_ae = X.copy()
X_ae[:, COUNT_IDX] = np.log1p(X_ae[:, COUNT_IDX])
ae_p99    = np.percentile(X_ae, 99, axis=0)
X_ae      = np.clip(X_ae, 0, ae_p99)
scaler_ae = RobustScaler()
X_ae_sc   = scaler_ae.fit_transform(X_ae)

ae_model = MLPRegressor(
    hidden_layer_sizes=(32, 16, 6, 16, 32),
    activation='relu',
    solver='adam',
    learning_rate_init=0.001,
    max_iter=500,
    random_state=42,
    early_stopping=True,
    validation_fraction=0.1,
    n_iter_no_change=20,
    verbose=False
)
ae_model.fit(X_ae_sc, X_ae_sc)

X_pred       = ae_model.predict(X_ae_sc)
train_errors = np.mean(np.square(X_ae_sc - X_pred), axis=1)
ae_p99_err   = np.percentile(train_errors, 99)  # scalar — for scoring threshold

joblib.dump(ae_model,  os.path.join(MODEL_DIR, 'ae_model.pkl'))
joblib.dump(scaler_ae, os.path.join(MODEL_DIR, 'ae_scaler.pkl'))
np.save(os.path.join(MODEL_DIR, 'ae_train_errors.npy'), train_errors)
# ae_p99.npy = 13-dim feature p99 for clipping in _preprocess (NOT the error p99)
np.save(os.path.join(MODEL_DIR, 'ae_p99.npy'),          ae_p99)
# ae_error_p99.npy = scalar error p99 for scoring threshold
np.save(os.path.join(MODEL_DIR, 'ae_error_p99.npy'),    np.array([ae_p99_err]))
np.save(os.path.join(MODEL_DIR, 'ae_count_idx.npy'),    np.array(COUNT_IDX))
print(f'  Done in {time.time()-t0:.1f}s | error p99: {ae_p99_err:.5f}')


# ── 5. Sanity check ──────────────────────────────────────────────────────────

def score(fv):
    Xs  = scaler_if.transform([fv])
    raw = if_model.decision_function(Xs)[0]
    lo, hi = bounds
    if_r = float(np.clip((hi-raw)/(hi-lo+1e-9)*100, 0, 100))

    Xae = np.array([fv], dtype=float)
    Xae[:, COUNT_IDX] = np.log1p(Xae[:, COUNT_IDX])
    Xae = np.clip(Xae, 0, ae_p99)
    Xae_sc = scaler_ae.transform(Xae)
    Xpred  = ae_model.predict(Xae_sc)
    mse    = float(np.mean(np.square(Xae_sc - Xpred)))
    ae_r   = float(np.mean(train_errors <= mse) * 100)
    return round(0.4*if_r + 0.6*ae_r, 1)

# Derive sanity-check vectors from actual training distribution
# Normal = median user; Bad = high suspicious rates + many unique IPs
feat_median  = np.median(X, axis=0)
feat_p95     = np.percentile(X, 95, axis=0)

normal = feat_median.tolist()

# Bad user: median counts but suspicious indicators pushed to 95th percentile
bad = feat_median.copy()
bad[1]  = feat_p95[1]   # failed_logins
bad[2]  = feat_p95[2]   # unique_ips
bad[3]  = feat_p95[3]   # off_hours
bad[4]  = feat_p95[4]   # fail_rate
bad[6]  = feat_p95[6]   # sensitive_count
bad[8]  = feat_p95[8]   # sensitive_rate
bad[10] = feat_p95[10]  # suspicious_count
bad[12] = feat_p95[12]  # suspicious_rate
bad = bad.tolist()

s_n = score(normal)
s_b = score(bad)
print(f'\nSanity check (data-derived vectors):')
print(f'  Normal user (median)         → ensemble risk: {s_n}  (want < 50)')
print(f'  Bad user   (p95 suspicious)  → ensemble risk: {s_b}  (want ≥ 50)')
print(f'  Normal: {"PASS" if s_n < 50 else "FAIL"}  |  Bad: {"PASS" if s_b >= 50 else "FAIL"}')


# ── 6. Summary ───────────────────────────────────────────────────────────────

print(f'\nModels saved to {MODEL_DIR}:')
for f in sorted(os.listdir(MODEL_DIR)):
    size = os.path.getsize(os.path.join(MODEL_DIR, f)) / 1e3
    print(f'  {f:30s}  {size:7.1f} KB')

import sklearn
print(f'\nsklearn version: {sklearn.__version__}')
print('Retraining complete — no more InconsistentVersionWarning.')
