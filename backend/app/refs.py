"""Check ids sent by a client before they reach the database, where an unknown one is a 500."""
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models.models import Client, Material, Ticket, User


def check_refs(db: Session, *, client_id: Optional[int] = None, user_id: Optional[int] = None,
               ticket_id: Optional[str] = None) -> None:
    for model, value, label in ((Client, client_id, "Client"), (User, user_id, "Technician"), (Ticket, ticket_id, "Ticket")):
        if value is not None and value != "" and not db.query(model.id).filter(model.id == value).first():
            raise HTTPException(status_code=422, detail=f"{label} not found")


def known_material_ids(db: Session, ids) -> set[int]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return set()
    return {i for (i,) in db.query(Material.id).filter(Material.id.in_(wanted)).all()}
