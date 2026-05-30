"""
Autoencoder anomaly detector.
Supports two backends:
  - PyTorch AEWrapper  (exported by cert_02_training.ipynb)
  - sklearn MLPRegressor (trained live by train_autoencoder())
Whichever is on disk gets used.
"""
import os
import numpy as np
import joblib

MODEL_DIR       = '/app/models'
AE_MODEL_PATH   = os.path.join(MODEL_DIR, 'ae_model.pkl')
AE_SCALER_PATH  = os.path.join(MODEL_DIR, 'ae_scaler.pkl')
AE_ERRORS_PATH  = os.path.join(MODEL_DIR, 'ae_train_errors.npy')
AE_P99_PATH     = os.path.join(MODEL_DIR, 'ae_p99.npy')
AE_CNTIDX_PATH  = os.path.join(MODEL_DIR, 'ae_count_idx.npy')

_DEFAULT_COUNT_IDX = [0, 1, 2, 3, 5, 6, 7, 9, 10, 11]
MIN_SAMPLES = 8

_ae_model     = None
_ae_scaler    = None
_ae_errors    = None
_ae_p99       = None
_ae_count_idx = None


def _preprocess(fv, count_idx, p99, scaler):
    """log1p + p99-clip + RobustScaler — must match the training pipeline."""
    import numpy as np
    X = np.array(fv, dtype=np.float64)
    if X.ndim == 1:
        X = X.reshape(1, -1)
    X[:, count_idx] = np.log1p(X[:, count_idx])
    if p99 is not None:
        X = np.clip(X, None, p99)
    return scaler.transform(X)


def _predict_recon_error(model, X_scaled):
    """
    Returns per-sample MSE reconstruction error.
    Handles both PyTorch AEWrapper and sklearn MLPRegressor.
    """
    cls_name = type(model).__name__
    if cls_name == 'AEWrapper':
        # PyTorch wrapper — calls model.predict() which runs CPU inference
        errors = model.predict(X_scaled.astype(np.float32))
    else:
        # sklearn MLPRegressor
        X_pred = model.predict(X_scaled)
        errors = np.mean(np.square(X_scaled - X_pred), axis=1)
    return errors


def train_autoencoder(X_raw):
    """
    Train sklearn MLPRegressor autoencoder on raw feature matrix.
    Returns number of users trained on, or 0 if not enough data.
    Only runs if no pre-trained model already exists on disk
    (pre-trained CERT model takes priority).
    """
    global _ae_model, _ae_scaler, _ae_errors, _ae_p99, _ae_count_idx

    if len(X_raw) < MIN_SAMPLES:
        return 0

    # Don't overwrite a pre-trained model from notebooks
    if os.path.exists(AE_MODEL_PATH):
        return len(X_raw)

    from sklearn.neural_network import MLPRegressor
    from sklearn.preprocessing import RobustScaler

    os.makedirs(MODEL_DIR, exist_ok=True)

    _ae_count_idx = _DEFAULT_COUNT_IDX
    X_log = np.array(X_raw, dtype=np.float64)
    X_log[:, _ae_count_idx] = np.log1p(X_log[:, _ae_count_idx])
    _ae_p99 = np.percentile(X_log, 99, axis=0)
    X_clipped = np.clip(X_log, None, _ae_p99)

    _ae_scaler = RobustScaler()
    X = _ae_scaler.fit_transform(X_clipped)

    np.save(AE_P99_PATH,    _ae_p99)
    np.save(AE_CNTIDX_PATH, np.array(_ae_count_idx))

    _ae_model = MLPRegressor(
        hidden_layer_sizes=(32, 16, 6, 16, 32),
        activation='relu',
        solver='adam',
        learning_rate_init=0.001,
        max_iter=300,
        random_state=42,
        early_stopping=True,
        validation_fraction=0.1 if len(X) >= 15 else 0.0,
        n_iter_no_change=15,
        verbose=False
    )
    _ae_model.fit(X, X)

    X_pred = _ae_model.predict(X)
    _ae_errors = np.mean(np.square(X - X_pred), axis=1)

    joblib.dump(_ae_model,  AE_MODEL_PATH)
    joblib.dump(_ae_scaler, AE_SCALER_PATH)
    np.save(AE_ERRORS_PATH, _ae_errors)

    return len(X_raw)


def ae_anomaly_score(feature_vector):
    """
    Returns anomaly score in [0, 1] for a single feature vector.
    0 = normal, 1 = extreme anomaly (percentile rank vs training errors).
    Returns None if model is not yet available.
    """
    global _ae_model, _ae_scaler, _ae_errors, _ae_p99, _ae_count_idx

    if _ae_model is None:
        if not os.path.exists(AE_MODEL_PATH):
            return None
        try:
            # PyTorch AEWrapper needs the class definition importable at load time
            _load_ae_from_disk()
        except Exception:
            return None

    X = _preprocess(feature_vector, _ae_count_idx, _ae_p99, _ae_scaler)
    errors = _predict_recon_error(_ae_model, X)
    mse = float(errors[0])
    return float(np.mean(_ae_errors <= mse))


def _load_ae_from_disk():
    """Load AE files — handles both PyTorch and MLPRegressor formats."""
    global _ae_model, _ae_scaler, _ae_errors, _ae_p99, _ae_count_idx

    # Register PyTorch AEWrapper so joblib can unpickle it
    try:
        import torch
        import torch.nn as nn

        class Autoencoder(nn.Module):
            def __init__(self, input_dim, latent_dim=6):
                super().__init__()
                self.encoder = nn.Sequential(
                    nn.Linear(input_dim, 32), nn.ReLU(), nn.Dropout(0.1),
                    nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, latent_dim),
                )
                self.decoder = nn.Sequential(
                    nn.Linear(latent_dim, 16), nn.ReLU(),
                    nn.Linear(16, 32), nn.ReLU(), nn.Linear(32, input_dim),
                )
            def forward(self, x):
                return self.decoder(self.encoder(x))

        class AEWrapper:
            def __init__(self, state_dict, input_dim, latent_dim):
                self.state_dict = state_dict
                self.input_dim = input_dim
                self.latent_dim = latent_dim
            def predict(self, X):
                import torch
                m = Autoencoder(self.input_dim, self.latent_dim)
                m.load_state_dict(self.state_dict)
                m.eval()
                with torch.no_grad():
                    t = torch.from_numpy(np.array(X, dtype=np.float32))
                    r = m(t).numpy()
                return np.mean((np.array(X) - r)**2, axis=1)

        # Make AEWrapper available in the global scope for unpickling
        import __main__
        __main__.AEWrapper = AEWrapper
        __main__.Autoencoder = Autoencoder

    except ImportError:
        pass  # No PyTorch — will fail on AEWrapper but MLPRegressor will still work

    _ae_model     = joblib.load(AE_MODEL_PATH)
    _ae_scaler    = joblib.load(AE_SCALER_PATH)
    _ae_errors    = np.load(AE_ERRORS_PATH)
    _ae_p99       = np.load(AE_P99_PATH)   if os.path.exists(AE_P99_PATH)    else None
    _ae_count_idx = (np.load(AE_CNTIDX_PATH).tolist()
                     if os.path.exists(AE_CNTIDX_PATH) else _DEFAULT_COUNT_IDX)


def is_trained():
    return os.path.exists(AE_MODEL_PATH)
