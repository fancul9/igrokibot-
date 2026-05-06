import logging
import random
from pathlib import Path
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.constants import ChatType
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    filters,
    ContextTypes,
)
import psycopg2
from datetime import datetime

# Налаштування логування
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Дані для підключення до БД
DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "igroki666_bot"
DB_USER = "postgres"
DB_PASSWORD = "fancy"

# Токен бота
TOKEN = "8693750536:AAFjUb_JYQH0fanW4yv4Bw_OXWzkzx1uQGk"

# Доступ до бота тільки для власника
OWNER_USERNAME = "kftudrkb"
AUTHORIZED_FILTER = filters.User(username=OWNER_USERNAME)

# Шлях до фото для фінального звіту
PHOTOS_DIR = Path(__file__).resolve().parent / "fotky"

# Список гравців
PLAYERS = ['gibson', 'ataraxia', 'mevar', 'dolki popki', 'денчік']

# Пул смайлів для гравців (випадково, без повторів у межах запуску)
PLAYER_EMOJI_POOL = [
    "😈", "☠️", "😋", "😞", "😡", "😱", "😶‍🌫️", "🥶", "🥵", "😨", "🤠", "👻", "👽", "🤖", "🎃", "🙀",
    "🧠", "👩🏼‍🎓", "👨🏼‍💻", "🧟", "🧟‍♂️", "🧑🏻‍🦼‍➡️", "🧑🏼‍🦯", "🧥", "👨‍❤️‍👨", "👩‍❤️‍👨", "👩‍❤️‍👩", "🧎🏿‍♂️‍➡️",
    "🦄", "🐴", "🐝", "🦃", "🦤", "🌎", "🌙", "🦓", "🦍", "🌈", "⛈", "🥙", "🍻", "⛸", "🥌", "🩰", "🗻",
    "🏚", "🏘", "🏭", "🏢", "📞", "☎️", "🏮", "♈️", "⛎", "♑️", "♊️", "♋️", "☣️", "🇦🇿", "🇯🇵", "🇨🇶",
    "🇸🇦", "🇿🇼", "🇻🇪", "🇩🇰", "🇷🇺", "🇺🇦"
]

# Кнопки меню
BTN_BONUS = "🖌 бонус +15 грн"
BTN_IGNORE_FINE = "🧸 штраф за ігнор -5 грн"
BTN_LATE_FINE = "⛄️ штраф за запізнення"
BTN_DONE_PLAYER = "🌎 done з гравцем"
BTN_FINISH_ALL = "🐽 завершити всіх"

# Стани конверсації
DATE, PLAYER, ACTION_TYPE, AMOUNT, NOTE = range(5)

def get_db_connection():
    """Підключення до БД"""
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD
    )


def ensure_player_exists(cur, player_name: str) -> None:
    """Створює гравця в таблиці players, якщо його ще немає."""
    cur.execute(
        """
        INSERT INTO players (name, balance)
        VALUES (%s, 0)
        ON CONFLICT (name) DO NOTHING
        """,
        (player_name,)
    )


def get_players_keyboard(processed_players: set[str]) -> ReplyKeyboardMarkup:
    """Клавіатура вибору наступного гравця."""
    remaining_players = [player for player in PLAYERS if player not in processed_players]
    keyboard = [[player] for player in remaining_players]
    if processed_players:
        keyboard.append([BTN_FINISH_ALL])
    return ReplyKeyboardMarkup(keyboard, one_time_keyboard=True, resize_keyboard=True)


def get_actions_keyboard() -> ReplyKeyboardMarkup:
    """Клавіатура вибору кількох дій для одного гравця."""
    keyboard = [
        [BTN_BONUS, BTN_IGNORE_FINE],
        [BTN_LATE_FINE],
        [BTN_DONE_PLAYER],
        [BTN_FINISH_ALL],
    ]
    return ReplyKeyboardMarkup(keyboard, one_time_keyboard=False, resize_keyboard=True)


def format_action_line(action: dict) -> str:
    """Форматування рядка дії для зведення."""
    return f"{action['label']}: {action['amount']:+} грн"


def get_player_emoji(context: ContextTypes.DEFAULT_TYPE, player_name: str) -> str:
    """Повертає унікальний смайл для гравця в межах одного запуску сценарію."""
    player_emojis = context.user_data.setdefault('player_emojis', {})
    used_player_emojis = context.user_data.setdefault('used_player_emojis', set())

    if player_name in player_emojis:
        return player_emojis[player_name]

    available_emojis = [emoji for emoji in PLAYER_EMOJI_POOL if emoji not in used_player_emojis]
    if not available_emojis:
        used_player_emojis.clear()
        available_emojis = PLAYER_EMOJI_POOL.copy()

    selected_emoji = random.choice(available_emojis)
    player_emojis[player_name] = selected_emoji
    used_player_emojis.add(selected_emoji)
    return selected_emoji


def get_random_summary_photo() -> Path | None:
    """Повертає випадкове фото зі списку у папці fotky."""
    if not PHOTOS_DIR.exists():
        return None

    photo_candidates = [
        path for path in PHOTOS_DIR.iterdir()
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"} and path.name.lower() != "igroki.jpg"
    ]
    if not photo_candidates:
        return None

    return random.choice(photo_candidates)


async def send_summary_with_random_photo(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    summary_text: str,
) -> None:
    """Надсилає випадкове фото з підписом-зведенням. Якщо не вдається, шле текст."""
    photo_path = get_random_summary_photo()

    if photo_path:
        try:
            with photo_path.open("rb") as photo_file:
                if len(summary_text) <= 1024:
                    await context.bot.send_photo(chat_id=chat_id, photo=photo_file, caption=summary_text)
                else:
                    await context.bot.send_photo(
                        chat_id=chat_id,
                        photo=photo_file,
                        caption="📊 зведення нижче повідомленням:"
                    )
            if len(summary_text) > 1024:
                await context.bot.send_message(chat_id=chat_id, text=summary_text)
            return
        except Exception as e:
            logger.error(f"Не вдалося відправити фото-зведення: {e}")

    await context.bot.send_message(chat_id=chat_id, text=summary_text)


async def ask_next_player(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Показати вибір наступного гравця або завершити пакет."""
    processed_players = context.user_data.get('processed_players', set())
    remaining_players = [player for player in PLAYERS if player not in processed_players]

    if not remaining_players:
        return await finish_batch(update, context)

    await update.message.reply_text(
        "👤 виберіть наступного гравця:",
        reply_markup=get_players_keyboard(processed_players)
    )
    return PLAYER


async def finalize_player(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Зберегти всі дії поточного гравця в БД."""
    current_player = context.user_data.get('current_player')
    current_actions = context.user_data.get('current_actions', [])
    current_player_note = context.user_data.get('current_player_note')

    if not current_actions:
        await update.message.reply_text("❌ для цього гравця ще немає дій, додайте хоча б одну")
        return False

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        date_obj = datetime.strptime(context.user_data['date'], "%d.%m.%Y").date()
        total_delta = 0

        ensure_player_exists(cur, current_player)

        for action in current_actions:
            cur.execute(
                """
                INSERT INTO transactions (player_name, date, amount, transaction_type, note)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    current_player,
                    date_obj,
                    action['amount'],
                    action['type'],
                    current_player_note
                )
            )
            total_delta += action['amount']

        cur.execute(
            """
            UPDATE players
            SET balance = balance + %s
            WHERE name = %s
            """,
            (total_delta, current_player)
        )

        conn.commit()

        cur.execute("SELECT balance FROM players WHERE name = %s", (current_player,))
        new_balance = cur.fetchone()[0]

        cur.close()
        conn.close()

        context.user_data['batch_results'].append({
            'player': current_player,
            'actions': current_actions,
            'note': current_player_note,
            'new_balance': new_balance,
            'total_delta': total_delta,
        })
        context.user_data['processed_players'].add(current_player)
        context.user_data['current_player'] = None
        context.user_data['current_actions'] = []
        context.user_data['current_player_note'] = None
        context.user_data['finish_after_player'] = False

        actions_text = "\n".join([f"• {format_action_line(action)}" for action in current_actions])
        await update.message.reply_text(
            f"{get_player_emoji(context, current_player)} {current_player} збережено\n"
            f"{actions_text}\n"
            f"примітка: {current_player_note or 'немає'}\n"
            f"разом: {total_delta:+} грн\n"
            f"баланс: {new_balance} грн"
        )
        return True

    except Exception as e:
        logger.error(f"Помилка БД: {e}")
        await update.message.reply_text(f"❌ помилка при збереженні гравця: {e}")
        return False


async def finish_batch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Показати фінальне зведення та завершити сценарій."""
    batch_results = context.user_data.get('batch_results', [])

    if not batch_results:
        await update.message.reply_text(
            "❌ немає жодного збереженого гравця",
            reply_markup=ReplyKeyboardRemove()
        )
        return ConversationHandler.END

    lines = [f"📊 зведення за {context.user_data['date']}"]
    for result in batch_results:
        lines.append("")
        lines.append(f"{get_player_emoji(context, result['player'])} {result['player']}")
        for action in result['actions']:
            lines.append(f"• {format_action_line(action)}")
        lines.append(f"примітка: {result['note'] or 'немає'}")
        lines.append(f"разом: {result['total_delta']:+} грн")
        lines.append(f"баланс: {result['new_balance']} грн")

    summary_text = "\n".join(lines)
    await update.message.reply_text("🏁 пакет завершено", reply_markup=ReplyKeyboardRemove())
    await send_summary_with_random_photo(context, update.effective_chat.id, summary_text)

    report_chat_id = context.user_data.get('report_chat_id')
    if report_chat_id and report_chat_id != update.effective_chat.id:
        try:
            await send_summary_with_random_photo(context, report_chat_id, summary_text)
            await update.message.reply_text("✅ зведення відправлено в групу")
        except Exception as e:
            logger.error(f"Не вдалося відправити зведення в групу: {e}")
            await update.message.reply_text(f"⚠️ не вдалося відправити зведення в групу: {e}")

    return ConversationHandler.END

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.effective_chat.type != ChatType.PRIVATE:
        bot_username = context.bot.username or "your_bot"
        deep_link = f"https://t.me/{bot_username}?start=group_{update.effective_chat.id}"
        await update.message.reply_text(
            "⚖️ПОЧИНАЄТЬСЯ СУД⚖️\n"
            f"відкрий: {deep_link}\n"
            "всім підсудимим очікувати на результат!"
        )
        return ConversationHandler.END

    context.user_data.clear()
    context.user_data['processed_players'] = set()
    context.user_data['batch_results'] = []
    context.user_data['current_actions'] = []
    context.user_data['current_player'] = None
    context.user_data['current_player_note'] = None
    context.user_data['finish_after_player'] = False
    context.user_data['player_emojis'] = {}
    context.user_data['used_player_emojis'] = set()

    if context.args:
        arg = context.args[0]
        if arg.startswith("group_"):
            try:
                context.user_data['report_chat_id'] = int(arg.split("group_")[1])
            except ValueError:
                logger.warning("Некоректний group id у start-параметрі")

    await update.message.reply_text(
        "введіть дату:"
    )
    return DATE

async def get_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Отримуємо дату і запускаємо пакетний обхід гравців."""
    date_str = update.message.text
    try:
        datetime.strptime(date_str, "%d.%m.%Y")
        context.user_data['date'] = date_str
        return await ask_next_player(update, context)
    except ValueError:
        await update.message.reply_text("❌ невірний формат, введіть дату у форматі дд.мм.рррр")
        return DATE

async def get_player(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обираємо гравця для обробки."""
    player = update.message.text

    if player == BTN_FINISH_ALL:
        return await finish_batch(update, context)

    processed_players = context.user_data.get('processed_players', set())
    remaining_players = [p for p in PLAYERS if p not in processed_players]

    if player not in remaining_players:
        await update.message.reply_text("❌ такого гравця немає, виберіть зі списку")
        await update.message.reply_text(
            "👤 виберіть гравця:",
            reply_markup=get_players_keyboard(processed_players)
        )
        return PLAYER

    context.user_data['current_player'] = player
    context.user_data['current_actions'] = []
    context.user_data['current_player_note'] = None
    context.user_data['finish_after_player'] = False

    await update.message.reply_text(
        f"📊 дії для {player}, можна додати кілька, натисніть done коли закінчите",
        reply_markup=get_actions_keyboard()
    )
    return ACTION_TYPE

async def get_action_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обробляємо вибір дії для поточного гравця."""
    action = update.message.text

    if action == BTN_BONUS:
        action_entry = {
            'type': 'бонус',
            'amount': 15,
            'label': 'бонус'
        }
        context.user_data['current_actions'].append(action_entry)
        await update.message.reply_text(
            f"✅ додано: {format_action_line(action_entry)}\n"
            "додайте ще дію або натисніть done з гравцем",
            reply_markup=get_actions_keyboard()
        )
        return ACTION_TYPE

    elif action == BTN_IGNORE_FINE:
        action_entry = {
            'type': 'штраф_ігнор',
            'amount': -5,
            'label': 'штраф за ігнор'
        }
        context.user_data['current_actions'].append(action_entry)
        await update.message.reply_text(
            f"✅ додано: {format_action_line(action_entry)}\n"
            "додайте ще дію або натисніть done з гравцем",
            reply_markup=get_actions_keyboard()
        )
        return ACTION_TYPE

    elif action == BTN_LATE_FINE:
        await update.message.reply_text(
            "⏰ скільки хвилин запізнення? (1-10)\nнапишіть число:",
            reply_markup=ReplyKeyboardRemove()
        )
        return AMOUNT

    elif action == BTN_DONE_PLAYER:
        current_actions = context.user_data.get('current_actions', [])
        if not current_actions:
            await update.message.reply_text(
                "❌ для цього гравця ще немає дій, додайте хоча б одну",
                reply_markup=get_actions_keyboard()
            )
            return ACTION_TYPE

        context.user_data['finish_after_player'] = False
        await update.message.reply_text(
            "📝 введіть загальну примітку на гравця:",
            reply_markup=ReplyKeyboardRemove()
        )
        return NOTE

    elif action == BTN_FINISH_ALL:
        current_actions = context.user_data.get('current_actions', [])
        if current_actions:
            context.user_data['finish_after_player'] = True
            await update.message.reply_text(
                "📝 перед завершенням введіть загальну примітку на поточного гравця:",
                reply_markup=ReplyKeyboardRemove()
            )
            return NOTE
        return await finish_batch(update, context)

    else:
        await update.message.reply_text(
            "❌ невірний вибір, оберіть дію з клавіатури",
            reply_markup=get_actions_keyboard()
        )
        return ACTION_TYPE

async def get_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Отримуємо хвилини запізнення і готуємо дію до збереження."""
    try:
        minutes = int(update.message.text)
        if 1 <= minutes <= 10:
            fine = min(minutes * 5, 50)
            action_entry = {
                'type': 'штраф_запізнення',
                'amount': -fine,
                'label': f'штраф за запізнення ({minutes} хв)'
            }
            context.user_data['current_actions'].append(action_entry)

            await update.message.reply_text(
                f"✅ додано: {format_action_line(action_entry)}\n"
                "додайте ще дію або натисніть done з гравцем",
                reply_markup=get_actions_keyboard()
            )
            return ACTION_TYPE
        else:
            await update.message.reply_text("❌ число повинно бути від 1 до 10")
            return AMOUNT
    except ValueError:
        await update.message.reply_text("❌ введіть число")
        return AMOUNT

async def get_note(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Отримуємо загальну примітку на гравця та завершуємо його."""
    note = update.message.text
    if note.lower() == "немає":
        note = None

    current_actions = context.user_data.get('current_actions', [])
    if not current_actions:
        await update.message.reply_text(
            "❌ для цього гравця ще немає дій, оберіть дію",
            reply_markup=get_actions_keyboard()
        )
        return ACTION_TYPE

    context.user_data['current_player_note'] = note
    saved = await finalize_player(update, context)
    if not saved:
        return ACTION_TYPE

    if context.user_data.get('finish_after_player'):
        return await finish_batch(update, context)
    return await ask_next_player(update, context)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Скасування"""
    await update.message.reply_text(
        "❌ скасовано",
        reply_markup=ReplyKeyboardRemove()
    )
    return ConversationHandler.END


async def end_bot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Зупиняє бота по команді /end."""
    await update.message.reply_text(
        "🛑 зупиняю бота",
        reply_markup=ReplyKeyboardRemove()
    )
    context.application.stop_running()
    return ConversationHandler.END


async def deny_access(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Повідомлення для неавторизованих користувачів."""
    if update.message:
        await update.message.reply_text("🔒 хулі ти клацаєш дура?")

def main():
    """Запуск бота."""
    app = Application.builder().token(TOKEN).build()

    # Conversation handler
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start, filters=AUTHORIZED_FILTER)],
        states={
            DATE: [MessageHandler(AUTHORIZED_FILTER & filters.TEXT & ~filters.COMMAND, get_date)],
            PLAYER: [MessageHandler(AUTHORIZED_FILTER & filters.TEXT & ~filters.COMMAND, get_player)],
            ACTION_TYPE: [MessageHandler(AUTHORIZED_FILTER & filters.TEXT & ~filters.COMMAND, get_action_type)],
            AMOUNT: [MessageHandler(AUTHORIZED_FILTER & filters.TEXT & ~filters.COMMAND, get_amount)],
            NOTE: [MessageHandler(AUTHORIZED_FILTER & filters.TEXT & ~filters.COMMAND, get_note)],
        },
        fallbacks=[
            CommandHandler("cancel", cancel, filters=AUTHORIZED_FILTER),
            CommandHandler("end", end_bot, filters=AUTHORIZED_FILTER)
        ],
        allow_reentry=True,
    )

    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("end", end_bot, filters=AUTHORIZED_FILTER))
    app.add_handler(CommandHandler("start", deny_access, filters=~AUTHORIZED_FILTER))
    app.add_handler(CommandHandler("end", deny_access, filters=~AUTHORIZED_FILTER))
    app.add_handler(CommandHandler("cancel", deny_access, filters=~AUTHORIZED_FILTER))

    print("бот запущений, натисніть ctrl+c щоб зупинити")
    app.run_polling()

if __name__ == '__main__':
    main()
