"""
Production-safe bootstrap script to create initial departments, categories,
and the first Main Admin account WITHOUT hardcoding any passwords.

Usage:
    # Option 1: via environment variables (ideal for CI/CD / Railway / Render shell)
    ADMIN_EMAIL=admin@college.edu ADMIN_PASSWORD=... python database/create_admin.py

    # Option 2: interactive prompt
    python database/create_admin.py
"""

import getpass
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import create_app
from extensions import bcrypt, db
from models import Category, Department, User

DEFAULT_DEPARTMENTS = [
    ("Computer Science & Engineering", "CSE", "Block A, Room 204", "cse-lf@college.edu"),
    ("Electronics & Communication", "ECE", "Block B, Room 112", "ece-lf@college.edu"),
    ("Mechanical Engineering", "MECH", "Block C, Room 105", "mech-lf@college.edu"),
    ("Civil Engineering", "CIVIL", "Block D, Room 108", "civil-lf@college.edu"),
    ("Central Library & Admin", "LIB", "Central Library Help Desk", "library-lf@college.edu"),
    ("Management Studies", "MBA", "Block E, Ground Floor", "mba-lf@college.edu"),
]

DEFAULT_CATEGORIES = [
    ("Electronics", "Laptops, smartphones, earbuds, chargers, smartwatches", "laptop"),
    ("ID Cards & Documents", "College ID cards, library cards, notebooks, certificates", "id-card"),
    ("Wallets & Keys", "Wallets, purses, bike/hostel keys, keychains", "wallet"),
    ("Bags & Backpacks", "Laptop bags, backpacks, tote bags, pouches", "backpack"),
    ("Bottles & Accessories", "Water bottles, glasses, umbrellas, watches", "bottle"),
    ("Academic Supplies", "Calculators, lab coats, drafters, textbooks", "calculator"),
]


def bootstrap():
    app = create_app()
    with app.app_context():
        db.create_all()

        # Seed default departments & categories if table is empty
        if Department.query.count() == 0:
            for name, code, loc, mail in DEFAULT_DEPARTMENTS:
                db.session.add(
                    Department(name=name, code=code, office_location=loc, contact_email=mail)
                )
            db.session.commit()
            print(f"Created {len(DEFAULT_DEPARTMENTS)} default departments.")

        if Category.query.count() == 0:
            for name, desc, icon in DEFAULT_CATEGORIES:
                db.session.add(Category(name=name, description=desc, icon=icon, is_active=True))
            db.session.commit()
            print(f"Created {len(DEFAULT_CATEGORIES)} default categories.")

        full_name = os.getenv("ADMIN_FULL_NAME", "").strip() or input("Admin full name: ").strip()
        email = os.getenv("ADMIN_EMAIL", "").strip().lower() or input("Admin email: ").strip().lower()
        password = os.getenv("ADMIN_PASSWORD") or getpass.getpass("Admin password (min 10 chars): ")

        if len(full_name) < 2 or "@" not in email or len(password) < 10:
            print("Error: Provide a valid name, email, and password (at least 10 characters).")
            sys.exit(1)

        existing = User.query.filter_by(email=email).first()
        if existing:
            print(f"User '{email}' already exists (role: {existing.role}). No changes made.")
            return

        lib = Department.query.filter_by(code="LIB").first()
        admin = User(
            full_name=full_name,
            email=email,
            password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
            role="main_admin",
            department_id=lib.id if lib else None,
            is_active=True,
        )
        db.session.add(admin)
        db.session.commit()
        print(f"Main Admin account created successfully for '{email}'.")


if __name__ == "__main__":
    bootstrap()
