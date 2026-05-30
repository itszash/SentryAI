import io
import json
import pandas as pd
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from ..processing import ingest_auth_logs, ingest_file_logs, ingest_command_logs
from ..scoring import train_model

upload_bp = Blueprint('upload', __name__)

INGESTORS = {
    'auth':    ingest_auth_logs,
    'file':    ingest_file_logs,
    'command': ingest_command_logs,
}


def _read_file(file):
    filename = file.filename.lower()
    content = file.read()
    if filename.endswith('.csv'):
        return pd.read_csv(io.BytesIO(content))
    if filename.endswith('.json'):
        data = json.loads(content)
        return pd.DataFrame(data if isinstance(data, list) else [data])
    raise ValueError('Only CSV and JSON files are supported.')


@upload_bp.route('/<log_type>', methods=['POST'])
@jwt_required()
def upload(log_type):
    if log_type not in INGESTORS:
        return jsonify({'message': f'Unknown log type: {log_type}'}), 400

    if 'file' not in request.files:
        return jsonify({'message': 'No file provided'}), 400

    file = request.files['file']
    if not file.filename:
        return jsonify({'message': 'Empty filename'}), 400

    try:
        df = _read_file(file)
        inserted, errors = INGESTORS[log_type](df)

        # Auto-run anomaly detection after every upload
        analysis = train_model()

        return jsonify({
            'message':       'Upload successful — analysis complete',
            'rows_processed': inserted,
            'errors':         errors[:10],
            'analysis':       analysis
        })

    except ValueError as e:
        return jsonify({'message': str(e)}), 400
    except Exception as e:
        return jsonify({'message': f'Processing failed: {str(e)}'}), 500
