import os
import asyncio
import discord
import aiohttp
from aiohttp import web

# قراءة المفاتيح من إعدادات السيرفر (Environment Variables)
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

class MyClient(discord.Client):
    async def on_ready(self):
        print(f'Logged on as {self.user}!')

    async def on_message(self, message):
        if message.author == self.user:
            return

        if message.content.startswith("مين عمك"):
            await message.channel.send("باسل")
        if message.content.startswith("مين الملكه"):
            await message.channel.send("مي💅🏻")    

        elif message.content.startswith("one"):
            await message.add_reaction("1\uFE0F\u20E3")

        elif message.content.startswith("عباس "):
            question = message.content[4:].strip()
            if not question:
                await message.channel.send("اكتب سؤالك بعد كلمة عباس.")
                return

            async with message.channel.typing():
                try:
                    base = "https://generativelanguage.googleapis.com"
                    path = "/v1beta/models/gemini-3.5-flash-lite:generateContent?key="
                    url = base + path + GEMINI_API_KEY

                    payload = {
                        "contents": [{"parts": [{"text": question}]}]
                    }

                    async with aiohttp.ClientSession() as session:
                        async with session.post(url, json=payload) as resp:
                            data = await resp.json()
                            
                            if resp.status == 200:
                                candidates = data.get("candidates", [])
                                if candidates and "content" in candidates[0]:
                                    reply = candidates[0]["content"]["parts"][0]["text"]
                                    # تقسيم الإجابة وبعتها كاملة لو أطول من 2000 حرف
                                    for i in range(0, len(reply), 2000):
                                        await message.channel.send(reply[i:i+2000])
                                else:
                                    await message.channel.send("مقدرتش أطلع إجابة للسؤال ده.")
                            else:
                                error_msg = data.get("error", {}).get("message", "حدث خطأ غير معروف")
                                await message.channel.send(f"خطأ: {error_msg}")

                except Exception as e:
                    await message.channel.send("حصلت مشكلة في الاتصال، جرب تسأل تاني.")
                    print(f"Error: {e}")

intents = discord.Intents.default()
intents.message_content = True
client = MyClient(intents=intents)

# سيرفر الويب الوهمي عشان Render ميفصلش البوت
async def handle(request):
    return web.Response(text="Bot is alive!")

async def start_server():
    app = web.Application()
    app.router.add_get('/', handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, '0.0.0.0', port) 
    await site.start()

async def main():
    await start_server()
    await client.start(DISCORD_TOKEN)

asyncio.run(main())
