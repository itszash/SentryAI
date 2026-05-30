"""
Data ingestion, validation, normalization, and feature generation.
"""
import hashlib
from datetime import datetime
import pandas as pd
from . import db
from .models import MonitoredUser, AuthLog, FileLog, CommandLog

SENSITIVE_KEYWORDS = ['secret', 'password', 'private', '.key', '.pem', '.env',
                      'confidential', 'financial', 'salary', 'credential', 'token']

SUSPICIOUS_COMMANDS = [
    'rm -rf', 'chmod 777', 'wget', 'curl', 'nmap', 'passwd', 'sudo su',
    'dd if', 'base64', 'python -c', 'python3 -c', 'perl -e', 'ruby -e',
    '/dev/null', 'mkfifo', 'telnet', 'nc ', 'ncat', 'netcat',
    'powershell', 'cmd.exe', '/bin/sh', '/bin/bash -i',
    'iptables', 'useradd', 'usermod', 'crontab', 'at ', 'schtasks',
    'whoami', 'net user', 'net localgroup', 'systeminfo',
    'mimikatz', 'msfconsole', 'msfvenom',
    'eval(', 'exec(', 'os.system(', 'subprocess',
]


def _parse_timestamp(val):
    """Try common timestamp formats."""
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M:%SZ',
                '%m/%d/%Y %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(str(val).strip(), fmt)
        except ValueError:
            continue
    return None


def _get_or_create_user(username, email=None, department=None):
    user = MonitoredUser.query.filter_by(username=username).first()
    if not user:
        user = MonitoredUser(username=username, email=email, department=department)
        db.session.add(user)
        db.session.flush()
    return user


def _make_event_id(row_dict):
    """Hash row dict to deduplicate events."""
    raw = str(sorted(row_dict.items()))
    return hashlib.md5(raw.encode()).hexdigest()


# ── Auth Logs ────────────────────────────────────────────────────────────────

def ingest_auth_logs(df):
    required = {'username', 'timestamp'}
    missing = required - set(c.lower() for c in df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    df.columns = [c.lower().strip() for c in df.columns]
    errors, inserted = [], 0

    for i, row in df.iterrows():
        ts = _parse_timestamp(row.get('timestamp'))
        if not ts:
            errors.append(f"Row {i}: invalid timestamp '{row.get('timestamp')}'")
            continue

        username = str(row.get('username', '')).strip()
        if not username:
            errors.append(f"Row {i}: empty username")
            continue

        user = _get_or_create_user(
            username,
            email=row.get('email'),
            department=row.get('department')
        )
        user.last_seen = max(user.last_seen or ts, ts)

        event_id = row.get('event_id') or _make_event_id(row.to_dict())
        if AuthLog.query.filter_by(event_id=event_id).first():
            continue  # dedup

        success_val = str(row.get('success', 'true')).lower()
        success = success_val not in ('false', '0', 'fail', 'failed', 'no')

        log = AuthLog(
            monitored_user_id=user.id,
            event_id=event_id,
            event_type=row.get('event_type', 'login'),
            timestamp=ts,
            source_ip=row.get('source_ip') or row.get('ip'),
            success=success
        )
        db.session.add(log)
        inserted += 1

    db.session.commit()
    return inserted, errors


# ── File Logs ────────────────────────────────────────────────────────────────

def ingest_file_logs(df):
    required = {'username', 'timestamp', 'filename'}
    missing = required - set(c.lower() for c in df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    df.columns = [c.lower().strip() for c in df.columns]
    errors, inserted = [], 0

    for i, row in df.iterrows():
        ts = _parse_timestamp(row.get('timestamp'))
        if not ts:
            errors.append(f"Row {i}: invalid timestamp")
            continue

        username = str(row.get('username', '')).strip()
        if not username:
            continue

        user = _get_or_create_user(username, email=row.get('email'), department=row.get('department'))
        user.last_seen = max(user.last_seen or ts, ts)

        event_id = row.get('event_id') or _make_event_id(row.to_dict())
        if FileLog.query.filter_by(event_id=event_id).first():
            continue

        filename = str(row.get('filename', ''))
        is_sensitive = any(kw in filename.lower() for kw in SENSITIVE_KEYWORDS)

        log = FileLog(
            monitored_user_id=user.id,
            event_id=event_id,
            filename=filename,
            action=row.get('action', 'read'),
            timestamp=ts,
            is_sensitive=is_sensitive
        )
        db.session.add(log)
        inserted += 1

    db.session.commit()
    return inserted, errors


# ── Command Logs ─────────────────────────────────────────────────────────────

def ingest_command_logs(df):
    required = {'username', 'timestamp', 'command'}
    missing = required - set(c.lower() for c in df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    df.columns = [c.lower().strip() for c in df.columns]
    errors, inserted = [], 0

    for i, row in df.iterrows():
        ts = _parse_timestamp(row.get('timestamp'))
        if not ts:
            errors.append(f"Row {i}: invalid timestamp")
            continue

        username = str(row.get('username', '')).strip()
        if not username:
            continue

        user = _get_or_create_user(username, email=row.get('email'), department=row.get('department'))
        user.last_seen = max(user.last_seen or ts, ts)

        event_id = row.get('event_id') or _make_event_id(row.to_dict())
        if CommandLog.query.filter_by(event_id=event_id).first():
            continue

        command = str(row.get('command', ''))
        is_suspicious = any(kw in command.lower() for kw in SUSPICIOUS_COMMANDS)

        log = CommandLog(
            monitored_user_id=user.id,
            event_id=event_id,
            command=command,
            timestamp=ts,
            hostname=row.get('hostname'),
            is_suspicious=is_suspicious
        )
        db.session.add(log)
        inserted += 1

    db.session.commit()
    return inserted, errors


# ── Feature Generation ────────────────────────────────────────────────────────

def build_feature_vector(user_id):
    """Build a single feature vector for a monitored user (all-time aggregate)."""
    from sqlalchemy import func

    auth_logs = AuthLog.query.filter_by(monitored_user_id=user_id).all()
    file_logs = FileLog.query.filter_by(monitored_user_id=user_id).all()
    cmd_logs = CommandLog.query.filter_by(monitored_user_id=user_id).all()

    # Auth features
    login_count = len(auth_logs)
    failed_logins = sum(1 for l in auth_logs if not l.success)
    unique_ips = len(set(l.source_ip for l in auth_logs if l.source_ip))
    off_hours = sum(1 for l in auth_logs if l.timestamp and (l.timestamp.hour < 7 or l.timestamp.hour > 20))
    fail_rate = failed_logins / max(login_count, 1)

    # File features
    file_count = len(file_logs)
    sensitive_count = sum(1 for l in file_logs if l.is_sensitive)
    delete_count = sum(1 for l in file_logs if l.action == 'delete')
    sensitive_rate = sensitive_count / max(file_count, 1)

    # Command features
    cmd_count = len(cmd_logs)
    suspicious_count = sum(1 for l in cmd_logs if l.is_suspicious)
    unique_commands = len(set(l.command for l in cmd_logs if l.command))
    suspicious_rate = suspicious_count / max(cmd_count, 1)

    return [
        login_count, failed_logins, unique_ips, off_hours, fail_rate,
        file_count, sensitive_count, delete_count, sensitive_rate,
        cmd_count, suspicious_count, unique_commands, suspicious_rate
    ]
