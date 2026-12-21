"""
Realistic demo database seeder for Campus Lost & Found.
Generates genuine PNG sample photos, populates all 9 relational tables,
and runs the REAL AI matching engine (no hardcoded match scores).
"""

import sys
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import create_app
from extensions import bcrypt, db
from models import (
    Category,
    Claim,
    Department,
    FoundItem,
    ItemMatch,
    LostItem,
    Notification,
    RecoveryRecord,
    User,
)
from services.ai_matcher import run_matching_engine
from services.image_utils import generate_item_illustration
from services.notifications import create_notification
from services.status_tracker import record_status_change


def seed_database(reset: bool = False):
    app = create_app()
    if app.config.get("ENV") == "production" and not (
        "--allow-prod-seed" in sys.argv
        or app.config.get("ALLOW_DEMO_SEED")
    ):
        raise RuntimeError(
            "Refusing to run demo seed data in production! Use database/create_admin.py instead."
        )
    with app.app_context():
        if reset:
            db.drop_all()
        db.create_all()

        if Department.query.count() > 0 and not reset:
            print("Database already seeded. Run with --reset to recreate sample data.")
            return

        upload_dir = Path(app.config["UPLOAD_FOLDER"])
        upload_dir.mkdir(parents=True, exist_ok=True)

        # 1. Departments
        departments_data = [
            ("Computer Science & Engineering", "CSE", "Block A, Room 204", "cse-lf@college.edu"),
            ("Electronics & Communication", "ECE", "Block B, Room 112", "ece-lf@college.edu"),
            ("Mechanical Engineering", "MECH", "Block C, Room 105", "mech-lf@college.edu"),
            ("Civil Engineering", "CIVIL", "Block D, Room 108", "civil-lf@college.edu"),
            ("Central Library & Admin", "LIB", "Central Library Help Desk", "library-lf@college.edu"),
            ("Management Studies", "MBA", "Block E, Ground Floor", "mba-lf@college.edu"),
        ]
        depts = {}
        for name, code, loc, mail in departments_data:
            d = Department(name=name, code=code, office_location=loc, contact_email=mail)
            db.session.add(d)
            depts[code] = d
        db.session.flush()

        # 2. Categories
        categories_data = [
            ("Electronics", "Laptops, smartphones, earbuds, chargers, smartwatches", "laptop"),
            ("ID Cards & Documents", "College ID cards, library cards, notebooks, certificates", "id-card"),
            ("Wallets & Keys", "Wallets, purses, bike/hostel keys, keychains", "wallet"),
            ("Bags & Backpacks", "Laptop bags, backpacks, tote bags, pouches", "backpack"),
            ("Bottles & Accessories", "Water bottles, glasses, umbrellas, watches", "bottle"),
            ("Academic Supplies", "Calculators, lab coats, drafters, textbooks", "calculator"),
        ]
        cats = {}
        for name, desc, icon in categories_data:
            c = Category(name=name, description=desc, icon=icon, is_active=True)
            db.session.add(c)
            cats[name] = c
        db.session.flush()

        # 3. Users (hashed with bcrypt)
        def mk_user(name, email, pw, role, dept_code, reg_id, phone):
            u = User(
                full_name=name,
                email=email,
                password_hash=bcrypt.generate_password_hash(pw).decode("utf-8"),
                role=role,
                department_id=depts[dept_code].id if dept_code else None,
                roll_or_employee_id=reg_id,
                phone=phone,
                is_active=True,
            )
            db.session.add(u)
            return u

        main_admin = mk_user("Dr. Arvind Krishnan", "admin@college.edu", "Admin@123", "main_admin", "LIB", "EMP-001", "9840011001")
        cse_admin = mk_user("Prof. Meera Nair", "cse.admin@college.edu", "Dept@123", "dept_admin", "CSE", "EMP-104", "9840011002")
        ece_admin = mk_user("Prof. Rajesh Sharma", "ece.admin@college.edu", "Dept@123", "dept_admin", "ECE", "EMP-205", "9840011003")
        faculty1 = mk_user("Dr. Kavitha Iyer", "kavitha.iyer@college.edu", "Faculty@123", "faculty", "CSE", "FAC-312", "9840011004")
        student1 = mk_user("Ananya Verma", "ananya.verma@college.edu", "Student@123", "student", "CSE", "22CSE041", "9840022001")
        student2 = mk_user("Rohan Patel", "rohan.patel@college.edu", "Student@123", "student", "ECE", "22ECE019", "9840022002")
        student3 = mk_user("Priya Subramanian", "priya.s@college.edu", "Student@123", "student", "MECH", "23ME014", "9840022003")
        student4 = mk_user("Karthik Reddy", "karthik.r@college.edu", "Student@123", "student", "MBA", "24MBA028", "9840022004")
        student5 = mk_user("Sneha Joshi", "sneha.j@college.edu", "Student@123", "student", "CIVIL", "23CV007", "9840022005")
        db.session.flush()

        # 4. Generate realistic synthetic item photos
        today = date.today()
        def photo(filename, title, subtitle, rgb1, rgb2, shape):
            generate_item_illustration(upload_dir / filename, title, subtitle, rgb1, rgb2, shape)
            return filename

        # Matched pairs (visual + textual similarity)
        p_lost_sony = photo("seed_lost_headphones.png", "Sony WH-1000XM4", "Black Headphones • Central Library", (30, 41, 59), (59, 130, 246), "headphones")
        p_found_sony = photo("seed_found_headphones.png", "Sony Wireless Headset", "Black • Library 2nd Floor", (32, 44, 62), (56, 128, 240), "headphones")

        p_lost_wallet = photo("seed_lost_wallet.png", "Fossil Leather Wallet", "Brown Bifold • Canteen", (120, 62, 32), (180, 110, 65), "wallet")
        p_found_wallet = photo("seed_found_wallet.png", "Brown Leather Wallet", "Fossil • Main Cafeteria", (118, 60, 30), (176, 108, 62), "wallet")

        p_lost_calc = photo("seed_lost_calc.png", "Casio fx-991EX", "Scientific Calc • Block B", (51, 65, 85), (14, 165, 233), "calculator")
        p_found_calc = photo("seed_found_calc.png", "Casio Scientific Calc", "Grey/Black • ECE Lab 2", (54, 68, 88), (16, 162, 230), "calculator")

        p_lost_bottle = photo("seed_lost_bottle.png", "Milton Thermosteel", "Navy Blue 1L • Auditorium", (15, 41, 74), (96, 165, 250), "bottle")
        p_found_bottle = photo("seed_found_bottle.png", "Blue Steel Water Bottle", "Milton 1L • Main Auditorium", (18, 44, 78), (94, 160, 248), "bottle")

        p_lost_bag = photo("seed_lost_bag.png", "HP Laptop Backpack", "Navy/Grey • Seminar Hall", (30, 58, 95), (148, 163, 184), "backpack")
        p_found_bag = photo("seed_found_bag.png", "Navy Backpack", "Laptop Compartment • Block A", (32, 60, 98), (144, 160, 180), "backpack")

        p_lost_id = photo("seed_lost_id.png", "Student ID Card", "Blue Lanyard • Parking Gate", (29, 78, 216), (147, 197, 253), "idcard")
        p_found_id = photo("seed_found_id.png", "College ID Card", "Lanyard Attached • Gate 2", (30, 80, 212), (145, 195, 250), "idcard")

        p_lost_phone = photo("seed_lost_phone.png", "iPhone 14 Blue", "Silicone Case • Sports Ground", (37, 99, 235), (191, 219, 254), "phone")
        p_found_keys = photo("seed_found_keys.png", "Honda Bike Keys", "Blue Tag • Block C Parking", (71, 85, 105), (59, 130, 246), "keys")
        p_lost_laptop = photo("seed_lost_laptop.png", "Dell Latitude Charger", "65W USB-C • Room A-201", (15, 23, 42), (100, 116, 139), "laptop")
        p_found_laptop = photo("seed_found_laptop.png", "Dell 65W Laptop Charger", "Black • CSE Lab 3", (18, 26, 46), (104, 120, 142), "laptop")

        # 5. Lost items
        lost_items = [
            LostItem(
                user_id=student1.id, category_id=cats["Electronics"].id, department_id=depts["CSE"].id,
                item_name="Sony WH-1000XM4 Headphones",
                description="Black over-ear wireless noise cancelling Sony headphones inside a dark grey zipper case. Left on reading table.",
                color="Black", brand="Sony", date_lost=today - timedelta(days=5),
                location_lost="Central Library 2nd Floor Reading Hall",
                image_filename=p_lost_sony,
                private_identifying_details="Small white scratch near the left ear cup hinge; sticker 'AV' inside the case.",
                status="Reported",
            ),
            LostItem(
                user_id=student2.id, category_id=cats["Wallets & Keys"].id, department_id=depts["ECE"].id,
                item_name="Fossil Brown Leather Wallet",
                description="Classic dark brown bifold leather wallet lost near the lunch tables at the main campus canteen.",
                color="Brown", brand="Fossil", date_lost=today - timedelta(days=9),
                location_lost="Main Campus Canteen Food Court",
                image_filename=p_lost_wallet,
                private_identifying_details="Contains metro smart card ending 4421 and a folded receipt from BookZone.",
                status="Reported",
            ),
            LostItem(
                user_id=student2.id, category_id=cats["Academic Supplies"].id, department_id=depts["ECE"].id,
                item_name="Casio fx-991EX ClassWiz Calculator",
                description="Grey and black scientific calculator with sliding cover left after Digital Circuits exam in Block B.",
                color="Black & Grey", brand="Casio", date_lost=today - timedelta(days=14),
                location_lost="Block B ECE Lab 2",
                image_filename=p_lost_calc,
                private_identifying_details="Roll number '22ECE019' written faintly inside the battery cover.",
                status="Reported",
            ),
            LostItem(
                user_id=student3.id, category_id=cats["Bottles & Accessories"].id, department_id=depts["MECH"].id,
                item_name="Milton Thermosteel Water Bottle",
                description="Navy blue 1L insulated stainless steel bottle with silver cap left near row F in the main auditorium.",
                color="Navy Blue", brand="Milton", date_lost=today - timedelta(days=22),
                location_lost="Main Auditorium Row F",
                image_filename=p_lost_bottle,
                private_identifying_details="Small dent at the bottom rim and blue vinyl sticker.",
                status="Reported",
            ),
            LostItem(
                user_id=faculty1.id, category_id=cats["Electronics"].id, department_id=depts["CSE"].id,
                item_name="Dell 65W USB-C Laptop Charger",
                description="Black Dell Latitude power adapter with velcro cable tie left plugged near podium in Block A room 201.",
                color="Black", brand="Dell", date_lost=today - timedelta(days=34),
                location_lost="Block A Room A-201",
                image_filename=p_lost_laptop,
                private_identifying_details="Orange marker dot on the USB-C plug housing.",
                status="Reported",
            ),
            LostItem(
                user_id=student4.id, category_id=cats["Bags & Backpacks"].id, department_id=depts["MBA"].id,
                item_name="HP Navy Laptop Backpack",
                description="Navy blue and slate grey laptop backpack containing presentation notes and pen drive.",
                color="Navy Blue", brand="HP", date_lost=today - timedelta(days=48),
                location_lost="Block A Seminar Hall",
                image_filename=p_lost_bag,
                private_identifying_details="Metal campus badge pinned to the front pocket strap.",
                status="Reported",
            ),
            LostItem(
                user_id=student5.id, category_id=cats["ID Cards & Documents"].id, department_id=depts["CIVIL"].id,
                item_name="College Student ID Card",
                description="Official college student ID card attached to a blue printed campus lanyard.",
                color="Blue", brand=None, date_lost=today - timedelta(days=3),
                location_lost="Main Parking Gate 2",
                image_filename=p_lost_id,
                private_identifying_details="Name: Sneha Joshi, Roll No: 23CV007, Blood Group: B+.",
                status="Reported",
            ),
            LostItem(
                user_id=student3.id, category_id=cats["Electronics"].id, department_id=depts["MECH"].id,
                item_name="iPhone 14 Blue Smartphone",
                description="Light blue iPhone 14 in transparent silicone bumper case lost near the basketball court bench.",
                color="Blue", brand="Apple", date_lost=today - timedelta(days=65),
                location_lost="Sports Ground Basketball Court",
                image_filename=p_lost_phone,
                private_identifying_details="Lockscreen wallpaper is a mountain lake sunset; IMEI last 4: 8821.",
                status="Reported",
            ),
        ]
        for l in lost_items:
            db.session.add(l)

        # 6. Found items
        found_items = [
            FoundItem(
                user_id=student4.id, category_id=cats["Electronics"].id, department_id=depts["CSE"].id,
                item_name="Sony Wireless Over-Ear Headphones",
                description="Black Sony wireless headphones found in a grey protective pouch under a study table on the 2nd floor.",
                color="Black", brand="Sony", date_found=today - timedelta(days=4),
                location_found="Central Library 2nd Floor",
                current_custody_location="Central Library Help Desk",
                image_filename=p_found_sony,
                private_identifying_details="Has faint mark on left hinge and initials inside pouch.",
                status="Reported",
            ),
            FoundItem(
                user_id=student1.id, category_id=cats["Wallets & Keys"].id, department_id=depts["ECE"].id,
                item_name="Brown Fossil Leather Wallet",
                description="Dark brown leather bifold wallet discovered beneath a chair in the main cafeteria.",
                color="Brown", brand="Fossil", date_found=today - timedelta(days=8),
                location_found="Main Cafeteria Food Court",
                current_custody_location="Central Lost & Found Desk",
                image_filename=p_found_wallet,
                private_identifying_details="Contains a transit card and a bookstore receipt.",
                status="Reported",
            ),
            FoundItem(
                user_id=ece_admin.id, category_id=cats["Academic Supplies"].id, department_id=depts["ECE"].id,
                item_name="Casio Scientific Calculator",
                description="Black and grey Casio fx-991EX scientific calculator handed in after lab session in Block B.",
                color="Grey & Black", brand="Casio", date_found=today - timedelta(days=13),
                location_found="Block B ECE Lab 2",
                current_custody_location="ECE Department Office, Room 112",
                image_filename=p_found_calc,
                private_identifying_details="Roll number etched inside rear cover.",
                status="Reported",
            ),
            FoundItem(
                user_id=student5.id, category_id=cats["Bottles & Accessories"].id, department_id=depts["MECH"].id,
                item_name="Blue Milton Steel Water Bottle",
                description="Navy blue 1 litre Milton thermosteel bottle picked up after college seminar in the main auditorium.",
                color="Navy Blue", brand="Milton", date_found=today - timedelta(days=21),
                location_found="Main Auditorium",
                current_custody_location="MECH Department Office, Room 105",
                image_filename=p_found_bottle,
                private_identifying_details="Small dent on bottom base.",
                status="Returned",
            ),
            FoundItem(
                user_id=cse_admin.id, category_id=cats["Electronics"].id, department_id=depts["CSE"].id,
                item_name="Dell 65W Laptop Charger",
                description="Black Dell USB-C laptop power adapter turned in from Block A CSE wing.",
                color="Black", brand="Dell", date_found=today - timedelta(days=33),
                location_found="Block A CSE Lab 3",
                current_custody_location="CSE Department Office, Room 204",
                image_filename=p_found_laptop,
                private_identifying_details="Orange paint dot on the connector tip.",
                status="Reported",
            ),
            FoundItem(
                user_id=student2.id, category_id=cats["Bags & Backpacks"].id, department_id=depts["MBA"].id,
                item_name="Navy Blue Laptop Backpack",
                description="HP navy backpack found left unattended outside the Block A seminar hall.",
                color="Navy Blue", brand="HP", date_found=today - timedelta(days=47),
                location_found="Block A Seminar Hall Lobby",
                current_custody_location="Central Lost & Found Desk",
                image_filename=p_found_bag,
                private_identifying_details="Badge pinned to side strap.",
                status="Reported",
            ),
            FoundItem(
                user_id=student3.id, category_id=cats["ID Cards & Documents"].id, department_id=depts["CIVIL"].id,
                item_name="Campus Student ID Card with Lanyard",
                description="College ID card on a blue lanyard recovered near Parking Gate 2 security booth.",
                color="Blue", brand=None, date_found=today - timedelta(days=2),
                location_found="Gate 2 Parking Area",
                current_custody_location="Main Security Desk",
                image_filename=p_found_id,
                private_identifying_details="Belongs to Civil Engineering batch 2023.",
                status="Reported",
            ),
            FoundItem(
                user_id=student4.id, category_id=cats["Wallets & Keys"].id, department_id=depts["MECH"].id,
                item_name="Honda Two-Wheeler Keys",
                description="Silver Honda bike key set with a blue rubber keychain tag found near Block C bike stand.",
                color="Silver & Blue", brand="Honda", date_found=today - timedelta(days=6),
                location_found="Block C Two-Wheeler Parking",
                current_custody_location="Main Security Desk",
                image_filename=p_found_keys,
                private_identifying_details="Key number stamped on tag: H-204.",
                status="Reported",
            ),
        ]
        for f in found_items:
            db.session.add(f)

        db.session.flush()

        # Record initial reported statuses
        for l in lost_items:
            record_status_change("lost", "Reported", None, lost_item_id=l.id, handled_by=l.user_id, notes="Initial lost item report.")
        for f in found_items:
            record_status_change("found", "Reported", None, found_item_id=f.id, handled_by=f.user_id, handover_location=f.current_custody_location, notes="Initial found item registration.")
        db.session.commit()

        # 7. Run REAL AI Matching Engine across all pairs
        matches = run_matching_engine(
            upload_folder=app.config["UPLOAD_FOLDER"],
            threshold=42.0,
            weights=app.config.get("AI_MATCH_WEIGHTS"),
            notify=True,
        )

        # 8. Add realistic claims + recovery workflow history
        # Claim 1: Pending claim on Sony Headphones
        m_sony = ItemMatch.query.filter_by(lost_item_id=lost_items[0].id, found_item_id=found_items[0].id).first()
        claim1 = Claim(
            claimant_id=student1.id,
            found_item_id=found_items[0].id,
            lost_item_id=lost_items[0].id,
            match_id=m_sony.id if m_sony else None,
            proof_description="These are my Sony WH-1000XM4 headphones left on Table 12 after studying for Data Structures.",
            identifying_answers="There is a small white scratch on the left hinge and 'AV' written on a sticker inside the zipper pouch.",
            status="Pending",
        )
        db.session.add(claim1)
        found_items[0].status = "Claim Submitted"
        lost_items[0].status = "Claim Submitted"

        # Claim 2: Evidence Requested on Fossil Wallet
        m_wallet = ItemMatch.query.filter_by(lost_item_id=lost_items[1].id, found_item_id=found_items[1].id).first()
        claim2 = Claim(
            claimant_id=student2.id,
            found_item_id=found_items[1].id,
            lost_item_id=lost_items[1].id,
            match_id=m_wallet.id if m_wallet else None,
            proof_description="I dropped my brown Fossil wallet at the canteen around 1:15 PM.",
            identifying_answers="Contains a green metro card and a bookstore receipt.",
            additional_evidence_request="Please confirm the last 4 digits of the metro smart card or approximate receipt amount.",
            status="Evidence Requested",
            reviewed_by=main_admin.id,
            admin_notes="Awaiting claimant confirmation of card suffix.",
        )
        db.session.add(claim2)
        found_items[1].status = "Under Verification"
        lost_items[1].status = "Under Verification"

        # Claim 3: Returned & completed recovery for Milton Bottle
        m_bottle = ItemMatch.query.filter_by(lost_item_id=lost_items[3].id, found_item_id=found_items[3].id).first()
        claim3 = Claim(
            claimant_id=student3.id,
            found_item_id=found_items[3].id,
            lost_item_id=lost_items[3].id,
            match_id=m_bottle.id if m_bottle else None,
            proof_description="Navy blue 1L Milton bottle left during the morning seminar.",
            identifying_answers="Has a tiny dent near the bottom rim and a blue sticker.",
            status="Returned",
            reviewed_by=main_admin.id,
            admin_notes="Verified student ID and dent mark. Handed over cleanly.",
        )
        db.session.add(claim3)
        lost_items[3].status = "Returned"
        found_items[3].status = "Returned"
        db.session.flush()

        record_status_change("found", "Claim Submitted", "Potential Match", found_item_id=found_items[0].id, claim_id=claim1.id, handled_by=student1.id, notes="Ownership claim submitted.")
        record_status_change("found", "Under Verification", "Claim Submitted", found_item_id=found_items[1].id, claim_id=claim2.id, handled_by=main_admin.id, notes="Admin requested additional evidence.")
        record_status_change("found", "Approved", "Under Verification", found_item_id=found_items[3].id, claim_id=claim3.id, handled_by=main_admin.id, handover_location="MECH Department Office", recipient_name=student3.full_name, notes="Ownership verified.", generate_code=True)
        record_status_change("found", "Returned", "Approved", found_item_id=found_items[3].id, claim_id=claim3.id, handled_by=main_admin.id, handover_location="MECH Department Office", recipient_name=student3.full_name, notes="Handed over to student after ID verification.", generate_code=True)
        record_status_change("lost", "Returned", "Approved", lost_item_id=lost_items[3].id, claim_id=claim3.id, handled_by=main_admin.id, recipient_name=student3.full_name, notes="Successfully recovered.")

        create_notification(
            user_id=student2.id,
            title="Additional evidence requested for your wallet claim",
            message="Please confirm the last 4 digits of the metro smart card inside the wallet.",
            notif_type="evidence",
            related_entity_type="claim",
            related_entity_id=claim2.id,
            send_email=False,
        )
        create_notification(
            user_id=student3.id,
            title="Item returned successfully!",
            message="Your Milton Thermosteel Water Bottle has been marked as returned. Thank you!",
            notif_type="status",
            related_entity_type="claim",
            related_entity_id=claim3.id,
            send_email=False,
        )
        create_notification(
            user_id=main_admin.id,
            title="Pending claim awaiting verification",
            message="Claim on 'Sony Wireless Over-Ear Headphones' submitted by Ananya Verma needs review.",
            notif_type="claim",
            related_entity_type="claim",
            related_entity_id=claim1.id,
            send_email=False,
        )

        db.session.commit()

        print(f"Seed complete!")
        print(f"  Departments: {Department.query.count()}")
        print(f"  Categories:  {Category.query.count()}")
        print(f"  Users:       {User.query.count()}")
        print(f"  Lost Items:  {LostItem.query.count()}")
        print(f"  Found Items: {FoundItem.query.count()}")
        print(f"  AI Matches:  {ItemMatch.query.count()} (computed dynamically by AI engine)")
        print(f"  Claims:      {Claim.query.count()}")
        print(f"  Records:     {RecoveryRecord.query.count()}")
        print(f"  Notifications: {Notification.query.count()}")
        if matches:
            print("\nTop AI Matches:")
            for m in matches[:5]:
                print(
                    f"  - {m.overall_score:5.1f}% | {m.lost_item.item_name} <-> {m.found_item.item_name} "
                    f"[text={m.text_similarity:.0f}% img={m.image_similarity:.0f}% cat={m.category_similarity:.0f}% loc={m.location_similarity:.0f}% date={m.date_similarity:.0f}% engine={m.image_engine}]"
                )


if __name__ == "__main__":
    seed_database(reset="--reset" in sys.argv)
