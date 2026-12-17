# Jacket Resale Bot

A local tool that helps one person run a small resale business of premium second-hand jackets: it finds listings, scores them, works out what each jacket really costs once it lands in Bogotá, suggests what to offer, and then tracks every purchase, shipment, sale and peso in double-entry books.

It never buys, bids, makes an offer, publishes or sends a message on its own. Every action with money or with other people waits for the owner's approval.

> **Work in progress, and a partial showcase.** 6 of 12 planned phases are finished (version 1.5.0); phase 7 is under way. This repository contains the business-logic core and the integrations with outside services, with part of their tests. The data layer, services, panel, database and the configuration with the business parameters stay private, so the code here does not run on its own. Code and comments are in Spanish.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Base, local panel, accounting engine, demo mode, "add by link" | Done |
| 2 | eBay search through the official API | Done |
| 3 | Decision panel: offers, bids, purchases, shipping, inventory | Done |
| 4 | Business accounting: income statement, balance sheet, cash flow, month close | Done |
| 5 | Facebook and Instagram posts prepared for manual publishing | Done |
| 6 | More sources, with a permission check before reading any store | Done |
| 7 | Hourly automatic search and Telegram alerts | In progress: scheduler and Telegram sender built, alert rules pending |
| 8 to 12 | Email reader, pricing that learns, visuals, customers, maintenance | Not started |

## What is in this repository

| Folder | What it holds |
|---|---|
| `nucleo/` | Pure calculations with no database, network or UI: landed cost, maximum price and offer ladder, listing filters and a 0 to 100 price/quality score, jacket life-cycle states, shipping estimates, pricing and markdown calendar, double-entry ledger, financial reports, cash projection. |
| `integraciones/` | One module per outside service, each with a simulated version for demo mode and tests: eBay Browse API, official exchange rate (TRM) from Colombia's open data portal, Telegram, public Shopify listings, and the safe HTTP layer everything else goes through. |
| `tests/` | 20 of the project's test files (293 tests), the ones that exercise these two layers. |
| `pyproject.toml` | Linting, strict typing for the core, and the import rules that keep the layers apart. |

## Rules the tool is built around

- **A person approves everything.** No purchase, offer, bid, post or message goes out alone.
- **Official APIs first.** A store is read only after checking its robots.txt and terms, and the tool stops if the site says no. It never tries to get around a block.
- **Exact money.** Pesos as integers, dollars in cents, exchange rate as `Decimal`, explicit rounding. No floats.
- **Double entry, nothing deleted.** Mistakes are fixed with an adjusting entry, and a closed month is locked.
- **Layers that cannot leak.** The core cannot import the database, the network or the panel; an import linter enforces it on every check.
- **Outside text is untrusted.** Everything that comes from a listing or a website is escaped, and secrets, emails and phone numbers are masked before reaching a log.
- **Safe network calls.** Only public addresses, checked again on every redirect, with timeouts, size limits and backoff.
- **Local and free.** Runs on one Windows PC with SQLite; the panel only listens on 127.0.0.1.

## Scope and numbers

- Full project: more than 170 Python modules across six layers and about 170 test files. One check script runs linting, type checking, tests, a security scan and the layer rules before anything is merged.
- Published here: 58 modules (about 8,600 lines) and 20 test files.

## How it was made

I am a business analyst, not a software engineer. I run the resale business this tool is for, wrote down how it works and what the tool must never do, made the decisions and tested each phase. The specification was developed with Claude, and the code was written by Claude Code (an AI coding agent) under my direction, phase by phase, in December 2026.

Stack: Python 3.14, Streamlit, SQLite, pydantic, eBay Browse API, Telegram Bot API.

## License

© 2026 Samuel Rojas Sanchez. All rights reserved. This code is shared for portfolio review only and is not licensed for reuse.
