"""Records that look like they were entered twice, for the warning on the dashboard.

Only exact matches count (ignoring capitals, spaces, "Inc"/"Ltd" and the way a phone number is written): a warning
that is often wrong gets ignored. The check while typing a new lead (leads.check_duplicates) also finds similar names.
"""
import hashlib
import re
from collections import defaultdict

from sqlalchemy.orm import Session

from . import config
from .models.models import Client, ClientType, Lead, Material
from .routers.leads import _normalize_email, _normalize_name, _normalize_phone, _normalize_website

_MATCH_ORDER = ("name", "email", "phone", "website")


def _name(value: str) -> str:
    return re.sub(r"\s+", " ", _normalize_name(value.strip().rstrip(".")).rstrip(" ,"))


def _phone(value: str) -> str:
    digits = _normalize_phone(value)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits if len(digits) >= 7 else ""


def _group(entries: list[tuple[dict, set[tuple[str, str]]]]) -> list[dict]:
    """entries = (record, its (field, value) keys). Records that share a key, directly or through another one, form a group."""
    parent = list(range(len(entries)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    holders: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, (_, keys) in enumerate(entries):
        for key in keys:
            if key[1]:
                holders[key].append(i)
    shared = {key: who for key, who in holders.items() if len(who) > 1}
    for who in shared.values():
        for i in who[1:]:
            parent[root(i)] = root(who[0])

    fields: dict[int, set[str]] = defaultdict(set)
    for (field, _), who in shared.items():
        fields[root(who[0])].add(field)
    members: dict[int, list[dict]] = defaultdict(list)
    for i, (record, _) in enumerate(entries):
        if root(i) in fields:
            members[root(i)].append(record)
    return [
        {"matched_on": [f for f in _MATCH_ORDER if f in fields[r]], "records": records}
        for r, records in members.items()
    ]


def group_key(group: dict) -> str:
    """Names these records and what they share, so a hidden warning comes back when another record or match joins it."""
    parts = sorted(f"{r['type']}:{r['id']}" for r in group["records"]) + group["matched_on"]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def find_duplicates(db: Session, include_materials: bool) -> list[dict]:
    groups: list[dict] = []

    # A company's contacts share its name, and often its phone and email, so a company counts as one entry.
    accounts: dict[tuple, list] = defaultdict(list)
    rows = db.query(Client.id, Client.name, Client.email, Client.phone, Client.client_type, Client.company).order_by(Client.id)
    for c in rows:
        is_company = c.client_type == ClientType.business and c.company
        accounts[("company", c.company) if is_company else ("client", c.id)].append(c)

    entries: list[tuple[dict, set[tuple[str, str]]]] = []
    for (kind, value), people in accounts.items():
        first = next((c for c in people if c.name == value), people[0])
        keys = {("email", _normalize_email(c.email)) for c in people} | {("phone", _phone(c.phone)) for c in people}
        if first.client_type == ClientType.business:   # two people may have the same name, two companies may not
            keys.add(("name", _name(first.company or first.name)))
        entries.append(({"type": "client", "id": first.id, "name": first.company if kind == "company" else first.name}, keys))
        if kind == "company":   # the same contact twice in one company
            groups += _group([
                ({"type": "client", "id": c.id, "name": c.name, "detail": c.company}, {("name", _normalize_email(c.name))})
                for c in people
            ])

    if config.FEATURE_LEADS:
        # A converted lead lives on as its client, so it would always match that client.
        leads = db.query(
            Lead.id, Lead.business_name, Lead.contact_email, Lead.phone, Lead.contact_phone, Lead.website,
        ).filter(Lead.converted_client_id.is_(None)).order_by(Lead.id)
        entries += [
            ({"type": "lead", "id": l.id, "name": l.business_name}, {
                ("name", _name(l.business_name)), ("email", _normalize_email(l.contact_email)),
                ("phone", _phone(l.phone)), ("phone", _phone(l.contact_phone)), ("website", _normalize_website(l.website)),
            })
            for l in leads
        ]
    groups += _group(entries)

    if include_materials and config.FEATURE_MATERIALS:
        groups += _group([
            ({"type": "material", "id": m.id, "name": m.name, "detail": m.category},
             {("name", f"{_normalize_email(m.category)}\n{_normalize_email(m.name)}")})
            for m in db.query(Material.id, Material.name, Material.category).order_by(Material.id)
        ])
    for group in groups:
        group["key"] = group_key(group)
    return groups
