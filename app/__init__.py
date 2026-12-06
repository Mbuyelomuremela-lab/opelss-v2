import uuid

from flask import Flask
from .config import Config
from .extensions import db, migrate, login_manager

def create_app():
    app = Flask(__name__, template_folder="templates")
    app.config.from_object(Config)

    db.init_app(app=app)
    
    # import models
    from .models import User, Address, user_address, Qualification, profile, user_qualification

    migrate.init_app(app=app, db=db)

    login_manager.init_app(app=app)
    login_manager.login_view = "auth.login"

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return User.query.filter_by(id=uuid.UUID(user_id)).first()
        except ValueError:
            return None

    # register blueprints
    from app.routes import auth_bp, user_bp, main_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(main_bp)
    
    return app