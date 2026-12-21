from extensions import db
from models.user import utcnow

ITEM_STATUSES = (
    "Reported",
    "Potential Match",
    "Claim Submitted",
    "Under Verification",
    "Approved",
    "Returned",
    "Closed",
)


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(50), nullable=False, default="package")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class LostItem(db.Model):
    __tablename__ = "lost_items"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    item_name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    color = db.Column(db.String(60), nullable=True)
    brand = db.Column(db.String(100), nullable=True)
    date_lost = db.Column(db.Date, nullable=False, index=True)
    location_lost = db.Column(db.String(200), nullable=False)
    image_filename = db.Column(db.String(255), nullable=True)
    private_identifying_details = db.Column(db.Text, nullable=True)
    status = db.Column(
        db.Enum(*ITEM_STATUSES, name="lost_status_enum", native_enum=False),
        nullable=False,
        default="Reported",
        index=True,
    )
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    reporter = db.relationship("User", back_populates="lost_items")
    category = db.relationship("Category")
    department = db.relationship("Department")
    matches = db.relationship(
        "ItemMatch",
        back_populates="lost_item",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    def to_dict(self, include_private=False):
        data = {
            "id": self.id,
            "item_type": "lost",
            "user_id": self.user_id,
            "reporter": self.reporter.to_public_summary() if self.reporter else None,
            "category_id": self.category_id,
            "category_name": self.category.name if self.category else None,
            "department_id": self.department_id,
            "department_name": self.department.name if self.department else None,
            "department_code": self.department.code if self.department else None,
            "item_name": self.item_name,
            "description": self.description,
            "color": self.color,
            "brand": self.brand,
            "date_lost": self.date_lost.isoformat() if self.date_lost else None,
            "event_date": self.date_lost.isoformat() if self.date_lost else None,
            "location_lost": self.location_lost,
            "location": self.location_lost,
            "image_filename": self.image_filename,
            "image_url": f"/api/uploads/{self.image_filename}" if self.image_filename else None,
            "status": self.status,
            "match_count": self.matches.count(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_private:
            data["private_identifying_details"] = self.private_identifying_details
            if self.reporter:
                data["reporter_email"] = self.reporter.email
                data["reporter_phone"] = self.reporter.phone
        return data


class FoundItem(db.Model):
    __tablename__ = "found_items"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    item_name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    color = db.Column(db.String(60), nullable=True)
    brand = db.Column(db.String(100), nullable=True)
    date_found = db.Column(db.Date, nullable=False, index=True)
    location_found = db.Column(db.String(200), nullable=False)
    current_custody_location = db.Column(
        db.String(200), nullable=True, default="Central Lost & Found Desk"
    )
    image_filename = db.Column(db.String(255), nullable=True)
    private_identifying_details = db.Column(db.Text, nullable=True)
    status = db.Column(
        db.Enum(*ITEM_STATUSES, name="found_status_enum", native_enum=False),
        nullable=False,
        default="Reported",
        index=True,
    )
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    reporter = db.relationship("User", back_populates="found_items")
    category = db.relationship("Category")
    department = db.relationship("Department")
    matches = db.relationship(
        "ItemMatch",
        back_populates="found_item",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    claims = db.relationship(
        "Claim",
        back_populates="found_item",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    def to_dict(self, include_private=False):
        data = {
            "id": self.id,
            "item_type": "found",
            "user_id": self.user_id,
            "reporter": self.reporter.to_public_summary() if self.reporter else None,
            "category_id": self.category_id,
            "category_name": self.category.name if self.category else None,
            "department_id": self.department_id,
            "department_name": self.department.name if self.department else None,
            "department_code": self.department.code if self.department else None,
            "item_name": self.item_name,
            "description": self.description,
            "color": self.color,
            "brand": self.brand,
            "date_found": self.date_found.isoformat() if self.date_found else None,
            "event_date": self.date_found.isoformat() if self.date_found else None,
            "location_found": self.location_found,
            "location": self.location_found,
            "current_custody_location": self.current_custody_location,
            "image_filename": self.image_filename,
            "image_url": f"/api/uploads/{self.image_filename}" if self.image_filename else None,
            "status": self.status,
            "match_count": self.matches.count(),
            "claim_count": self.claims.count(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_private:
            data["private_identifying_details"] = self.private_identifying_details
            if self.reporter:
                data["reporter_email"] = self.reporter.email
                data["reporter_phone"] = self.reporter.phone
        return data
