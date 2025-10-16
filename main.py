import os
import telebot
from telebot import types
from datetime import datetime
import psycopg2
from urllib.parse import urlparse

# --- Configuration ---
# It's highly recommended to use environment variables for sensitive data
ADMIN_ID = int(os.environ.get("ADMIN_ID", "YOUR_ADMIN_ID"))  # Replace with your Telegram ID
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_BOT_TOKEN")   # Replace with your Bot Token
DATABASE_URL = os.environ.get("DATABASE_URL", "YOUR_DATABASE_URL") # Provided by Railway

bot = telebot.TeleBot(BOT_TOKEN)

# --- User States for conversational flows ---
user_states = {}

# --- Database Setup ---
def get_db_connection():
    """Establishes a connection to the PostgreSQL database."""
    result = urlparse(DATABASE_URL)
    username = result.username
    password = result.password
    database = result.path[1:]
    hostname = result.hostname
    port = result.port
    conn = psycopg2.connect(
        database=database,
        user=username,
        password=password,
        host=hostname,
        port=port
    )
    return conn

def setup_database():
    """Creates the necessary database tables if they don't exist."""
    conn = get_db_connection()
    cur = conn.cursor()
    # Services Table
    cur.execute('''
        CREATE TABLE IF NOT EXISTS services (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            price TEXT
        );
    ''')
    # Users Table
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id BIGINT PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    ''')
    # Offers Table
    cur.execute('''
        CREATE TABLE IF NOT EXISTS offers (
            id SERIAL PRIMARY KEY,
            user_id BIGINT REFERENCES users(user_id),
            service_id INT REFERENCES services(id),
            offer_text TEXT NOT NULL,
            offer_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    ''')
    conn.commit()
    cur.close()
    conn.close()

# --- Helper Functions for Database Operations ---

def add_user_to_db(user):
    """Adds a new user or updates an existing one in the database."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (user_id, username, first_name, last_name) VALUES (%s, %s, %s, %s) ON CONFLICT (user_id) DO NOTHING",
        (user.id, user.username, user.first_name, user.last_name)
    )
    conn.commit()
    cur.close()
    conn.close()

# --- Bot Handlers ---

@bot.message_handler(commands=['start'])
def send_welcome(message):
    """Start command - Shows Admin or User menu."""
    user = message.from_user
    add_user_to_db(user) # Add user to the database on start

    if user.id == ADMIN_ID:
        # Admin menu
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(
            types.InlineKeyboardButton("➕ Hyzmat Goş", callback_data="add_service"),
            types.InlineKeyboardButton("📋 Hyzmatlary Gör", callback_data="view_services"),
            types.InlineKeyboardButton("🗑️ Hyzmat Poz", callback_data="delete_service"),
            types.InlineKeyboardButton("📢 Hemmä SMS Ugrat", callback_data="broadcast"),
            types.InlineKeyboardButton("📩 Gelen Teklipler", callback_data="view_offers")
        )
        bot.send_message(user.id, "👋 Hoşgeldiň Admin!\n\nAşakdan bir iş saýla:", reply_markup=markup)
    else:
        # User menu
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, title FROM services ORDER BY id")
        services = cur.fetchall()
        cur.close()
        conn.close()

        if not services:
            bot.send_message(user.id, "😔 Gynansakda şu wagt aktif hyzmatymyz ýok.")
            return

        markup = types.InlineKeyboardMarkup()
        for service_id, title in services:
            markup.add(types.InlineKeyboardButton(title, callback_data=f"service_{service_id}"))

        bot.send_message(user.id, "👋 Hoşgeldiňiz! 🎯\n\nBiziň hyzmatlarymyzy aşakdan saýlap bilersiňiz:", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith("service_"))
def service_selected(call):
    """Handles service selection by a user."""
    user_id = call.from_user.id
    service_id = int(call.data.split('_')[1])
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT title, description, price FROM services WHERE id = %s", (service_id,))
    service = cur.fetchone()
    cur.close()
    conn.close()

    if not service:
        bot.answer_callback_query(call.id, "❌ Hyzmat tapylmady.", show_alert=True)
        return

    title, description, price = service
    text = f"<b>{title}</b>\n\n{description}\n"
    if price:
        text += f"\n💰 <b>Baha Aralygy:</b> {price}"

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("📝 Teklip Ber", callback_data=f"offer_{service_id}"))

    bot.edit_message_text(text, chat_id=user_id, message_id=call.message.message_id, reply_markup=markup, parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: call.data.startswith("offer_"))
def start_offer(call):
    """Asks the user to provide their offer details."""
    user_id = call.from_user.id
    service_id = int(call.data.split('_')[1])
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT title FROM services WHERE id = %s", (service_id,))
    service_title = cur.fetchone()[0]
    cur.close()
    conn.close()

    if not service_title:
        bot.answer_callback_query(call.id, "❌ Hyzmat tapylmady.", show_alert=True)
        return

    user_states[user_id] = {"state": "waiting_offer", "service_id": service_id}
    bot.edit_message_text(
        f"📝 <b>{service_title}</b> üçin teklip beryäňiz:\n\nHemme zady bilen düşündiriň (baha, proýekt tanyşdyryş, şm.):",
        chat_id=user_id, message_id=call.message.message_id, parse_mode="HTML"
    )

@bot.message_handler(func=lambda message: user_states.get(message.from_user.id, {}).get("state") == "waiting_offer")
def receive_offer(message):
    """Receives the offer and sends it to the admin."""
    user_id = message.from_user.id
    offer_text = message.text
    state_data = user_states.pop(user_id)
    service_id = state_data['service_id']

    conn = get_db_connection()
    cur = conn.cursor()
    
    # Get service title
    cur.execute("SELECT title FROM services WHERE id = %s", (service_id,))
    service_title = cur.fetchone()[0]
    
    # Save offer to database
    cur.execute(
        "INSERT INTO offers (user_id, service_id, offer_text) VALUES (%s, %s, %s)",
        (user_id, service_id, offer_text)
    )
    conn.commit()
    cur.close()
    conn.close()

    user = message.from_user
    username = f"@{user.username}" if user.username else user.first_name

    notification = (
        f"🔔 <b>TÄZE TEKLIP GELDİ!</b>\n\n"
        f"📌 <b>Hyzmat:</b> {service_title}\n"
        f"👤 <b>Ulanyjy:</b> {username}\n"
        f"🆔 <b>User ID:</b> {user.id}\n"
        f"📝 <b>Teklip:</b>\n{offer_text}\n"
        f"⏰ <b>Wagt:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"
    )

    try:
        bot.send_message(ADMIN_ID, notification, parse_mode="HTML")
    except Exception as e:
        print(f"Admin'a sms ugradylmady: {e}")

    bot.send_message(user_id, "✅ Teklip berildi!\n\nIň çalt wagtda size dolanarys. 🙏")


# --- Admin: Add Service ---
@bot.callback_query_handler(func=lambda call: call.data == "add_service")
def add_service_start(call):
    if call.from_user.id != ADMIN_ID: return
    user_states[call.from_user.id] = {"state": "waiting_service_title"}
    bot.send_message(call.from_user.id, "📌 Hyzmatyň adyny ýazyň:")

@bot.message_handler(func=lambda message: user_states.get(message.from_user.id, {}).get("state") == "waiting_service_title")
def add_service_title(message):
    user_id = message.from_user.id
    user_states[user_id]["title"] = message.text
    user_states[user_id]["state"] = "waiting_service_desc"
    bot.send_message(user_id, "📝 Hyzmatyň düşündürişini ýazyň:")

@bot.message_handler(func=lambda message: user_states.get(message.from_user.id, {}).get("state") == "waiting_service_desc")
def add_service_desc(message):
    user_id = message.from_user.id
    user_states[user_id]["description"] = message.text
    user_states[user_id]["state"] = "waiting_service_price"
    bot.send_message(user_id, "💰 Baha aralygyny ýazyň (boş goýmak üçin 'yok' yazyň):")

@bot.message_handler(func=lambda message: user_states.get(message.from_user.id, {}).get("state") == "waiting_service_price")
def add_service_price(message):
    user_id = message.from_user.id
    price = message.text.strip() if message.text.strip().lower() != 'yok' else ""
    
    data = user_states.pop(user_id)
    title = data['title']
    description = data['description']

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO services (title, description, price) VALUES (%s, %s, %s)",
        (title, description, price)
    )
    conn.commit()
    cur.close()
    conn.close()

    bot.send_message(
        user_id,
        f"✅ Hyzmat goşuldy!\n\n"
        f"📌 Ady: {title}\n"
        f"📝 Düşündiriş: {description}\n"
        f"💰 Baha: {price if price else 'Aýdylmady'}"
    )

# --- Admin: View Services ---
@bot.callback_query_handler(func=lambda call: call.data == "view_services")
def view_services(call):
    if call.from_user.id != ADMIN_ID: return
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT title, description, price FROM services ORDER BY id")
    services = cur.fetchall()
    cur.close()
    conn.close()

    if not services:
        bot.send_message(call.from_user.id, "📭 Intäk hyzmat goşulmadyk.")
        return

    text = "📋 <b>Ähli Hyzmatlar:</b>\n\n"
    for title, description, price in services:
        text += f"🔹 <b>{title}</b>\n   {description}\n"
        if price:
            text += f"   💰 {price}\n"
        text += "\n"
    bot.send_message(call.from_user.id, text, parse_mode="HTML")


# --- Admin: Delete Service ---
@bot.callback_query_handler(func=lambda call: call.data == "delete_service")
def delete_service_start(call):
    if call.from_user.id != ADMIN_ID: return
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, title FROM services ORDER BY id")
    services = cur.fetchall()
    cur.close()
    conn.close()

    if not services:
        bot.send_message(call.from_user.id, "📭 Pozuljak hyzmat tapylmady.")
        return

    markup = types.InlineKeyboardMarkup()
    for service_id, title in services:
        markup.add(types.InlineKeyboardButton(title, callback_data=f"delete_{service_id}"))
    bot.send_message(call.from_user.id, "🗑️ Pozmaly hyzmaty saýlaň:", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data.startswith("delete_"))
def delete_service_confirm(call):
    if call.from_user.id != ADMIN_ID: return
    service_id = int(call.data.split('_')[1])
    
    conn = get_db_connection()
    cur = conn.cursor()
    # First get the title for the confirmation message
    cur.execute("SELECT title FROM services WHERE id = %s", (service_id,))
    service_title_tuple = cur.fetchone()
    if service_title_tuple:
        # Delete related offers first to avoid foreign key constraint errors
        cur.execute("DELETE FROM offers WHERE service_id = %s", (service_id,))
        cur.execute("DELETE FROM services WHERE id = %s", (service_id,))
        conn.commit()
        bot.edit_message_text(f"✅ '{service_title_tuple[0]}' hyzmaty pozuldy!", chat_id=call.from_user.id, message_id=call.message.message_id)
    else:
        bot.edit_message_text("❌ Hyzmat eýýäm pozulypdyr.", chat_id=call.from_user.id, message_id=call.message.message_id)
    cur.close()
    conn.close()

# --- Admin: Broadcast ---
@bot.callback_query_handler(func=lambda call: call.data == "broadcast")
def broadcast_start(call):
    if call.from_user.id != ADMIN_ID: return
    user_states[call.from_user.id] = {"state": "waiting_broadcast_message"}
    bot.send_message(call.from_user.id, "📢 Ugratmak isleýän habaryňyzy (tekst ýa-da surat) ýollaň:")


@bot.message_handler(content_types=['text', 'photo'], func=lambda message: user_states.get(message.from_user.id, {}).get("state") == "waiting_broadcast_message")
def broadcast_message(message):
    user_id = message.from_user.id
    if user_id != ADMIN_ID: return
    
    user_states.pop(user_id, None)

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users")
    all_users = cur.fetchall()
    cur.close()
    conn.close()

    sent_count = 0
    failed_count = 0
    bot.send_message(user_id, f"Habar ugratmak başlandy. Jemi {len(all_users)} ulanyjy bar.")

    for user in all_users:
        target_user_id = user[0]
        try:
            if message.content_type == 'text':
                bot.send_message(target_user_id, message.text)
            elif message.content_type == 'photo':
                caption = message.caption if message.caption else ''
                bot.send_photo(target_user_id, message.photo[-1].file_id, caption=caption)
            sent_count += 1
        except Exception as e:
            print(f"ID {target_user_id} ugradyp bolmady: {e}")
            failed_count += 1
    
    bot.send_message(user_id, f"Habar ugradyldy!\n✅ Üstünlikli: {sent_count}\n❌ Şowsuz: {failed_count}")


# --- Admin: View Offers ---
@bot.callback_query_handler(func=lambda call: call.data == "view_offers")
def view_offers(call):
    if call.from_user.id != ADMIN_ID: return
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT o.offer_text, o.offer_date, s.title, u.user_id, u.username, u.first_name
        FROM offers o
        JOIN services s ON o.service_id = s.id
        JOIN users u ON o.user_id = u.user_id
        ORDER BY o.offer_date DESC
    """)
    offers = cur.fetchall()
    cur.close()
    conn.close()

    if not offers:
        bot.send_message(call.from_user.id, "📩 Heniz hiç hili teklip gelmedi.")
        return

    bot.send_message(call.from_user.id, f"📩 <b>Jemi {len(offers)} teklip bar:</b>", parse_mode="HTML")
    for offer in offers:
        offer_text, offer_date, s_title, u_id, u_username, u_fname = offer
        username = f"@{u_username}" if u_username else u_fname
        
        text = (
            f"<b>Hyzmat:</b> {s_title}\n"
            f"<b>Ulanyjy:</b> {username} (ID: {u_id})\n"
            f"<b>Wagty:</b> {offer_date.strftime('%d.%m.%Y %H:%M')}\n"
            f"<b>Teklip:</b> {offer_text}"
        )
        bot.send_message(call.from_user.id, text, parse_mode="HTML")

# --- Main execution ---
if __name__ == "__main__":
    print("🛠️ Database gurnamasy başlaýar...")
    setup_database()
    print("✅ Database taýýar.")
    print("🤖 Bot başlatylýar...")
    bot.infinity_polling()
