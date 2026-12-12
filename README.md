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
- **Private files**: data folders are `0700`, databases and the key are `0600`.
- **Hardened web app**: HttpOnly + SameSite session cookie, same-origin check on every POST, login throttling, a strict Content-Security-Policy (no inline scripts), a DNS-rebinding host check, and `nosniff` / `DENY` framing / same-origin referrer headers.
- **Bounded PDF parsing**: attachments over 5 MB or past 20 pages are not parsed.
- All data lives in `data/` (git-ignored): one SQLite database per user, plus `app.db` for accounts.

For stronger protection, keep the encryption key out of the data folder by setting
`SPEND_SECRET_KEY` (a Fernet key) instead of using the generated `data/secret.key`.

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

## Author

Built (Prompted) by Omprakash Patel ·
[LinkedIn](https://www.linkedin.com/in/omprakashpatel27) ·
[GitHub](https://github.com/omprakashpatel27)
