import os
from datetime import timedelta
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from flask_cors import CORS

db = SQLAlchemy()
jwt = JWTManager()


def create_app():
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
        'DATABASE_URL', 'postgresql://threatwatch:threatwatch123@localhost:5432/threatwatch'
    )
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['JWT_SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-32bytes-padded!!')
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=8)
    app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB upload limit

    db.init_app(app)
    jwt.init_app(app)
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    with app.app_context():
        from . import models
        db.create_all()
        _seed_admin()
        _load_saved_models()

    from .routes.auth import auth_bp
    from .routes.upload import upload_bp
    from .routes.dashboard import dashboard_bp
    from .routes.users import users_bp
    from .routes.model import model_bp

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(upload_bp, url_prefix='/api/upload')
    app.register_blueprint(dashboard_bp, url_prefix='/api/dashboard')
    app.register_blueprint(users_bp, url_prefix='/api/users')
    app.register_blueprint(model_bp, url_prefix='/api/model')

    return app


def _load_saved_models():
    """Pre-load persisted models from disk so first request is fast."""
    import os
    from .scoring import _load_models
    if os.path.exists('/app/models/if_model.pkl'):
        _load_models()


def _seed_admin():
    from .models import User
    from werkzeug.security import generate_password_hash
    if not User.query.filter_by(email='admin@company.com').first():
        admin = User(
            email='admin@company.com',
            password_hash=generate_password_hash('admin123'),
            role='admin'
        )
        db.session.add(admin)
        db.session.commit()
