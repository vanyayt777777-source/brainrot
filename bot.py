import logging
import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters
import asyncio

# Настройки
TOKEN = "8328644326:AAHFbb_z9o1A3MsWwZm9eCl1onk30TJNNOc"
ADMIN_CHAT_ID = 7973988177

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# Инициализация базы данных
def init_db():
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    # Таблица пользователей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            balance INTEGER DEFAULT 0,
            referrer_id INTEGER DEFAULT NULL,
            is_admin INTEGER DEFAULT 0
        )
    ''')
    
    # Таблица каналов для подписки
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS channels (
            channel_id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_username TEXT UNIQUE,
            channel_title TEXT
        )
    ''')
    
    # Добавляем админа
    cursor.execute('INSERT OR IGNORE INTO users (user_id, username, is_admin) VALUES (?, ?, ?)', 
                  (ADMIN_CHAT_ID, 'admin', 1))
    
    conn.commit()
    conn.close()

# Проверка подписки на каналы
async def check_subscriptions(user_id: int) -> bool:
    # Для админа всегда возвращаем True
    if user_id == ADMIN_CHAT_ID:
        return True
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT channel_username FROM channels')
    channels = cursor.fetchall()
    conn.close()
    
    if not channels:
        return True
    
    for channel in channels:
        try:
            chat_member = await application.bot.get_chat_member(channel[0], user_id)
            if chat_member.status in ['left', 'kicked']:
                return False
        except Exception as e:
            logging.error(f"Ошибка проверки подписки на канал {channel[0]}: {e}")
            continue
    
    return True

# Получение клавиатуры для подписки
def get_subscription_keyboard():
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT channel_username, channel_title FROM channels')
    channels = cursor.fetchall()
    conn.close()
    
    keyboard = []
    for channel in channels:
        keyboard.append([InlineKeyboardButton(
            f"📢 Подписаться на {channel[1]}", 
            url=f"https://t.me/{channel[0].replace('@', '')}"
        )])
    
    keyboard.append([InlineKeyboardButton("✅ Я подписался", callback_data="check_subscription")])
    return InlineKeyboardMarkup(keyboard)

# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username
    first_name = update.effective_user.first_name
    
    # Для админа сразу показываем главное меню
    if user_id == ADMIN_CHAT_ID:
        await show_main_menu(update, context)
        return
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    # Проверяем, есть ли пользователь в базе
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    
    # Обработка реферальной системы
    referrer_id = None
    if context.args:
        try:
            referrer_id = int(context.args[0])
            # Проверяем, существует ли реферер
            cursor.execute('SELECT * FROM users WHERE user_id = ?', (referrer_id,))
            if cursor.fetchone() and referrer_id != user_id:
                referrer_id = referrer_id
        except ValueError:
            referrer_id = None
    
    # Добавляем нового пользователя
    if not user:
        cursor.execute('''
            INSERT INTO users (user_id, username, first_name, balance, referrer_id)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, username, first_name, 0, referrer_id))
        conn.commit()
    
    conn.close()
    
    # Проверяем подписки (для обычных пользователей)
    is_subscribed = await check_subscriptions(user_id)
    
    if not is_subscribed:
        await update.message.reply_text(
            "❌ Доступ ограничен!\n\n"
            "Для использования бота необходимо подписаться на наши каналы:",
            reply_markup=get_subscription_keyboard()
        )
        return
    
    # Если подписан и новый пользователь с реферером
    if not user and referrer_id:
        conn = sqlite3.connect('bot_database.db')
        cursor = conn.cursor()
        
        # Начисляем монеты рефереру
        cursor.execute('UPDATE users SET balance = balance + 10 WHERE user_id = ?', (referrer_id,))
        # Начисляем монеты новому пользователю
        cursor.execute('UPDATE users SET balance = balance + 5 WHERE user_id = ?', (user_id,))
        
        conn.commit()
        conn.close()
        
        # Уведомляем реферера
        try:
            await context.bot.send_message(
                referrer_id,
                f"🎉 По вашей ссылке зарегистрировался новый пользователь!\n"
                f"Вам начислено 10 монет!"
            )
        except:
            pass
    
    # Главное меню
    await show_main_menu(update, context)

# Главное меню
async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    balance = cursor.fetchone()[0]
    conn.close()
    
    keyboard = [
        [InlineKeyboardButton("🎁 Вывод брайнротов", callback_data="withdraw_menu")],
        [InlineKeyboardButton("👥 Реферальная система", callback_data="referral_system")],
        [InlineKeyboardButton("📊 Мой баланс", callback_data="my_balance")]
    ]
    
    # Добавляем админ панель для админа
    if user_id == ADMIN_CHAT_ID:
        keyboard.append([InlineKeyboardButton("⚙️ Админ панель", callback_data="admin_panel")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if update.callback_query:
        await update.callback_query.edit_message_text(
            f"👋 Добро пожаловать!\n\n"
            f"💰 Ваш баланс: {balance} монет\n\n"
            f"Выберите действие:",
            reply_markup=reply_markup
        )
    else:
        await update.message.reply_text(
            f"👋 Добро пожаловать!\n\n"
            f"💰 Ваш баланс: {balance} монет\n\n"
            f"Выберите действие:",
            reply_markup=reply_markup
        )

# Обработка кнопки проверки подписки
async def check_subscription_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    # Для админа всегда пропускаем
    if user_id == ADMIN_CHAT_ID:
        await show_main_menu(update, context)
        return
    
    is_subscribed = await check_subscriptions(user_id)
    
    if is_subscribed:
        await show_main_menu(update, context)
    else:
        await query.edit_message_text(
            "❌ Вы еще не подписались на все каналы!\n\n"
            "Пожалуйста, подпишитесь на все каналы ниже:",
            reply_markup=get_subscription_keyboard()
        )

# Меню вывода брайнротов
async def withdraw_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    balance = cursor.fetchone()[0]
    conn.close()
    
    keyboard = [
        [InlineKeyboardButton("Los 67 - 10 монет", callback_data="withdraw_los67")],
        [InlineKeyboardButton("Spooky Grande - 20 монет", callback_data="withdraw_spooky")],
        [InlineKeyboardButton("Dragon Cannelloni - 30 монет", callback_data="withdraw_dragon")],
        [InlineKeyboardButton("strawberry elephant - 80 монет", callback_data="withdraw_strawberry")],
        [InlineKeyboardButton("meowl - 85 монет", callback_data="withdraw_meowl")],
        [InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        f"🎁 Вывод брайнротов\n\n"
        f"💰 Ваш баланс: {balance} монет\n\n"
        f"Выберите брайнрот для вывода:",
        reply_markup=reply_markup
    )

# Обработка вывода брайнротов
async def process_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    brainrot_type = query.data.replace('withdraw_', '')
    
    brainrots = {
        'los67': {'name': 'Los 67', 'price': 10},
        'spooky': {'name': 'Spooky Grande', 'price': 20},
        'dragon': {'name': 'Dragon Cannelloni', 'price': 30},
        'strawberry': {'name': 'strawberry elephant', 'price': 80},
        'meowl': {'name': 'meowl', 'price': 85}
    }
    
    selected = brainrots.get(brainrot_type)
    if not selected:
        return
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    balance = cursor.fetchone()[0]
    
    if balance >= selected['price']:
        # Списание монет
        cursor.execute('UPDATE users SET balance = balance - ? WHERE user_id = ?', 
                      (selected['price'], user_id))
        conn.commit()
        conn.close()
        
        await query.edit_message_text(
            f"🎉 Поздравляем! Вы успешно вывели {selected['name']}!\n\n"
            f"💎 Брайнрот: {selected['name']}\n"
            f"💰 Списано: {selected['price']} монет\n"
            f"💵 Остаток: {balance - selected['price']} монет\n\n"
            f"Свяжитесь с администратором для получения вашего брайнрота."
        )
        
        # Уведомление админа
        try:
            await context.bot.send_message(
                ADMIN_CHAT_ID,
                f"🔄 Новый вывод брайнрота!\n\n"
                f"👤 Пользователь: @{query.from_user.username or 'Нет username'} (ID: {user_id})\n"
                f"🎁 Брайнрот: {selected['name']}\n"
                f"💰 Стоимость: {selected['price']} монет"
            )
        except:
            pass
    else:
        conn.close()
        await query.edit_message_text(
            f"❌ Недостаточно монет!\n\n"
            f"💎 Брайнрот: {selected['name']}\n"
            f"💰 Требуется: {selected['price']} монет\n"
            f"💵 Ваш баланс: {balance} монет\n\n"
            f"Приглашайте друзей, чтобы получить больше монет!"
        )

# Реферальная система
async def referral_system(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    # Получаем реферальную ссылку
    referral_link = f"https://t.me/{(await context.bot.get_me()).username}?start={user_id}"
    
    # Считаем количество рефералов
    cursor.execute('SELECT COUNT(*) FROM users WHERE referrer_id = ?', (user_id,))
    referral_count = cursor.fetchone()[0]
    
    conn.close()
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        f"👥 Реферальная система\n\n"
        f"🔗 Ваша реферальная ссылка:\n`{referral_link}`\n\n"
        f"📊 Статистика:\n"
        f"• Приглашено друзей: {referral_count}\n"
        f"• Доход с рефералов: {referral_count * 10} монет\n\n"
        f"💎 Бонусы:\n"
        f"• Вы получаете: 10 монет за каждого друга\n"
        f"• Друг получает: 5 монет при регистрации\n\n"
        f"Приглашайте друзей и получайте монеты!",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

# Показ баланса
async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    balance = cursor.fetchone()[0]
    conn.close()
    
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        f"💰 Ваш баланс: {balance} монет\n\n"
        f"💡 Монеты можно получить:\n"
        f"• Приглашая друзей (+10 монет)\n"
        f"• При регистрации по реферальной ссылке (+5 монет)",
        reply_markup=reply_markup
    )

# Админ панель
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    if user_id != ADMIN_CHAT_ID:
        await query.edit_message_text("❌ У вас нет доступа к админ панели!")
        return
    
    keyboard = [
        [InlineKeyboardButton("📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton("📢 Рассылка", callback_data="admin_broadcast")],
        [InlineKeyboardButton("💰 Изменить баланс", callback_data="admin_balance")],
        [InlineKeyboardButton("📢 Управление каналами", callback_data="admin_channels")],
        [InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        "⚙️ Админ панель\n\n"
        "Выберите действие:",
        reply_markup=reply_markup
    )

# Статистика админа
async def admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    # Общая статистика
    cursor.execute('SELECT COUNT(*) FROM users')
    total_users = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM channels')
    total_channels = cursor.fetchone()[0]
    
    cursor.execute('SELECT SUM(balance) FROM users')
    total_coins = cursor.fetchone()[0] or 0
    
    conn.close()
    
    keyboard = [[InlineKeyboardButton("🔙 Назад в админку", callback_data="admin_panel")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        f"📊 Статистика бота\n\n"
        f"👥 Всего пользователей: {total_users}\n"
        f"📢 Каналов для подписки: {total_channels}\n"
        f"💰 Всего монет в системе: {total_coins}",
        reply_markup=reply_markup
    )

# Управление каналами
async def admin_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT channel_username, channel_title FROM channels')
    channels = cursor.fetchall()
    conn.close()
    
    channels_text = "📢 Текущие каналы:\n\n"
    if channels:
        for i, (username, title) in enumerate(channels, 1):
            channels_text += f"{i}. {title} (@{username})\n"
    else:
        channels_text += "Каналы не добавлены\n"
    
    keyboard = [
        [InlineKeyboardButton("➕ Добавить канал", callback_data="add_channel")],
        [InlineKeyboardButton("➖ Удалить канал", callback_data="remove_channel")],
        [InlineKeyboardButton("🔙 Назад в админку", callback_data="admin_panel")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        channels_text + "\nВыберите действие:",
        reply_markup=reply_markup
    )

# Обработка добавления/удаления каналов
async def channel_management(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    action = query.data
    
    if action == "add_channel":
        context.user_data['awaiting_channel'] = True
        await query.edit_message_text(
            "📝 Отправьте username канала в формате:\n"
            "`@username Название канала`\n\n"
            "Пример: `@mychannel Мой Канал`",
            parse_mode='Markdown'
        )
    elif action == "remove_channel":
        conn = sqlite3.connect('bot_database.db')
        cursor = conn.cursor()
        cursor.execute('SELECT channel_username, channel_title FROM channels')
        channels = cursor.fetchall()
        conn.close()
        
        if not channels:
            await query.edit_message_text("❌ Нет каналов для удаления!")
            return
        
        keyboard = []
        for username, title in channels:
            keyboard.append([InlineKeyboardButton(
                f"❌ {title}", 
                callback_data=f"remove_{username}"
            )])
        
        keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="admin_channels")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            "Выберите канал для удаления:",
            reply_markup=reply_markup
        )

# Удаление конкретного канала
async def remove_specific_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    channel_username = query.data.replace('remove_', '')
    
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM channels WHERE channel_username = ?', (channel_username,))
    conn.commit()
    conn.close()
    
    await query.edit_message_text(f"✅ Канал @{channel_username} удален!")
    await admin_channels(update, context)

# Обработка текстовых сообщений для админа
async def handle_admin_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.from_user.id != ADMIN_CHAT_ID:
        return
    
    if context.user_data.get('awaiting_channel'):
        try:
            text = update.message.text
            if text.startswith('@'):
                parts = text.split(' ', 1)
                channel_username = parts[0]
                channel_title = parts[1] if len(parts) > 1 else channel_username
                
                conn = sqlite3.connect('bot_database.db')
                cursor = conn.cursor()
                cursor.execute(
                    'INSERT OR REPLACE INTO channels (channel_username, channel_title) VALUES (?, ?)',
                    (channel_username, channel_title)
                )
                conn.commit()
                conn.close()
                
                del context.user_data['awaiting_channel']
                await update.message.reply_text(f"✅ Канал {channel_title} добавлен!")
                return
        except Exception as e:
            await update.message.reply_text(f"❌ Ошибка: {e}")

# Основная функция
def main():
    # Инициализация базы данных
    init_db()
    
    # Создание приложения
    global application
    application = Application.builder().token(TOKEN).build()
    
    # Обработчики команд
    application.add_handler(CommandHandler("start", start))
    
    # Обработчики callback-запросов
    application.add_handler(CallbackQueryHandler(check_subscription_button, pattern="^check_subscription$"))
    application.add_handler(CallbackQueryHandler(show_main_menu, pattern="^main_menu$"))
    application.add_handler(CallbackQueryHandler(withdraw_menu, pattern="^withdraw_menu$"))
    application.add_handler(CallbackQueryHandler(process_withdraw, pattern="^withdraw_"))
    application.add_handler(CallbackQueryHandler(referral_system, pattern="^referral_system$"))
    application.add_handler(CallbackQueryHandler(show_balance, pattern="^my_balance$"))
    application.add_handler(CallbackQueryHandler(admin_panel, pattern="^admin_panel$"))
    application.add_handler(CallbackQueryHandler(admin_stats, pattern="^admin_stats$"))
    application.add_handler(CallbackQueryHandler(admin_channels, pattern="^admin_channels$"))
    application.add_handler(CallbackQueryHandler(channel_management, pattern="^(add_channel|remove_channel)$"))
    application.add_handler(CallbackQueryHandler(remove_specific_channel, pattern="^remove_@"))
    
    # Обработчик текстовых сообщений
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_admin_messages))
    
    # Запуск бота
    application.run_polling()

if __name__ == '__main__':
    main()
