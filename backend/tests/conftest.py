import shutil
import sys
import tempfile
from pathlib import Path
import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import create_app
from config import TestConfig
from extensions import bcrypt, db
from models import Category, Department, User


@pytest.fixture()
def app():
    tmp_uploads = tempfile.mkdtemp(prefix="campus_lf_test_uploads_")

    class _Cfg(TestConfig):
        UPLOAD_FOLDER = tmp_uploads

    flask_app = create_app(_Cfg)
    with flask_app.app_context():
        db.create_all()

        cse = Department(name="Computer Science", code="CSE", office_location="Block A")
        ece = Department(name="Electronics", code="ECE", office_location="Block B")
        db.session.add_all([cse, ece])
        cat_elec = Category(name="Electronics", icon="laptop")
        cat_wallet = Category(name="Wallets & Keys", icon="wallet")
        db.session.add_all([cat_elec, cat_wallet])
        db.session.flush()

        users = [
            User(
                full_name="Main Admin",
                email="admin@college.edu",
                password_hash=bcrypt.generate_password_hash("Admin@123").decode("utf-8"),
                role="main_admin",
                department_id=cse.id,
            ),
            User(
                full_name="Dept Admin CSE",
                email="dept@college.edu",
                password_hash=bcrypt.generate_password_hash("Dept@123").decode("utf-8"),
                role="dept_admin",
                department_id=cse.id,
            ),
            User(
                full_name="Student One",
                email="student1@college.edu",
                password_hash=bcrypt.generate_password_hash("Pass@123").decode("utf-8"),
                role="student",
                department_id=cse.id,
            ),
            User(
                full_name="Student Two",
                email="student2@college.edu",
                password_hash=bcrypt.generate_password_hash("Pass@123").decode("utf-8"),
                role="student",
                department_id=ece.id,
            ),
        ]
        db.session.add_all(users)
        db.session.commit()

        yield flask_app

        db.session.remove()
        db.drop_all()
    shutil.rmtree(tmp_uploads, ignore_errors=True)


@pytest.fixture()
def client(app):
    return app.test_client()


def login_token(client, email, password):
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.get_json()["access_token"]
