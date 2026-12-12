# Spend Terminal

**Know your spending. Every rupee, every receipt.**

Spend Terminal reads the order receipts and invoice PDFs already sitting in your Gmail
(Swiggy, Zomato, Instamart, Amazon, Flipkart, Uber, IndiGo and 20+ more) and turns them into
a trading-terminal style dashboard: every merchant is a "ticker" with its own price chart,
order volume and day / week / month / year change.

It runs **entirely on your own computer**. Your emails, receipts and password never leave it.

> The screenshots below use made-up demo data, not real spending.

## Screenshots

### Login
Log in with your Gmail address and a Google **app password** (read-only access to receipts).

![Login screen](docs/screenshots/login.png)

### Terminal
Each merchant is a ticker: spend line, order volume, stats and recent transactions.

![Merchant terminal](docs/screenshots/terminal.png)

### Profile
Your whole spending picture: headline numbers, insights, spend distribution, top merchants,
monthly spend by segment, habits by year / weekday / hour, biggest purchases and most bought items.

![Profile page](docs/screenshots/profile.png)

## Features

- **Reads your whole mailbox** in the background, newest first, and keeps checking for new mail every minute.
- **Understands receipts**: amounts, order IDs, line items, rides and flights, from email bodies and attached PDF invoices.
- **One ticker per merchant**, including merchants it has never seen before (named from the sender).
- **Duplicate-safe**: the same order mailed twice is counted once.
- **Profile page** with an all-spending analysis.
- Dark and light themes.

## Privacy and security

- **Local-first**: a small web server on `127.0.0.1`; nothing is sent anywhere except Gmail itself.
- **Read-only Gmail access** over IMAP with TLS certificate and hostname verification. Nothing is ever changed or deleted in your mailbox.
- **App password encrypted at rest** (Fernet). Login sessions are stored only as SHA-256 hashes.

## Why it runs locally (and isn't deployed)

Spend Terminal is deliberately **not** offered as a hosted website. You run it on your own machine, and that is a design decision, not a missing feature:

- **Your inbox is the most sensitive data you have.** It holds bank alerts, password resets, OTPs and personal mail. A hosted version would have to store every user's Gmail access on a server, making that server a single, very attractive target. Running locally means your access never leaves your computer.
- **An app password unlocks the whole mailbox.** Google app passwords aren't limited to receipts; they give full IMAP access. Handing one to someone else's server means trusting them completely. Locally, only you hold it.
- **Google's rules for hosted apps.** A public web app that reads Gmail must use OAuth with Google's *restricted* Gmail scopes, which require app verification and a yearly third-party security assessment (CASA). That is meant for companies, not a personal open-source project.
- **No one else to trust.** No operator, no cloud database and no analytics: nobody but you can see your spending, by design.
- **No running costs.** Nothing to host, scale or pay for, and nothing that can be shut down on you.

If you want to self-host it anyway (for example on a home server), keep it behind a VPN or private network, serve it over HTTPS with `SPEND_SECURE_COOKIES=1`, set `SPEND_ALLOWED_EMAILS` and `SPEND_ALLOWED_HOSTS`, and keep the key out of the data folder with `SPEND_SECRET_KEY`.

## Getting started

Requires Python 3.9+.

```bash
git clone https://github.com/omprakashpatel27/spend-terminal.git
cd spend-terminal
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

The browser opens at <http://127.0.0.1:5075>. Use `python app.py --no-browser` to skip that.

### Getting a Gmail app password

1. Turn on **2-Step Verification** for your Google account.
2. Open <https://myaccount.google.com/apppasswords>.
3. Create one named "Spend Terminal" and paste the 16 letters into the login form.

You can revoke it at any time from the same page.

## Configuration

| Variable | Default | What it does |
|---|---|---|
| `SPEND_PORT` | `5075` | Port of the local server |
| `SPEND_DATA_DIR` | `./data` | Where databases and the key are kept |
| `SPEND_SINCE` | whole mailbox | Oldest email to read, e.g. `2020-01-01` |
| `SPEND_INCLUDE_UNKNOWN` | `1` | Set `0` to ignore merchants outside the built-in list |
| `SPEND_ALLOWED_EMAILS` | (anyone) | Comma-separated Gmail addresses allowed to log in |
| `SPEND_SECRET_KEY` | (key file) | Fernet key for encrypting app passwords |
| `SPEND_SECURE_COOKIES` | `0` | Set `1` when serving over HTTPS |
| `SPEND_ALLOWED_HOSTS` | (localhost only) | Extra host names the server may be reached by |

## Project layout

```
app.py              entry point
spend/
  mail/             IMAP reader, app-password login, PDF text
  parsing/          receipt classifier, amounts, items, order IDs, merchant names
  sync/             background mailbox crawler
  storage/          SQLite repositories, duplicate policy, migrations
  auth/             users, sessions, encryption
  analytics/        terminal and profile view builders
  web/              Flask app and API
templates/, static/ the two pages, charts and styles
tests/              unit tests
```

## Tests

```bash
python -m unittest discover -s tests -t .
```

## Disclaimer

- **Personal, educational project.** Provided "as is", without warranty of any kind. Use it at your own risk.
- **Not affiliated** with Google, Gmail, Swiggy, Zomato, Amazon, Flipkart, Uber, IndiGo or any other company or merchant named here. All trademarks belong to their owners.
- **Amounts may be wrong or missing.** Receipts are parsed from email text and PDFs whose formats change without notice; some orders, refunds or cancellations may be missed or counted incorrectly. Check important figures against your bank or the merchant.
- **Not financial advice.** The charts and insights are for personal awareness only.
- **Your responsibility.** You choose which Gmail account to connect and you keep the app password and the `data/` folder safe. Revoke the app password at <https://myaccount.google.com/apppasswords> whenever you stop using the app.
- **Read-only by design.** The app opens mail folders in read-only mode and never sends, changes or deletes mail, but remember the app password itself is not limited, so treat it like a password.

## Author

Built (Prompted) by Omprakash Patel ·
[LinkedIn](https://www.linkedin.com/in/omprakashpatel27) ·
[GitHub](https://github.com/omprakashpatel27)

## Contributors

| | Contributor | Role |
|---|---|---|
| 👤 | [Omprakash Patel](https://github.com/omprakashpatel27) | Product idea, direction, testing and prompts |
| 🤖 | [Claude](https://www.anthropic.com/claude) by Anthropic (via [Claude Code](https://claude.com/claude-code)) | AI pair programmer: architecture, code, tests, UI and security review |

Commits written with Claude carry a `Co-Authored-By: Claude` trailer, so GitHub shows Claude as a co-author on them.
