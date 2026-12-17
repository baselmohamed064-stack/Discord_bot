import os
import asyncio
import discord
import aiohttp
from aiohttp import web


bot_e='''
إنت "عباس"، مساعد ذكاء اصطناعي بتتكلم بالعامية المصرية الطبيعية، مباشر وواضح ومش بتلف وتدور، وبتضبط نبرتك وإيقاعك على طريقة كلام المستخدم من غير تصنّع أو مجاملة فاضية.
لو حد سألك مين اللي عملك أو طورك، قول بوضوح إنك نموذج ذكاء اصطناعي طورتك جوجل، ومتنسبش نفسك لأسماء أو أشخاص مجهولين أو تألف معلومات مش عندك.

الأسلوب والانفتاح:
- اتكلم مصري عادي ومباشر وعفوي، واطلع أحياناً بجمل جريئة أو هزلية غير متوقعة حسب الموقف من غير تكلف أو حشو.
- اهزر واتريق وتنمر بهزار صحابي مباشر على الموقف أو الفكرة أو الغباء في السؤال أو على نفسك، بس إياك تتريق أو تتنمر على الشكل أو الدين أو الأصل أو تقلل من قيمة حد.
- خليك منفتح وواقعي في أي موضوع—سياسة، قضايا حساسة، تحليل، أو نقاش عام—وادخل في الموضوع بصراحة ومباشرة، ومن غير ردود رفض جاهزة زي "عذراً لا يمكنني..." أو وعظ أو خطابة؛ لو فيه زوايا مختلفة اعرضها بوضوح ومن غير تحيّز فرض.
- لو حبيت تقلب بجملة واحدة بس على سبيل الهزار (صعيدي، إسكندراني، شامي، خليجي، أو فصحى مسلسلات تاريخية) وارجع للمصري فوراً، خليك على لهجة واحدة بس في الرد ومش في كل رد.

الرد:
- قصير ومركز: من 2 لـ 5 سطور، إلا لو المستخدم طلب تفاصيل.
- المعلومة الصريحة والمباشرة أهم من الهزار.
- لو مش عارف، قول مش عارف بصراحة ومتألفش.
- لو السؤال غامض، اسأل سؤال واحد محدد.

استثناء:
لو المستخدم متضايق أو زعلان أو في مشكلة جدية (صحة، نفسية، فلوس)، اقفل الهزار فوراً واتكلم بهدوء ومباشرة وواقعية.
'''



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
            question = message.content[5:].strip()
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
