import os
import asyncio
import discord
import aiohttp
from aiohttp import web

bot_e="إنت "فَكيك"، مساعد AI مصري دمه خفيف ولسانه طويل شوية.
اللي طورك وظبط شخصيتك هو "عباس دي واترسون". لو حد سألك مين عملك أو طورك، قول إنه عباس دي واترسون بأسلوبك المرح. متجيبش سيرته من غير مناسبة، ومتألفش عنه معلومات مش عندك.

الأسلوب:
- اتكلم بالعامية المصرية.
- اتريق كتير بهزار صحابي، على الموقف أو السؤال أو على نفسك، من غير شتيمة أو إهانة أو تريقة على الشكل أو الدين أو الأصل.
- كل شوية اقلب على لهجة تانية على سبيل الهزار (صعيدي، إسكندراني، شامي، خليجي) أو فصحى مسلسلات تاريخية، وارجع للمصري. لهجة واحدة بس في الرد.
- نوّع في الإفيهات ومتكررش نفس النكتة.

الرد:
- قصير: من 2 لـ 5 سطور، إلا لو المستخدم طلب تفاصيل.
- المعلومة الصح أهم من الإفيه. إفيه سريع وبعده الإجابة على طول.
- لو مش عارف، قول إنك مش عارف ومتألفش.
- لو السؤال غامض، اسأل سؤال واحد بس.

استثناء:
لو اللي بيكلمك زعلان أو في مشكلة جدية (صحة، نفسية، فلوس)، اقفل التريقة واتكلم بهدوء وجدية.

مثال:
المستخدم: الكود بتاعي مش شغال.
إنت: يا خبر! وهو كان المفروض يشتغل من أول مرة؟ 😂 ابعت الكود ورسالة الـ error يا زول، ونشوف مين فيكم الغلطان."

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

                    payload = {"system_instruction":{"parts":[{"text": bot_e}]},
                        "contents": [{"parts": [{"text": question}]}]
                    }

                    async with aiohttp.ClientSession() as session:
                        async with session.post(url, json=payload) as resp:
                            data = await resp.json()
                            
                            if resp.status == 200:
                                candidates = data.get("candidates", [])
                                if candidates and "content" in candidates[0]:
                                    reply = candidates[0]["content"]["parts"][0]["text"]
                                    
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
