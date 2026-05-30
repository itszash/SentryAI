"""
Isolation Forest + Autoencoder ensemble scoring.
Models are persisted to /app/models/ so they survive container restarts.
"""
import os
import numpy as np
import joblib
from datetime import datetime, date
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler
from . import db
from .models import MonitoredUser, Alert, RiskScore
from .processing import build_feature_vector
from .autoencoder import train_autoencoder, ae_anomaly_score, is_trained as ae_is_trained

MODEL_DIR      = '/app/models'
IF_MODEL_PATH  = os.path.join(MODEL_DIR, 'if_model.pkl')
IF_SCALER_PATH = os.path.join(MODEL_DIR, 'if_scaler.pkl')
IF_BOUNDS_PATH = os.path.join(MODEL_DIR, 'if_bounds.npy')   # [min, max] of raw scores

_model  = None
_scaler = None
_bounds = None   # [raw_min, raw_max] from training set for normalisation


# ── Severity ─────────────────────────────────────────────────────────────────

def _severity(score):
    if score >= 80: return 'Critical'
    if score >= 60: return 'High'
    if score >= 40: return 'Medium'
    return 'Low'


# ── Score normalisation ───────────────────────────────────────────────────────

def _normalise_if_score(raw, bounds):
    """Convert IF decision_function score to 0-100 risk using training bounds."""
    lo, hi = bounds
    # Higher raw = more normal; lower raw = more anomalous
    # Invert so higher risk = higher number
    norm = (hi - raw) / (hi - lo + 1e-9)
    return round(float(np.clip(norm * 100, 0, 100)), 1)


def _combined_risk(if_score_100, ae_score_01):
    """Weighted ensemble: IF (40%) + AE (60%). AE detects subtle correlated patterns."""
    if ae_score_01 is None:
        return if_score_100   # AE not trained yet, fall back to IF only
    ae_score_100 = ae_score_01 * 100
    return round(float(np.clip(0.4 * if_score_100 + 0.6 * ae_score_100, 0, 100)), 1)


# ── Model persistence ─────────────────────────────────────────────────────────

def _load_models():
    global _model, _scaler, _bounds
    if os.path.exists(IF_MODEL_PATH):
        try:
            _model  = joblib.load(IF_MODEL_PATH)
            _scaler = joblib.load(IF_SCALER_PATH)
            _bounds = np.load(IF_BOUNDS_PATH)
        except Exception:
            _model = _scaler = _bounds = None


def _save_models():
    os.makedirs(MODEL_DIR, exist_ok=True)
    joblib.dump(_model,  IF_MODEL_PATH)
    joblib.dump(_scaler, IF_SCALER_PATH)
    np.save(IF_BOUNDS_PATH, _bounds)


# ── Training ──────────────────────────────────────────────────────────────────

def train_model():
    """
    Train Isolation Forest (+ Autoencoder if enough data) on all monitored users.
    Saves models to /app/models/.
    Returns a summary dict with scored users and generated alerts.
    """
    global _model, _scaler, _bounds

    users = MonitoredUser.query.all()
    if not users:
        return {'users_scored': 0, 'new_alerts': 0, 'alerts': [], 'model': 'none'}

    # Build feature vectors — skip users with zero activity
    vectors, valid_users = [], []
    for u in users:
        fv = build_feature_vector(u.id)
        if any(v > 0 for v in fv):
            vectors.append(fv)
            valid_users.append(u)

    if len(vectors) < 2:
        return {'users_scored': 0, 'new_alerts': 0, 'alerts': [],
                'model': 'insufficient_data',
                'note': 'Need at least 2 users with activity to train.'}

    X_raw = np.array(vectors, dtype=float)

    # ── Isolation Forest ──────────────────────────────────────────────────────
    _scaler = RobustScaler()   # robust to skewed behavioral distributions
    X = _scaler.fit_transform(X_raw)

    _model = IsolationForest(
        n_estimators=200,
        contamination=0.05,    # expect ~5% anomalies (realistic for insider threats)
        random_state=42
    )
    _model.fit(X)

    raw_scores = _model.decision_function(X)
    _bounds = np.array([raw_scores.min(), raw_scores.max()])
    _save_models()

    # ── Autoencoder (optional, needs ≥8 users) ────────────────────────────────
    ae_trained_count = train_autoencoder(X_raw)
    model_label = 'isolation_forest+autoencoder' if ae_trained_count > 0 else 'isolation_forest'

    # ── Score all users + generate alerts ─────────────────────────────────────
    new_alerts = []
    for u, raw, fv in zip(valid_users, raw_scores, vectors):
        if_score  = _normalise_if_score(raw, _bounds)
        ae_score  = ae_anomaly_score(fv)
        risk      = _combined_risk(if_score, ae_score)

        u.risk_score = risk
        _save_risk_score(u.id, risk)

        if risk >= 40:
            alert = _create_or_update_alert(u, risk, fv)
            if alert:
                new_alerts.append({
                    'user':     u.username,
                    'severity': _severity(risk),
                    'type':     alert.alert_type,
                    'score':    risk
                })

    db.session.commit()

    return {
        'users_scored': len(valid_users),
        'new_alerts':   len(new_alerts),
        'alerts':       new_alerts,
        'model':        model_label
    }


# ── Single-user scoring ───────────────────────────────────────────────────────

def score_user(user_id):
    """Score a single user against the trained model. Returns 0–100."""
    global _model, _scaler, _bounds
    if _model is None:
        _load_models()

    fv = build_feature_vector(user_id)
    if _model is None or all(v == 0 for v in fv):
        return 0.0

    X = _scaler.transform(np.array([fv], dtype=float))
    raw = _model.decision_function(X)[0]
    if_score = _normalise_if_score(raw, _bounds)
    ae_score = ae_anomaly_score(fv)
    return _combined_risk(if_score, ae_score)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _save_risk_score(user_id, score):
    today = date.today()
    existing = RiskScore.query.filter_by(monitored_user_id=user_id, date=today).first()
    if existing:
        existing.score = score
    else:
        db.session.add(RiskScore(monitored_user_id=user_id, date=today, score=score))


def _create_or_update_alert(user, risk_score, feature_vector):
    """Create today's alert if it doesn't exist; update score if it does."""
    today = datetime.utcnow().date()
    existing = Alert.query.filter(
        Alert.monitored_user_id == user.id,
        db.func.date(Alert.timestamp) == today
    ).first()

    alert_type = _classify_alert(feature_vector)

    if existing:
        existing.anomaly_score = risk_score
        existing.severity      = _severity(risk_score)
        existing.alert_type    = alert_type
        return None   # not a new alert

    alert = Alert(
        monitored_user_id=user.id,
        alert_type=alert_type,
        severity=_severity(risk_score),
        status='Open',
        anomaly_score=risk_score,
        timestamp=datetime.utcnow(),
        description=(
            f'Anomaly score {risk_score:.1f}/100. '
            f'Failed logins: {int(feature_vector[1])}, '
            f'Sensitive files: {int(feature_vector[6])}, '
            f'Suspicious cmds: {int(feature_vector[10])}, '
            f'Off-hours logins: {int(feature_vector[3])}.'
        )
    )
    db.session.add(alert)
    return alert


def _classify_alert(fv):
    """Determine alert type from the dominant anomalous feature."""
    (login_count, failed_logins, unique_ips, off_hours, fail_rate,
     file_count, sensitive_count, delete_count, sensitive_rate,
     cmd_count, suspicious_count, unique_commands, suspicious_rate) = fv

    if suspicious_rate > 0.3:  return 'Suspicious Command Execution'
    if fail_rate > 0.5:        return 'Brute Force / Auth Anomaly'
    if sensitive_rate > 0.4:   return 'Sensitive Data Access'
    if off_hours > 5:          return 'Off-Hours Activity'
    return 'Behavioral Anomaly'


def model_status():
    """Return current model state for the status endpoint."""
    global _model
    if _model is None:
        _load_models()
    return {
        'isolation_forest': _model is not None,
        'autoencoder':      ae_is_trained(),
        'model_dir':        MODEL_DIR
    }
