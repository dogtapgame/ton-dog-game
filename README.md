# TON DOG GAME

## Render settings
- Build command: `pip install -r requirements.txt`
- Start command: `python main.py`

## Required environment variables
- `BOT_TOKEN` — Telegram bot token from BotFather. Keep it secret.
- `WEBAPP_URL` — public HTTPS URL of this Render web service.
- `BOT_USERNAME` — bot username without `@`.
- `PUBLIC_BASE_URL` — same public HTTPS Render URL (used by the TON Connect manifest endpoint; wallet-connect UI is not enabled in this package).
- `ADMIN_IDS` — optional comma-separated Telegram numeric user IDs.

After deploying, set the bot's Mini App URL in BotFather to the same `WEBAPP_URL` if you want the menu button there.

## Shop and payments
The shop offers Telegram Stars invoices. Digital goods inside Telegram must use Telegram Stars. This package does not accept TON or USDT for in-game points.

## Important
Render's local filesystem may be ephemeral on free services. For production, attach a persistent disk or move SQLite to a managed database so player data and payment records survive redeploys/restarts.
