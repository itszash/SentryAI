"""
Behavioral drift detection using population-based Z-scores.

Compares a user's current feature vector against the population baseline
captured during IF model training (RobustScaler center/scale).
"""
import os
import json
import numpy as np
import joblib

MODEL_DIR            = '/app/models'
IF_SCALER_PATH       = os.path.join(MODEL_DIR, 'if_scaler.pkl')
DRIFT_THRESHOLDS_PATH = os.path.join(MODEL_DIR, 'drift_thresholds.json')

FEATURE_NAMES = [
    'login_count', 'failed_logins', 'unique_ips', 'off_hours', 'fail_rate',
    'file_count', 'sensitive_count', 'delete_count', 'sensitive_rate',
    'cmd_count', 'suspicious_count', 'unique_commands', 'suspicious_rate'
]

FEATURE_LABELS = {
    'login_count':      'Logins',
    'failed_logins':    'Failed Logins',
    'unique_ips':       'Unique IPs',
    'off_hours':        'Off-Hours',
    'fail_rate':        'Fail Rate',
    'file_count':       'File Access',
    'sensitive_count':  'Sensitive Files',
    'delete_count':     'Deletes',
    'sensitive_rate':   'Sensitive Rate',
    'cmd_count':        'Commands',
    'suspicious_count': 'Susp. Commands',
    'unique_commands':  'Unique Cmds',
    'suspicious_rate':  'Suspicious Rate',
}

# Features shown in radar chart (most security-relevant)
RADAR_FEATURES = [
    'failed_logins', 'unique_ips', 'off_hours',
    'sensitive_count', 'suspicious_count', 'suspicious_rate'
]


def _load_thresholds():
    if not os.path.exists(DRIFT_THRESHOLDS_PATH):
        # Fallback defaults if drift_thresholds.json not present
        return {
            'weights': {n: 1/len(FEATURE_NAMES) for n in FEATURE_NAMES},
            'feature_thresholds': {n: 1.5 for n in FEATURE_NAMES},
            'alert_composite_threshold': 10.0,
        }
    with open(DRIFT_THRESHOLDS_PATH) as f:
        return json.load(f)


def compute_drift(feature_vector):
    """
    Given a 13-dim feature vector, compute per-feature Z-scores and a
    composite drift score (0-100).

    Returns dict with:
      composite_score  — 0-100 drift intensity (>=50 = significant drift)
      is_drifted       — True if composite >= alert_composite_threshold
      drifted_count    — number of features exceeding their threshold
      features         — list of per-feature results
      radar            — 6-point radar data for recharts RadarChart
    """
    if not os.path.exists(IF_SCALER_PATH):
        return None

    try:
        scaler = joblib.load(IF_SCALER_PATH)
    except Exception:
        return None

    thresholds     = _load_thresholds()
    feat_thresh    = thresholds.get('feature_thresholds', {})
    weights        = thresholds.get('weights', {})
    alert_thresh   = float(thresholds.get('alert_composite_threshold', 10.0))

    fv = np.array(feature_vector, dtype=float)

    feature_results = []
    composite_raw   = 0.0

    for i, name in enumerate(FEATURE_NAMES):
        center = float(scaler.center_[i])
        scale  = float(scaler.scale_[i]) if scaler.scale_[i] > 1e-9 else 1.0

        z        = (fv[i] - center) / scale   # signed z-score
        z_pos    = max(0.0, z)                 # only upward drift counts
        thresh   = float(feat_thresh.get(name, 1.5))
        weight   = float(weights.get(name, 0.05))
        drifted  = bool(z_pos > thresh)

        # Contribution: excess z-score weighted
        excess = max(0.0, z_pos - thresh)
        composite_raw += weight * excess

        # Normalize to [0, 100] for display: thresh maps to 50
        norm_pct = min(100.0, (z_pos / (thresh + 1e-9)) * 50.0) if thresh > 0 else 0.0

        feature_results.append({
            'name':        name,
            'label':       FEATURE_LABELS.get(name, name),
            'z_score':     round(z, 3),
            'threshold':   thresh,
            'drifted':     drifted,
            'normalized':  round(norm_pct, 1),   # 0-100, 50 = at threshold
        })

    # Scale composite to 0-100: alert_thresh maps to 50
    composite_pct = min(100.0, (composite_raw / (alert_thresh + 1e-9)) * 50.0)

    drifted_features = [f for f in feature_results if f['drifted']]

    # Build radar data (6 features)
    radar = [
        {'feature': FEATURE_LABELS.get(n, n), 'value': next(
            (f['normalized'] for f in feature_results if f['name'] == n), 0.0
        ), 'fullMark': 100}
        for n in RADAR_FEATURES
    ]

    return {
        'composite_score':  round(composite_pct, 1),
        'is_drifted':       bool(composite_raw >= alert_thresh),
        'drifted_count':    len(drifted_features),
        'features':         feature_results,
        'radar':            radar,
    }
