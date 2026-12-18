---
doc_id: office-contact
title: Office and contact details
version: 1.1
last_updated: 2026-12-18
language: en
status: DUMMY DATA FOR DEMO
---

# Office and contact

## Agency

- **Name:** Al-Noor Travels & Tours
- **Operating since:** 1998
- **Licence:** DUMMY-HAJ-UMR-0421

## Services and destinations

- **Country served:** Saudi Arabia only. Every package is an Umrah trip to
  Makkah and Madinah.
- **Other countries:** The agency does not offer tour packages to any other
  country (no Turkey, Dubai, Malaysia, Europe or other holiday tours).
- **Customers:** Travellers from Pakistan. Packages depart from Karachi, and
  some also from Lahore and Islamabad (see the packages document).
- **Services:** Umrah packages (visa, flights, hotels, transfers, Ziyarat, as
  listed per package). Hajj, flight-only tickets, visa-only and hotel-only
  requests are handled by the office directly.

## Office

- **Address:** Shop 12, Ground Floor, Saddar Plaza, Preedy Street, Karachi
- **Hours:** Monday to Saturday, 10:00 AM to 8:00 PM. Closed Sunday.
- **Map coordinates for the WhatsApp location pin:** 24.8607, 67.0099
  (placeholder, replace with the real shop coordinates)

## Phone

- **PTCL landline:** 021-3456 7890
- **Mobile and WhatsApp:** 0300-1234567

## What goes to the office

The bot routes these without attempting an answer:

| Reason code | Example customer message |
|---|---|
| `flight_booking` | "Jeddah ka ticket kitne ka hai" |
| `ticket_issue_or_date_change` | "Meri flight ki date change karni hai" |
| `visa_only_request` | "Sirf visa laga do" |
| `hotel_only_request` | "Sirf hotel book karna hai" |
| `payment_or_refund` | "Paisay kahan jama karane hain" |
| `seat_confirmation` | "Meri seat confirm hai?" |
| `custom_or_group_quote` | "15 log hain, rate kam karo" |
| `hajj_enquiry` | "Hajj package ka kya rate hai" |
| `complaint` | "Pichli baar hotel ghalat tha" |
| `religious_ruling` | "Ihram mein ye jaiz hai ya nahi" |
| `out_of_data` | Anything not covered in documents 01 to 06 |

## Handoff message contents

Every handoff sends three things on WhatsApp:

1. One line of text naming what the office will do
2. A location message with the office coordinates
3. A contact card carrying the PTCL and mobile numbers

On the web demo the same information renders as a contact card.

## Rules for the handoff

- Never report that a message has been passed to staff, a callback has been
  booked, or someone will contact them. The bot does not do any of those.
- Never invent an alternative contact, an email address, or a second branch.
- If the customer asks outside office hours, still give the same details and
  state the hours so they know when to call.
