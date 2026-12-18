---
doc_id: readme
title: Knowledge base README
version: 1.0
last_updated: 2026-12-15
language: en
status: DUMMY DATA FOR DEMO
---

# Al-Noor Travels knowledge base (dummy)

Every name, price, hotel, phone number and licence number in this folder is a
placeholder for demo purposes. Replace all of it with the agency's real content
before anything goes live.

## What is in here

| File | Contents | Bot uses it for |
|---|---|---|
| `01-packages.md` | The five Umrah packages in detail | Price and package questions |
| `02-faq.md` | Common customer questions | General enquiries |
| `03-visa-and-documents.md` | Documents required, visa process | Document questions |
| `04-booking-payment-cancellation.md` | Booking, payment, cancellation rules | Mostly handoff, with context |
| `05-hotels-and-transport.md` | Hotel and transport detail | Distance and hotel questions |
| `06-ziyarat-and-itinerary.md` | Day structure and Ziyarat | Itinerary questions |
| `07-office-and-contact.md` | Office, hours, numbers | Every handoff |
| `08-roman-urdu-style-guide.md` | Approved spellings, ban list, templates | Every Roman Urdu reply |

## Rules for maintaining this folder

1. **One source of truth.** The bot answers only from these documents. If a fact
   is not here, the bot does not state it.
2. **English is the authoring language** for documents 01 to 07. The bot renders
   the reply in the customer's language at generation time. Do not maintain
   parallel Roman Urdu copies of the facts, they will drift out of sync.
   Document 08 is the exception and is authored in Roman Urdu on purpose.
3. **Prices are digits only**, in the format `PKR 285,000`. Never write a price
   as number words anywhere in this folder.
4. **Bump `version` and `last_updated`** on every edit. The bot logs which
   version answered each customer.
5. **Anything not in these documents routes to the office.** That is a feature,
   not a gap.

## Price validity

All prices in this folder are valid until 2027-01-31 and are subject to
availability. Final confirmation is given by the office.
