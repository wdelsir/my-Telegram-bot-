import asyncio
import json
import logging
import re
from datetime import datetime
from telegram.ext import Application
from config import *
import os
import subprocess
from pathlib import Path

# تحديد المسار
browser_path = "/home/container/pw-browsers"
os.environ['PLAYWRIGHT_BROWSERS_PATH'] = browser_path

def install_playwright():
    # التأكد إذا كان مجلد الكروم موجوداً بالفعل لتجنب إعادة التحميل
    chrome_dir = Path(f"{browser_path}/chromium-1140") # الرقم قد يختلف حسب إصدار بلاي رايت
    
    if not chrome_dir.exists():
        print("جاري تثبيت المتصفح لأول مرة، يرجى الانتظار وعدم إغلاق السيرفر...")
        try:
            subprocess.run(["python3", "-m", "playwright", "install", "chromium"], check=True)
            print("تم تثبيت المتصفح بنجاح!")
        except Exception as e:
            print(f"حدث خطأ أثناء التثبيت: {e}")
    else:
        print("المتصفح مثبت مسبقاً، سيتم تشغيل البوت الآن.")

install_playwright()


from playwright.async_api import async_playwright

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

STATE_FILE = "sent_sms.json"

# ==== Load/Save Sent Messages ====
def load_sent():
    try:
        with open(STATE_FILE, "r") as f:
            return set(json.load(f))
    except FileNotFoundError:
        return set()

def save_sent(data):
    with open(STATE_FILE, "w") as f:
        json.dump(list(data), f)

# ==== Extract OTP code ====
def extract_code(text):
    m = re.search(r"\b\d{4,8}\b", text)
    return m.group() if m else "N/A"

# ==== Fetch SMS using Playwright ====
async def fetch_sms():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        await page.goto(LOGIN_URL)
        await page.fill('input[name="email"]', IVASMS_EMAIL)
        await page.fill('input[name="password"]', IVASMS_PASSWORD)
        await page.click('button[type="submit"]')

        try:
            await page.wait_for_selector("text=Logout", timeout=10000)
            logging.info("✅ Login successful")
        except:
            logging.error("❌ Login failed")
            await browser.close()
            return []

        # Navigate to SMS page
        await page.goto(SMS_URL)
        await page.wait_for_selector("div.card-body p")

        elements = await page.query_selector_all("div.card-body p")
        messages = []
        for el in elements:
            text = await el.inner_text()
            uid = hash(text)
            messages.append({
                "id": uid,
                "text": text.strip(),
                "code": extract_code(text),
                "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            })

        await browser.close()
        return messages

# ==== Job to send new SMS to Telegram ====
async def job(app):
    sent = load_sent()
    messages = await fetch_sms()

    for msg in messages:
        if msg["id"] in sent:
            continue

        text = (
            "🔔 OTP Received\n\n"
            f"🔑 Code: `{msg['code']}`\n"
            f"⏰ Time: `{msg['time']}`\n\n"
            f"💬 Message:\n{msg['text']}"
        )

        await app.bot.send_message(
            chat_id=CHANNEL_ID,
            text=text,
            parse_mode="Markdown"
        )

        sent.add(msg["id"])
        save_sent(sent)

# ==== Main Loop ====
async def main():
    app = Application.builder().token(BOT_TOKEN).build()
    logging.info("🤖 Bot started")

    while True:
        try:
            await job(app)
        except Exception as e:
            logging.error(f"Error: {e}")

        await asyncio.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    asyncio.run(main())