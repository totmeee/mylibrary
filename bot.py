import asyncio
import logging
import sys
import sqlite3
import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import os
BOT_TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
dp = Dispatcher()

# --- БАЗА ДАННЫХ ---
def init_db():
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS books
                      (id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, author TEXT, rating INTEGER, category TEXT, review TEXT, added_date TEXT, status TEXT DEFAULT 'read')''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS categories
                      (id INTEGER PRIMARY KEY, user_id INTEGER, name TEXT UNIQUE)''')
    # Новая таблица для целей
    cursor.execute('''CREATE TABLE IF NOT EXISTS goals
                      (user_id INTEGER PRIMARY KEY, target INTEGER)''')
    conn.commit()
    conn.close()

def get_user_categories(user_id):
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM categories WHERE user_id = ?", (user_id,))
    cats = [row[0] for row in cursor.fetchall()]
    conn.close()
    if not cats:
        default_cats = ["Фантастика", "Детектив", "Учеба", "Для души"]
        conn = sqlite3.connect('library.db')
        cursor = conn.cursor()
        for cat in default_cats:
            cursor.execute("INSERT OR IGNORE INTO categories (user_id, name) VALUES (?, ?)", (user_id, cat))
        conn.commit()
        conn.close()
        return default_cats
    return cats

# --- СОСТОЯНИЯ ---
class AddBook(StatesGroup):
    waiting_for_status = State()
    waiting_for_title = State()
    waiting_for_author = State()
    waiting_for_rating = State()
    waiting_for_category = State()
    waiting_for_review = State()

class FilterBook(StatesGroup):
    waiting_for_type = State()
    waiting_for_value = State()

class EditBook(StatesGroup):
    waiting_for_new_rating = State()
    waiting_for_new_category = State()

class ManageCategories(StatesGroup):
    waiting_for_new_category = State()
    waiting_for_delete = State()

class SetGoal(StatesGroup):
    waiting_for_target = State()

# --- МЕНЮ ---
main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="➕ Добавить книгу")], 
        [KeyboardButton(text="✅ Прочитано"), KeyboardButton(text="📝 Планы")],
        [KeyboardButton(text="🗂 Сортировка и поиск"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="📁 Мои папки")]
    ],
    resize_keyboard=True
)

status_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="✅ Уже прочитал(а)")], [KeyboardButton(text="📝 В планы на будущее")]],
    resize_keyboard=True
)

rating_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="1"), KeyboardButton(text="2"), KeyboardButton(text="3"), KeyboardButton(text="4"), KeyboardButton(text="5")]],
    resize_keyboard=True
)
skip_review_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Пропустить")]],
    resize_keyboard=True
)
filter_type_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="По папке")], [KeyboardButton(text="По оценке")], [KeyboardButton(text="Назад в меню")]],
    resize_keyboard=True
)
edit_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Изменить оценку")], [KeyboardButton(text="Изменить папку")], [KeyboardButton(text="Отмена")]],
    resize_keyboard=True
)
stats_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Общая статистика")], [KeyboardButton(text="По месяцам")], [KeyboardButton(text="🎯 Моя цель")], [KeyboardButton(text="Назад в меню")]],
    resize_keyboard=True
)
cat_manage_menu = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Добавить папку")], [KeyboardButton(text="Удалить папку")], [KeyboardButton(text="Назад в меню")]],
    resize_keyboard=True
)

@dp.message(CommandStart())
async def cmd_start(message: Message):
    get_user_categories(message.from_user.id)
    await message.answer(f"Привет, {message.from_user.first_name}! 👋\nЯ твой книжный бот.", reply_markup=main_menu)

# --- ОБРАБОТКА ССЫЛОК (ПОДЕЛИТЬСЯ) ---
@dp.message(CommandStart(deep_link=True))
async def cmd_start_share(message: Message, command: CommandObject):
    payload = command.args
    if payload and payload.startswith("share_"):
        book_id = int(payload.split("_")[1])
        
        conn = sqlite3.connect('library.db')
        cursor = conn.cursor()
        cursor.execute("SELECT title, author, rating, category, review FROM books WHERE id = ?", (book_id,))
        book = cursor.fetchone()
        conn.close()
        
        if book:
            title, author, rating, category, review = book
            review_text = review if review else "Без отзыва."
            card = f"📚 **Книжная рекомендация!**\n\n"
            card += f"«{title}»\n"
            card += f"Автор: {author}\n"
            card += f"Оценка: {rating}⭐\n"
            card += f"Папка: {category}\n\n"
            card += f"📝 **Отзыв:**\n{review_text}"
            await message.answer(card, parse_mode="Markdown", reply_markup=main_menu)
        else:
            await message.answer("Книга не найдена.", reply_markup=main_menu)
    else:
        await message.answer(f"Привет, {message.from_user.first_name}! 👋\nЯ твой книжный бот.", reply_markup=main_menu)

# --- УПРАВЛЕНИЕ ПАПКАМИ ---
@dp.message(F.text == "📁 Мои папки")
async def manage_categories(message: Message):
    await message.answer("Что хочешь сделать с папками?", reply_markup=cat_manage_menu)

@dp.message(F.text == "Добавить папку")
async def add_cat_start(message: Message, state: FSMContext):
    await state.set_state(ManageCategories.waiting_for_new_category)
    await message.answer("Напиши название новой папки:", reply_markup=None)

@dp.message(ManageCategories.waiting_for_new_category)
async def add_cat_process(message: Message, state: FSMContext):
    new_cat = message.text.strip()
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO categories (user_id, name) VALUES (?, ?)", (message.from_user.id, new_cat))
        conn.commit()
        await message.answer(f"Папка «{new_cat}» создана!", reply_markup=main_menu)
    except sqlite3.IntegrityError:
        await message.answer(f"Папка «{new_cat}» уже существует.", reply_markup=main_menu)
    finally:
        conn.close()
        await state.clear()

@dp.message(F.text == "Удалить папку")
async def delete_cat_start(message: Message, state: FSMContext):
    cats = get_user_categories(message.from_user.id)
    kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=c)] for c in cats] + [[KeyboardButton(text="Отмена")]], resize_keyboard=True)
    await state.set_state(ManageCategories.waiting_for_delete)
    await message.answer("Какую папку удалить?", reply_markup=kb)

@dp.message(ManageCategories.waiting_for_delete)
async def delete_cat_process(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Отменено.", reply_markup=main_menu)
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("DELETE FROM categories WHERE user_id = ? AND name = ?", (message.from_user.id, message.text))
    conn.commit()
    conn.close()
    await state.clear()
    await message.answer(f"Папка «{message.text}» удалена.", reply_markup=main_menu)

# --- ДОБАВЛЕНИЕ КНИГИ ---
@dp.message(F.text == "➕ Добавить книгу")
async def start_add_book(message: Message, state: FSMContext):
    await state.set_state(AddBook.waiting_for_status)
    await message.answer("Ты уже прочитал(а) эту книгу или она в планах?", reply_markup=status_menu)

@dp.message(AddBook.waiting_for_status)
async def process_status(message: Message, state: FSMContext):
    if message.text == "✅ Уже прочитал(а)":
        await state.update_data(status='read')
        await state.set_state(AddBook.waiting_for_title)
        await message.answer("Отлично! Напиши название книги:", reply_markup=None)
    elif message.text == "📝 В планы на будущее":
        await state.update_data(status='plan')
        await state.set_state(AddBook.waiting_for_title)
        await message.answer("Добавляем в планы. Напиши название книги:", reply_markup=None)
    else:
        await message.answer("Выбери один из вариантов кнопками.", reply_markup=status_menu)

@dp.message(AddBook.waiting_for_title)
async def process_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(AddBook.waiting_for_author)
    await message.answer("Теперь напиши автора:")

@dp.message(AddBook.waiting_for_author)
async def process_author(message: Message, state: FSMContext):
    await state.update_data(author=message.text)
    user_data = await state.get_data()
    
    if user_data.get('status') == 'plan':
        today = datetime.date.today().strftime("%Y-%m-%d")
        conn = sqlite3.connect('library.db')
        cursor = conn.cursor()
        cursor.execute("INSERT INTO books (user_id, title, author, category, added_date, status) VALUES (?, ?, ?, ?, ?, ?)", 
                       (message.from_user.id, user_data['title'], user_data['author'], "Планы", today, 'plan'))
        conn.commit()
        conn.close()
        await state.clear()
        await message.answer(f"Книга «{user_data['title']}» добавлена в твои планы! 📝", reply_markup=main_menu)
    else:
        await state.set_state(AddBook.waiting_for_rating)
        await message.answer("Какую оценку поставишь?", reply_markup=rating_menu)

@dp.message(AddBook.waiting_for_rating)
async def process_rating(message: Message, state: FSMContext):
    if message.text not in ["1", "2", "3", "4", "5"]:
        return await message.answer("Выбери оценку кнопками.", reply_markup=rating_menu)
    await state.update_data(rating=int(message.text))
    await state.set_state(AddBook.waiting_for_category)
    cats = get_user_categories(message.from_user.id)
    cat_menu = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=c)] for c in cats], resize_keyboard=True)
    await message.answer("В какую папку отправим?", reply_markup=cat_menu)

@dp.message(AddBook.waiting_for_category)
async def process_category(message: Message, state: FSMContext):
    await state.update_data(category=message.text)
    await state.set_state(AddBook.waiting_for_review)
    await message.answer("Напиши свой отзыв (или нажми «Пропустить»):", reply_markup=skip_review_menu)

@dp.message(AddBook.waiting_for_review)
async def process_review(message: Message, state: FSMContext):
    review = "" if message.text == "Пропустить" else message.text
    user_data = await state.get_data()
    today = datetime.date.today().strftime("%Y-%m-%d")
    
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("INSERT INTO books (user_id, title, author, rating, category, review, added_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", 
                   (message.from_user.id, user_data['title'], user_data['author'], user_data['rating'], user_data['category'], review, today, 'read'))
    conn.commit()
    conn.close()

    await state.clear()
    await message.answer(f"Книга «{user_data['title']}» добавлена в прочитанное!", reply_markup=main_menu)

# --- ПРОЧИТАНО ---
@dp.message(F.text == "✅ Прочитано")
@dp.message(Command("mybooks"))
async def show_books(message: Message):
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, author, rating, category FROM books WHERE user_id = ? AND status = 'read'", (message.from_user.id,))
    books = cursor.fetchall()
    conn.close()

    if not books:
        await message.answer("Ты пока не добавил ни одной прочитанной книги.", reply_markup=main_menu)
    else:
        await message.answer("✅ **Твои прочитанные книги:**", reply_markup=main_menu, parse_mode="Markdown")
        for book_id, title, author, rating, category in books:
            text = f"«{title}»\nАвтор: {author}\nОценка: {rating}⭐\nПапка: {category}"
            buttons = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📖 Читать отзыв", callback_data=f"read_{book_id}")],
                [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_{book_id}")],
                [InlineKeyboardButton(text="📤 Поделиться", callback_data=f"share_{book_id}")],
                [InlineKeyboardButton(text="❌ Удалить", callback_data=f"del_{book_id}")]
            ])
            await message.answer(text, reply_markup=buttons)

# --- ПЛАНЫ ---
@dp.message(F.text == "📝 Планы")
async def show_plans(message: Message):
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, title, author FROM books WHERE user_id = ? AND status = 'plan'", (message.from_user.id,))
    books = cursor.fetchall()
    conn.close()

    if not books:
        await message.answer("Твой список планов пуст. Добавь книги, которые хочешь прочитать!", reply_markup=main_menu)
    else:
        response = "📝 **Твои планы:**\n\n"
        for i, (book_id, title, author) in enumerate(books, 1):
            response += f"{i}. **{title}** — {author}\n"
        await message.answer(response, reply_markup=main_menu, parse_mode="Markdown")

# --- СТАТИСТИКА ---
@dp.message(F.text == "📊 Статистика")
async def stats_choice(message: Message):
    await message.answer("Какую статистику хочешь посмотреть?", reply_markup=stats_menu)

@dp.message(F.text == "Общая статистика")
async def show_stats(message: Message):
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM books WHERE user_id = ? AND status = 'read'", (message.from_user.id,))
    total = cursor.fetchone()[0]
    
    if total == 0:
        await message.answer("Пока нет данных для статистики.", reply_markup=main_menu)
        conn.close()
        return

    cursor.execute("SELECT AVG(rating) FROM books WHERE user_id = ? AND status = 'read'", (message.from_user.id,))
    avg_rating = round(cursor.fetchone()[0], 1)
    
    cursor.execute("SELECT category, COUNT(*) as cnt FROM books WHERE user_id = ? AND status = 'read' GROUP BY category ORDER BY cnt DESC LIMIT 1", (message.from_user.id,))
    top_cat = cursor.fetchone()
    
    cursor.execute("SELECT COUNT(*) FROM books WHERE user_id = ? AND status = 'read' AND rating = 5", (message.from_user.id,))
    fives = cursor.fetchone()[0]
    
    conn.close()
    
    text = f"📊 **Твоя общая статистика:**\n\n"
    text += f"📖 Всего прочитано: {total}\n"
    text += f"⭐ Средняя оценка: {avg_rating}\n"
    text += f"🔥 Книг на 5⭐: {fives}\n"
    if top_cat:
        text += f"📁 Любимая папка: «{top_cat[0]}» ({top_cat[1]} книг)"
    
    await message.answer(text, reply_markup=main_menu, parse_mode="Markdown")

@dp.message(F.text == "По месяцам")
async def show_monthly_stats(message: Message):
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("""
        SELECT SUBSTR(added_date, 1, 7) as month, COUNT(*), AVG(rating)
        FROM books 
        WHERE user_id = ? AND status = 'read' 
        GROUP BY month 
        ORDER BY month DESC
    """, (message.from_user.id,))
    stats = cursor.fetchall()
    conn.close()
    
    if not stats:
        await message.answer("Статистики по месяцам пока нет.", reply_markup=main_menu)
    else:
        response = "📅 **Статистика по месяцам:**\n\n"
        for month, count, avg in stats:
            year, m = month.split('-')
            months_ru = {"01": "Январь", "02": "Февраль", "03": "Март", "04": "Апрель", "05": "Май", "06": "Июнь", "07": "Июль", "08": "Август", "09": "Сентябрь", "10": "Октябрь", "11": "Ноябрь", "12": "Декабрь"}
            month_name = months_ru.get(m, m)
            response += f"**{month_name} {year}**\n📖 Прочитано: {count}\n⭐ Средняя оценка: {round(avg, 1)}\n\n"
        await message.answer(response, reply_markup=main_menu, parse_mode="Markdown")

@dp.message(F.text == "🎯 Моя цель")
async def show_goal(message: Message, state: FSMContext):
    user_id = message.from_user.id
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    
    # Получаем цель
    cursor.execute("SELECT target FROM goals WHERE user_id = ?", (user_id,))
    goal = cursor.fetchone()
    
    # Получаем прочитанное за текущий год
    current_year = datetime.date.today().year
    cursor.execute("SELECT COUNT(*) FROM books WHERE user_id = ? AND status = 'read' AND SUBSTR(added_date, 1, 4) = ?", (user_id, str(current_year)))
    read_this_year = cursor.fetchone()[0]
    
    conn.close()
    
    if not goal:
        await state.set_state(SetGoal.waiting_for_target)
        await message.answer("У тебя пока нет цели. Сколько книг ты хочешь прочитать в этом году? Напиши число (например, 20):", reply_markup=None)
    else:
        target = goal[0]
        percent = int((read_this_year / target) * 100) if target > 0 else 0
        if percent > 100: percent = 100
        
        # Рисуем прогресс-бар
        bar_length = 10
        filled = int(bar_length * percent / 100)
        bar = "🟩" * filled + "⬜️" * (bar_length - filled)
        
        text = f"🎯 **Твоя цель на {current_year} год:**\n\n"
        text += f"Прочитать: {target} книг\n"
        text += f"Уже прочитано: {read_this_year}\n\n"
        text += f"{bar} {percent}%\n\n"
        
        if read_this_year >= target:
            text += "🎉 Поздравляю! Ты выполнил(а) цель!"
        elif percent >= 50:
            text += "🔥 Отличный темп! Так держать!"
        else:
            text += "💪 Всё получится, просто продолжай читать!"
            
        await message.answer(text, reply_markup=main_menu, parse_mode="Markdown")

@dp.message(SetGoal.waiting_for_target)
async def process_goal_target(message: Message, state: FSMContext):
    if not message.text.isdigit():
        return await message.answer("Пожалуйста, введи число (например, 20).")
    
    target = int(message.text)
    user_id = message.from_user.id
    
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO goals (user_id, target) VALUES (?, ?)", (user_id, target))
    conn.commit()
    conn.close()
    
    await state.clear()
    await message.answer(f"Цель установлена! Ты планируешь прочитать {target} книг(и) в этом году. Удачи! 🚀", reply_markup=main_menu)

@dp.message(F.text == "Назад в меню")
async def back_to_main(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Возвращаемся.", reply_markup=main_menu)

# --- СОРТИРОВКА И ПОИСК ---
@dp.message(F.text == "🗂 Сортировка и поиск")
async def start_filter(message: Message, state: FSMContext):
    await state.set_state(FilterBook.waiting_for_type)
    await message.answer("Как будем сортировать прочитанное?", reply_markup=filter_type_menu)

@dp.message(FilterBook.waiting_for_type)
async def process_filter_type(message: Message, state: FSMContext):
    if message.text == "Назад в меню":
        await state.clear()
        return await message.answer("Возвращаемся.", reply_markup=main_menu)
        
    if message.text == "По папке":
        await state.set_state(FilterBook.waiting_for_value)
        cats = get_user_categories(message.from_user.id)
        cat_menu = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=c)] for c in cats], resize_keyboard=True)
        await message.answer("Выбери папку:", reply_markup=cat_menu)
    elif message.text == "По оценке":
        await state.set_state(FilterBook.waiting_for_value)
        await message.answer("Выбери оценку:", reply_markup=rating_menu)
    else:
        await message.answer("Пожалуйста, выбери кнопку.", reply_markup=filter_type_menu)

@dp.message(FilterBook.waiting_for_value)
async def process_filter_value(message: Message, state: FSMContext):
    filter_value = message.text
    user_id = message.from_user.id
    
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    
    if filter_value in ["1", "2", "3", "4", "5"]:
        cursor.execute("SELECT id, title, author, rating, category FROM books WHERE user_id = ? AND status = 'read' AND rating = ?", (user_id, int(filter_value)))
        filter_name = f"Оценка {filter_value}⭐"
    else:
        cursor.execute("SELECT id, title, author, rating, category FROM books WHERE user_id = ? AND status = 'read' AND category = ?", (user_id, filter_value))
        filter_name = f"Папка «{filter_value}»"
        
    books = cursor.fetchall()
    conn.close()
    
    await state.clear()
    
    if not books:
        await message.answer(f"В прочитанном по фильтру {filter_name} ничего не найдено.", reply_markup=main_menu)
    else:
        await message.answer(f"Результаты по фильтру {filter_name}:", reply_markup=main_menu)
        for book_id, title, author, rating, category in books:
            text = f"«{title}»\nАвтор: {author}\nОценка: {rating}⭐\nПапка: {category}"
            buttons = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📖 Читать отзыв", callback_data=f"read_{book_id}")],
                [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_{book_id}")],
                [InlineKeyboardButton(text="📤 Поделиться", callback_data=f"share_{book_id}")],
                [InlineKeyboardButton(text="❌ Удалить", callback_data=f"del_{book_id}")]
            ])
            await message.answer(text, reply_markup=buttons)

# --- РЕДАКТИРОВАНИЕ ---
@dp.callback_query(F.data.startswith("edit_"))
async def start_edit(callback, state: FSMContext):
    book_id = int(callback.data.split("_")[1])
    await state.update_data(edit_book_id=book_id)
    await callback.message.answer("Что хочешь изменить?", reply_markup=edit_menu)
    await callback.answer()

@dp.message(F.text == "Изменить оценку")
async def edit_rating_choice(message: Message, state: FSMContext):
    await state.set_state(EditBook.waiting_for_new_rating)
    await message.answer("Выбери новую оценку:", reply_markup=rating_menu)

@dp.message(EditBook.waiting_for_new_rating)
async def process_new_rating(message: Message, state: FSMContext):
    if message.text not in ["1", "2", "3", "4", "5"]:
        return await message.answer("Выбери кнопками.", reply_markup=rating_menu)
    user_data = await state.get_data()
    book_id = user_data.get('edit_book_id')
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE books SET rating = ? WHERE id = ?", (int(message.text), book_id))
    conn.commit()
    conn.close()
    await state.clear()
    await message.answer("Оценка обновлена!", reply_markup=main_menu)

@dp.message(F.text == "Изменить папку")
async def edit_category_choice(message: Message, state: FSMContext):
    await state.set_state(EditBook.waiting_for_new_category)
    cats = get_user_categories(message.from_user.id)
    cat_menu = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=c)] for c in cats], resize_keyboard=True)
    await message.answer("Выбери новую папку:", reply_markup=cat_menu)

@dp.message(EditBook.waiting_for_new_category)
async def process_new_category(message: Message, state: FSMContext):
    user_data = await state.get_data()
    book_id = user_data.get('edit_book_id')
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE books SET category = ? WHERE id = ?", (message.text, book_id))
    conn.commit()
    conn.close()
    await state.clear()
    await message.answer("Папка обновлена!", reply_markup=main_menu)

@dp.message(F.text == "Отмена")
async def cancel_edit(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено.", reply_markup=main_menu)

# --- ЧТЕНИЕ ОТЗЫВА ---
@dp.callback_query(F.data.startswith("read_"))
async def read_review(callback):
    book_id = int(callback.data.split("_")[1])
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("SELECT title, review FROM books WHERE id = ?", (book_id,))
    book = cursor.fetchone()
    conn.close()
    if book:
        title, review = book
        if review:
            await callback.message.answer(f"📝 Твой отзыв на книгу «{title}»:\n\n{review}")
        else:
            await callback.message.answer(f"Ты не оставил отзыв на книгу «{title}».")
    await callback.answer()

# --- ПОДЕЛИТЬСЯ КНИГОЙ ---
@dp.callback_query(F.data.startswith("share_"))
async def share_book(callback):
    book_id = int(callback.data.split("_")[1])
    share_link = f"https://t.me/mylibrary_agent_bot?start=share_{book_id}"
    text = f"📤 Отправь эту ссылку другу, и он увидит твою рецензию на эту книгу:\n\n{share_link}"
    await callback.message.answer(text)
    await callback.answer()

# --- УДАЛЕНИЕ ---
@dp.callback_query(F.data.startswith("del_"))
async def delete_book(callback):
    book_id = int(callback.data.split("_")[1])
    conn = sqlite3.connect('library.db')
    cursor = conn.cursor()
    cursor.execute("DELETE FROM books WHERE id = ?", (book_id,))
    conn.commit()
    conn.close()
    await callback.message.delete() 
    await callback.answer("Удалено!")

async def main():
    init_db()
    bot = Bot(token=BOT_TOKEN)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())