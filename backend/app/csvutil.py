"""CSV export hardening against formula injection ("CSV injection").

A cell that starts with = + - @ (or a tab / carriage return) is executed as a formula when the file is
opened in Excel / LibreOffice / Sheets, and ticket titles, lead names, notes and portal/inbound-email
content are attacker-controlled. Such cells are prefixed with an apostrophe so they open as plain text.
`unescape_cell` undoes that on import, so exporting and re-importing our own CSV round-trips unchanged.
"""
import csv
import re

_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"^[+-]?\d+(\.\d+)?$")   # "-50.00" is data, not a formula


def sanitize_cell(value):
    if isinstance(value, str) and value.startswith(_TRIGGERS) and not _PLAIN_NUMBER.match(value):
        return "'" + value
    return value


def unescape_cell(value: str) -> str:
    """Inverse of sanitize_cell for text read back from a CSV we exported."""
    if value.startswith("'") and value[1:].startswith(_TRIGGERS):
        return value[1:]
    return value


class _SafeWriter:
    def __init__(self, target):
        self._w = csv.writer(target)

    def writerow(self, row):
        return self._w.writerow([sanitize_cell(v) for v in row])

    def writerows(self, rows):
        for row in rows:
            self.writerow(row)


def writer(target) -> _SafeWriter:
    """Drop-in for csv.writer(target) that neutralises formula-looking cells."""
    return _SafeWriter(target)
