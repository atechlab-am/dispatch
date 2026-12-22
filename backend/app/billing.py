"""What a ticket is worth: the one definition shared by the ticket list, the CSV export and invoices.

These used to be separate copies of the same sums, and they had drifted: attaching a ticket to an
invoice billed hourly services on top of their hour logs and left the travel fee out. Anything that
prices a ticket must go through ticket_lines().
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

_CENT = Decimal("0.01")

# Keep in step with TRAVEL_FEES in src/App.jsx.
TRAVEL_FEES = {
    "travel_none": ("None (remote only)", Decimal("0")),
    "travel_15": ("Within 15 km", Decimal("40")),
    "travel_30": ("15–30 km", Decimal("60")),
    "travel_30p": ("30+ km", Decimal("80")),
}


def money(value) -> Decimal:
    """Exact cents (half-up). Going through str() avoids binary-float artefacts like 0.1 + 0.2."""
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class BillableLine:
    kind: str            # service | labour | material | travel
    description: str
    qty: Decimal
    unit_price: Decimal

    @property
    def amount(self) -> Decimal:
        return money(self.qty * self.unit_price)


def _value(enum_or_str) -> str:
    return getattr(enum_or_str, "value", enum_or_str)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def ticket_lines(ticket) -> list[BillableLine]:
    """Everything a ticket charges for. Every line's amount is exactly qty x unit price, so saving an
    invoice (which recomputes amounts that way) never changes a total."""
    lines = []
    for sl in ticket.service_lines:
        kind = _value(sl.type)
        if kind == "hourly":
            continue   # charged through the hour logs; a line here would bill the work twice
        if kind == "per_unit":
            qty, unit = _dec(sl.qty), _dec(sl.rate)
        else:          # flat: base price plus any extras, as one item
            qty, unit = Decimal("1"), _dec(sl.base) + _dec(sl.per_unit) * _dec(sl.extra_qty)
        lines.append(BillableLine("service", sl.name, qty, unit))
    for hl in ticket.hour_logs:
        if _dec(hl.hours) > 0:   # a timer that is still running has no hours yet
            lines.append(BillableLine("labour", f"Labour — {hl.description}" if hl.description else "Labour",
                                      _dec(hl.hours), _dec(hl.rate)))
    for tm in ticket.materials_used:
        lines.append(BillableLine("material", tm.name, _dec(tm.qty), _dec(tm.unit_price)))
    label, fee = TRAVEL_FEES.get(_value(ticket.travel_fee), ("", Decimal("0")))
    if fee > 0:
        lines.append(BillableLine("travel", f"Travel ({label})", Decimal("1"), fee))
    return lines


def ticket_subtotals(ticket) -> dict[str, Decimal]:
    """Totals per kind of charge, plus "total"."""
    out = {k: Decimal("0") for k in ("service", "labour", "material", "travel")}
    for line in ticket_lines(ticket):
        out[line.kind] += line.amount
    out["total"] = sum(out.values(), Decimal("0"))
    return out


def ticket_total(ticket) -> Decimal:
    return ticket_subtotals(ticket)["total"]
