"""Fingerprint of what the ticket editor can change, used to notice conflicting edits.

A save sends the whole ticket, so saving from an old copy silently undoes whatever someone else
saved in between. The editor sends back the revision it loaded; if the ticket has another one by
then, the save is refused.

`updated_at` can't do this job: SLA checks and invoicing touch it as well, and would cause false
alarms. Rows owned by the timer (started_at set) are left out because a ticket save never touches them.
"""
import hashlib
import json


def _plain(value):
    return getattr(value, "value", value)


def _money(value) -> str:
    return f"{value or 0:.2f}"


def ticket_revision(t) -> str:
    """Works on a Ticket row and on a TicketIn body: both use the same field names."""
    content = {
        "fields": [
            _plain(getattr(t, name)) for name in (
                "client_id", "assigned_to", "ticket_type", "status", "priority", "client_type",
                "client_name", "client_email", "client_phone", "client_address", "title",
                "description", "internal_notes", "travel_fee", "work_location", "needs_scheduling",
            )
        ],
        # Sorted: the order of child rows is not stored.
        "service_lines": sorted(
            [s.service_id, s.name, _plain(s.type), _money(s.rate), _money(s.base), _money(s.per_unit),
             s.per_unit_label, s.unit_label, s.qty, s.extra_qty]
            for s in t.service_lines
        ),
        "hour_logs": sorted(
            [str(h.date), _money(h.hours), _money(h.rate), h.description]
            for h in t.hour_logs if getattr(h, "started_at", None) is None
        ),
        "materials_used": sorted(
            [str(m.material_id or ""), m.name, _money(m.unit_price), m.qty] for m in t.materials_used
        ),
    }
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()[:32]
