import asyncio
import sys
import random
import logging
import os
from aiogram import Bot, Dispatcher, types
from aiogram.exceptions import TelegramNetworkError
from aiogram.filters import Command
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from GigaPred import ask_gigachat, giga_client
from table_for_the_bot import init_db, add_message, get_history, clear_old_history

init_db()

BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_CHECK_CHAT = int(os.getenv("GROUP_CHAT_ID", "id чата"))

QUOTES_FILE = "GERALT_FROM_NOWHERE_QUOTES.txt"

if not os.path.exists("/data"):
    os.makedirs("/data")

USED_QUOTES_FILE = os.path.join("/", "data", "used_quotes.txt")

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def load_quotes(file_path):
    if not os.path.exists(file_path):
        return []
    with open(file_path, "r", encoding="utf-8") as f:
        return [line.strip().replace("\\n", "\n") for line in f if line.strip()]


def mark_as_used(quote):
    with open(USED_QUOTES_FILE, "a", encoding="utf-8") as f:
        f.write(quote + "\n")


def reset_used_quotes():
    if os.path.exists(USED_QUOTES_FILE):
        os.remove(USED_QUOTES_FILE)


async def setup_high_priority_commands(bot: Bot):
    commands = [
        BotCommand(
            command="quote", description='📜 "В бою знания важны не меньше меча..."'
        ),
    ]
    await bot.set_my_commands(commands=commands, scope=BotCommandScopeAllGroupChats())


async def send_daily_quote(bot: Bot):

    try:
        all_quotes = load_quotes(QUOTES_FILE)
        used_quotes = load_quotes(USED_QUOTES_FILE)

        if not all_quotes:
            logging.error(f"Файл {QUOTES_FILE} пуст или не найден!")
            return

        available_quotes = [q for q in all_quotes if q not in used_quotes]

        if not available_quotes:
            reset_used_quotes()
            available_quotes = all_quotes
            logging.info("Все цитаты из файла были отправлены. Цикл начался заново.")

        random_quote = random.choice(available_quotes)

        corrected_quote = f"⚔️🔥👩‍🦳<b><i>Цитата дня:</i></b>🧙🌛👑\n\n<blockquote expandable><i>📖{random_quote}🎮</i></blockquote>"

        max_retries = 3
        delay = 15

        for attempt in range(max_retries):
            try:
                await bot.send_message(
                    chat_id=BOT_CHECK_CHAT, text=corrected_quote, parse_mode="HTML"
                )

                mark_as_used(random_quote)

                logging.info(
                    f"Ежедневная цитата отправлена. Осталось в цикле: {len(available_quotes) - 1}"
                )

                add_message(
                    chat_id=BOT_CHECK_CHAT,
                    user_id="id бота",
                    username=(await bot.get_me()).username,
                    role="bot",
                    text=f"(Ведьмак процитировал воспоминание): {random_quote}",
                )

                return
            except TelegramNetworkError as net_err:
                logging.warning(
                    f"Попытка {attempt + 1} не удалась из-за сети: {net_err}"
                )
                if attempt < max_retries - 1:
                    await asyncio.sleep(delay)
                else:
                    logging.critical(
                        "Критический сбой сети ночью. Перезапускаем контейнер Amvera..."
                    )
                    sys.exit(1)
    except Exception as e:
        logging.error(f"Ошибка при автоматической отправке: {e}")


@dp.message(Command("quote"))
async def cmd_quote(message: types.Message):
    if message.chat.type == "group" or message.chat.type == "private":
        all_quotes = load_quotes(QUOTES_FILE)

        if all_quotes:
            random_quote = random.choice(all_quotes)
            corrected_quote = f"<blockquote expandable><i>⚔️🔥👩‍🦳{random_quote}🧙🌛👑</i></blockquote>"
            await message.reply(text=corrected_quote, parse_mode="HTML")
            logging.info(
                f"Цитата отправлена по запросу пользователя @{message.from_user.username}"
            )

            add_message(
                chat_id=message.chat.id,
                user_id=message.bot.id,
                username=(await message.bot.get_me()).username,
                role="bot",
                text=f"(Ведьмак процитировал воспоминание): {random_quote}",
            )

        else:
            await message.reply(text="Холера... Что-то пошло не так.")


@dp.message()
async def handle_ai_responses(message: types.Message):

    bot_info = await bot.get_me()
    bot_username = f"@{bot_info.username}"

    chat_id = message.chat.id

    if not message.text:
        return

    if message.text.startswith("/"):
        return

    is_mentioned = bot_username in message.text

    clean_text = message.text.replace(bot_username, "").strip() if message.text else ""

    if not clean_text:
        clean_text = (
            "Ответь так, будто не понимаешь, что тебе говорят, и что от тебя хотят."
        )

    add_message(
        chat_id=chat_id,
        user_id=message.from_user.id,
        username=message.from_user.first_name,
        role="user",
        text=clean_text,
    )

    is_reply_to_bot = (
        message.reply_to_message
        and message.reply_to_message.from_user.id == bot_info.id
    )

    is_random_chance = random.random() < 0.03

    if is_mentioned or is_reply_to_bot or is_random_chance:

        trigger = (
            "УПОМИНАНИЕ"
            if is_mentioned
            else "ОТВЕТ (РЕПЛАЙ)" if is_reply_to_bot else f"СЛУЧАЙНЫЙ ОТВЕТ"
        )

        logging.info(
            f"Триггер ИИ: {trigger} | Чат ID: {message.chat.id} | "
            f"От: {message.from_user.username or message.from_user.id} | Текст: {message.text[:50]}..."
        )

        await bot.send_chat_action(chat_id=message.chat.id, action="typing")

        chat_context = get_history(chat_id, limit=20)

        try:
            ai_response = await ask_gigachat(chat_context)
            await asyncio.sleep(5)
            await message.reply(ai_response)
            logging.info(f"Успешный ответ ИИ отправлен в чат {message.chat.id}")

            add_message(
                chat_id=chat_id,
                user_id=bot_info.id,
                username=bot_info.username,
                role="bot",
                text=ai_response,
            )

        except Exception as e:
            logging.exception(
                f"Критическая ошибка при генерации ответа GigaChat в чате {message.chat.id}: {e}"
            )
            await message.reply(
                "(глядя сверху вних и пренебрежительно качая головой)\n...Чего ещё ждать от ведьмака?\nГеральт молчит, что вскоре будет исправлено."
            )


@dp.shutdown()
async def on_shutdown():
    giga_client.close()
    print("Сессия GigaChat успешно закрыта!")


async def main():
    init_db()
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
    scheduler.add_job(
        send_daily_quote,
        "cron",
        hour=8,
        minute=0,
        misfire_grace_time=3600,
        coalesce=True,
        args=[bot],
    )

    scheduler.add_job(
        clear_old_history,
        trigger="cron",
        day="*/3",
        hour=4,
        minute=0,
        args=[7],
        id="db_cleaner",
    )

    scheduler.start()
    logging.info("Планировщик задач запущен.")

    await setup_high_priority_commands(bot)

    print("Команды установлены.")

    try:
        await dp.start_polling(bot, skip_updates=True)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
