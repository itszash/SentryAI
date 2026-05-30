"""
Network anomaly analysis.
Detects unusual IP patterns, lateral movement, and access graph anomalies.
"""
from collections import defaultdict
from .models import AuthLog, FileLog, MonitoredUser


def analyze_network(user_id):
    """
    Returns a dict of network-level anomaly indicators for a user.
    """
    auth_logs = AuthLog.query.filter_by(monitored_user_id=user_id).all()
    file_logs = FileLog.query.filter_by(monitored_user_id=user_id).all()

    # IP diversity — many unique IPs = potential credential sharing / lateral movement
    ips = [l.source_ip for l in auth_logs if l.source_ip]
    unique_ips = len(set(ips))
    ip_diversity_score = min(unique_ips * 10, 100)

    # Rapid IP switching — many IPs in short time windows
    rapid_switch = _detect_rapid_ip_switch(auth_logs)

    # Access spread — number of distinct filenames accessed (breadth of access)
    filenames = [l.filename for l in file_logs if l.filename]
    unique_files = len(set(filenames))
    access_spread = min(unique_files * 2, 100)

    # Failed auth ratio
    failed = sum(1 for l in auth_logs if not l.success)
    fail_ratio = failed / max(len(auth_logs), 1)

    network_anomaly_score = (
        ip_diversity_score * 0.35 +
        (100 if rapid_switch else 0) * 0.35 +
        access_spread * 0.15 +
        fail_ratio * 100 * 0.15
    )

    return {
        'unique_ips': unique_ips,
        'ip_diversity_score': round(ip_diversity_score, 1),
        'rapid_ip_switch': rapid_switch,
        'unique_files_accessed': unique_files,
        'access_spread_score': round(access_spread, 1),
        'failed_auth_ratio': round(fail_ratio, 3),
        'network_anomaly_score': round(network_anomaly_score, 1)
    }


def _detect_rapid_ip_switch(auth_logs):
    """True if user logged in from 3+ IPs within a 1-hour window."""
    if len(auth_logs) < 3:
        return False
    logs = sorted(auth_logs, key=lambda l: l.timestamp)
    window = []
    for log in logs:
        if not log.source_ip or not log.timestamp:
            continue
        window = [w for w in window
                  if (log.timestamp - w.timestamp).total_seconds() <= 3600]
        window.append(log)
        ips_in_window = set(w.source_ip for w in window if w.source_ip)
        if len(ips_in_window) >= 3:
            return True
    return False


def network_summary():
    """Global network stats across all users."""
    users = MonitoredUser.query.all()
    results = []
    for u in users:
        stats = analyze_network(u.id)
        stats['user_id'] = u.id
        stats['username'] = u.username
        results.append(stats)
    return sorted(results, key=lambda r: r['network_anomaly_score'], reverse=True)
