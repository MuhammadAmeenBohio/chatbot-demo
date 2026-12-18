"""Structured facts read from the knowledge base for templates (task 1.5).

Templates fill slots from these records, never from model output, so every
number in a template reply is a number in documents 01 and 07.

The parsing follows the layout of Docs/01-packages.md and
Docs/07-office-and-contact.md. When the real package sheet arrives (task 0.1),
keep that layout, or change only this module. `KBError` is raised when a field
cannot be read, so a malformed edit fails at load time, not mid-conversation.
"""

import re

from pydantic import BaseModel

from app.kb import OFFICE_ID, PACKAGES_ID, KBError, KnowledgeBase

# --- packages ----------------------------------------------------------------


class Hotel(BaseModel):
    name: str
    location: str  # as written: "about 900 m from Haram, shuttle service provided"


class Package(BaseModel):
    id: str
    name: str
    nights: int
    makkah_nights: int
    madinah_nights: int
    price_pkr: int
    room_basis: str
    departure: str
    availability: str
    makkah_hotel: Hotel
    madinah_hotel: Hotel
    included: list[str]
    not_included: list[str]


_SECTION = re.compile(r"^## (.+?)\n(.*?)(?=^## |\Z)", re.M | re.S)


def _field(body: str, label: str) -> str:
    m = re.search(rf"^- \*\*{re.escape(label)}:\*\* (.+)$", body, re.M)
    if not m:
        raise KBError(f"packages: missing '{label}'")
    return m.group(1).strip()


def _paragraph(body: str, label: str) -> str:
    """A bold-labelled paragraph that may wrap over several lines."""
    m = re.search(rf"^\*\*{re.escape(label)}:\*\* (.+?)(?:\n\s*\n|\Z)", body, re.M | re.S)
    if not m:
        raise KBError(f"packages: missing '{label}'")
    return " ".join(m.group(1).split())


def _items(paragraph: str) -> list[str]:
    return [p.strip() for p in paragraph.rstrip(".").split(",") if p.strip()]


def _hotel(body: str, city: str) -> Hotel:
    m = re.search(rf"^- {city}: ([^,\n]+), (.+)$", body, re.M)
    if not m:
        raise KBError(f"packages: missing {city} hotel")
    return Hotel(name=m.group(1).strip(), location=m.group(2).strip())


def _pkr(text: str) -> int:
    m = re.search(r"PKR\s*([\d,]+)", text)
    if not m:
        raise KBError(f"packages: no PKR amount in {text!r}")
    return int(m.group(1).replace(",", ""))


def packages(kb: KnowledgeBase) -> list[Package]:
    """Every package in document order."""
    doc = kb.docs.get(PACKAGES_ID)
    if doc is None:
        return []
    out = []
    for name, body in _SECTION.findall(doc.body + "\n"):
        if "**Package ID:**" not in body:
            continue
        pid = _field(body, "Package ID")
        try:
            dur = re.match(r"(\d+) nights \((\d+) in Makkah, (\d+) in Madinah\)", _field(body, "Duration"))
            if not dur:
                raise KBError("packages: Duration must read 'N nights (A in Makkah, B in Madinah)'")
            out.append(Package(
                id=pid,
                name=name.strip(),
                nights=int(dur.group(1)),
                makkah_nights=int(dur.group(2)),
                madinah_nights=int(dur.group(3)),
                price_pkr=_pkr(_field(body, "Price")),
                room_basis=_field(body, "Room basis"),
                departure=_field(body, "Departure city"),
                availability=_field(body, "Availability"),
                makkah_hotel=_hotel(body, "Makkah"),
                madinah_hotel=_hotel(body, "Madinah"),
                included=_items(_paragraph(body, "Included")),
                not_included=_items(_paragraph(body, "Not included")),
            ))
        except KBError as e:
            raise KBError(f"{e} (package {pid})") from e
    return out


# --- office ------------------------------------------------------------------


class Office(BaseModel):
    agency_name: str
    address: str
    hours: str  # as written, English
    ptcl: str
    mobile: str
    lat: float
    lon: float


def office(kb: KnowledgeBase) -> Office:
    doc = kb.docs.get(OFFICE_ID)
    if doc is None:
        raise KBError(f"office document (doc_id {OFFICE_ID!r}) not found")

    def get(label: str) -> str:
        m = re.search(rf"^- \*\*{re.escape(label)}[^*]*:\*\* (.+)$", doc.body, re.M)
        if not m:
            raise KBError(f"office: missing '{label}'")
        return m.group(1).strip()

    coords = re.match(r"(-?[\d.]+),\s*(-?[\d.]+)", get("Map coordinates"))
    if not coords:
        raise KBError("office: map coordinates must read 'lat, lon'")
    return Office(
        agency_name=get("Name"),
        address=get("Address"),
        hours=get("Hours"),
        ptcl=get("PTCL landline"),
        mobile=get("Mobile and WhatsApp"),
        lat=float(coords.group(1)),
        lon=float(coords.group(2)),
    )
