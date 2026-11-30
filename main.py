import os
import re
import time
import threading
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from playwright.sync_api import sync_playwright

try:
    from playwright_stealth import stealth_sync
    HAS_STEALTH = True
except ImportError:
    HAS_STEALTH = False

BOT_TOKEN = os.environ.get("BOT_TOKEN", "9165532918:AAFrYkLVvKVU1EYz_6oq8OL45F_7ZjCVZug")
bot = telebot.TeleBot(BOT_TOKEN)

user_states = {}
active_tasks = {}
captcha_replies = {}
SESSIONS_ROOT = "./google_sessions"
os.makedirs(SESSIONS_ROOT, exist_ok=True)


def start_kb():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("🔐 تسجيل الدخول إلى Google Play", callback_data="login_google"))
    return kb


def cancel_kb(chat_id):
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("⬅️ إلغاء", callback_data=f"cancel_{chat_id}"))
    return kb


def extract_prompt_number(page):
    """استخراج رقم تأكيد جوجل الكبير الظاهر في منتصف الشاشة بدقة"""
    try:
        samp = page.locator("samp")
        if samp.count() > 0:
            num = samp.first.inner_text().strip()
            if num.isdigit():
                return num

        return page.evaluate("""() => {
            const els = document.querySelectorAll('div, span, samp, h1, h2');
            for (let el of els) {
                let txt = (el.innerText || '').trim();
                if (/^\d{1,2}$/.test(txt)) {
                    let size = parseFloat(window.getComputedStyle(el).fontSize);
                    if (size >= 30) return txt;
                }
            }
            return null;
        }""")
    except Exception:
        return None


def progress_bar(percent: int) -> str:
    filled = int(percent / 10)
    empty = 10 - filled
    return f"📊 {'⬜' * filled}{'⬛' * empty} {percent}%"


def login_google_play_task(chat_id: int, email: str, password: str):
    active_tasks[chat_id] = True
    captcha_replies.pop(chat_id, None)
    safe_dir = os.path.join(SESSIONS_ROOT, re.sub(r"[^a-zA-Z0-9]", "_", email))

    def update_status(percent: int, stage_text: str):
        text = (
            f"🔐 <b>تسجيل الدخول • Google Play</b>\n"
            f"{progress_bar(percent)}\n\n"
            f"<blockquote>📧 الحساب: <code>{email}</code>\n"
            f"⏱️ المرحلة الحالية: {stage_text}</blockquote>"
        )
        try:
            bot.edit_message_text(
                text,
                chat_id,
                msg_id,
                parse_mode="HTML",
                reply_markup=cancel_kb(chat_id),
            )
        except Exception:
            pass

    init_text = (
        f"🔐 <b>تسجيل الدخول • Google Play</b>\n"
        f"{progress_bar(15)}\n\n"
        f"<blockquote>📧 الحساب: <code>{email}</code>\n"
        f"⏱️ المرحلة الحالية: 🚀 جاري تشغيل المتصفح المخفي...</blockquote>"
    )
    sent = bot.send_message(chat_id, init_text, parse_mode="HTML", reply_markup=cancel_kb(chat_id))
    msg_id = sent.message_id

    context = None
    try:
        with sync_playwright() as p:
            launch_kwargs = dict(
                user_data_dir=safe_dir,
                headless=True,
                locale="ar-EG",
                timezone_id="Africa/Cairo",
                viewport={"width": 1366, "height": 768},
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                ],
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            )

            try:
                context = p.chromium.launch_persistent_context(channel="chrome", **launch_kwargs)
            except Exception:
                context = p.chromium.launch_persistent_context(**launch_kwargs)

            context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                window.chrome = { runtime: {} };
            """)
            page = context.pages[0] if context.pages else context.new_page()
            if HAS_STEALTH:
                stealth_sync(page)

            if not active_tasks.get(chat_id):
                return

            update_status(30, "🌐 جاري فتح صفحة تسجيل دخول جوجل...")
            page.goto(
                "https://accounts.google.com/v3/signin/identifier?hl=ar&flowName=GlifWebSignIn&flowEntry=ServiceLogin",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            page.wait_for_timeout(3000)

            # 1. إدخال البريد الإلكتروني
            update_status(45, "📧 جاري كتابة البريد الإلكتروني...")
            email_box = page.locator('input[type="email"]')
            email_box.wait_for(state="visible", timeout=20000)
            email_box.click()
            email_box.type(email, delay=70)
            page.wait_for_timeout(600)
            page.keyboard.press("Enter")
            page.wait_for_timeout(4500)

            # 2. فحص الكابتشا النصية
            captcha_input = page.locator('input[name="ca"], input[aria-label*="النص"], input[aria-label*="text"]')
            if captcha_input.count() > 0 and captcha_input.first.is_visible():
                update_status(55, "🧩 جوجل طلب كابتشا! في انتظار حلك...")
                cap_shot = f"cap_{chat_id}.png"
                page.screenshot(path=cap_shot)
                user_states[chat_id] = {"step": "captcha"}
                with open(cap_shot, "rb") as f:
                    bot.send_photo(
                        chat_id,
                        f,
                        caption="🧩 <b>اكتب الحروف الظاهرة في الصورة دلوقتي عشان البوت يكمل:</b>",
                        parse_mode="HTML",
                    )
                os.remove(cap_shot)

                for _ in range(90):
                    if not active_tasks.get(chat_id):
                        return
                    if chat_id in captcha_replies:
                        sol = captcha_replies.pop(chat_id)
                        captcha_input.first.fill(sol)
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(4000)
                        break
                    time.sleep(1)

            # التأكد من الوصول لخانة كلمة المرور
            pass_box = page.locator('input[type="password"]')
            if pass_box.count() == 0:
                shot = f"err_step1_{chat_id}.png"
                page.screenshot(path=shot)
                with open(shot, "rb") as f:
                    bot.send_photo(
                        chat_id,
                        f,
                        caption="❌ جوجل لم ينتقل لخانة كلمة المرور (راجع الصورة لمعرفة السبب).",
                        reply_markup=start_kb(),
                    )
                os.remove(shot)
                return

            # 3. إدخال كلمة المرور
            update_status(70, "🔑 جاري كتابة كلمة المرور والدخول...")
            pass_box.wait_for(state="visible", timeout=20000)
            pass_box.click()
            pass_box.type(password, delay=70)
            page.wait_for_timeout(600)
            page.keyboard.press("Enter")
            page.wait_for_timeout(5500)

            # 4. فحص شاشة التحقق برقم على الموبايل (Google Prompt)
            if "myaccount.google.com" not in page.url and "play.google.com" not in page.url:
                code = extract_prompt_number(page)
                update_status(85, f"📱 في انتظار اختيار الرقم ({code or 'الظاهر بالصورة'}) على موبايلك...")

                shot = f"code_{chat_id}.png"
                page.screenshot(path=shot)

                if code:
                    caption = (
                        f"🔢 <b>الكود المطلوب اختياره هو: <code>{code}</code></b>\n\n"
                        f"📱 افتح إشعار Google على موبايلك الآن واختار رقم <b>{code}</b> عشان يقدر يدخل!\n"
                        f"⏳ البوت مستنيك لمدة دقيقتين..."
                    )
                else:
                    caption = (
                        "📱 <b>مطلوب تأكيد الدخول من موبايلك!</b>\n"
                        "افتح إشعار Google على موبايلك واختار الرقم الظاهر في الصورة.\n"
                        "⏳ البوت مستنيك لمدة دقيقتين..."
                    )

                with open(shot, "rb") as f:
                    bot.send_photo(chat_id, f, caption=caption, parse_mode="HTML")
                os.remove(shot)

                page.wait_for_url(re.compile(r".*(myaccount\.google\.com|play\.google\.com).*"), timeout=120000)

            # 5. التوجه مباشرة إلى متجر Google Play وتأكيد الجلسة
            update_status(95, "🛍️ جاري فتح متجر Google Play بالحساب...")
            page.goto("https://play.google.com/store/games", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)

            update_status(100, "🎉 تم تسجيل الدخول بنجاح إلى Google Play!")
            final_shot = f"success_{chat_id}.png"
            page.screenshot(path=final_shot)
            with open(final_shot, "rb") as f:
                bot.send_photo(
                    chat_id,
                    f,
                    caption=f"🎉 <b>تم تسجيل الدخول بنجاح إلى Google Play!</b>\n📧 الحساب: <code>{email}</code>\n💾 تم حفظ الجلسة.",
                    parse_mode="HTML",
                    reply_markup=start_kb(),
                )
            os.remove(final_shot)

    except Exception as e:
        bot.send_message(
            chat_id,
            f"❌ توقفت العملية:\n<code>{str(e)[:300]}</code>",
            parse_mode="HTML",
            reply_markup=start_kb(),
        )
    finally:
        active_tasks.pop(chat_id, None)
        user_states.pop(chat_id, None)
        if context:
            try:
                context.close()
            except Exception:
                pass


@bot.message_handler(commands=["start"])
def cmd_start(message):
    chat_id = message.chat.id
    user_states[chat_id] = {"step": "email"}
    bot.send_message(
        chat_id,
        "📧 <b>أرسل البريد الإلكتروني لحساب Google الآن:</b>\n"
        "(أو أرسل الإيميل وكلمة المرور معاً بالشكل:\n"
        "<code>email---password</code> أو <code>email:password</code> للتسجيل الفوري)",
        parse_mode="HTML",
        reply_markup=cancel_kb(chat_id),
    )


@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    chat_id = call.message.chat.id
    data = call.data

    if data == "login_google":
        user_states[chat_id] = {"step": "email"}
        bot.edit_message_text(
            "📧 <b>أرسل البريد الإلكتروني لحساب Google الآن:</b>\n"
            "(أو أرسل الإيميل وكلمة المرور معاً بالشكل:\n"
            "<code>email---password</code> أو <code>email:password</code>)",
            chat_id,
            call.message.message_id,
            parse_mode="HTML",
            reply_markup=cancel_kb(chat_id),
        )

    elif data.startswith("cancel_"):
        active_tasks[chat_id] = False
        user_states.pop(chat_id, None)
        bot.edit_message_text(
            "❌ تم إلغاء العملية.",
            chat_id,
            call.message.message_id,
            reply_markup=start_kb(),
        )


@bot.message_handler(func=lambda m: True)
def handle_text(message):
    chat_id = message.chat.id
    txt = message.text.strip()

    state = user_states.get(chat_id, {"step": "email"})

    if state.get("step") == "captcha":
        captcha_replies[chat_id] = txt
        user_states.pop(chat_id, None)
        bot.reply_to(message, "✅ تم استلام الكابتشا، جاري الإكمال...")
        return

    try:
        bot.delete_message(chat_id, message.message_id)
    except Exception:
        pass

    if "---" in txt or ":" in txt:
        sep = "---" if "---" in txt else ":"
        email, password = [x.strip() for x in txt.split(sep, 1)]
        user_states.pop(chat_id, None)
        threading.Thread(target=login_google_play_task, args=(chat_id, email, password), daemon=True).start()
        return

    if state.get("step") == "email" and "@" in txt:
        user_states[chat_id] = {"step": "password", "email": txt}
        bot.send_message(
            chat_id,
            f"<blockquote>📧 الحساب: <code>{txt}</code>\n\n"
            "🔒 أرسل كلمة المرور لحساب Google الآن:\n"
            "(سيتم حذف رسالتك تلقائياً فور قراءتها)</blockquote>",
            parse_mode="HTML",
            reply_markup=cancel_kb(chat_id),
        )
        return

    if state.get("step") == "password":
        email = state["email"]
        user_states.pop(chat_id, None)
        threading.Thread(target=login_google_play_task, args=(chat_id, email, txt), daemon=True).start()
        return

    bot.send_message(chat_id, "⚠️ أرسل الإيميل بشكل صحيح أو اضغط /start للبدء.", reply_markup=start_kb())


if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
