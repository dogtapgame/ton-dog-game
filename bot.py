
import os
import logging

from telegram import (
    Update,
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    WebAppInfo,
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

log = logging.getLogger(__name__)

TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
BOT_USERNAME = os.getenv("BOT_USERNAME", "tondogtapgamebot").strip().lstrip("@")

ADMIN_IDS = {
    int(x)
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}

PACKAGES = {
    "starter": {
        "title": "Puppy Pack",
        "stars": 50,
        "points": 1000,
    },
    "pro": {
        "title": "Good Boy Pack",
        "stars": 150,
        "points": 3500,
    },
    "mega": {
        "title": "Legendary Dog Pack",
        "stars": 400,
        "points": 10000,
    },
}


async def setup_commands(app):
    await app.bot.set_my_commands([
        BotCommand("start", "Start the game"),
        BotCommand("play", "Open the game"),
        BotCommand("shop", "Buy packages"),
        BotCommand("leaderboard", "Top players"),
        BotCommand("myid", "Show Telegram ID"),
        BotCommand("terms", "Game terms"),
        BotCommand("paysupport", "Payment support"),
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    p = player(user.id, user.username)

    if context.args and context.args[0].startswith("shop_"):
        key = context.args[0][5:]
        await send_invoice(update, context, key)
        return

    keyboard = []

    if WEBAPP_URL:
        keyboard.append([
            InlineKeyboardButton(
                "🐶 PLAY DOG GAME",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ])

    keyboard.append([
        InlineKeyboardButton("🛒 SHOP", callback_data="open_shop")
    ])

    await update.effective_message.reply_text(
        f"🐶 WELCOME TO TON DOG GAME!\n\n"
        f"Your Points: {p['points']:,}\n\n"
        f"Tap, earn, and climb the leaderboard!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def play(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not WEBAPP_URL:
        await update.effective_message.reply_text(
            "Game URL is not configured. Set WEBAPP_URL in Render."
        )
        return

    await update.effective_message.reply_text(
        "🐶 Open TON DOG GAME:",
        reply_markup=InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "PLAY DOG GAME",
                    web_app=WebAppInfo(url=WEBAPP_URL)
                )
            ]
        ])
    )


async def shop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_shop(update.effective_message)


async def show_shop(message):
    rows = []

    for key, pack in PACKAGES.items():
        rows.append([
            InlineKeyboardButton(
                f"{pack['title']} — {pack['stars']} ⭐",
                callback_data=f"buy:{key}"
            )
        ])

    await message.reply_text(
        "🛒 TON DOG SHOP\n\n"
        "Choose your package below.\n"
        "Payment is processed using Telegram Stars.",
        reply_markup=InlineKeyboardMarkup(rows)
    )


async def send_invoice(update, context, key):
    pack = PACKAGES.get(key)

    if not pack:
        await update.effective_message.reply_text(
            "❌ Package not found.\nUse /shop to see available packages."
        )
        return

    await context.bot.send_invoice(
        chat_id=update.effective_chat.id,
        title=pack["title"],
        description=f"{pack['points']:,} Dog Points",
        payload=f"dogpoints:{key}",
        provider_token="",
        currency="XTR",
        prices=[
            LabeledPrice(
                pack["title"],
                pack["stars"]
            )
        ],
    )


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query

    await q.answer()

    if q.data == "open_shop":
        await show_shop(q.message)

    elif q.data.startswith("buy:"):
        key = q.data.split(":", 1)[1]
        await send_invoice(update, context, key)


async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.pre_checkout_query

    payload = q.invoice_payload or ""
    key = payload.removeprefix("dogpoints:")
    pack = PACKAGES.get(key)

    if (
        not pack
        or q.currency != "XTR"
        or q.total_amount != pack["stars"]
    ):
        await q.answer(
            ok=False,
            error_message="Invalid package. Please open /shop again."
        )
        return

    await q.answer(ok=True)


async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment = update.effective_message.successful_payment

    payload = payment.invoice_payload or ""
    key = payload.removeprefix("dogpoints:")
    pack = PACKAGES.get(key)

    if not pack:
        await update.effective_message.reply_text(
            "Payment received, but package needs admin review."
        )
        return

    uid = update.effective_user.id

    fresh = record_payment(
        payment.telegram_payment_charge_id,
        uid,
        key,
        payment.total_amount
    )

    if fresh:
        add_points(uid, pack["points"])

    await update.effective_message.reply_text(
        f"✅ PAYMENT CONFIRMED!\n\n"
        f"Package: {pack['title']}\n"
        f"Stars Paid: {payment.total_amount} ⭐\n"
        f"Dog Points: {pack['points']:,}\n\n"
        f"{'Points successfully added!' if fresh else 'Payment already credited.'}"
    )


async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = top_players(10)

    if not rows:
        await update.effective_message.reply_text("No players yet.")
        return

    lines = ["🏆 TOP DOG PLAYERS"]

    for i, p in enumerate(rows, 1):
        name = (
            "@" + p["username"]
            if p["username"]
            else f"Player {p['user_id']}"
        )

        lines.append(f"{i}. {name} — {p['points']:,}")

    await update.effective_message.reply_text("\n".join(lines))


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


async def terms(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "Game points are virtual in-game items. "
        "Purchases of digital goods inside Telegram use Telegram Stars. "
        "Points have no guaranteed cash value and are not withdrawable "
        "unless an official feature explicitly says so."
    )


async def paysupport(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "For payment help, contact the game administrator "
        "and include your Telegram payment receipt."
    )


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.effective_message.reply_text("Admin only.")
        return

    await update.effective_message.reply_text(
        "✅ Admin access confirmed."
    )


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.effective_message.reply_text("Admin only.")
        return

    await update.effective_message.reply_text(
        f"Top players recorded: {len(top_players(100000))}"
    )


async def addpoints_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.effective_message.reply_text("Admin only.")
        return

    if len(context.args) != 2 or not all(x.isdigit() for x in context.args):
        await update.effective_message.reply_text(
            "Usage: /addpoints USER_ID AMOUNT"
        )
        return

    uid, amount = map(int, context.args)

    player(uid)
    add_points(uid, amount)

    await update.effective_message.reply_text(
        f"✅ Added {amount:,} points to {uid}."
    )


def main():
    if not TOKEN:
        raise RuntimeError(
            "Missing BOT_TOKEN environment variable in Render."
        )

    init_db()

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(setup_commands)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("play", play))
    app.add_handler(CommandHandler("shop", shop))
    app.add_handler(CommandHandler("leaderboard", leaderboard))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("terms", terms))
    app.add_handler(CommandHandler("paysupport", paysupport))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("addpoints", addpoints_cmd))

    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(
        MessageHandler(
            filters.SUCCESSFUL_PAYMENT,
            successful_payment
        )
    )

    log.info("TON DOG GAME bot starting")
    log.info("Bot username: @%s", BOT_USERNAME)

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
