import os
from pathlib import Path
from flask import Blueprint, abort, current_app, jsonify, send_from_directory
from models import Category, Department, FoundItem, LostItem
from services.ai_matcher import get_active_image_engine

meta_bp = Blueprint("meta", __name__, url_prefix="/api")


def _is_upload_dir_writable() -> bool:
    try:
        upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
        upload_dir.mkdir(parents=True, exist_ok=True)
        return os.access(str(upload_dir), os.W_OK)
    except OSError:
        return False


@meta_bp.route("/health", methods=["GET"])
def health():
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    db_mode = "sqlite" if db_uri.startswith("sqlite:") else "mysql"
    writable = _is_upload_dir_writable()
    return jsonify(
        {
            "status": "ok" if writable else "degraded",
            "environment": current_app.config.get("ENV", "development"),
            "database_mode": db_mode,
            "storage_backend": current_app.config.get("STORAGE_BACKEND", "local"),
            "upload_dir_writable": writable,
            "image_engine": get_active_image_engine(),
            "ai_weights": current_app.config.get("AI_MATCH_WEIGHTS"),
            "allowed_email_domains": current_app.config.get("ALLOWED_EMAIL_DOMAINS"),
        }
    )


@meta_bp.route("/meta/departments", methods=["GET"])
def list_departments():
    depts = Department.query.order_by(Department.name.asc()).all()
    return jsonify({"departments": [d.to_dict() for d in depts]})


@meta_bp.route("/meta/categories", methods=["GET"])
def list_categories():
    cats = Category.query.filter_by(is_active=True).order_by(Category.name.asc()).all()
    return jsonify({"categories": [c.to_dict() for c in cats]})


@meta_bp.route("/meta/public-stats", methods=["GET"])
def public_stats():
    total_lost = LostItem.query.count()
    total_found = FoundItem.query.count()
    recovered = (
        LostItem.query.filter(LostItem.status.in_(("Returned", "Closed"))).count()
        + FoundItem.query.filter(FoundItem.status.in_(("Returned", "Closed"))).count()
    )
    departments = Department.query.count()
    return jsonify(
        {
            "total_lost": total_lost,
            "total_found": total_found,
            "total_recovered": recovered,
            "departments": departments,
            "image_engine": get_active_image_engine(),
        }
    )


@meta_bp.route("/uploads/<path:filename>", methods=["GET"])
def serve_upload(filename):
    # Strictly block path traversal outside UPLOAD_FOLDER
    safe_name = os.path.basename(filename)
    if not safe_name or safe_name in (".", "..") or safe_name != filename:
        abort(400)
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    target = (upload_dir / safe_name).resolve()
    if not str(target).startswith(str(upload_dir)) or not target.is_file():
        abort(404)
    response = send_from_directory(str(upload_dir), safe_name)
    response.headers["Cache-Control"] = "public, max-age=86400"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
