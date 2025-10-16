import json
import os
import telebot
from telebot import types
from datetime import datetime

# --- Konfigürasyon ---
SERVICES_FILE = "services.json"
USERS_FILE = "users.json"
OFFERS_FILE = "offers.json"

# Bu değişkenleri kendi bilgilerinizle doldurun veya ortam değişkeni olarak ayarlayın
ADMIN_ID = int(os.environ.get("ADMIN_ID", "YOUR_ADMIN_ID"))  # Buraya kendi Telegram ID'nizi yazın
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_BOT_TOKEN")  # Bot token'ınızı yazın

bot = telebot.TeleBot(BOT_TOKEN)

# User states (kullanıcı durumları)
user_states = {}

# --- JSON Dosya Yardımcı Fonksiyonları ---

def load_data(file_path, default_type={}):
    """Belirtilen JSON dosyasından veriyi yükler."""
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            return default_type
    return default_type

def save_data(data, file_path):
    """Veriyi belirtilen JSON dosyasına kaydeder."""
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# --- Bot Başlangıç ve Menüler ---

@bot.message_handler(commands=['start'])
def send_welcome(message):
    """Start komutu - Admin veya Kullanıcı menüsünü gösterir."""
    user = message.from_user

    # Kullanıcıyı listeye ekle (broadcast için)
    users = set(load_data(USERS_FILE, default_type=[]))
    users.add(user.id)
    save_data(list(users), USERS_FILE)

    if user.id == ADMIN_ID:
        # Admin menüsü
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(
            types.InlineKeyboardButton("➕ Hyzmat Goş", callback_data="add_service"),
            types.InlineKeyboardButton("📋 Hyzmatlary Gör", callback_data="view_services"),
            types.InlineKeyboardButton("🗑️ Hyzmat Poz", callback_data="delete_service"),
            types.InlineKeyboardButton("📢 Hemmä SMS Ugrat", callback_data="broadcast"),
            types.InlineKeyboardButton("📩 Gelen Teklipler", callback_data="view_offers")
        )
        bot.send_message(
            user.id,
            "👋 Hoşgeldiň Admin!\n\nAşakdan bir iş saýla:",
            reply_markup=markup
        )
    else:
        # Kullanıcı menüsü
        services = load_data(SERVICES_FILE)
        if not services:
            bot.send_message(user.id, "😔 Gynansakda şu wagt aktif hyzmatymyz ýok.")
            return

        markup = types.InlineKeyboardMarkup()
        for service_key in services:
            markup.add(types.InlineKeyboardButton(
                services[service_key]["title"],
                callback_data=f"service_{service_key}"
            ))
        bot.send_message(
            user.id,
            "👋 Hoşgeldiňiz! 🎯\n\nBiziň hyzmatlarymyzy aşakdan saýlap bilersiňiz:",
            reply_markup=markup
        )

# --- Kullanıcı İşlemleri ---

@bot.callback_query_handler(func=lambda call: call.data.startswith("service_"))
def service_selected(call):
    """Müşteri bir hizmet seçtiğinde çalışır."""
    user_id = call.from_user.id
    service_key = call.data.replace("service_", "")
    services = load_data(SERVICES_FILE)

    if service_key not in services:
        bot.answer_callback_query(call.id, "❌ Hyzmat tapylmady.", show_alert=True)
        return

    service = services[service_key]
    text = f"<b>{service['title']}</b>\n\n{service['description']}\n"
    if service.get("price"):
        text += f"\n💰 <b>Baha Aralygy:</b> {service['price']}"

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("📝 Teklip Ber", callback_data=f"offer_{service_key}"))
    bot.edit_message_text(
        text,
        chat_id=user_id,
        message_id=call.message.message_id,
        reply_markup=markup,
        parse_mode="HTML"
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith("offer_"))
def start_offer(call):
    """Kullanıcıdan teklif vermesini ister."""
    user_id = call.from_user.id
    service_key = call.data.replace("offer_", "")
    user_states[user_id] = {"service_key": service_key, "state": "waiting_offer"}

    services = load_data(SERVICES_FILE)
    service = services.get(service_key, {})
    bot.edit_message_text(
        f"📝 <b>{service.get('title', 'Bilinmeyen Hyzmat')}</b> üçin teklip beryäňiz:\n\n"
        "Hemme zady bilen düşündiriň (baha, proýekt tanyşdyryş, şm.):",
        chat_id=user_id,
        message_id=call.message.message_id,
        parse_mode="HTML"
    )

@bot.message_handler(func=lambda message: user_states.get(message.from_user.id, {}).get("state") == "waiting_offer")
def receive_offer(message):
    """Teklifi alır, kaydeder ve admine gönderir."""
    user_id = message.from_user.id
    offer_text = message.text
    state_data = user_states.pop(user_id)
    service_key = state_data["service_key"]

    services = load_data(SERVICES_FILE)
    service = services.get(service_key, {})
    user = message.from_user

    # Teklifi kaydet
    offers = load_data(OFFERS_FILE, default_type=[])
    new_offer = {
        "service_key": service_key,
        "service_title": service.get("title", "Bilinmeyen"),
        "user_id": user.id,
        "username": user.username or user.first_name,
        "offer_text": offer_text,
        "timestamp": datetime.now().strftime('%d.%m.%Y %H:%M:%S')
    }
    offers.append(new_offer)
    save_data(offers, OFFERS_FILE)

    # Admine bildirim gönder
    notification = (
        f"🔔 <b>TÄZE TEKLIP GELDİ!</b>\n\n"
        f"📌 <b>Hyzmat:</b> {service.get('title', 'Bilinmeyen')}\n"
        f"👤 <b>Ulanyjy:</b> @{user.username if user.username else user.first_name}\n"
        f"🆔 <b>User ID:</b> {user.id}\n"
        f"📝 <b>Teklip:</b>\n{offer_text}\n"
        f"⏰ <b>Wagt:</b> {new_offer['timestamp']}"
    )
    bot.send_message(ADMIN_ID, notification, parse_mode="HTML")

    # Müşteriye onay mesajı
    bot.send_message(user_id, "✅ Teklip berildi!\n\nIň çalt wagtda size dolanarys. 🙏")

# --- Admin Paneli Fonksiyonları ---

# Hyzmat Goş (Hizmet Ekleme)
@bot.callback_query_handler(func=lambda call: call.data == "add_service")
def add_service_start(call):
    if call.from_user.id != ADMIN_ID: return
    user_states[call.from_user.id] = {"state": "waiting_service_title"}
    bot.send_message(call.from_user.id, "📌 Hyzmatyň adyny ýazyň:")

@bot.message_handler(func=lambda msg: user_states.get(msg.from_user.id, {}).get("state") == "waiting_service_title")
def add_service_title(message):
    user_id = message.from_user.id
    user_states[user_id]["title"] = message.text
    user_states[user_id]["state"] = "waiting_service_desc"
    bot.send_message(user_id, "📝 Hyzmatyň düşündürişini ýazyň:")

@bot.message_handler(func=lambda msg: user_states.get(msg.from_user.id, {}).get("state") == "waiting_service_desc")
def add_service_desc(message):
    user_id = message.from_user.id
    user_states[user_id]["description"] = message.text
    user_states[user_id]["state"] = "waiting_service_price"
    bot.send_message(user_id, "💰 Baha aralygyny ýazyň (boş goýmak üçin 'yok' yazyň):")

@bot.message_handler(func=lambda msg: user_states.get(msg.from_user.id, {}).get("state") == "waiting_service_price")
def add_service_price(message):
    user_id = message.from_user.id
    price = message.text.strip() if message.text.strip().lower() != 'yok' else ""
    
    state_data = user_states.pop(user_id)
    services = load_data(SERVICES_FILE)
    service_id = str(int(max(services.keys(), default="0")) + 1)

    services[service_id] = {
        "title": state_data["title"],
        "description": state_data["description"],
        "price": price,
    }
    save_data(services, SERVICES_FILE)
    bot.send_message(user_id, f"✅ Hyzmat goşuldy: {state_data['title']}")

# Hyzmatlary Gör (Hizmetleri Görüntüleme)
@bot.callback_query_handler(func=lambda call: call.data == "view_services")
def view_services(call):
    if call.from_user.id != ADMIN_ID: return
    services = load_data(SERVICES_FILE)
    if not services:
        bot.send_message(call.from_user.id, "📭 Intäk hyzmat goşulmadyk.")
        return
    text = "📋 <b>Ähli Hyzmatlar:</b>\n\n"
    for key, service in services.items():
        text += f"🔹 <b>{service['title']}</b> (ID: {key})\n"
        text += f"   {service['description']}\n"
        if service.get("price"):
            text += f"   💰 {service['price']}\n"
        text += "\n"
    bot.send_message(call.from_user.id, text, parse_mode="HTML")

# Hyzmat Poz (Hizmet Silme)
@bot.callback_query_handler(func=lambda call: call.data == "delete_service")
def delete_service_start(call):
    if call.from_user.id != ADMIN_ID: return
    services = load_data(SERVICES_FILE)
    if not services:
        bot.send_message(call.from_user.id, "📭 Pozuljak hyzmat tapylmady.")
        return
    markup = types.InlineKeyboardMarkup()
    for key, service in services.items():
        markup.add(types.InlineKeyboardButton(service["title"], callback_data=f"delete_{key}"))
    bot.send_message(call.from_user.id, "🗑️ Pozmaly hyzmaty saýlaň:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith("delete_"))
def delete_service_confirm(call):
    if call.from_user.id != ADMIN_ID: return
    service_key = call.data.replace("delete_", "")
    services = load_data(SERVICES_FILE)
    if service_key in services:
        deleted_title = services.pop(service_key)["title"]
        save_data(services, SERVICES_FILE)
        bot.edit_message_text(f"✅ '{deleted_title}' hyzmaty pozuldy!", chat_id=call.from_user.id, message_id=call.message.message_id)
    else:
        bot.edit_message_text("❌ Hyzmat tapylmady.", chat_id=call.from_user.id, message_id=call.message.message_id)

# --- Yeni Özellikler (Admin) ---

# Gelen Teklipler (Gelen Teklifleri Görüntüleme)
@bot.callback_query_handler(func=lambda call: call.data == "view_offers")
def view_offers(call):
    if call.from_user.id != ADMIN_ID: return
    offers = load_data(OFFERS_FILE, default_type=[])
    if not offers:
        bot.send_message(call.from_user.id, "📩 Heniz hiç hili teklip gelmedi.")
        return

    bot.send_message(call.from_user.id, f"📩 <b>Jemi {len(offers)} teklip bar:</b>", parse_mode="HTML")
    # Teklifleri tersine çevirerek en yeniden eskiye sırala
    for offer in reversed(offers):
        text = (
            f"<b>Hyzmat:</b> {offer['service_title']}\n"
            f"<b>Ulanyjy:</b> @{offer['username']} (ID: {offer['user_id']})\n"
            f"<b>Wagty:</b> {offer['timestamp']}\n"
            f"<b>Teklip:</b> {offer['offer_text']}"
        )
        bot.send_message(call.from_user.id, text, parse_mode="HTML")

# Hemmä SMS Ugrat (Broadcast)
@bot.callback_query_handler(func=lambda call: call.data == "broadcast")
def broadcast_start(call):
    if call.from_user.id != ADMIN_ID: return
    user_states[call.from_user.id] = {"state": "waiting_broadcast_message"}
    bot.send_message(call.from_user.id, "📢 Ugratmak isleýän habaryňyzy (tekst ýa-da surat) ýollaň:")

@bot.message_handler(content_types=['text', 'photo'], func=lambda msg: user_states.get(msg.from_user.id, {}).get("state") == "waiting_broadcast_message")
def broadcast_message(message):
    user_id = message.from_user.id
    if user_id != ADMIN_ID: return
    user_states.pop(user_id, None)

    all_users = load_data(USERS_FILE, default_type=[])
    sent_count, failed_count = 0, 0
    bot.send_message(user_id, f"Habar ugratmak başlandy. Jemi {len(all_users)} ulanyjy bar.")

    for target_id in all_users:
        try:
            if message.content_type == 'text':
                bot.send_message(target_id, message.text)
            elif message.content_type == 'photo':
                bot.send_photo(target_id, message.photo[-1].file_id, caption=message.caption or '')
            sent_count += 1
        except Exception as e:
            print(f"ID {target_id} ugradyp bolmady: {e}")
            failed_count += 1
    
    bot.send_message(user_id, f"Habar ugradyldy!\n✅ Üstünlikli: {sent_count}\n❌ Şowsuz: {failed_count}")

# --- Bot'u Başlatma ---
if __name__ == "__main__":
    print("🤖 Bot başlatylýar...")
    bot.infinity_polling()
