import os
import logging
from telegram import Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, WebAppInfo
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, PreCheckoutQueryHandler,
    MessageHandler, ContextTypes, filters
)
from database import init_db, player, add_points, record_payment, record_skin_payment, record_energy_payment, record_mystery_box_payment, top_players, register_referral

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}

PACKAGES = {
    "pro": {"title": "Good Boy Pack", "stars": 150, "points": 3500},
    "mega": {"title": "Legendary Dog Pack", "stars": 400, "points": 10000},
}

ENERGY_PACKAGES = {
    "e50": {"title": "Energy Boost", "stars": 50, "energy": 100},
    "e99": {"title": "Super Energy Boost", "stars": 99, "energy": 500},
    "e199": {"title": "Mega Energy Boost", "stars": 199, "energy": 1500},
    "e499": {"title": "Ultra Energy Boost", "stars": 499, "energy": 2000, "bonus_points": 3500},
    "e999": {"title": "Legendary Energy Boost", "stars": 999, "energy": 5000, "bonus_points": 10000},
}

SKINS = {
    "shiba": {"title": "Corgi Premium Skin", "stars": 500, "description": "Permanent Corgi dog skin with premium red bandana and golden paw effects"},
    "golden": {"title": "Golden Dog Skin", "stars": 1000, "description": "Permanent Golden Dog skin"},
    "husky": {"title": "Husky Skin", "stars": 1500, "description": "Permanent Husky dog skin"},
    "samoyed": {"title": "Samoyed Skin", "stars": 2500, "description": "Permanent Samoyed dog skin"},
    "dragon": {"title": "Legendary Dragon Dog", "stars": 5000, "description": "Permanent Legendary Dragon Dog skin"},
}

async def setup_commands(app):
    await app.bot.set_my_commands([
        BotCommand("start", "Start the game"),
        BotCommand("play", "Open the game"),
        BotCommand("shop", "Browse game packages"),
        BotCommand("leaderboard", "View the global leaderboard"),
        BotCommand("myid", "Show your Telegram ID"),
        BotCommand("terms", "Read game terms"),
        BotCommand("paysupport", "Get payment support"),
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = player(update.effective_user.id, update.effective_user.username)
    if context.args and context.args[0] == "box":
        await send_mystery_box_invoice(update, context)
        return
    if context.args and context.args[0].startswith("shop_"):
        key = context.args[0][5:]
        await send_invoice(update, context, key)
        return
    if context.args and context.args[0].startswith("energy_"):
        key = context.args[0][7:]
        await send_energy_invoice(update, context, key)
        return
    if context.args and context.args[0].startswith("skin_"):
        key = context.args[0][5:]
        await send_skin_invoice(update, context, key)
        return
    if context.args and context.args[0].startswith("ref_"):
        try:
            inviter_id = int(context.args[0][4:])
            if register_referral(inviter_id, update.effective_user.id):
                await update.message.reply_text("🎉 Referral linked! Make 100 taps in the game to unlock your welcome bonus. Your friend gets 1,000 points when you qualify.")
        except (TypeError, ValueError):
            pass
    keyboard = []
    if WEBAPP_URL:
        keyboard.append([InlineKeyboardButton("🐶 PLAY DOG GAME", web_app=WebAppInfo(url=WEBAPP_URL))])
    keyboard.append([InlineKeyboardButton("🛒 SHOP", callback_data="open_shop")])
    await update.message.reply_text(
        f"🐶 Welcome to TON DOG GAME!\n\nJoin players around the world. Tap your dog, earn Dog Points, collect exclusive skins, and climb the global leaderboard.\n\n💰 Your balance: {p['points']}\nUse /play to open the game, /shop to browse packages, and /leaderboard to see the top players.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def play(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not WEBAPP_URL:
        await update.message.reply_text("Game URL is not configured yet. Set WEBAPP_URL in Render.")
        return
    await update.message.reply_text("Open the game:", reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton("🐶 PLAY", web_app=WebAppInfo(url=WEBAPP_URL))]
    ]))

async def shop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_shop(update.effective_message)

async def show_shop(message):
    rows = []
    for key, pack in PACKAGES.items():
        rows.append([InlineKeyboardButton(
            f"{pack['title']} — {pack['stars']} ⭐",
            callback_data=f"buy:{key}"
        )])
    await message.reply_text(
        "🛒 DOG SHOP\nChoose a package. Payment is processed securely using Telegram Stars.",
        reply_markup=InlineKeyboardMarkup(rows)
    )


async def send_mystery_box_invoice(update, context):
    await context.bot.send_invoice(
        chat_id=update.effective_chat.id,
        title="TON DOG Premium Surprise Box",
        description="Guaranteed bonuses: 7,000 Dog Points total (including 2,000 bonus points) + 500 Energy. Digital game items only.",
        payload="dogbox:premium",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice("Premium Surprise Box", 100)],
    )

async def send_invoice(update, context, key):
    pack = PACKAGES.get(key)
    if not pack:
        msg = update.effective_message
        if msg:
            await msg.reply_text("Package not found. Use /shop.")
        return
    await context.bot.send_invoice(
        chat_id=update.effective_chat.id,
        title=pack["title"],
        description=f"{pack['points']:,} Dog Points",
        payload=f"dogpoints:{key}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(pack["title"], pack["stars"])],
    )

async def send_energy_invoice(update, context, key):
    pack = ENERGY_PACKAGES.get(key)
    if not pack:
        msg = update.effective_message
        if msg:
            await msg.reply_text("Energy package not found. Please reopen the game shop.")
        return
    await context.bot.send_invoice(
        chat_id=update.effective_chat.id,
        title=pack["title"],
        description=f"+{pack['energy']:,} game energy" + (f" + {pack['bonus_points']:,} bonus points" if pack.get("bonus_points") else ""),
        payload=f"dogenergy:{key}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(pack["title"], pack["stars"])],
    )


async def send_skin_invoice(update, context, key):
    skin = SKINS.get(key)
    if not skin:
        msg = update.effective_message
        if msg:
            await msg.reply_text("Dog skin not found. Please reopen the game shop.")
        return
    await context.bot.send_invoice(
        chat_id=update.effective_chat.id,
        title=skin["title"],
        description=skin["description"],
        payload=f"dogskin:{key}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(skin["title"], skin["stars"])],
    )


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "open_shop":
        await show_shop(q.message)
    elif q.data.startswith("buy:"):
        await send_invoice(update, context, q.data.split(":", 1)[1])

async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.pre_checkout_query
    payload = q.invoice_payload or ""
    if payload == "dogbox:premium":
        if q.currency != "XTR" or q.total_amount != 100:
            await q.answer(ok=False, error_message="Invalid Mystery Box price. Please reopen the game.")
            return
        await q.answer(ok=True)
        return
    if payload.startswith("dogenergy:"):
        key = payload.removeprefix("dogenergy:")
        item = ENERGY_PACKAGES.get(key)
        if not item or q.currency != "XTR" or q.total_amount != item["stars"]:
            await q.answer(ok=False, error_message="Invalid energy package. Please reopen the game shop.")
            return
        buyer = player(q.from_user.id, q.from_user.username)
        if int(buyer["energy"]) + item["energy"] > 5000:
            await q.answer(ok=False, error_message="Use some energy first so the full boost will fit.")
            return
        await q.answer(ok=True)
        return
    if payload.startswith("dogskin:"):
        key = payload.removeprefix("dogskin:")
        item = SKINS.get(key)
        if not item or q.currency != "XTR" or q.total_amount != item["stars"]:
            await q.answer(ok=False, error_message="Invalid dog skin. Please reopen the game shop.")
            return
        await q.answer(ok=True)
        return
    key = payload.removeprefix("dogpoints:")
    pack = PACKAGES.get(key)
    if not pack or q.currency != "XTR" or q.total_amount != pack["stars"]:
        await q.answer(ok=False, error_message="Invalid package. Please open /shop again.")
        return
    await q.answer(ok=True)

async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment = update.message.successful_payment
    payload = payment.invoice_payload or ""
    if payload == "dogbox:premium":
        if payment.currency != "XTR" or payment.total_amount != 100:
            await update.message.reply_text("Payment received, but this box purchase needs admin review.")
            return
        fresh = record_mystery_box_payment(
            payment.telegram_payment_charge_id, update.effective_user.id,
            payment.total_amount, points=7000, energy=500
        )
        if fresh:
            await update.message.reply_text("🎁 Mystery Box opened! +7,000 Dog Points and +500 Energy added (Energy is capped at 5,000).")
        else:
            await update.message.reply_text("✅ This Mystery Box purchase was already credited.")
        return
    if payload.startswith("dogenergy:"):
        key = payload.removeprefix("dogenergy:")
        pack = ENERGY_PACKAGES.get(key)
        if not pack or payment.currency != "XTR" or payment.total_amount != pack["stars"]:
            await update.message.reply_text("Payment received, but this energy purchase needs admin review.")
            return
        fresh = record_energy_payment(
            payment.telegram_payment_charge_id, update.effective_user.id,
            key, payment.total_amount, pack["energy"]
        )
        if fresh and pack.get("bonus_points"):
            add_points(update.effective_user.id, pack["bonus_points"])
        if fresh:
            bonus = f"\n🎁 Bonus: +{pack['bonus_points']:,} points!" if pack.get("bonus_points") else ""
            await update.message.reply_text(f"✅ Payment confirmed! +{pack['energy']:,} energy added.{bonus}")
        else:
            await update.message.reply_text("✅ This energy payment was already credited.")
        return
    if payload.startswith("dogskin:"):
        key = payload.removeprefix("dogskin:")
        skin = SKINS.get(key)
        if not skin or payment.currency != "XTR" or payment.total_amount != skin["stars"]:
            await update.message.reply_text("Payment received, but this skin needs admin review.")
            return
        fresh = record_skin_payment(payment.telegram_payment_charge_id, update.effective_user.id,
                                    key, payment.total_amount)
        await update.message.reply_text(
            f"✅ Payment confirmed! {skin['title']} is now permanently unlocked."
            if fresh else f"✅ You already own {skin['title']}."
        )
        return
    key = payload.removeprefix("dogpoints:")
    pack = PACKAGES.get(key)
    if not pack:
        await update.message.reply_text("Payment received, but package needs admin review.")
        return
    uid = update.effective_user.id
    fresh = record_payment(payment.telegram_payment_charge_id, uid, key, payment.total_amount)
    if fresh:
        add_points(uid, pack["points"])
    await update.message.reply_text(
        f"✅ Payment confirmed!\n{pack['points']:,} Dog Points {'added' if fresh else 'already credited'}."
    )

async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = top_players(10)
    if not rows:
        await update.message.reply_text("No players yet.")
        return
    lines = ["🏆 TOP DOG PLAYERS"]
    for i, p in enumerate(rows, 1):
        name = ("@" + p["username"]) if p["username"] else f"Player {p['user_id']}"
        lines.append(f"{i}. {name} — {p['points']:,}")
    await update.message.reply_text("\n".join(lines))

async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Your Telegram ID: {update.effective_user.id}")

async def terms(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Game points are virtual in-game items. Purchases of digital goods inside Telegram use Telegram Stars. "
        "Points have no guaranteed cash value and are not withdrawable unless an official feature explicitly says so."
    )

async def paysupport(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("For payment help, contact the game administrator and include your Telegram payment receipt.")

async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("Admin only.")
        return
    await update.message.reply_text("Admin access confirmed.")

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("Admin only.")
        return
    await update.message.reply_text(f"Top players recorded: {len(top_players(100000))}")

async def addpoints_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("Admin only.")
        return
    if len(context.args) != 2 or not all(x.isdigit() for x in context.args):
        await update.message.reply_text("Usage: /addpoints USER_ID AMOUNT")
        return
    uid, amount = map(int, context.args)
    player(uid)
    add_points(uid, amount)
    await update.message.reply_text(f"Added {amount:,} points to {uid}.")

def main():
    if not TOKEN:
        raise RuntimeError("Missing BOT_TOKEN environment variable in Render.")
    init_db()
    app = Application.builder().token(TOKEN).post_init(setup_commands).build()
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
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    log.info("TON DOG GAME bot starting")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
