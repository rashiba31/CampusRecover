import secrets
from typing import Optional
from extensions import db
from models import RecoveryRecord


def record_status_change(
    item_type: str,
    new_status: str,
    previous_status: Optional[str] = None,
    lost_item_id: Optional[int] = None,
    found_item_id: Optional[int] = None,
    claim_id: Optional[int] = None,
    handled_by: Optional[int] = None,
    handover_location: Optional[str] = None,
    recipient_name: Optional[str] = None,
    notes: Optional[str] = None,
    generate_code: bool = False,
) -> RecoveryRecord:
    code = f"RCV-{secrets.token_hex(3).upper()}" if generate_code else None
    record = RecoveryRecord(
        item_type=item_type,
        lost_item_id=lost_item_id,
        found_item_id=found_item_id,
        claim_id=claim_id,
        previous_status=previous_status,
        new_status=new_status,
        handled_by=handled_by,
        handover_location=handover_location,
        recipient_name=recipient_name,
        verification_code=code,
        notes=notes,
    )
    db.session.add(record)
    return record
