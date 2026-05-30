from datetime import datetime
from . import db


# Table 1: System login accounts
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), default='analyst')  # admin | analyst
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {'id': self.id, 'email': self.email, 'role': self.role}


# Table 2: Subjects being monitored (from log data)
class MonitoredUser(db.Model):
    __tablename__ = 'monitored_users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120))
    department = db.Column(db.String(100))
    risk_score = db.Column(db.Float, default=0.0)
    last_seen = db.Column(db.DateTime)

    auth_logs = db.relationship('AuthLog', backref='monitored_user', lazy=True)
    file_logs = db.relationship('FileLog', backref='monitored_user', lazy=True)
    command_logs = db.relationship('CommandLog', backref='monitored_user', lazy=True)
    alerts = db.relationship('Alert', backref='monitored_user', lazy=True)
    risk_scores = db.relationship('RiskScore', backref='monitored_user', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'department': self.department,
            'risk_score': round(self.risk_score or 0, 1),
            'last_seen': self.last_seen.isoformat() if self.last_seen else None
        }


# Table 3: Auth log entries
class AuthLog(db.Model):
    __tablename__ = 'auth_logs'
    id = db.Column(db.Integer, primary_key=True)
    monitored_user_id = db.Column(db.Integer, db.ForeignKey('monitored_users.id'), nullable=False)
    event_id = db.Column(db.String(64), unique=True)
    event_type = db.Column(db.String(50))   # login | logout | failed_login
    timestamp = db.Column(db.DateTime, nullable=False)
    source_ip = db.Column(db.String(45))
    success = db.Column(db.Boolean, default=True)


# Table 4: File access log entries
class FileLog(db.Model):
    __tablename__ = 'file_logs'
    id = db.Column(db.Integer, primary_key=True)
    monitored_user_id = db.Column(db.Integer, db.ForeignKey('monitored_users.id'), nullable=False)
    event_id = db.Column(db.String(64), unique=True)
    filename = db.Column(db.String(500))
    action = db.Column(db.String(50))       # read | write | delete | copy
    timestamp = db.Column(db.DateTime, nullable=False)
    is_sensitive = db.Column(db.Boolean, default=False)


# Table 5: Command log entries
class CommandLog(db.Model):
    __tablename__ = 'command_logs'
    id = db.Column(db.Integer, primary_key=True)
    monitored_user_id = db.Column(db.Integer, db.ForeignKey('monitored_users.id'), nullable=False)
    event_id = db.Column(db.String(64), unique=True)
    command = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, nullable=False)
    hostname = db.Column(db.String(100))
    is_suspicious = db.Column(db.Boolean, default=False)


# Table 6: Alerts / anomalies
class Alert(db.Model):
    __tablename__ = 'alerts'
    id = db.Column(db.Integer, primary_key=True)
    monitored_user_id = db.Column(db.Integer, db.ForeignKey('monitored_users.id'), nullable=False)
    alert_type = db.Column(db.String(100))
    severity = db.Column(db.String(20))     # Critical | High | Medium | Low
    status = db.Column(db.String(20), default='Open')  # Open | Resolved
    anomaly_score = db.Column(db.Float)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    description = db.Column(db.Text)

    def to_dict(self):
        u = self.monitored_user
        return {
            'id': self.id,
            'user_id': self.monitored_user_id,
            'username': u.username if u else '',
            'alert_type': self.alert_type,
            'severity': self.severity,
            'status': self.status,
            'anomaly_score': self.anomaly_score,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'description': self.description
        }


# Table 7: Historical risk scores (one per user per day)
class RiskScore(db.Model):
    __tablename__ = 'risk_scores'
    id = db.Column(db.Integer, primary_key=True)
    monitored_user_id = db.Column(db.Integer, db.ForeignKey('monitored_users.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    score = db.Column(db.Float, nullable=False)
    __table_args__ = (db.UniqueConstraint('monitored_user_id', 'date'),)

    def to_dict(self):
        return {
            'date': self.date.isoformat(),
            'score': round(self.score, 1)
        }
