from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required
from ..models import MonitoredUser, Alert, CommandLog

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/summary', methods=['GET'])
@jwt_required()
def summary():
    users_monitored = MonitoredUser.query.count()
    anomalies_found = Alert.query.count()
    high_risk_users = MonitoredUser.query.filter(MonitoredUser.risk_score >= 60).count()
    cmd_total        = CommandLog.query.count()
    suspicious_total = CommandLog.query.filter_by(is_suspicious=True).count()
    return jsonify({
        'users_monitored':  users_monitored,
        'anomalies_found':  anomalies_found,
        'high_risk_users':  high_risk_users,
        'cmd_total':        cmd_total,
        'suspicious_total': suspicious_total,
    })


@dashboard_bp.route('/alerts', methods=['GET'])
@jwt_required()
def alerts():
    all_alerts = (
        Alert.query
        .order_by(Alert.timestamp.desc())
        .limit(200)
        .all()
    )
    return jsonify([a.to_dict() for a in all_alerts])
