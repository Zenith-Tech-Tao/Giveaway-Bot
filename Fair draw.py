

import logging
import secrets
import sqlite3
import json
import time

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from config import TOKEN, ADMIN_ID, CHANNEL_ID

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

CHANNEL_LINK = "https://t.me/ZTTao_Network"

bot = telebot.TeleBot(TOKEN)


# ── Database ──────────────────────────────────────────────────────────────────

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect("giveaway.db")
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id         INTEGER PRIMARY KEY,
                username        TEXT,
                first_name      TEXT,
                is_participating INTEGER DEFAULT 0,
                registered_date  INTEGER
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS giveaways (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                date    INTEGER,
                winners TEXT
            )
        """)
    logger.info("Database initialized.")


def register_user(user_id: int, username: str | None, first_name: str | None) -> None:
    with get_db() as conn:
        exists = conn.execute(
            "SELECT 1 FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO users (user_id, username, first_name, is_participating, registered_date) "
                "VALUES (?, ?, ?, 0, ?)",
                (user_id, username or "", first_name or "", int(time.time())),
            )


def get_user(user_id: int) -> dict | None:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def set_participating(user_id: int, status: int = 1) -> None:
    with get_db() as conn:
        conn.execute("UPDATE users SET is_participating = ? WHERE user_id = ?", (status, user_id))


def get_participants() -> list[dict]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM users WHERE is_participating = 1").fetchall()
    return [dict(r) for r in rows]


def get_all_users_count() -> int:
    with get_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def reset_participants() -> None:
    with get_db() as conn:
        conn.execute("UPDATE users SET is_participating = 0")


def save_giveaway(winner_ids: list[int]) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO giveaways (date, winners) VALUES (?, ?)",
            (int(time.time()), json.dumps(winner_ids)),
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def secure_sample(population: list, k: int) -> list:
    """Cryptographically secure random sample using the `secrets` module."""
    pool = list(population)
    result = []
    for _ in range(min(k, len(pool))):
        index = secrets.randbelow(len(pool))
        result.append(pool.pop(index))
    return result


def display_name(user: dict) -> str:
    return f"@{user['username']}" if user.get("username") else user.get("first_name", "?")


def check_subscription(user_id: int) -> bool:
    try:
        member = bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception as exc:
        logger.warning("Subscription check failed for %s: %s", user_id, exc)
        return False


# ── Keyboards ─────────────────────────────────────────────────────────────────

def main_menu(user_id: int) -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🎟 Участвовать в розыгрыше", callback_data="participate"))
    markup.row(InlineKeyboardButton("👤 Мой статус", callback_data="my_status"))
    markup.row(InlineKeyboardButton("📢 Перейти на канал", url=CHANNEL_LINK))
    if user_id == ADMIN_ID:
        markup.row(InlineKeyboardButton("⚙️ Админ панель", callback_data="admin_panel"))
    return markup


def admin_menu() -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🏆 Провести розыгрыш", callback_data="start_giveaway"))
    markup.row(InlineKeyboardButton("📊 Список участников", callback_data="list_participants"))
    markup.row(InlineKeyboardButton("🔄 Сброс участников", callback_data="reset_confirm"))
    markup.row(InlineKeyboardButton("📈 Статистика", callback_data="stats"))
    markup.row(InlineKeyboardButton("🔙 Назад", callback_data="back_main"))
    return markup


def back_to_main() -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("🔙 Главное меню", callback_data="back_main"))
    return markup


def reset_confirm_menu() -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("✅ Да, сбросить", callback_data="reset_confirmed"),
        InlineKeyboardButton("❌ Отмена", callback_data="admin_panel"),
    )
    return markup


def participate_markup() -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("📢 Подписаться на канал", url=CHANNEL_LINK))
    markup.row(InlineKeyboardButton("🔙 Главное меню", callback_data="back_main"))
    return markup


# ── Handlers ──────────────────────────────────────────────────────────────────

@bot.message_handler(commands=["start"])
def cmd_start(message: telebot.types.Message) -> None:
    user = message.from_user
    register_user(user.id, user.username, user.first_name)
    bot.send_message(
        message.chat.id,
        f"👋 Привет, {user.first_name}!\n\nДобро пожаловать в бот розыгрыша!\nВыбери действие в меню ниже:",
        reply_markup=main_menu(user.id),
    )


@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call: telebot.types.CallbackQuery) -> None:
    user_id = call.from_user.id
    data = call.data
    register_user(user_id, call.from_user.username, call.from_user.first_name)

    chat_id = call.message.chat.id
    msg_id = call.message.message_id

    if data == "back_main":
        bot.edit_message_text("Главное меню:", chat_id, msg_id, reply_markup=main_menu(user_id))

    elif data == "participate":
        user_db = get_user(user_id)
        if user_db and user_db.get("is_participating") == 1:
            bot.answer_callback_query(call.id, "Вы уже участвуете в розыгрыше! ✅", show_alert=True)
            return
        if check_subscription(user_id):
            set_participating(user_id)
            bot.edit_message_text(
                "✅ Вы успешно зарегистрированы в розыгрыше! Удачи! 🍀",
                chat_id, msg_id, reply_markup=back_to_main(),
            )
        else:
            bot.edit_message_text(
                "❌ Чтобы участвовать, подпишитесь на канал и нажмите кнопку снова.",
                chat_id, msg_id, reply_markup=participate_markup(),
            )

    elif data == "my_status":
        user_db = get_user(user_id)
        if user_db and user_db.get("is_participating") == 1:
            text = "👤 Вы участвуете в розыгрыше: ✅ Да"
            markup = back_to_main()
        else:
            text = "👤 Вы участвуете в розыгрыше: ❌ Нет"
            markup = InlineKeyboardMarkup()
            markup.row(InlineKeyboardButton("🎟 Участвовать", callback_data="participate"))
            markup.row(InlineKeyboardButton("🔙 Назад", callback_data="back_main"))
        bot.edit_message_text(text, chat_id, msg_id, reply_markup=markup)

    elif data == "admin_panel":
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "⛔ Нет доступа.", show_alert=True)
            return
        bot.edit_message_text("⚙️ Панель администратора:", chat_id, msg_id, reply_markup=admin_menu())

    elif data == "list_participants":
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "⛔ Нет доступа.", show_alert=True)
            return
        participants = get_participants()
        count = len(participants)
        if count == 0:
            text = "📊 Участников пока нет."
        else:
            lines = [f"📊 Участников: {count}\n"]
            for i, p in enumerate(participants[:20], 1):
                lines.append(f"{i}. {display_name(p)} (ID: {p['user_id']})")
            if count > 20:
                lines.append(f"\n...и ещё {count - 20} участников.")
            text = "\n".join(lines)
        bot.edit_message_text(text, chat_id, msg_id, reply_markup=admin_menu())

    elif data == "stats":
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "⛔ Нет доступа.", show_alert=True)
            return
        total = get_all_users_count()
        parts = len(get_participants())
        text = f"📈 Статистика:\n\n👥 Всего пользователей: {total}\n🎟 Участников розыгрыша: {parts}"
        bot.edit_message_text(text, chat_id, msg_id, reply_markup=admin_menu())

    elif data == "reset_confirm":
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "⛔ Нет доступа.", show_alert=True)
            return
        bot.edit_message_text(
            "⚠️ Вы уверены, что хотите сбросить всех участников?",
            chat_id, msg_id, reply_markup=reset_confirm_menu(),
        )

    elif data == "reset_confirmed":
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "⛔ Нет доступа.", show_alert=True)
            return
        reset_participants()
        bot.edit_message_text("✅ Список участников сброшен.", chat_id, msg_id, reply_markup=admin_menu())

    elif data == "start_giveaway":
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "⛔ Нет доступа.", show_alert=True)
            return
        participants = get_participants()
        if not participants:
            bot.edit_message_text(
                "❌ Недостаточно участников для розыгрыша.", chat_id, msg_id, reply_markup=admin_menu()
            )
            return
        winners = secure_sample(participants, min(3, len(participants)))
        conduct_giveaway(call, winners)

    else:
        bot.answer_callback_query(call.id)


# ── Giveaway ──────────────────────────────────────────────────────────────────

def conduct_giveaway(call: telebot.types.CallbackQuery, winners: list[dict]) -> None:
    places = ["🥇 1-е место", "🥈 2-е место", "🥉 3-е место"]
    lines = ["🏆 Результаты розыгрыша!\n"]
    winner_ids = []

    for i, winner in enumerate(winners):
        place = places[i] if i < len(places) else f"{i + 1}-е место"
        name = display_name(winner)
        lines.append(f"{place}: {name} (ID: {winner['user_id']})")
        winner_ids.append(winner["user_id"])
        try:
            bot.send_message(
                winner["user_id"],
                f"🎉 Поздравляем! Вы заняли {place} в розыгрыше!\n"
                "Свяжитесь с администратором для получения приза.",
            )
        except Exception as exc:
            logger.warning("Could not notify winner %s: %s", winner["user_id"], exc)

    logger.info("Giveaway completed. Winners: %s", winner_ids)
    save_giveaway(winner_ids)
    reset_participants()
    bot.edit_message_text(
        "\n".join(lines), call.message.chat.id, call.message.message_id, reply_markup=admin_menu()
    )


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    logger.info("Bot started.")
    bot.infinity_polling()