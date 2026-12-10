TON DOG TAP GAME - starter MVP

1) Copy .env.example to .env and fill BOT_TOKEN, BOT_USERNAME, WEBAPP_URL, ADMIN_IDS.
2) Install: pip install -r requirements.txt
3) Run web server: python game.py
4) In another Termux session run bot: python bot.py
5) Set Mini App URL in @BotFather: /mybots > your bot > Bot Settings > Menu Button (or Mini App settings) and use your HTTPS URL.
6) Open bot, send /start, tap Play. Send /shop in bot chat for Telegram Stars invoices.

IMPORTANT:
- Stars payments are implemented for digital game packs. The backend credits points only after a successful_payment update.
- TON/USDT deposits are deliberately NOT wired to game points, upgrades, or characters. Telegram requires Stars for digital goods/services inside Telegram. Do not use crypto payments to sell or unlock in-game digital items.
- Any separate crypto service must be for a genuinely separate permitted purpose, use TON Connect for wallet interaction, and receive separate legal/compliance review. Never ask users for seed phrases/private keys.
- This is a starter MVP, not production-hardened: add HTTPS reverse proxy, rate limiting, backups, monitoring, abuse protection, and review payment/refund/dispute handling before launch.
- Energy currently does not regenerate automatically; this is a starter mechanic. Add server-side energy regeneration before public launch.
- Admin IDs are numeric Telegram user IDs. /admin, /stats, /addpoints USER_ID AMOUNT are restricted to ADMIN_IDS.
- Keep .env private. Never paste bot tokens or wallet secrets into chats.
