from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt
from ..scoring import train_model, model_status
from ..network import network_summary

model_bp = Blueprint('model', __name__)


@model_bp.route('/train', methods=['POST'])
@jwt_required()
def train():
    claims = get_jwt()
    if claims.get('role') != 'admin':
        return jsonify({'message': 'Admin access required'}), 403

    try:
        result = train_model()
        return jsonify({
            'message':      'Model trained successfully',
            'users_scored': result['users_scored'],
            'new_alerts':   result['new_alerts'],
            'model':        result['model'],
            'alerts':       result['alerts']
        })
    except Exception as e:
        return jsonify({'message': f'Training failed: {str(e)}'}), 500


@model_bp.route('/status', methods=['GET'])
@jwt_required()
def status():
    """Check which models are trained and ready."""
    return jsonify(model_status())


@model_bp.route('/network-summary', methods=['GET'])
@jwt_required()
def get_network_summary():
    return jsonify(network_summary())
