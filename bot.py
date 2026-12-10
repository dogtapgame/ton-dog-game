
import os
import logging
import asyncio

from dotenv import load_dotenv
from telegram import (
    Update,
    WebAppInfo,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    LabeledPrice,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    PreCheckoutQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from database import init_db, player, add_points, record_payment, top_players

load_dotenv()

TOKEN = os.environ["BOT_TOKEN"]
WEBAPP_URL = os.environ["WEBAPP_URL"].rstrip("/")
ADMIN_IDS = {
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}

PACKAGES = {
    "starter": {"title": "Puppy Pack", "stars": 50, "points": 1000},
    "pro": {"title": "Good Boy Pack", "stars": 150, "points": 3500},
    "mega": {"title": "Legendary Dog Pack", "stars": 400, "points": 10000},
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

log = logging.getLogger("ton-dog")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    player(u.id, u.username)

    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "🐶 PLAY TON DOG",
            web_app=WebAppInfo(url=WEBAPP_URL)
        )
    ]])

    await update.message.reply_text(
        "🐶 Welcome to TON DOG!\n"
        "Tap your puppy, earn game points, complete daily rewards "
        "and climb the leaderboard.\n\n"
        "Points are virtual, non-transferable and non-withdrawable.",
        reply_markup=kb
    )


async def shop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    player(u.id, u.username)

    rows = []
    for key, p in PACKAGES.items():
        rows.append([
            InlineKeyboardButton(
                f'{p["title"]} — {p["stars"]} ⭐',
                callback_data=f"buy:{key}"
            )
        ])

    await update.message.reply_text(
        "Choose a game pack (Telegram Stars):",
        reply_markup=InlineKeyboardMarkup(rows)
    )


async def buy_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    key = q.data.split(":", 1)[1]
    p = PACKAGES.get(key)

    if not p:
        await q.edit_message_text("Unknown package.")
        return

    await context.bot.send_invoice(
        chat_id=q.from_user.id,
        title=p["title"],
        description=f'{p["points"]:,} virtual TON DOG game points. No cash or withdrawal value.',
        payload=f"dogpack:{key}:{q.from_user.id}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(p["title"], p["stars"])],
    )


async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.pre_checkout_query
    parts = q.invoice_payload.split(":")

    valid = (
        len(parts) == 3
        and parts[0] == "dogpack"
        and parts[1] in PACKAGES
        and str(q.from_user.id) == parts[2]
        and q.currency == "XTR"
        and q.total_amount == PACKAGES[parts[1]]["stars"]
    )

    await q.answer(
        ok=valid,
        error_message=None if valid else
        "Invoice validation failed. Please contact /paysupport."
    )


async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sp = update.message.successful_payment
    parts = sp.invoice_payload.split(":")

    if (
        len(parts) != 3
        or parts[0] != "dogpack"
        or parts[1] not in PACKAGES
        or not parts[2].isdigit()
        or int(parts[2]) != update.effective_user.id
    ):
        await update.message.reply_text(
            "Payment received but package could not be matched. Contact /paysupport."
        )
        return

    key = parts[1]
    p = PACKAGES[key]

    if sp.currency != "XTR" or sp.total_amount != p["stars"]:
        await update.message.reply_text(
            "Payment validation issue. Contact /paysupport."
        )
        return

    inserted = record_payment(
        sp.telegram_payment_charge_id,
        update.effective_user.id,
        key,
        sp.total_amount
    )

    if inserted:
        add_points(update.effective_user.id, p["points"])

    await update.message.reply_text(
        f'🐾 Payment confirmed! {p["points"]:,} game points credited.\n'
        "Your payment receipt is saved. Use /play to open the game."
    )


async def play(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = top_players()

    if not rows:
        await update.message.reply_text("No players yet.")
        return

    lines = ["🏆 TOP DOGS"]

    for i, r in enumerate(rows, 1):
        name = (
            "@" + r["username"]
            if r["username"]
            else f'Player {r["user_id"]}'
        )
        lines.append(f'{i}. {name} — {r["points"]:,} pts')

    await update.message.reply_text("\n".join(lines))


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


async def terms(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Terms: Points are virtual game credits only. They are not cryptocurrency, "
        "cannot be transferred, redeemed, sold, or withdrawn. Purchases are handled "
        "in Telegram Stars. For payment help use /paysupport."
    )


async def paysupport(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "For payment support, send your Telegram ID and payment receipt details "
        "to the game administrator."
    )


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    await update.message.reply_text(
        "Admin: /stats or /addpoints USER_ID AMOUNT"
    )


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    from database import db

    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM players").fetchone()[0]
        pts = c.execute(
            "SELECT COALESCE(SUM(points),0) FROM players"
        ).fetchone()[0]

    await update.message.reply_text(
        f"Players: {n}\nTotal points: {pts:,}"
    )


async def addpoints_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        return

    try:
        uid = int(context.args[0])
        amount = int(context.args[1])

        if amount <= 0 or amount > 1_000_000:
            raise ValueError()

        player(uid)
        add_points(uid, amount)

        await update.message.reply_text(
            f"Added {amount:,} points to {uid}."
        )

    except (ValueError, IndexError):
        await update.message.reply_text(
            "Usage: /addpoints USER_ID AMOUNT (1 to 1,000,000)"
        )


def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("play", play))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("shop", shop))
    app.add_handler(CommandHandler("leaderboard", leaderboard))
    app.add_handler(CommandHandler("terms", terms))
    app.add_handler(CommandHandler("paysupport", paysupport))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("addpoints", addpoints_cmd))

    app.add_handler(
        CallbackQueryHandler(buy_callback, pattern=r"^buy:")
    )
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(
        MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment)
    )

    logging.info("TON DOG BOT starting...")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
