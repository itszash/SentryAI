from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from ..models import MonitoredUser, AuthLog, FileLog, CommandLog, Alert, RiskScore
from ..network import analyze_network
from ..processing import build_feature_vector
from ..drift import compute_drift

users_bp = Blueprint('users', __name__)


@users_bp.route('/<int:user_id>', methods=['GET'])
@jwt_required()
def get_user(user_id):
    user = MonitoredUser.query.get_or_404(user_id)
    return jsonify(user.to_dict())


@users_bp.route('/<int:user_id>/timeline', methods=['GET'])
@jwt_required()
def timeline(user_id):
    MonitoredUser.query.get_or_404(user_id)

    events = []

    for log in AuthLog.query.filter_by(monitored_user_id=user_id).all():
        events.append({
            'timestamp': log.timestamp.isoformat(),
            'event_type': 'Auth',
            'description': f"{log.event_type} from {log.source_ip or 'unknown IP'} ({'success' if log.success else 'failed'})"
        })

    for log in FileLog.query.filter_by(monitored_user_id=user_id).all():
        events.append({
            'timestamp': log.timestamp.isoformat(),
            'event_type': 'File',
            'description': f"{log.action} {log.filename}{' [SENSITIVE]' if log.is_sensitive else ''}"
        })

    for log in CommandLog.query.filter_by(monitored_user_id=user_id).all():
        events.append({
            'timestamp': log.timestamp.isoformat(),
            'event_type': 'Command',
            'description': f"{log.command}{' [SUSPICIOUS]' if log.is_suspicious else ''}"
        })

    events.sort(key=lambda e: e['timestamp'], reverse=True)
    return jsonify(events[:50])  # latest 50 events


@users_bp.route('/<int:user_id>/risk-trend', methods=['GET'])
@jwt_required()
def risk_trend(user_id):
    MonitoredUser.query.get_or_404(user_id)
    scores = (
        RiskScore.query
        .filter_by(monitored_user_id=user_id)
        .order_by(RiskScore.date.asc())
        .all()
    )
    return jsonify([s.to_dict() for s in scores])


@users_bp.route('/<int:user_id>/alerts', methods=['GET'])
@jwt_required()
def user_alerts(user_id):
    MonitoredUser.query.get_or_404(user_id)
    alerts = (
        Alert.query
        .filter_by(monitored_user_id=user_id)
        .order_by(Alert.timestamp.desc())
        .all()
    )
    return jsonify([a.to_dict() for a in alerts])


@users_bp.route('/<int:user_id>/commands', methods=['GET'])
@jwt_required()
def commands(user_id):
    MonitoredUser.query.get_or_404(user_id)

    page     = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 50, type=int)
    per_page = min(per_page, 200)  # cap

    q = (
        CommandLog.query
        .filter_by(monitored_user_id=user_id)
        .order_by(CommandLog.timestamp.desc())
    )
    total   = q.count()
    logs    = q.offset((page - 1) * per_page).limit(per_page).all()

    suspicious_total = CommandLog.query.filter_by(
        monitored_user_id=user_id, is_suspicious=True
    ).count()

    return jsonify({
        'total':            total,
        'suspicious_total': suspicious_total,
        'page':             page,
        'per_page':         per_page,
        'commands': [
            {
                'id':           l.id,
                'command':      l.command,
                'hostname':     l.hostname,
                'timestamp':    l.timestamp.isoformat() if l.timestamp else None,
                'is_suspicious': l.is_suspicious,
            }
            for l in logs
        ]
    })


@users_bp.route('/<int:user_id>/network', methods=['GET'])
@jwt_required()
def network(user_id):
    MonitoredUser.query.get_or_404(user_id)
    return jsonify(analyze_network(user_id))


@users_bp.route('/<int:user_id>/drift', methods=['GET'])
@jwt_required()
def drift(user_id):
    MonitoredUser.query.get_or_404(user_id)
    fv = build_feature_vector(user_id)
    if all(v == 0 for v in fv):
        return jsonify({'available': False, 'reason': 'No activity data for this user'})
    result = compute_drift(fv)
    if result is None:
        return jsonify({'available': False, 'reason': 'Drift model not trained yet'})
    result['available'] = True
    return jsonify(result)
