# Medicine Reminder Bot

A WhatsApp bot that reminds a parent to take their medicine and alerts the family when a dose isn't confirmed.

![Dashboard showing today's doses, the last 7 days, medicines and people](docs/dashboard.png)

*The dashboard with sample data.*

> **A learning project.** It isn't a medical device. Don't use it as the only safeguard for a critical medicine.

**Built with:** Python, SQLite, plain HTML, CSS and JavaScript, the WhatsApp Cloud API and Cloudflare Tunnel, using
only free resources.

## Features

- **WhatsApp reminders** with three buttons: Taken, Later and Skip
- **Family alerts** when a dose is missed or skipped, and an update if it is confirmed late
- **Free messages first:** uses normal WhatsApp messages when the person was in touch in the last 24 hours, and
  approved templates otherwise
- **Private dashboard** for medicines, people, today's doses and the last 7 days
- **Survives restarts and lost internet:** reminders and alerts are saved and retried
- **Shows its own problems:** bot stopped, token expired, messages undelivered or button taps not arriving
- **Few dependencies:** Python and SQLite, with no AI and no web framework

## What happens at medicine time

| Time | Action |
|---|---|
| Due time | The parent gets a message with Taken, Later and Skip |
| +15 and +30 minutes | They are reminded again if there is no answer |
| +45 minutes | The family is alerted |
| Skip tapped | The family is alerted straight away |
| Later tapped | Reminded in 15 minutes. The family alert can wait at most 2 hours after the due time |
| Taken tapped after an alert | The family is told |

## How it works

```mermaid
flowchart LR
    F[Family] --> D[Dashboard<br>dashboard.py]
    D <--> DB[(SQLite<br>medicine.db)]
    B[Bot<br>bot.py] <--> DB
    B -- reminders and alerts --> W[WhatsApp Cloud API]
    W -- button taps --> B
    W <--> P[Phones]
```

| File | Purpose |
|---|---|
| `bot.py` | Sends messages on time and receives button taps |
| `core.py` | Reminder rules and storage |
| `whatsapp.py` | Talks to WhatsApp's official Cloud API and holds the message wording |
| `dashboard.py`, `dashboard.html` | The family dashboard |
| `setup_templates.py` | Submits the message wording to Meta for approval |
| `config.py` | Reads the settings from `.env` |
| `PRIVACY.md` | Privacy policy for this bot |
| `test_bot.py` | Automated tests with a simulated WhatsApp |

## Set up

You need Python 3.13 or newer and a Facebook account. The commands are for Windows PowerShell. Meta changes its
pages often, so names may differ a little.

### 1. Create the Meta app

1. Register at <https://developers.facebook.com> and create an app with the use case
   **Connect with customers through WhatsApp**.
2. Open **Use cases > Connect on WhatsApp > Step 1. Try it out** and claim the free test number.
3. Under **To**, add the phones that will receive messages. The test number can message at most 5.

### 2. Install

Run these in the project folder, one at a time:

```powershell
python -m venv .venv
```
```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
```
```powershell
Copy-Item .env.example .env
```

### 3. Fill in `.env`

| Setting | Where to find it |
|---|---|
| `WHATSAPP_TOKEN` | "Try it out" page, **Generate token**. It lasts only hours; for longer use, create a system user token in Meta Business settings with `business_management`, `whatsapp_business_management` and `whatsapp_business_messaging` |
| `PHONE_NUMBER_ID` | "Try it out" page. It is not the phone number itself |
| `WHATSAPP_ACCOUNT_ID` | "Try it out" page, shown as **Messaging account ID** |
| `APP_SECRET` | **App settings > Basic** |
| `VERIFY_TOKEN` | Any long random text you make up |
| `TIMEZONE` | Where the parent lives, such as `Asia/Karachi` |
| `COUNTRY_CODE` | Used for local phone numbers, such as `92` |
| `REPEAT_MINUTES`, `ALERT_MINUTES` | Time between reminders, and before the family is alerted |

**Never share or commit `.env`.** Git already ignores it.

### 4. Get the message wording approved

This submits the wording and links the WhatsApp account to your app:

```powershell
.\.venv\Scripts\python setup_templates.py
```

Run it again later to see the status. Until all three templates say `APPROVED`, the bot can only message people who
wrote to it or tapped a button in the last 24 hours. To try it straight away, send "Hi" to the test number first.

### 5. Start the bot and the dashboard

Run each in its own window and leave both open:

```powershell
.\.venv\Scripts\python bot.py
```
```powershell
.\.venv\Scripts\python dashboard.py
```

Open <http://127.0.0.1:8765>, then add the people and medicines. For a trial, add your own number as both parent
and family.

### 6. Connect the button taps

WhatsApp needs a public `https://` address that forwards to `http://127.0.0.1:8080`. For a short test,
[Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) provides one:

```powershell
cloudflared tunnel --url http://127.0.0.1:8080
```

In the WhatsApp settings of your Meta app, set the webhook to `https://YOUR-ADDRESS/webhook`, enter your
`VERIFY_TOKEN` and subscribe to **messages**. The free address changes each time the tunnel restarts.

Meta delivers real button taps only after the app is **published**, which needs a public privacy policy address. This
project's is [PRIVACY.md](PRIVACY.md); write your own if you run your own copy.

**Forward only port 8080.** The dashboard (port 8765) has no password and must stay private.

## Security and privacy

- Settings and the medicine database are never committed to Git.
- Button taps are accepted only with a valid signature from Meta, and only from the parent's number.
- The dashboard answers only the computer it runs on and refuses requests from other websites.
- Medicine details are stored unencrypted in `medicine.db`, and messages pass through Meta's servers.

## Limits

- Reminders go out only while the bot is running and online. If it stops, the dashboard shows it, but nobody is
  messaged.
- "Taken" means the button was tapped, not that the medicine was swallowed.
- The test number is for trials. Everyday use needs its own number, and Meta charges for some messages.
- Run only one copy of the bot at a time.

## Troubleshooting

The red box at the top of the dashboard shows WhatsApp's latest error.

| Problem | What to check |
|---|---|
| Meta can't validate the callback URL or verify token | Paste `VERIFY_TOKEN`, not `WHATSAPP_TOKEN`, and check that the bot and tunnel are running |
| "Recipient phone number not in allowed list" | Add the phone under **To** on Meta's "Try it out" page. Adding it in the dashboard isn't enough |
| Messages go out, but button taps don't arrive | Run `setup_templates.py` to link the account, subscribe to **messages** and publish the Meta app |
| It worked earlier, but now sending fails | The access token has probably expired. Generate a new one, save it in `.env` and restart the bot |
| No reminder although the bot is running | Check the medicine's time in the dashboard. Send "Hi" to the test number if the templates aren't approved yet |

## What I learned

- **Choose a platform people can reach.** The first version used Telegram, which needed a VPN on my network.
- **"Sent" is not "delivered".** WhatsApp reports each step separately, so the bot keeps track of both.
- **Plan for failure.** Lost internet, restarts, double taps and expired tokens each need their own handling.
- **Integration takes patience.** Webhooks, permissions, publishing and message approval all have to be right before
  one button tap arrives.

## Tests

```powershell
.\.venv\Scripts\python -m unittest
```

The tests use a simulated WhatsApp server and a fake clock, so they need no account and send no real messages.
