import io
from datetime import date, timedelta
from PIL import Image
from tests.conftest import login_token


def _make_image_bytes(color=(30, 58, 95)):
    buf = io.BytesIO()
    img = Image.new("RGB", (160, 120), color)
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def test_health_and_meta(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert abs(sum(data["ai_weights"].values()) - 1.0) < 1e-6

    depts = client.get("/api/meta/departments").get_json()["departments"]
    cats = client.get("/api/meta/categories").get_json()["categories"]
    assert len(depts) == 2
    assert len(cats) == 2


def test_college_email_validation_and_role_protection(client):
    # Invalid domain rejected
    r_bad = client.post(
        "/api/auth/register",
        json={"full_name": "Outsider", "email": "user@gmail.com", "password": "Password1"},
    )
    assert r_bad.status_code == 400

    # Privilege escalation rejected
    r_priv = client.post(
        "/api/auth/register",
        json={
            "full_name": "Sneaky",
            "email": "sneaky@college.edu",
            "password": "Password1",
            "role": "main_admin",
        },
    )
    assert r_priv.status_code == 403

    # Valid student registration
    r_ok = client.post(
        "/api/auth/register",
        json={
            "full_name": "New Student",
            "email": "new.student@college.edu",
            "password": "Password1",
            "role": "student",
        },
    )
    assert r_ok.status_code == 201
    assert r_ok.get_json()["user"]["role"] == "student"


def test_rbac_protects_admin_routes(client):
    student_token = login_token(client, "student1@college.edu", "Pass@123")
    res = client.get(
        "/api/admin/analytics", headers={"Authorization": f"Bearer {student_token}"}
    )
    assert res.status_code == 403

    admin_token = login_token(client, "admin@college.edu", "Admin@123")
    res_admin = client.get(
        "/api/admin/analytics", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res_admin.status_code == 200
    assert res_admin.get_json()["kpis"]["total_users"] == 4


def test_reject_invalid_image_upload(client):
    student_token = login_token(client, "student1@college.edu", "Pass@123")
    res = client.post(
        "/api/lost-items",
        headers={"Authorization": f"Bearer {student_token}"},
        data={
            "item_name": "Fake Image Item",
            "category_id": "1",
            "description": "Testing upload validation security",
            "date_lost": date.today().isoformat(),
            "location_lost": "Library",
            "image": (io.BytesIO(b"not a real image"), "evil.png"),
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 400


def test_full_end_to_end_ai_matching_claim_and_recovery(client):
    s1_token = login_token(client, "student1@college.edu", "Pass@123")
    s2_token = login_token(client, "student2@college.edu", "Pass@123")
    admin_token = login_token(client, "admin@college.edu", "Admin@123")

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    today = date.today().isoformat()

    # Student 1 reports lost black Sony headphones with photo + private identifying note
    r_lost = client.post(
        "/api/lost-items",
        headers={"Authorization": f"Bearer {s1_token}"},
        data={
            "item_name": "Sony WH-1000XM4 Headphones",
            "category_id": "1",
            "description": "Black wireless noise cancelling headphones in grey case",
            "color": "Black",
            "brand": "Sony",
            "date_lost": yesterday,
            "location_lost": "Central Library 2nd Floor",
            "private_identifying_details": "SECRET-SERIAL-9988",
            "image": (_make_image_bytes((30, 40, 60)), "lost_hp.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_lost.status_code == 201
    lost_id = r_lost.get_json()["item"]["id"]

    # Public browse MUST hide private identifying details
    public_view = client.get(f"/api/lost-items/{lost_id}").get_json()["item"]
    assert "private_identifying_details" not in public_view

    # Student 2 reports matching found headphones with similar photo
    r_found = client.post(
        "/api/found-items",
        headers={"Authorization": f"Bearer {s2_token}"},
        data={
            "item_name": "Sony Wireless Headphones",
            "category_id": "1",
            "description": "Black Sony noise cancelling headset found in grey case",
            "color": "Black",
            "brand": "Sony",
            "date_found": today,
            "location_found": "Central Library Reading Hall",
            "image": (_make_image_bytes((32, 42, 62)), "found_hp.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_found.status_code == 201
    found_data = r_found.get_json()
    found_id = found_data["item"]["id"]
    assert found_data["matches_found"] >= 1

    top_match = found_data["top_matches"][0]
    assert top_match["overall_score"] >= 60.0
    assert top_match["text_similarity"] > 0
    assert top_match["image_similarity"] > 0
    assert top_match["category_similarity"] == 100.0
    assert top_match["matching_reasons"]

    # Advisory only: item is 'Potential Match', NOT auto-returned/approved
    assert client.get(f"/api/found-items/{found_id}").get_json()["item"]["status"] == "Potential Match"

    # Student 1 received match notification
    notifs = client.get(
        "/api/notifications", headers={"Authorization": f"Bearer {s1_token}"}
    ).get_json()
    assert notifs["unread_count"] >= 1

    # Student 1 submits ownership claim
    r_claim = client.post(
        "/api/claims",
        headers={"Authorization": f"Bearer {s1_token}"},
        json={
            "found_item_id": found_id,
            "lost_item_id": lost_id,
            "match_id": top_match["id"],
            "proof_description": "My Sony headphones left at the library 2nd floor table.",
            "identifying_answers": "Serial ends in 9988.",
        },
    )
    assert r_claim.status_code == 201
    claim_id = r_claim.get_json()["claim"]["id"]

    # Admin requests additional evidence
    r_ev_req = client.post(
        f"/api/claims/{claim_id}/review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"action": "request_evidence", "additional_evidence_request": "Upload purchase receipt photo."},
    )
    assert r_ev_req.status_code == 200
    assert r_ev_req.get_json()["claim"]["status"] == "Evidence Requested"

    # Student 1 responds with evidence
    r_ev_res = client.post(
        f"/api/claims/{claim_id}/submit-evidence",
        headers={"Authorization": f"Bearer {s1_token}"},
        json={"response": "Purchased on Amazon order #402-1192-9988."},
    )
    assert r_ev_res.status_code == 200
    assert r_ev_res.get_json()["claim"]["status"] == "Under Verification"

    # Admin approves claim and marks returned
    r_app = client.post(
        f"/api/claims/{claim_id}/review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"action": "approve", "handover_location": "Central Desk"},
    )
    assert r_app.status_code == 200
    assert r_app.get_json()["claim"]["status"] == "Approved"

    r_ret = client.post(
        f"/api/claims/{claim_id}/review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"action": "return", "notes": "ID checked and handed over."},
    )
    assert r_ret.status_code == 200
    assert r_ret.get_json()["claim"]["status"] == "Returned"

    # Analytics reflects real recovery count & CSV export works
    analytics = client.get(
        "/api/admin/analytics", headers={"Authorization": f"Bearer {admin_token}"}
    ).get_json()
    assert analytics["kpis"]["recovered_found_items"] == 1
    assert analytics["kpis"]["recovery_rate"] == 100.0

    csv_res = client.get(
        "/api/admin/reports/export?type=all",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert csv_res.status_code == 200
    assert b"Sony WH-1000XM4" in csv_res.data


def test_production_config_validation_and_mysql_normalization(monkeypatch):
    import pytest
    from config import ProductionConfig, _normalize_database_url

    assert (
        _normalize_database_url("mysql://user:pass@db.example.com:3306/campus")
        == "mysql+pymysql://user:pass@db.example.com:3306/campus"
    )

    # Reject SQLite / missing secrets / wildcard CORS in production
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "short")
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", "short")
    monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_DATABASE_URI", "sqlite:///local.db")
    monkeypatch.setattr(ProductionConfig, "CORS_ORIGINS", ["*"])
    with pytest.raises(RuntimeError) as exc_info:
        ProductionConfig.validate()
    msg = str(exc_info.value)
    assert "SECRET_KEY" in msg
    assert "JWT_SECRET_KEY" in msg
    assert "SQLite" in msg
    assert "CORS_ORIGINS" in msg

    # Accept valid production configuration
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "a" * 48)
    monkeypatch.setattr(ProductionConfig, "JWT_SECRET_KEY", "b" * 48)
    monkeypatch.setattr(
        ProductionConfig,
        "SQLALCHEMY_DATABASE_URI",
        "mysql+pymysql://appuser:placeholder@db.host:3306/campus_lost_found",
    )
    monkeypatch.setattr(ProductionConfig, "CORS_ORIGINS", ["https://campus.vercel.app"])
    monkeypatch.delenv("USE_SQLITE", raising=False)
    ProductionConfig.validate()


def test_security_headers_and_health_storage_metadata(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    data = res.get_json()
    assert data["upload_dir_writable"] is True
    assert "storage_backend" in data
    assert "environment" in data

    # Block path traversal on /api/uploads
    traversal = client.get("/api/uploads/..%2Fconfig.py")
    assert traversal.status_code in (400, 404)
