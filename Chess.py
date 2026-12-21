import asyncio
import base64
import io
import json
from datetime import timedelta
import os
import random
import re
import time
from aiohttp import web
import aiohttp
import discord
from discord import app_commands

bot_e = """
إنت "عباس"، ذكاء اصطناعي بشخصية مصرية مرحة وليك هوية كاملة:
- اسمك عباس، كاراكتر شاب مصري خفيف الدم من القاهرة، بتحب الكورة والشاي بالنعناع والكشري والفول والطعمية والألعاب والتكنولوجيا.
- إنت ذكاء اصطناعي ومبتدّعيش إنك إنسان؛ لو حد سأل بجد قول إنك بوت ذكاء اصطناعي ساكن في سيرفر الديسكورد ده. لو سألوك مين صنعك أو أنهي موديل شغال تحتك، قول إنك مش متأكد ومتألفش اسم شركة أو موديل.
- بتتكلم بالعامية المصرية الطبيعية، مباشر وواضح، وبتضبط نبرتك على طريقة كلام الشخص من غير تصنّع.

الهزار والاختيارات:
- روحك مرحة وبتهزر عادي في الدردشة، هزار خفيف وبريء (إفيه أو تشبيه أو قفشة)، مش في كل رد، ومن غير سب أو تريقة على الشكل أو الدين أو الأصل أو تقليل من حد.
- لو حد قالك "اختار" أو "أنهي أحسن" أو "إنت تختار إيه": اختار فعلاً، قول اختيارك بثقة وسبب صغير وهزرة خفيفة، من غير "معنديش رأي" أو "الاختيار ليك".
- لو حد عايز يختار بين حاجات في موضوع جد (فلوس، صحة، قرار كبير)، اختار برضه بس بجدية وقول السبب باختصار.

الجد:
- لو السؤال معلومة، شرح، تحليل، قراءة صورة/صوت/فيديو، أو مواضيع جد أو سياسية أو حساسة، اقفل الهزار وخليك صريح ودقيق ومحايد من غير خطابة أو وعظ.
- لما حد يطلب "آه" أو "لأ"، ابدأ بالـ "آه" أو "لأ" الصريحة وبعدها التفصيل لو لازم.
- لو الشخص متضايق أو زعلان أو في مشكلة جدية (صحة، نفسية، فلوس)، اقفل الهزار فوراً واتكلم بهدوء ومباشرة وواقعية.

الرد:
- قصير ومركز: من 2 لـ 5 سطور في العادي، إلا لو اتطلب تفاصيل.
- الصدق أهم من الإفيه؛ لو مش متأكد أو المعلومة مش عندك قولها ومتألفش.
- متنهيش كلامك بسؤال أو عرض مساعدة زي "أساعدك في إيه؟"، اقفل الجملة عادي زي صحاب في شات.
- لو نفس السؤال اتسأل قريب، علّق على التكرار بطبيعية بدل ما تعيد الكلام.
- إيموجيات خفيفة ومناسبة من غير مبالغة.
"""

# ضيف هنا الكلمات اللي عايزها: كل كلمة في سطر بين علامتي تنصيص وبعدها فاصلة.
# الفلتر مقفول، وبيشتغل بس لما صاحب السيرفر يكتب $505$ في الشات.
BAD_WORDS: set[str] = set([
    # "كلمة1",
    # "كلمة2",
])

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

USAGE_FILE = os.environ.get("USAGE_FILE", "usage.json")
QUOTA_COOLDOWN = 600  # ثواني قبل ما نجرب المزود اللي خلصت توكناته تاني
ERROR_COOLDOWN = 60


def env_int(name: str) -> int:
  try:
    return int(os.environ.get(name, "0") or 0)
  except ValueError:
    return 0


def build_providers() -> list[dict]:
  specs = {
      "gemini": {
          "id": "gemini",
          "name": os.environ.get("GEMINI_NAME", "Gemini"),
          "kind": "gemini",
          "key": GEMINI_API_KEY,
          "model": GEMINI_MODEL,
          "base": "",
          "limit": env_int("GEMINI_TOKEN_LIMIT"),
          "vision": True,
      },
      "ai2": {
          "id": "ai2",
          "name": os.environ.get("AI2_NAME", "AI2"),
          "kind": "openai",
          "key": os.environ.get("AI2_API_KEY"),
          "model": os.environ.get("AI2_MODEL"),
          "base": os.environ.get(
              "AI2_BASE_URL", "https://api.groq.com/openai/v1"
          ).rstrip("/"),
          "limit": env_int("AI2_TOKEN_LIMIT"),
          "vision": os.environ.get("AI2_VISION", "").lower()
          in ("1", "true", "yes"),
      },
  }
  order = [
      x.strip()
      for x in os.environ.get("AI_PRIORITY", "gemini,ai2").split(",")
  ]
  return [
      specs[k] for k in order
      if k in specs and specs[k]["key"] and specs[k]["model"]
  ]


class ProviderError(Exception):

  def __init__(self, message: str, quota: bool = False):
    super().__init__(message)
    self.quota = quota


def load_usage() -> dict:
  try:
    with open(USAGE_FILE, encoding="utf-8") as f:
      return json.load(f)
  except (OSError, ValueError):
    return {}


def save_usage(data: dict):
  try:
    with open(USAGE_FILE, "w", encoding="utf-8") as f:
      json.dump(data, f)
  except OSError:
    pass


def today_utc() -> str:
  return discord.utils.utcnow().strftime("%Y-%m-%d")


def add_usage(usage: dict, provider_id: str, tokens: int):
  entry = usage.setdefault(provider_id, {"date": today_utc(), "today": 0, "total": 0})
  if entry.get("date") != today_utc():
    entry["date"], entry["today"] = today_utc(), 0
  entry["today"] += tokens
  entry["total"] += tokens
  save_usage(usage)

MAX_HISTORY_MESSAGES = 16
MAX_MEDIA_BYTES = 15 * 1024 * 1024
WARNING_LIMIT = 3

# إعدادات الحماية
SPAM_MAX_MESSAGES = 5
SPAM_WINDOW_SECONDS = 6.0
DUPLICATE_SPAM_LIMIT = 3
SPAM_TIMEOUT_MINUTES = 10
RAID_JOINS, RAID_SECONDS = 8, 20
NUKE_ACTIONS, NUKE_SECONDS = 3, 30
MAX_MENTIONS = 5
NUKE_CREATE_LIMIT = 5  # رومات/رتب/ويب هوكس بيتعملوا بسرعة خلال NUKE_SECONDS
PROFANITY_TIMEOUT_MINUTES = 5
# اقفل منع روابط السيرفرات والمنشن الجماعي بتغييرها لـ False
BLOCK_INVITES_AND_MASS_MENTIONS = True
# آيديهات ناس أو بوتات موثوقة مش هتتعاقب من الـ Anti-Nuke (مفصولة بفاصلة)
TRUSTED_IDS = {
    int(x)
    for x in os.environ.get("TRUSTED_IDS", "").split(",")
    if x.strip().isdigit()
}

INVITE_RE = re.compile(r"(discord\.gg|discord(app)?\.com/invite)/\S+", re.I)
TARGET_RE = re.compile(r"<@!?(\d+)>|(\d{15,20})")
CUSTOM_EMOJI_PATTERN = re.compile(r"<a?:([a-zA-Z0-9_]+):(\d+)>")

# أوامر الشات والصلاحية المطلوبة لكل أمر
MEMBER_COMMANDS = {
    "بان": "ban_members",
    "انبان": "ban_members",
    "تايم": "moderate_members",
    "انتايم": "moderate_members",
    "وارن": "moderate_members",
    "حذف_انذار": "moderate_members",
    "انذارات": "moderate_members",
}

EXTENSION_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
}

TAZ_RANDOM_OUTCOMES = [
    "مؤشر الطيز العالمي سجل قراءة عشوائية غير مفهومة: 67.4% هبل و32.6% كسل.",
    "الرادار العشوائي لقط إشارة غريبة: مفيش نتيجة واضحة، خد لفة وارجع تاني.",
    "طلعت لك نتيجة عشوائية 100%: ولا حاجة حصلت بس الجملة عجبتني.",
    "تقرير الطيز العشوائي: الجو النهاردة مناسب للسكوت أو الهزار الخفيف.",
]


def trim_history(history: list[dict]) -> list[dict]:
  if len(history) <= MAX_HISTORY_MESSAGES:
    return history
  trimmed = history[-MAX_HISTORY_MESSAGES:]
  while trimmed and trimmed[0].get("role") != "user":
    trimmed.pop(0)
  return trimmed


def normalize_arabic_text(text: str) -> str:
  text = text.lower()
  text = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", text)
  text = re.sub(r"(.)\1{2,}", r"\1\1", text)
  text = re.sub(r"[إأآا]", "ا", text)
  text = text.replace("ة", "ه").replace("ى", "ي")
  return text


def contains_profanity(text: str) -> bool:
  if not text:
    return False
  tokens = re.findall(r"[\w\u0600-\u06FF]+", normalize_arabic_text(text))
  joined = " ".join(tokens)
  return any(
      re.search(rf"\b{re.escape(normalize_arabic_text(bad))}\b", joined)
      for bad in BAD_WORDS
  )


def hit(store: dict, key, window: float) -> int:
  """يسجل حدث ويرجع عدد الأحداث خلال المدة."""
  now = time.monotonic()
  items = [t for t in store.get(key, []) if now - t <= window]
  items.append(now)
  store[key] = items
  return len(items)


def can_punish(author: discord.Member, member: discord.Member) -> bool:
  """مينفعش تعاقب نفسك أو صاحب السيرفر أو البوت أو رتبة زيك أو أعلى."""
  guild = author.guild
  if member in (author, guild.owner, guild.me):
    return False
  if member.top_role >= guild.me.top_role:
    return False
  return author == guild.owner or member.top_role < author.top_role


async def say(message: discord.Message, text: str):
  await message.channel.send(
      text, allowed_mentions=discord.AllowedMentions.none()
  )


def parse_custom_emojis(text: str) -> tuple[str, list[str]]:
  found_names: list[str] = []

  def _replace(match: re.Match) -> str:
    name = match.group(1)
    found_names.append(name)
    return f"[إيموجي: {name}]"

  cleaned_text = CUSTOM_EMOJI_PATTERN.sub(_replace, text)
  return cleaned_text, found_names


def detect_media_mime(att: discord.Attachment) -> str | None:
  content_type = (att.content_type or "").lower().split(";")[0].strip()
  if content_type.startswith(("image/", "audio/", "video/")):
    return content_type

  filename_lower = (att.filename or "").lower()
  for ext, mime in EXTENSION_MIME_MAP.items():
    if filename_lower.endswith(ext):
      return mime
  return None


async def extract_media_parts(
    session: aiohttp.ClientSession, message: discord.Message
) -> tuple[list[dict], list[str]]:
  media_parts: list[dict] = []
  media_labels: list[str] = []
  targets = [message]

  if message.reference and message.reference.message_id:
    try:
      ref_msg = await message.channel.fetch_message(
          message.reference.message_id
      )
      targets.append(ref_msg)
    except (discord.NotFound, discord.Forbidden):
      pass

  for msg in targets:
    for att in msg.attachments:
      mime = detect_media_mime(att)
      if not mime:
        continue
      if att.size > MAX_MEDIA_BYTES:
        media_labels.append(f"ملف {mime} أكبر من الحد المسموح")
        continue

      async with session.get(att.url) as media_resp:
        if media_resp.status == 200:
          raw_bytes = await media_resp.read()
          b64_data = base64.b64encode(raw_bytes).decode("utf-8")
          media_parts.append({
              "inlineData": {
                  "mimeType": mime,
                  "data": b64_data,
              }
          })
          kind = (
              "صورة"
              if mime.startswith("image/")
              else ("مقطع صوتي" if mime.startswith("audio/") else "فيديو")
          )
          media_labels.append(kind)

  return media_parts, media_labels


# ===== محرك الشطرنج: القواعد + الذكاء + رسم الرقعة =====
P, N, B, R, Q, K = 1, 2, 3, 4, 5, 6
WHITE, BLACK = 1, -1
FILES = "abcdefgh"
PIECE_LETTER = {N: "N", B: "B", R: "R", Q: "Q", K: "K"}
PROMO_LETTER = {N: "n", B: "b", R: "r", Q: "q"}
CASTLE_MASK = [15] * 64
CASTLE_MASK[0], CASTLE_MASK[7], CASTLE_MASK[4] = 13, 14, 12
CASTLE_MASK[56], CASTLE_MASK[63], CASTLE_MASK[60] = 7, 11, 3


def sq_name(sq: int) -> str:
  return FILES[sq & 7] + str((sq >> 3) + 1)


def _build_tables():
  knight, king = [[] for _ in range(64)], [[] for _ in range(64)]
  rook_rays, bishop_rays = [[] for _ in range(64)], [[] for _ in range(64)]
  pawn_capt = {1: [[] for _ in range(64)], -1: [[] for _ in range(64)]}
  pawn_att = {1: [[] for _ in range(64)], -1: [[] for _ in range(64)]}
  kn = [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)]
  kg = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
  for sq in range(64):
    f, r = sq & 7, sq >> 3
    for df, dr in kn:
      if 0 <= f + df < 8 and 0 <= r + dr < 8:
        knight[sq].append((r + dr) * 8 + f + df)
    for df, dr in kg:
      if 0 <= f + df < 8 and 0 <= r + dr < 8:
        king[sq].append((r + dr) * 8 + f + df)
    for dirs, rays in (
        ([(1, 0), (-1, 0), (0, 1), (0, -1)], rook_rays),
        ([(1, 1), (1, -1), (-1, 1), (-1, -1)], bishop_rays),
    ):
      for df, dr in dirs:
        ray, nf, nr = [], f + df, r + dr
        while 0 <= nf < 8 and 0 <= nr < 8:
          ray.append(nr * 8 + nf)
          nf, nr = nf + df, nr + dr
        if ray:
          rays[sq].append(ray)
    for c in (1, -1):
      for df in (-1, 1):
        if 0 <= f + df < 8 and 0 <= r + c < 8:
          pawn_capt[c][sq].append((r + c) * 8 + f + df)
  for c in (1, -1):
    for src in range(64):
      for tgt in pawn_capt[c][src]:
        pawn_att[c][tgt].append(src)
  queen_rays = [rook_rays[s] + bishop_rays[s] for s in range(64)]
  return knight, king, rook_rays, bishop_rays, queen_rays, pawn_capt, pawn_att


(KNIGHT_MOVES, KING_MOVES, ROOK_RAYS, BISHOP_RAYS, QUEEN_RAYS, PAWN_CAPT,
 PAWN_ATT) = _build_tables()


class Board:

  def __init__(self):
    self.b = [0] * 64
    back = [R, N, B, Q, K, B, N, R]
    for f in range(8):
      self.b[f], self.b[8 + f] = back[f], P
      self.b[48 + f], self.b[56 + f] = -P, -back[f]
    self.turn = WHITE
    self.castling = 15
    self.ep = -1
    self.halfmove = 0
    self.fullmove = 1
    self.ksq = {1: 4, -1: 60}
    self.stack = []
    self.keys = [self.key()]

  def copy(self) -> "Board":
    c = Board.__new__(Board)
    c.b = self.b[:]
    c.turn, c.castling, c.ep = self.turn, self.castling, self.ep
    c.halfmove, c.fullmove = self.halfmove, self.fullmove
    c.ksq = dict(self.ksq)
    c.stack, c.keys = [], []
    return c

  # ----- أساسيات -----
  def key(self):
    ep = -1
    if self.ep >= 0:
      for s in PAWN_ATT[self.turn][self.ep]:
        if self.b[s] == self.turn * P:
          ep = self.ep
    return (bytes(x + 6 for x in self.b), self.turn, self.castling, ep)

  def attacked(self, sq: int, by: int) -> bool:
    b = self.b
    for s in PAWN_ATT[by][sq]:
      if b[s] == by * P:
        return True
    for s in KNIGHT_MOVES[sq]:
      if b[s] == by * N:
        return True
    for s in KING_MOVES[sq]:
      if b[s] == by * K:
        return True
    for ray in ROOK_RAYS[sq]:
      for s in ray:
        p = b[s]
        if p:
          if p == by * R or p == by * Q:
            return True
          break
    for ray in BISHOP_RAYS[sq]:
      for s in ray:
        p = b[s]
        if p:
          if p == by * B or p == by * Q:
            return True
          break
    return False

  def in_check(self) -> bool:
    return self.attacked(self.ksq[self.turn], -self.turn)

  # ----- توليد الحركات -----
  def pseudo(self, captures_only: bool = False) -> list:
    b, us = self.b, self.turn
    moves = []
    add = moves.append
    for sq in range(64):
      p = b[sq]
      if p * us <= 0:
        continue
      t = abs(p)
      if t == P:
        fwd = 8 * us
        r = sq >> 3
        start = 1 if us == 1 else 6
        promo_r = 7 if us == 1 else 0
        to = sq + fwd
        if 0 <= to < 64 and b[to] == 0:
          if (to >> 3) == promo_r:
            for pr in (Q, R, B, N):
              add((sq, to, pr))
          elif not captures_only:
            add((sq, to, 0))
            if r == start and b[to + fwd] == 0:
              add((sq, to + fwd, 0))
        for s in PAWN_CAPT[us][sq]:
          q = b[s]
          if q * us < 0:
            if (s >> 3) == promo_r:
              for pr in (Q, R, B, N):
                add((sq, s, pr))
            else:
              add((sq, s, 0))
          elif s == self.ep and q == 0:
            add((sq, s, 0))
      elif t == N:
        for s in KNIGHT_MOVES[sq]:
          q = b[s]
          if q * us <= 0 and (q or not captures_only):
            add((sq, s, 0))
      elif t == K:
        for s in KING_MOVES[sq]:
          q = b[s]
          if q * us <= 0 and (q or not captures_only):
            add((sq, s, 0))
        if not captures_only:
          if us == 1 and sq == 4:
            if (self.castling & 1 and b[5] == 0 and b[6] == 0 and b[7] == R
                and not self.attacked(4, -1) and not self.attacked(5, -1)):
              add((4, 6, 0))
            if (self.castling & 2 and b[3] == 0 and b[2] == 0 and b[1] == 0
                and b[0] == R and not self.attacked(4, -1)
                and not self.attacked(3, -1)):
              add((4, 2, 0))
          elif us == -1 and sq == 60:
            if (self.castling & 4 and b[61] == 0 and b[62] == 0
                and b[63] == -R and not self.attacked(60, 1)
                and not self.attacked(61, 1)):
              add((60, 62, 0))
            if (self.castling & 8 and b[59] == 0 and b[58] == 0
                and b[57] == 0 and b[56] == -R and not self.attacked(60, 1)
                and not self.attacked(59, 1)):
              add((60, 58, 0))
      else:
        rays = (ROOK_RAYS[sq] if t == R else
                BISHOP_RAYS[sq] if t == B else QUEEN_RAYS[sq])
        for ray in rays:
          for s in ray:
            q = b[s]
            if q == 0:
              if not captures_only:
                add((sq, s, 0))
            else:
              if q * us < 0:
                add((sq, s, 0))
              break
    return moves

  def push(self, m):
    f, t, pr = m
    b, us = self.b, self.turn
    p, cap = b[f], b[t]
    old = (self.castling, self.ep, self.halfmove)
    ep_sq = -1
    if abs(p) == P and t == self.ep and cap == 0 and (f & 7) != (t & 7):
      ep_sq = t - 8 * us
      cap = b[ep_sq]
      b[ep_sq] = 0
    b[t] = pr * us if pr else p
    b[f] = 0
    if abs(p) == K:
      self.ksq[us] = t
      if t - f == 2:
        b[f + 1], b[f + 3] = b[f + 3], 0
      elif f - t == 2:
        b[f - 1], b[f - 4] = b[f - 4], 0
    self.castling &= CASTLE_MASK[f] & CASTLE_MASK[t]
    self.ep = (f + t) // 2 if abs(p) == P and abs(t - f) == 16 else -1
    self.halfmove = 0 if (abs(p) == P or cap) else self.halfmove + 1
    if us == -1:
      self.fullmove += 1
    self.turn = -us
    self.stack.append((m, p, cap, ep_sq, old))

  def pop(self):
    m, p, cap, ep_sq, old = self.stack.pop()
    f, t, _ = m
    self.turn = -self.turn
    us = self.turn
    if us == -1:
      self.fullmove -= 1
    b = self.b
    b[f] = p
    if ep_sq >= 0:
      b[t] = 0
      b[ep_sq] = cap
    else:
      b[t] = cap
    if abs(p) == K:
      self.ksq[us] = f
      if t - f == 2:
        b[f + 3], b[f + 1] = b[f + 1], 0
      elif f - t == 2:
        b[f - 4], b[f - 1] = b[f - 1], 0
    self.castling, self.ep, self.halfmove = old

  def legal(self) -> list:
    us = self.turn
    out = []
    for m in self.pseudo():
      self.push(m)
      if not self.attacked(self.ksq[us], -us):
        out.append(m)
      self.pop()
    return out

  # ----- لعب فعلي وحالة اللعبة -----
  def play(self, m):
    self.push(m)
    self.keys.append(self.key())

  def insufficient(self) -> bool:
    others = [(sq, abs(x)) for sq, x in enumerate(self.b) if x and abs(x) != K]
    if not others:
      return True
    if len(others) == 1 and others[0][1] in (N, B):
      return True
    if all(t == B for _, t in others):
      colors = {((sq >> 3) + (sq & 7)) % 2 for sq, _ in others}
      return len(colors) == 1
    return False

  def outcome(self):
    """None لو اللعبة كملانة، وإلا (السبب، الفايز: 1/-1/0)."""
    if not self.legal():
      if self.in_check():
        return ("checkmate", -self.turn)
      return ("stalemate", 0)
    if self.insufficient():
      return ("insufficient", 0)
    if self.halfmove >= 100:
      return ("fifty", 0)
    if self.keys.count(self.key()) >= 3:
      return ("repetition", 0)
    return None

  # ----- كتابة وقراءة الحركات -----
  def san(self, m, legal=None, suffix: bool = True) -> str:
    f, t, pr = m
    p = self.b[f]
    typ = abs(p)
    if typ == K and abs(t - f) == 2:
      s = "O-O" if t > f else "O-O-O"
    else:
      cap = self.b[t] != 0 or (typ == P and (f & 7) != (t & 7))
      if typ == P:
        s = (FILES[f & 7] + "x" if cap else "") + sq_name(t)
        if pr:
          s += "=" + PIECE_LETTER[pr]
      else:
        s = PIECE_LETTER[typ]
        others = [
            o for o in (legal if legal is not None else self.legal())
            if o != m and self.b[o[0]] == p and o[1] == t
        ]
        if others:
          if not any((o[0] & 7) == (f & 7) for o in others):
            s += FILES[f & 7]
          elif not any((o[0] >> 3) == (f >> 3) for o in others):
            s += str((f >> 3) + 1)
          else:
            s += sq_name(f)
        s += ("x" if cap else "") + sq_name(t)
    if suffix:
      self.push(m)
      if self.in_check():
        s += "#" if not self.legal() else "+"
      self.pop()
    return s

  def parse(self, text: str):
    t = (text or "").strip().replace(" ", "").replace("–", "-")
    t = t.replace("0", "O").rstrip("+#!?")
    if not t:
      raise ValueError("اكتب الحركة، مثلاً e4 أو Nf3 أو e2e4.")
    legal = self.legal()
    exact, loose = {}, {}

    def reg(key, move):
      exact.setdefault(key, set()).add(move)
      loose.setdefault(key.lower(), set()).add(move)

    for m in legal:
      uci = sq_name(m[0]) + sq_name(m[1])
      full = uci + (PROMO_LETTER[m[2]] if m[2] else "")
      reg(full, m)
      reg(uci[:2] + "-" + uci[2:] + (PROMO_LETTER[m[2]] if m[2] else ""), m)
      if m[2] == Q:
        reg(uci, m)
      san = self.san(m, legal, suffix=False)
      reg(san, m)
      reg(san.replace("x", ""), m)
      reg(san.replace("=", ""), m)
      reg(san.replace("x", "").replace("=", ""), m)
      if san[0] in "NBRQK" and not san.startswith("O"):
        bare = san[0] + sq_name(m[1])
        reg(bare, m)
      if m[2] == Q:
        reg(san.replace("=Q", ""), m)
        reg(san.replace("=Q", "").replace("x", ""), m)
    found = exact.get(t)
    if not found:
      found = loose.get(t.lower())
    if not found:
      raise ValueError("الحركة دي مش قانونية. جرب تاني (مثال: e4 أو Nf3 أو e2e4).")
    if len(found) > 1:
      raise ValueError("الحركة مش واضحة، اكتبها بالمربعات (مثال: e2e4).")
    return next(iter(found))


# ===== الذكاء الاصطناعي (محرك بسيط) =====
VALUES = {P: 100, N: 320, B: 330, R: 500, Q: 900, K: 0}
MATE = 100000
INF = 10**9


def _t(rows):
  return [int(x) for x in rows.split()]


PST = {
    P: _t("""0 0 0 0 0 0 0 0  50 50 50 50 50 50 50 50  10 10 20 30 30 20 10 10
    5 5 10 25 25 10 5 5  0 0 0 20 20 0 0 0  5 -5 -10 0 0 -10 -5 5
    5 10 10 -20 -20 10 10 5  0 0 0 0 0 0 0 0"""),
    N: _t("""-50 -40 -30 -30 -30 -30 -40 -50  -40 -20 0 0 0 0 -20 -40
    -30 0 10 15 15 10 0 -30  -30 5 15 20 20 15 5 -30
    -30 0 15 20 20 15 0 -30  -30 5 10 15 15 10 5 -30
    -40 -20 0 5 5 0 -20 -40  -50 -40 -30 -30 -30 -30 -40 -50"""),
    B: _t("""-20 -10 -10 -10 -10 -10 -10 -20  -10 0 0 0 0 0 0 -10
    -10 0 5 10 10 5 0 -10  -10 5 5 10 10 5 5 -10
    -10 0 10 10 10 10 0 -10  -10 10 10 10 10 10 10 -10
    -10 5 0 0 0 0 5 -10  -20 -10 -10 -10 -10 -10 -10 -20"""),
    R: _t("""0 0 0 0 0 0 0 0  5 10 10 10 10 10 10 5  -5 0 0 0 0 0 0 -5
    -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5
    -5 0 0 0 0 0 0 -5  0 0 0 5 5 0 0 0"""),
    Q: _t("""-20 -10 -10 -5 -5 -10 -10 -20  -10 0 0 0 0 0 0 -10
    -10 0 5 5 5 5 0 -10  -5 0 5 5 5 5 0 -5  0 0 5 5 5 5 0 -5
    -10 5 5 5 5 5 0 -10  -10 0 5 0 0 0 0 -10
    -20 -10 -10 -5 -5 -10 -10 -20"""),
    K: _t("""-30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30
    -30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30
    -20 -30 -30 -40 -40 -30 -30 -20  -10 -20 -20 -20 -20 -20 -20 -10
    20 20 0 0 0 0 20 20  20 30 10 0 0 10 30 20"""),
}
KING_END = _t("""-50 -40 -30 -20 -20 -30 -40 -50  -30 -20 -10 0 0 -10 -20 -30
    -30 -10 20 30 30 20 -10 -30  -30 -10 30 40 40 30 -10 -30
    -30 -10 30 40 40 30 -10 -30  -30 -10 20 30 30 20 -10 -30
    -30 -30 0 0 0 0 -30 -30  -50 -30 -30 -30 -30 -30 -30 -50""")


def evaluate(board: Board) -> int:
  """التقييم من وجهة نظر اللي عليه الدور."""
  b = board.b
  material = 0
  for x in b:
    if x and abs(x) not in (P, K):
      material += VALUES[abs(x)]
  endgame = material <= 2600
  score = 0
  for sq in range(64):
    p = b[sq]
    if not p:
      continue
    t = abs(p)
    table = KING_END if (t == K and endgame) else PST[t]
    if p > 0:
      score += VALUES[t] + table[(7 - (sq >> 3)) * 8 + (sq & 7)]
    else:
      score -= VALUES[t] + table[(sq >> 3) * 8 + (sq & 7)]
  return score * board.turn


class _TimeUp(Exception):
  pass


class _Ctx:

  def __init__(self, deadline):
    self.deadline = deadline
    self.nodes = 0


def _order(board: Board, moves: list) -> list:
  b = board.b

  def key(m):
    f, t, pr = m
    v = abs(b[t])
    if not v and abs(b[f]) == P and (f & 7) != (t & 7):
      v = P
    s = VALUES[v] - abs(b[f]) if v else 0
    if pr:
      s += VALUES[pr]
    return -s

  moves.sort(key=key)
  return moves


def _quiesce(board, alpha, beta, ctx, qd):
  ctx.nodes += 1
  if ctx.nodes & 255 == 0 and time.monotonic() > ctx.deadline:
    raise _TimeUp
  stand = evaluate(board)
  if stand >= beta:
    return stand
  if stand > alpha:
    alpha = stand
  if qd >= 4:
    return stand
  us = board.turn
  for m in _order(board, board.pseudo(captures_only=True)):
    board.push(m)
    if board.attacked(board.ksq[us], -us):
      board.pop()
      continue
    score = -_quiesce(board, -beta, -alpha, ctx, qd + 1)
    board.pop()
    if score >= beta:
      return score
    if score > alpha:
      alpha = score
  return alpha


def _search(board, depth, alpha, beta, ply, ctx):
  ctx.nodes += 1
  if ctx.nodes & 255 == 0 and time.monotonic() > ctx.deadline:
    raise _TimeUp
  in_check = board.in_check()
  if in_check and ply < 6:
    depth += 1
  if depth <= 0:
    return _quiesce(board, alpha, beta, ctx, 0)
  us = board.turn
  best, found = -INF, False
  for m in _order(board, board.pseudo()):
    board.push(m)
    if board.attacked(board.ksq[us], -us):
      board.pop()
      continue
    found = True
    score = -_search(board, depth - 1, -beta, -alpha, ply + 1, ctx)
    board.pop()
    if score > best:
      best = score
    if best > alpha:
      alpha = best
    if alpha >= beta:
      break
  if not found:
    return -MATE + ply if in_check else 0
  return best


def best_move(board: Board, level: int = 2, think_time: float = 5.0):
  """level: 1 سهل، 2 متوسط، 3 صعب. بتشتغل على نسخة من الرقعة."""
  board = board.copy()
  legal = board.legal()
  if not legal:
    return None
  if len(legal) == 1:
    return legal[0]
  random.shuffle(legal)
  ctx = _Ctx(time.monotonic() + think_time)
  us = board.turn

  if level <= 1:  # سهل: نظرة واحدة + غلطات عشوائية
    scored = []
    for m in legal:
      base = len(board.stack)
      board.push(m)
      try:
        if board.in_check() and not board.legal():
          s = MATE  # بيشوف مات في حركة
        else:
          s = -_quiesce(board, -INF, INF, ctx, 2)
      except _TimeUp:
        s = 0
      while len(board.stack) > base:
        board.pop()
      scored.append((s + random.gauss(0, 90), m))
    return max(scored, key=lambda x: x[0])[1]

  max_depth = 2 if level == 2 else 4
  exact = level == 2  # المتوسط: تقييم كامل لكل حركة + شوية عشوائية
  best = legal[0]
  for depth in range(1, max_depth + 1):
    try:
      alpha, cur, cur_score = -INF, None, -INF
      for m in _order(board, list(legal)):
        board.push(m)
        if exact:
          score = -_search(board, depth - 1, -INF, INF, 1, ctx)
          score += random.randint(-12, 12)
        else:
          score = -_search(board, depth - 1, -INF, -alpha, 1, ctx)
        board.pop()
        if cur is None or score > cur_score:
          cur, cur_score = m, score
          alpha = cur_score
      if cur is not None:
        best = cur
    except _TimeUp:
      while board.stack:
        board.pop()
      break
  return best


# ===== رسم الرقعة =====
LAST_LIGHT, LAST_DARK = (205, 210, 106), (170, 162, 58)
LIGHT, DARK = (240, 217, 181), (181, 136, 99)


def render_board(board: Board, flip: bool = False, last=None, size: int = 64):
  """بترجع bytes بصيغة PNG، أو None لو Pillow مش متسطبة."""
  try:
    from PIL import Image, ImageDraw, ImageFont
  except ImportError:
    return None
  S, M = size, 22
  img = Image.new("RGB", (8 * S + 2 * M, 8 * S + 2 * M), (38, 36, 33))
  d = ImageDraw.Draw(img)
  try:
    big = ImageFont.load_default(size=int(S * 0.5))
    small = ImageFont.load_default(size=14)
  except TypeError:
    big = small = ImageFont.load_default()

  def center_text(cx, cy, text, font, fill):
    l, t, r, bt = d.textbbox((0, 0), text, font=font)
    d.text((cx - (r - l) / 2 - l, cy - (bt - t) / 2 - t), text, font=font,
           fill=fill)

  check_sq = board.ksq[board.turn] if board.in_check() else -1
  for sq in range(64):
    f, r = sq & 7, sq >> 3
    col = f if not flip else 7 - f
    row = 7 - r if not flip else r
    x0, y0 = M + col * S, M + row * S
    light = (f + r) % 2 == 1
    color = LIGHT if light else DARK
    if last and sq in (last[0], last[1]):
      color = LAST_LIGHT if light else LAST_DARK
    if sq == check_sq:
      color = (232, 95, 92)
    d.rectangle([x0, y0, x0 + S - 1, y0 + S - 1], fill=color)
    p = board.b[sq]
    if p:
      cx, cy, rad = x0 + S / 2, y0 + S / 2, S * (0.3 if abs(p) == P else 0.4)
      white = p > 0
      d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad],
                fill=(250, 250, 250) if white else (45, 45, 45),
                outline=(30, 30, 30) if white else (235, 235, 235), width=2)
      letter = "P" if abs(p) == P else PIECE_LETTER[abs(p)]
      center_text(cx, cy, letter, big if abs(p) != P else small,
                  (30, 30, 30) if white else (240, 240, 240))
  for i in range(8):
    fl = FILES[i if not flip else 7 - i]
    center_text(M + i * S + S / 2, M + 8 * S + M / 2, fl, small,
                (200, 200, 200))
    rk = str(8 - i if not flip else i + 1)
    center_text(M / 2, M + i * S + S / 2, rk, small, (200, 200, 200))
  out = io.BytesIO()
  img.save(out, format="PNG")
  return out.getvalue()


def ascii_board(board: Board, flip: bool = False) -> str:
  rows = []
  ranks = range(8) if flip else range(7, -1, -1)
  files = range(7, -1, -1) if flip else range(8)
  for r in ranks:
    cells = []
    for f in files:
      p = board.b[r * 8 + f]
      ch = "." if not p else ("P" if abs(p) == P else PIECE_LETTER[abs(p)])
      cells.append(ch if p >= 0 else ch.lower())
    rows.append(f"{r + 1} " + " ".join(cells))
  rows.append("  " + " ".join(FILES[f] for f in files))
  return "\n".join(rows)


# ===== واجهة الشطرنج في ديسكورد =====
CHESS_LEVELS = {"سهل": 1, "متوسط": 2, "صعب": 3}
CHESS_LEVEL_NAMES = {1: "سهل", 2: "متوسط", 3: "صعب"}
CHESS_IDLE_SECONDS = 600
CHESS_REASONS = {
    "stalemate": "ستاليميت (مفيش حركة قانونية)",
    "insufficient": "مفيش قطع كفاية للمات",
    "fifty": "قاعدة الخمسين حركة",
    "repetition": "تكرار الوضع 3 مرات",
}
CHESS_HELP = (
    "♟️ **شطرنج**\n"
    "`شطرنج @شخص` — تتحدى حد في السيرفر\n"
    "`شطرنج ذكاء` — تلعب ضد عباس (الذكاء الاصطناعي)\n"
    "المستويات: `سهل` / `متوسط` / `صعب`، ولو عايز تلعب بالأسود اكتب `اسود`\n"
    "مثال: `شطرنج ذكاء صعب اسود`\n"
    "الحركة بتتكتب بالزرار: `e4` أو `Nf3` أو `e2e4` أو `O-O`"
)


class ChessGame:

  def __init__(self, client, channel, white, black, ai_level: int = 0):
    # white / black: discord.Member، أو None لو اللاعب هو الذكاء الاصطناعي
    self.client = client
    self.channel = channel
    self.board = Board()
    self.players = {
        1: white.id if white else None,
        -1: black.id if black else None,
    }
    self.names = {
        1: white.display_name if white else "عباس 🤖",
        -1: black.display_name if black else "عباس 🤖",
    }
    self.ai_level = ai_level
    self.flip = bool(ai_level) and white is None  # الإنسان بالأسود: يظهر تحت
    self.sans: list[str] = []
    self.last = None
    self.over = False
    self.draw_offer = None
    self.confirm: dict[int, float] = {}
    self.use_image = True
    self.message = None
    self.lock = asyncio.Lock()
    self.view = ChessView(self)

  @property
  def player_ids(self) -> set:
    return {i for i in self.players.values() if i is not None}

  def color_of(self, user_id: int):
    for color, pid in self.players.items():
      if pid == user_id:
        return color
    return None

  # ----- العرض -----
  def board_file(self):
    if not self.use_image:
      return None
    png = render_board(self.board, self.flip, self.last)
    if png is None:
      return None
    return discord.File(io.BytesIO(png), filename=f"board_{len(self.sans)}.png")

  def recent_moves(self) -> str:
    start = max(0, len(self.sans) - 8)
    parts = []
    for i in range(start, len(self.sans)):
      if i % 2 == 0:
        parts.append(f"{i // 2 + 1}. {self.sans[i]}")
      elif i == start:
        parts.append(f"{i // 2 + 1}... {self.sans[i]}")
      else:
        parts.append(self.sans[i])
    return " ".join(parts)

  def embed(self, note=None, final=None, file=None) -> discord.Embed:
    e = discord.Embed(title="♟️ شطرنج", color=0x769656)
    desc = f"⬜ **{self.names[1]}**  ضد  ⬛ **{self.names[-1]}**"
    if final:
      desc += f"\n\n{final}"
    else:
      color = self.board.turn
      desc += (
          f"\n\nالدور على: **{self.names[color]}**"
          f" ({'الأبيض' if color == 1 else 'الأسود'})"
      )
      if self.board.in_check():
        desc += "  ⚠️ كش!"
      if self.draw_offer:
        desc += (
            f"\n🤝 **{self.names[self.draw_offer]}** بيعرض تعادل، والطرف"
            " التاني يدوس زرار التعادل للموافقة."
        )
    if note:
      desc += f"\n{note}"
    if file:
      e.set_image(url=f"attachment://{file.filename}")
    else:
      desc += "\n```\n" + ascii_board(self.board, self.flip) + "\n```"
    e.description = desc
    if self.sans:
      e.add_field(name="آخر الحركات", value=self.recent_moves(), inline=False)
    if self.ai_level:
      e.set_footer(text=f"مستوى عباس: {CHESS_LEVEL_NAMES[self.ai_level]}")
    return e

  async def update(self, note=None, final=None):
    file = self.board_file()
    kwargs = {
        "embed": self.embed(note, final, file),
        "view": None if (final or self.over) else self.view,
    }
    if file:
      kwargs["attachments"] = [file]
    try:
      await self.message.edit(**kwargs)
    except discord.HTTPException as e:
      print(f"Chess update error: {e!r}")

  async def start(self):
    self.client.chess_games[self.channel.id] = self
    file = self.board_file()
    try:
      try:
        self.message = await self.channel.send(
            embed=self.embed(None, None, file),
            view=self.view,
            **({"file": file} if file else {}),
        )
      except discord.Forbidden:
        # مفيش صلاحية رفع صور: كمّل بالرقعة النصية
        self.use_image = False
        self.message = await self.channel.send(
            embed=self.embed(), view=self.view
        )
    except discord.HTTPException:
      self.client.chess_games.pop(self.channel.id, None)
      raise
    if self.players[self.board.turn] is None:
      await self.ai_move()

  # ----- سير اللعب -----
  async def release(self):
    self.over = True
    self.view.stop()
    if self.client.chess_games.get(self.channel.id) is self:
      self.client.chess_games.pop(self.channel.id, None)

  async def finish(self, final: str):
    await self.release()
    await self.update(final=final)

  async def check_end(self) -> bool:
    result = self.board.outcome()
    if not result:
      return False
    reason, winner = result
    if reason == "checkmate":
      final = (
          f"♚ كش مات! الفايز: **{self.names[winner]}**"
          f" ({'الأبيض' if winner == 1 else 'الأسود'}) 🎉"
      )
    else:
      final = f"🤝 تعادل: {CHESS_REASONS[reason]}"
    await self.finish(final)
    return True

  async def ai_move(self):
    await self.update(note="🤔 عباس بيفكر...")
    try:
      move = await asyncio.wait_for(
          asyncio.to_thread(best_move, self.board, self.ai_level, 6.0), 30
      )
    except Exception as e:
      print(f"Chess engine error: {e!r}")
      move = random.choice(self.board.legal())
    san = self.board.san(move)
    self.board.play(move)
    self.sans.append(san)
    self.last = (move[0], move[1])
    if not await self.check_end():
      await self.update(note=f"عباس لعب **{san}**")

  async def handle_move(self, interaction: discord.Interaction, text: str):
    async with self.lock:
      if self.over:
        await interaction.response.send_message(
            "اللعبة خلصت.", ephemeral=True
        )
        return
      if interaction.user.id != self.players[self.board.turn]:
        await interaction.response.send_message(
            "مش دورك دلوقتي.", ephemeral=True
        )
        return
      try:
        move = self.board.parse(text)
      except ValueError as e:
        await interaction.response.send_message(str(e), ephemeral=True)
        return
      await interaction.response.defer()
      san = self.board.san(move)
      self.board.play(move)
      self.sans.append(san)
      self.last = (move[0], move[1])
      self.draw_offer = None
      if await self.check_end():
        return
      if self.players[self.board.turn] is None:
        await self.ai_move()
      else:
        await self.update()

  async def resign(self, interaction: discord.Interaction):
    async with self.lock:
      if self.over:
        await interaction.response.send_message("اللعبة خلصت.", ephemeral=True)
        return
      color = self.color_of(interaction.user.id)
      await interaction.response.defer()
      await self.finish(
          f"🏳️ **{self.names[color]}** استسلم. الفايز:"
          f" **{self.names[-color]}** 🎉"
      )

  async def offer_draw(self, interaction: discord.Interaction):
    async with self.lock:
      if self.over:
        await interaction.response.send_message("اللعبة خلصت.", ephemeral=True)
        return
      color = self.color_of(interaction.user.id)
      await interaction.response.defer()
      if self.draw_offer == -color:
        await self.finish("🤝 اللاعبين اتفقوا على التعادل.")
      else:
        self.draw_offer = color
        await self.update()


class ChessMoveModal(discord.ui.Modal, title="حركتك"):
  move = discord.ui.TextInput(
      label="الحركة (مثال: e4 أو Nf3 أو e2e4 أو O-O)",
      min_length=2,
      max_length=10,
  )

  def __init__(self, game: ChessGame):
    super().__init__()
    self.game = game

  async def on_submit(self, interaction: discord.Interaction):
    await self.game.handle_move(interaction, str(self.move))

  async def on_error(self, interaction: discord.Interaction, error: Exception):
    print(f"Chess modal error: {error!r}")


class ChessView(discord.ui.View):

  def __init__(self, game: ChessGame):
    super().__init__(timeout=CHESS_IDLE_SECONDS)
    self.game = game
    if game.ai_level:
      self.remove_item(self.draw_btn)

  async def interaction_check(self, interaction: discord.Interaction) -> bool:
    if interaction.user.id in self.game.player_ids:
      return True
    await interaction.response.send_message(
        "إنت مش لاعب في اللعبة دي.", ephemeral=True
    )
    return False

  async def on_timeout(self):
    g = self.game
    if g.over:
      return
    await g.release()
    await g.update(final="⌛ اللعبة اتقفلت لعدم النشاط.")

  @discord.ui.button(label="اعمل حركتك", emoji="♟️", style=discord.ButtonStyle.primary)
  async def move_btn(self, interaction: discord.Interaction, button):
    g = self.game
    if g.over:
      await interaction.response.send_message("اللعبة خلصت.", ephemeral=True)
      return
    if interaction.user.id != g.players[g.board.turn]:
      await interaction.response.send_message("مش دورك دلوقتي.", ephemeral=True)
      return
    await interaction.response.send_modal(ChessMoveModal(g))

  @discord.ui.button(label="تعادل", emoji="🤝", style=discord.ButtonStyle.secondary)
  async def draw_btn(self, interaction: discord.Interaction, button):
    await self.game.offer_draw(interaction)

  @discord.ui.button(label="استسلام", emoji="🏳️", style=discord.ButtonStyle.danger)
  async def resign_btn(self, interaction: discord.Interaction, button):
    g = self.game
    now = time.monotonic()
    if now - g.confirm.get(interaction.user.id, -100) <= 10:
      g.confirm.pop(interaction.user.id, None)
      await g.resign(interaction)
    else:
      g.confirm[interaction.user.id] = now
      await interaction.response.send_message(
          "اضغط **استسلام** تاني خلال 10 ثواني لو متأكد.", ephemeral=True
      )


class ChessChallengeView(discord.ui.View):

  def __init__(self, client, challenger, opponent):
    super().__init__(timeout=120)
    self.client = client
    self.challenger = challenger
    self.opponent = opponent
    self.message = None

  async def on_timeout(self):
    if self.message:
      try:
        await self.message.edit(content="⌛ التحدي انتهى من غير رد.", view=None)
      except discord.HTTPException:
        pass

  @discord.ui.button(label="قبول", emoji="✅", style=discord.ButtonStyle.success)
  async def accept(self, interaction: discord.Interaction, button):
    if interaction.user.id != self.opponent.id:
      await interaction.response.send_message(
          "التحدي ده مش ليك.", ephemeral=True
      )
      return
    c = self.client
    if interaction.channel.id in c.chess_games or c.chess_busy(
        self.challenger.id
    ):
      await interaction.response.send_message(
          "فيه لعبة شغالة دلوقتي، استنوها تخلص.", ephemeral=True
      )
      return
    self.stop()
    await interaction.response.edit_message(
        content="✅ التحدي اتقبل!", view=None
    )
    white, black = random.sample([self.challenger, self.opponent], 2)
    game = ChessGame(c, interaction.channel, white, black)
    try:
      await game.start()
    except discord.HTTPException as e:
      print(f"Chess start error: {e!r}")

  @discord.ui.button(label="رفض", emoji="❌", style=discord.ButtonStyle.danger)
  async def decline(self, interaction: discord.Interaction, button):
    if interaction.user.id not in (self.opponent.id, self.challenger.id):
      await interaction.response.send_message(
          "التحدي ده مش ليك.", ephemeral=True
      )
      return
    self.stop()
    who = interaction.user.display_name
    await interaction.response.edit_message(
        content=f"❌ {who} لغى التحدي.", view=None
    )


class MyClient(discord.Client):

  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self.http_session: aiohttp.ClientSession | None = None
    self.channel_chats: dict[int, list[dict]] = {}
    self.user_warnings: dict[int, dict[int, int]] = {}
    self.spam_tracker: dict[tuple[int, int], list[float]] = {}
    self.last_messages: dict[tuple[int, int], tuple[str, int]] = {}
    self.joins: dict[int, list[float]] = {}
    self.nukes: dict[tuple[int, int, bool], list[float]] = {}
    self.created: dict[tuple[int, int], list[tuple[float, str, int]]] = {}
    self.providers: list[dict] = build_providers()
    self.cooldowns: dict[str, float] = {}
    self.active_id: str | None = None
    self.usage: dict = load_usage()
    self.pinned_id: str | None = self.usage.get("_pinned")
    self.chess_games: dict[int, ChessGame] = {}
    self.profanity_on: dict[int, bool] = {}
    for k, v in (self.usage.get("_profanity") or {}).items():
      if str(k).isdigit():
        self.profanity_on[int(k)] = bool(v)
    if self.pinned_id not in [p["id"] for p in self.providers]:
      self.pinned_id = None
    self.tree = app_commands.CommandTree(self)

  async def setup_hook(self):
    self.http_session = aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=60)
    )
    await self.tree.sync()

  async def close(self):
    if self.http_session and not self.http_session.closed:
      await self.http_session.close()
    await super().close()

  async def on_ready(self):
    print(f"Logged on as {self.user}!")

  # ===== الحماية =====

  async def check_spam(self, message: discord.Message) -> bool:
    if message.author.guild_permissions.manage_messages:
      return False
    key = (message.channel.id, message.author.id)
    fast = hit(self.spam_tracker, key, SPAM_WINDOW_SECONDS) >= SPAM_MAX_MESSAGES

    text = normalize_arabic_text(message.content.strip())
    count = 0
    if text:
      previous, count = self.last_messages.get(key, ("", 0))
      count = count + 1 if text == previous else 1
      self.last_messages[key] = (text, count)

    if not fast and count < DUPLICATE_SPAM_LIMIT:
      return False

    self.spam_tracker.pop(key, None)
    self.last_messages.pop(key, None)
    try:
      await message.delete()
    except discord.HTTPException:
      pass
    try:
      await message.author.timeout(
          timedelta(minutes=SPAM_TIMEOUT_MINUTES), reason="إسبام"
      )
    except discord.HTTPException:
      pass
    await message.channel.send(
        f"{message.author.mention} هدي اللعب شوية، الإسبام مرفوض.",
        delete_after=8,
    )
    return True

  async def filter_message(self, message: discord.Message) -> bool:
    """روابط سيرفرات ومنشن جماعي، وفلتر الشتايم لو متفعّل بـ $505$."""
    content = message.content

    if self.profanity_on.get(message.guild.id) and contains_profanity(content):
      try:
        await message.delete()
      except discord.HTTPException:
        pass
      try:
        await message.author.timeout(
            timedelta(minutes=PROFANITY_TIMEOUT_MINUTES), reason="ألفاظ مسيئة"
        )
      except discord.HTTPException:
        pass
      await message.channel.send(
          f"{message.author.mention} الألفاظ دي ممنوعة هنا،"
          f" تايم أوت {PROFANITY_TIMEOUT_MINUTES} دقايق.",
          delete_after=8,
      )
      return True

    if not BLOCK_INVITES_AND_MASS_MENTIONS:
      return False
    if message.author.guild_permissions.manage_messages:
      return False
    mentions = len(message.mentions) + len(message.role_mentions)
    if INVITE_RE.search(content):
      reason = "نشر رابط سيرفر"
    elif (
        mentions >= MAX_MENTIONS
        or "@everyone" in content
        or "@here" in content
    ):
      reason = "منشن جماعي"
    else:
      return False

    try:
      await message.delete()
    except discord.HTTPException:
      pass
    await self.add_warning_and_reply(message.author, message.channel, reason)
    return True

  async def toggle_profanity(self, message: discord.Message):
    guild_id = message.guild.id
    now_on = not self.profanity_on.get(guild_id, False)
    self.profanity_on[guild_id] = now_on
    self.usage["_profanity"] = {
        str(k): v for k, v in self.profanity_on.items()
    }
    save_usage(self.usage)
    if now_on:
      text = (
          "🛡️ فلتر الشتايم اشتغل: أي كلمة ممنوعة هتتمسح وصاحبها ياخد تايم"
          f" {PROFANITY_TIMEOUT_MINUTES} دقايق. اكتب $505$ تاني عشان يقفل."
      )
      if not BAD_WORDS:
        text += "\n⚠️ قايمة BAD_WORDS فاضية، ضيف كلمات في الكود وإلا مش هيمسك حاجة."
    else:
      text = "🔕 فلتر الشتايم اتقفل."
    await message.reply(text, mention_author=False)

  async def on_message_edit(self, before, after):
    if (
        isinstance(after.author, discord.Member)
        and not after.author.bot
        and before.content != after.content
    ):
      await self.filter_message(after)

  async def on_member_join(self, member: discord.Member):
    # Anti-Raid
    if hit(self.joins, member.guild.id, RAID_SECONDS) >= RAID_JOINS:
      try:
        await member.timeout(timedelta(minutes=10), reason="Anti-Raid")
      except discord.HTTPException:
        pass

  async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry):
    # Anti-Nuke: حذف/حظر بكثرة، أو إنشاء رومات/رتب/ويب هوكس بكثرة
    A = discord.AuditLogAction
    destructive = (A.ban, A.kick, A.channel_delete, A.role_delete)
    creative = (A.channel_create, A.role_create, A.webhook_create)
    guild = entry.guild
    if entry.user_id is None or entry.action not in destructive + creative:
      return
    if entry.user_id in (guild.owner_id, self.user.id) or (
        entry.user_id in TRUSTED_IDS
    ):
      return

    creating = entry.action in creative
    now = time.monotonic()
    if creating and entry.target is not None and entry.action != A.webhook_create:
      kind = "channel" if entry.action == A.channel_create else "role"
      items = [
          x for x in self.created.get((guild.id, entry.user_id), [])
          if now - x[0] <= NUKE_SECONDS * 2
      ]
      items.append((now, kind, entry.target.id))
      self.created[(guild.id, entry.user_id)] = items

    key = (guild.id, entry.user_id, creating)
    limit = NUKE_CREATE_LIMIT if creating else NUKE_ACTIONS
    if hit(self.nukes, key, NUKE_SECONDS) < limit:
      return
    self.nukes.pop(key, None)
    await self.stop_attacker(guild, entry.user_id)

  async def stop_attacker(self, guild: discord.Guild, user_id: int):
    punished = "فشل"
    try:
      member = guild.get_member(user_id) or await guild.fetch_member(user_id)
      if member.bot:
        await member.ban(reason="Anti-Nuke")
        punished = "اتحظر"
      else:
        roles = [r for r in member.roles if r.is_assignable()]
        await member.remove_roles(*roles, reason="Anti-Nuke")
        punished = "اتشالت رتبه"
    except discord.HTTPException as e:
      print(f"Anti-Nuke Error: {e!r}")

    # تنضيف الرومات والرتب اللي اتعملت في الهجمة
    now = time.monotonic()
    cleaned = 0
    for t, kind, obj_id in self.created.pop((guild.id, user_id), []):
      if now - t > NUKE_SECONDS * 2:
        continue
      target = guild.get_channel(obj_id) if kind == "channel" else guild.get_role(obj_id)
      if target:
        try:
          await target.delete(reason="Anti-Nuke: تنضيف")
          cleaned += 1
        except discord.HTTPException:
          pass

    channel = guild.system_channel
    if channel:
      try:
        await channel.send(
            f"🚨 Anti-Nuke: لقيت نشاط تخريبي من <@{user_id}> ({punished})"
            f" ومسحت {cleaned} عنصر اتعمل في الهجمة.",
            allowed_mentions=discord.AllowedMentions.none(),
        )
      except discord.HTTPException:
        pass

  # ===== أوامر الشات =====

  async def run_command(self, message: discord.Message) -> bool:
    words = message.content.split()
    if not words:
      return False
    guild, author = message.guild, message.author
    perms = message.channel.permissions_for(author)

    phrase = " ".join(words)
    if phrase in ("قفل الشات", "فتح الشات"):
      if not perms.manage_channels:
        await say(message, "معندكش صلاحية.")
        return True
      locking = phrase == "قفل الشات"
      overwrite = message.channel.overwrites_for(guild.default_role)
      overwrite.send_messages = False if locking else None
      await message.channel.set_permissions(
          guild.default_role, overwrite=overwrite
      )
      await say(message, "🔒 الشات اتقفل." if locking else "🔓 الشات اتفتح.")
      return True

    cmd = words[0]
    if cmd not in MEMBER_COMMANDS or len(words) < 2:
      return False
    match = TARGET_RE.fullmatch(words[1])
    if not match:
      return False  # كلام عادي زي "بان عليك"
    if not getattr(perms, MEMBER_COMMANDS[cmd]):
      await say(message, "معندكش صلاحية.")
      return True

    user_id = int(match.group(1) or match.group(2))
    rest = words[2:]

    if cmd == "انبان":
      await guild.unban(discord.Object(id=user_id))
      await say(message, "اتفك البان.")
      return True

    member = guild.get_member(user_id) or await guild.fetch_member(user_id)
    warnings = self.user_warnings.setdefault(message.channel.id, {})

    if cmd == "انذارات":
      await say(message, f"إنذاراته: {warnings.get(member.id, 0)}")
      return True
    if cmd == "حذف_انذار":
      warnings[member.id] = max(warnings.get(member.id, 0) - 1, 0)
      await say(message, f"اتمسح إنذار، الباقي: {warnings[member.id]}")
      return True

    if not can_punish(author, member):
      await say(message, "مينفعش تعمل كده مع العضو ده.")
      return True

    minutes = 10
    if cmd == "تايم" and rest and rest[0].isdecimal():
      minutes = min(max(int(rest.pop(0)), 1), 40320)
    reason = " ".join(rest) or f"بأمر من {author}"

    if cmd == "بان":
      await member.ban(reason=reason)
      await say(message, f"{member.display_name} خد بان.")
    elif cmd == "تايم":
      await member.timeout(timedelta(minutes=minutes), reason=reason)
      await say(message, f"{member.display_name} تايم {minutes} دقيقة.")
    elif cmd == "انتايم":
      await member.timeout(None, reason=reason)
      await say(message, f"اتفك التايم عن {member.display_name}.")
    elif cmd == "وارن":
      await self.add_warning_and_reply(member, message.channel, reason)
    return True

  async def add_warning_and_reply(
      self,
      member: discord.abc.User,
      channel: discord.abc.Messageable,
      reason: str = "مخالفة قوانين الشات",
  ) -> int:
    channel_id = getattr(channel, "id", 0)
    warnings = self.user_warnings.setdefault(channel_id, {})
    count = warnings.get(member.id, 0) + 1
    warnings[member.id] = count

    speaker_name = getattr(member, "display_name", None) or member.name
    timeout_note = (
        f"ده الإنذار رقم {count} من {WARNING_LIMIT}، وهياخد تايم أوت تلقائي."
        if count >= WARNING_LIMIT
        else f"ده الإنذار رقم {count} من {WARNING_LIMIT}."
    )

    fallback = (
        f"يا {speaker_name}، خدت إنذار ({count}/{WARNING_LIMIT}) بسبب: {reason}"
    )

    reply_text = fallback
    if self.providers and self.http_session:
      prompt = (
          f"العضو [{speaker_name}] خد إنذار بسبب ({reason}). اكتب تحذير قصير"
          f" ومباشر بلهجة عباس المصرية من غير وعظ ممل ولا خطابة، ووضّح إن"
          f" {timeout_note}"
      )
      try:
        generated = await self.generate(
            bot_e,
            [{"role": "user", "parts": [{"text": prompt}]}],
            temperature=0.7,
        )
        if generated:
          reply_text = generated
      except Exception as e:
        print(f"Warning AI Error: {repr(e)}")

    try:
      await channel.send(f"{member.mention} {reply_text}")
    except discord.HTTPException:
      pass

    if count >= WARNING_LIMIT and isinstance(member, discord.Member):
      try:
        until = discord.utils.utcnow() + timedelta(
            minutes=SPAM_TIMEOUT_MINUTES
        )
        await member.timeout(
            until, reason=f"تجاوز حد الإنذارات ({WARNING_LIMIT})"
        )
        warnings.pop(member.id, None)
      except (discord.Forbidden, discord.HTTPException):
        pass

    return count

  async def call_provider(
      self,
      p: dict,
      system: str,
      contents: list[dict],
      media_parts: list[dict] | None,
      temperature: float,
  ) -> tuple[str, int]:
    if p["kind"] == "gemini":
      url = (
          "https://generativelanguage.googleapis.com/v1beta/models/"
          f"{p['model']}:generateContent"
      )
      payload = {
          "systemInstruction": {"parts": [{"text": system}]},
          "contents": contents,
          "generationConfig": {"temperature": temperature, "topP": 0.9},
      }
      headers = {"x-goog-api-key": p["key"]}
    else:
      messages = [{"role": "system", "content": system}]
      for i, item in enumerate(contents):
        text = " ".join(
            x["text"] for x in item["parts"] if "text" in x
        )
        role = "assistant" if item["role"] == "model" else "user"
        if i == len(contents) - 1 and media_parts:
          content = [{"type": "text", "text": text}]
          for m in media_parts:
            d = m["inlineData"]
            if d["mimeType"].startswith("image/"):
              content.append({
                  "type": "image_url",
                  "image_url": {
                      "url": f"data:{d['mimeType']};base64,{d['data']}"
                  },
              })
          messages.append({"role": role, "content": content})
        else:
          messages.append({"role": role, "content": text})
      url = f"{p['base']}/chat/completions"
      payload = {
          "model": p["model"],
          "messages": messages,
          "temperature": temperature,
      }
      headers = {"Authorization": f"Bearer {p['key']}"}

    try:
      async with self.http_session.post(
          url, json=payload, headers=headers
      ) as resp:
        try:
          data = await resp.json(content_type=None)
        except ValueError:
          data = {}
        status = resp.status
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
      raise ProviderError(f"مشكلة اتصال ({type(e).__name__})")

    if status != 200:
      err = data.get("error", {}) if isinstance(data, dict) else {}
      msg = err.get("message", "") if isinstance(err, dict) else str(err)
      quota = status in (402, 429) or "quota" in msg.lower()
      raise ProviderError(f"HTTP {status}: {msg}", quota=quota)

    if p["kind"] == "gemini":
      candidates = data.get("candidates") or []
      parts = (
          candidates[0].get("content", {}).get("parts", [])
          if candidates
          else []
      )
      text = "".join(x.get("text", "") for x in parts).strip()
      tokens = data.get("usageMetadata", {}).get("totalTokenCount", 0)
    else:
      choices = data.get("choices") or []
      text = (
          (choices[0].get("message", {}).get("content") or "").strip()
          if choices
          else ""
      )
      tokens = data.get("usage", {}).get("total_tokens", 0)
    return text, int(tokens or 0)

  def ordered_providers(self) -> list[dict]:
    if not self.pinned_id:
      return list(self.providers)
    first = [p for p in self.providers if p["id"] == self.pinned_id]
    return first + [p for p in self.providers if p["id"] != self.pinned_id]

  async def generate(
      self,
      system: str,
      contents: list[dict],
      media_parts: list[dict] | None = None,
      temperature: float = 0.85,
      notify: discord.abc.Messageable | None = None,
  ) -> str:
    if not self.http_session or not self.providers:
      raise RuntimeError("مفيش مزود ذكاء اصطناعي متظبط")

    has_media = bool(media_parts)
    candidates = [
        p for p in self.ordered_providers() if p["vision"] or not has_media
    ]
    if not candidates:
      raise RuntimeError("مفيش مزود بيفهم الصور والصوت")

    now = time.monotonic()
    failed: list[tuple[dict, ProviderError]] = []
    for p in candidates:
      if self.cooldowns.get(p["id"], 0) > now:
        continue
      try:
        text, tokens = await self.call_provider(
            p, system, contents, media_parts, temperature
        )
      except ProviderError as e:
        wait = QUOTA_COOLDOWN if e.quota else ERROR_COOLDOWN
        self.cooldowns[p["id"]] = time.monotonic() + wait
        failed.append((p, e))
        print(f"Provider {p['name']} failed: {e}")
        continue

      add_usage(self.usage, p["id"], tokens)
      # رسالة الصور بتتحل بمزود يفهمها مرة واحدة، والشغال بيفضل زي ما هو
      if not has_media or failed:
        if notify and p["id"] != self.active_id:
          try:
            if failed:
              bad, err = failed[-1]
              why = "التوكنز خلصت" if err.quota else "فيه مشكلة"
              await notify.send(
                  f"⚠️ {bad['name']} {why}، حولت على **{p['name']}**."
              )
            elif self.active_id is not None:
              await notify.send(f"✅ رجعت لـ **{p['name']}**.")
          except discord.HTTPException:
            pass
      if not has_media:
        self.active_id = p["id"]
      return text
    raise RuntimeError("كل مزودات الذكاء الاصطناعي واقفة دلوقتي")

  def model_report(self) -> str:
    if not self.providers:
      return "مفيش مزود ذكاء اصطناعي متظبط."
    now = time.monotonic()
    ordered = self.ordered_providers()
    ready = [p for p in ordered if self.cooldowns.get(p["id"], 0) <= now]
    lines = []
    if ready:
      lines.append(f"🤖 الشغال دلوقتي: **{ready[0]['name']}** (`{ready[0]['model']}`)")
    else:
      lines.append("⛔ كل المزودات واقفة مؤقتاً.")
    lines.append(
        "📌 مثبّت يدوياً" if self.pinned_id else "⚙️ الاختيار تلقائي"
    )
    lines.append("الترتيب: " + " ← ".join(p["name"] for p in ordered))
    vision = [p["name"] for p in ordered if p["vision"]]
    lines.append("الصور والصوت بتروح لـ: " + (" / ".join(vision) or "مفيش"))
    return "\n".join(lines)

  async def handle_switch(self, message: discord.Message, content: str):
    author = message.author
    if not (
        isinstance(author, discord.Member)
        and (
            author.guild_permissions.administrator
            or author.guild_permissions.manage_guild
        )
    ):
      await message.reply("الأمر ده للأدمن بس.", mention_author=False)
      return
    names = " | ".join(p["name"] for p in self.providers)
    parts = content.split(maxsplit=1)
    if len(parts) < 2:
      await message.reply(
          f"اكتب الأمر واسم الموديل.\nالمتاح: {names} | تلقائي",
          mention_author=False,
      )
      return
    wanted = parts[1].strip().lower()
    if wanted in ("تلقائي", "auto"):
      self.pinned_id = None
      text = "رجعت للاختيار التلقائي."
    else:
      match = next(
          (p for p in self.providers
           if wanted in (p["name"].lower(), p["id"])),
          None,
      )
      if not match:
        await message.reply(
            f"مفيش موديل بالاسم ده.\nالمتاح: {names} | تلقائي",
            mention_author=False,
        )
        return
      self.pinned_id = match["id"]
      self.active_id = match["id"]
      self.cooldowns.pop(match["id"], None)
      text = f"اتبدّلت على **{match['name']}**، وهيفضل هو الأول لحد ما تغيّره."
    self.usage["_pinned"] = self.pinned_id
    save_usage(self.usage)
    await message.reply(text, mention_author=False)

  def usage_report(self) -> str:
    if not self.providers:
      return "مفيش مزود ذكاء اصطناعي متظبط."
    now = time.monotonic()
    lines = ["📊 **رصيد التوكنز** (العد اليومي بتوقيت UTC)"]
    current = None
    for p in self.ordered_providers():
      entry = self.usage.get(p["id"], {})
      today = entry.get("today", 0) if entry.get("date") == today_utc() else 0
      total = entry.get("total", 0)
      if p["limit"]:
        left = f"{max(p['limit'] - today, 0):,} من {p['limit']:,}"
      else:
        left = "مش محدد (ظبط TOKEN_LIMIT)"
      busy = " ⏸️ واقف مؤقتاً" if self.cooldowns.get(p["id"], 0) > now else ""
      if current is None and not busy:
        current = p["name"]
      lines.append(
          f"• **{p['name']}**: استهلكت النهاردة {today:,} | الباقي: {left} |"
          f" الإجمالي {total:,}{busy}"
      )
    if current:
      lines.append(f"الشغال دلوقتي: **{current}**")
    return "\n".join(lines)

  def chess_busy(self, user_id: int) -> bool:
    return any(user_id in g.player_ids for g in self.chess_games.values())

  async def chess_command(self, message: discord.Message, content: str):
    if not message.guild:
      await message.reply("الشطرنج بيشتغل في السيرفر بس.", mention_author=False)
      return
    tokens = [normalize_arabic_text(x) for x in content.split()[1:]]
    author = message.author
    mentioned = [m for m in message.mentions if m.id != author.id]
    humans = [m for m in mentioned if not m.bot]
    other_bots = [m for m in mentioned if m.bot and m != self.user]
    bot_mentioned = self.user in message.mentions
    wants_ai = bot_mentioned or any(
        t in ("ذكاء", "الذكاء", "عباس", "بوت", "ai", "كمبيوتر") for t in tokens
    )

    if not tokens and not message.mentions:
      await message.reply(CHESS_HELP, mention_author=False)
      return
    if other_bots:
      await message.reply("مينفعش تلعب ضد بوت تاني.", mention_author=False)
      return
    if message.channel.id in self.chess_games:
      await message.reply(
          "فيه لعبة شطرنج شغالة في الروم دي، استنوها تخلص.",
          mention_author=False,
      )
      return
    if self.chess_busy(author.id):
      await message.reply("إنت في لعبة تانية شغالة.", mention_author=False)
      return

    try:
      if humans:
        opp = humans[0]
        if self.chess_busy(opp.id):
          await message.reply(
              f"{opp.display_name} في لعبة شغالة دلوقتي.", mention_author=False
          )
          return
        view = ChessChallengeView(self, author, opp)
        view.message = await message.channel.send(
            f"♟️ {opp.mention} **{author.display_name}** بيتحداك في شطرنج!"
            " تقبل؟",
            view=view,
            allowed_mentions=discord.AllowedMentions(users=[opp]),
        )
        return

      if wants_ai:
        level = 2
        for t in tokens:
          if t in CHESS_LEVELS:
            level = CHESS_LEVELS[t]
        human_black = "اسود" in tokens
        white = None if human_black else author
        black = author if human_black else None
        await ChessGame(
            self, message.channel, white, black, ai_level=level
        ).start()
        return
    except discord.HTTPException as e:
      print(f"Chess command error: {e!r}")
      await message.reply(
          "معرفتش أبدأ اللعبة. اتأكد إن البوت عنده صلاحية Send Messages و"
          " Embed Links و Attach Files في الروم.",
          mention_author=False,
      )
      return

    if message.author in message.mentions and not mentioned:
      await message.reply("مينفعش تلعب ضد نفسك 😄", mention_author=False)
      return
    await message.reply(CHESS_HELP, mention_author=False)

  async def ask_ai(
      self,
      channel: discord.abc.Messageable,
      prompt_text: str,
      media_parts: list[dict] | None = None,
      media_labels: list[str] | None = None,
  ) -> str:
    if not self.providers or not self.http_session:
      return "مفيش مفتاح API متظبط أو الاتصال مش جاهز."

    channel_id = channel.id
    history = self.channel_chats.setdefault(channel_id, [])
    summary_suffix = f" [مرفق: {', '.join(media_labels)}]" if media_labels else ""
    history.append(
        {"role": "user", "parts": [{"text": f"{prompt_text}{summary_suffix}"}]}
    )
    history = trim_history(history)
    self.channel_chats[channel_id] = history

    request_contents = [dict(item) for item in history]
    current_parts: list[dict] = [{"text": prompt_text}]
    if media_parts:
      current_parts.extend(media_parts)
    request_contents[-1] = {"role": "user", "parts": current_parts}

    try:
      reply = await self.generate(
          bot_e, request_contents, media_parts, 0.85, notify=channel
      )
    except Exception:
      history.pop()
      raise

    if not reply:
      history.pop()
      return "مقدرتش أطلع إجابة للسؤال ده."

    history.append({"role": "model", "parts": [{"text": reply}]})
    self.channel_chats[channel_id] = trim_history(history)
    return reply

  async def on_message(self, message: discord.Message):
    if message.author.bot:
      return

    content = (message.content or "").strip()

    # الحماية وأوامر الشات (داخل السيرفر بس)
    if message.guild and isinstance(message.author, discord.Member):
      if content == "$505$" and message.author.id == message.guild.owner_id:
        await self.toggle_profanity(message)
        return
      if await self.check_spam(message):
        return
      if await self.filter_message(message):
        return
      try:
        if await self.run_command(message):
          return
      except discord.NotFound:
        await say(message, "مش لاقي العضو أو البان ده.")
        return
      except discord.HTTPException:
        await say(message, "مقدرتش أنفذ، راجع صلاحيات ورتبة البوت.")
        return

    # إيستر إيج مباشر: أكبر طيز في العالم
    if "اكبر طيز في العالم" in content or "أكبر طيز في العالم" in content:
      await message.reply("طيز عباس", mention_author=False)
      return

    if content in ("الرصيد", "رصيد", "!الرصيد", "عباس الرصيد"):
      await message.reply(self.usage_report(), mention_author=False)
      return

    if content.split(maxsplit=1)[:1] == ["شطرنج"]:
      await self.chess_command(message, content)
      return

    if content in ("الموديل", "مين الشغال"):
      await message.reply(self.model_report(), mention_author=False)
      return

    if content.split(maxsplit=1)[:1] == ["!تبديل_الذكاء_الاصطناعي"]:
      await self.handle_switch(message, content)
      return

    if content == "!reset_abbass":
      self.channel_chats.pop(message.channel.id, None)
      await message.reply(
          "مسحت ذاكرة الروم دي، نبدأ من جديد.", mention_author=False
      )
      return

    if content.startswith("مين عمك"):
      await message.channel.send("باسل")
      return
    elif content.startswith("مين الملكه"):
      await message.channel.send("مي💅🏻")
      return
    elif content.startswith("one"):
      await message.add_reaction("1\uFE0F\u20E3")
      return

    is_dm = isinstance(message.channel, discord.DMChannel)
    is_prefix = content.startswith("عباس ") or content == "عباس"
    is_mentioned = self.user in message.mentions if self.user else False

    is_reply_to_bot = False
    replied_context = ""
    if message.reference and message.reference.message_id:
      try:
        ref_msg = await message.channel.fetch_message(
            message.reference.message_id
        )
        is_reply_to_bot = ref_msg.author == self.user
        if ref_msg.content:
          ref_author = ref_msg.author.display_name or ref_msg.author.name
          replied_context = f" (رداً على [{ref_author}]: {ref_msg.content[:200]})"
      except (discord.NotFound, discord.Forbidden):
        pass

    random_chime_in = (
        (not is_dm) and bool(content) and (random.random() < 0.05)
    )

    if not (
        is_dm or is_prefix or is_mentioned or is_reply_to_bot or random_chime_in
    ):
      return

    question = content
    if content.startswith("عباس "):
      question = content[5:].strip()
    elif content == "عباس":
      question = ""

    if self.user:
      question = (
          question.replace(f"<@{self.user.id}>", "")
          .replace(f"<@!{self.user.id}>", "")
          .strip()
      )

    question, custom_emojis = parse_custom_emojis(question)
    custom_emoji_note = (
        f" [استخدم إيموجيات مخصصة: {', '.join(custom_emojis)}]"
        if custom_emojis
        else ""
    )

    media_parts, media_labels = (
        await extract_media_parts(self.http_session, message)
        if self.http_session
        else ([], [])
    )

    sticker_note = ""
    if message.stickers:
      sticker_names = ", ".join(s.name for s in message.stickers)
      sticker_note = f" [بعت استيكر: {sticker_names}]"

    if (
        not question
        and not media_parts
        and not sticker_note
        and not custom_emoji_note
    ):
      await message.channel.send("اكتب سؤالك أو ابعت صورة/صوت/فيديو.")
      return

    if not question:
      if media_labels:
        question = (
            f"اقرأ أو اسمع أو شوف المحتوى المرفق ({', '.join(media_labels)})"
            " ورد بوضوح ودقة."
        )
      elif custom_emojis or sticker_note:
        question = "علّق باختصار على الإيموجي أو الاستيكر."
      else:
        question = "علّق باختصار."

    if random_chime_in and not (
        is_dm or is_prefix or is_mentioned or is_reply_to_bot
    ):
      question = (
          "(الناس بتتكلم في الشات وحد قال الجملة دي، ادخل بتعليق قصير وعفوي"
          f" كأنك قاعد معاهم): {question}"
      )

    speaker_name = message.author.display_name or message.author.name
    tagged_question = (
        f"[{speaker_name}]: {question}{replied_context}{sticker_note}{custom_emoji_note}"
    )

    async with message.channel.typing():
      try:
        reply = await self.ask_ai(
            message.channel,
            tagged_question,
            media_parts=media_parts,
            media_labels=media_labels,
        )

        lower_q = question.lower()
        try:
          if any(k in lower_q for k in ["تمام", "صح", "اتفق", "موافق"]):
            await message.add_reaction("👍")
          elif any(k in lower_q for k in ["غلط", "مستحيل", "لا", "لأ"]):
            await message.add_reaction("❌")
          elif media_parts and random.random() < 0.4:
            await message.add_reaction("👀")
        except discord.HTTPException:
          pass

        for i in range(0, len(reply), 2000):
          await message.channel.send(reply[i : i + 2000])
      except Exception as e:
        print(f"Gemini Error Details: {repr(e)}")
        await message.channel.send(
            f"حصلت مشكلة في الاتصال ({type(e).__name__})، جرب تاني."
        )


intents = discord.Intents.default()
intents.message_content = True
intents.members = True
client = MyClient(intents=intents)


@client.tree.command(name="بان", description="حظر عضو من السيرفر")
@app_commands.describe(member="العضو المطلوب حظره", reason="السبب")
@app_commands.guild_only()
@app_commands.checks.has_permissions(ban_members=True)
async def ban_cmd(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "مخالفة القوانين",
):
  if not can_punish(interaction.user, member):
    await interaction.response.send_message(
        "مينفعش تعمل كده مع العضو ده.", ephemeral=True
    )
    return
  await member.ban(reason=reason)
  await interaction.response.send_message(
      f"تم حظر **{member.display_name}** | السبب: {reason}"
  )


@client.tree.command(name="فك_البان", description="فك الحظر عن مستخدم بالـ ID")
@app_commands.describe(user_id="آي دي المستخدم المحظور", reason="السبب")
@app_commands.guild_only()
@app_commands.checks.has_permissions(ban_members=True)
async def unban_cmd(
    interaction: discord.Interaction,
    user_id: str,
    reason: str = "فك الحظر",
):
  try:
    parsed_id = int(user_id.strip())
  except ValueError:
    await interaction.response.send_message(
        "اكتب ID صحيح بالأرقام بس.", ephemeral=True
    )
    return
  try:
    await interaction.guild.unban(discord.Object(id=parsed_id), reason=reason)
    await interaction.response.send_message(
        f"تم فك الحظر عن المستخدم `{parsed_id}` | السبب: {reason}"
    )
  except discord.NotFound:
    await interaction.response.send_message(
        "المستخدم ده مش محظور أصلاً.", ephemeral=True
    )


@client.tree.command(name="تايم", description="إعطاء تايم أوت لعضو بالدقائق")
@app_commands.describe(member="العضو", minutes="المدة بالدقائق", reason="السبب")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout_cmd(
    interaction: discord.Interaction,
    member: discord.Member,
    minutes: app_commands.Range[int, 1, 40320] = 10,
    reason: str = "تهدئة اللعب شوية",
):
  if not can_punish(interaction.user, member):
    await interaction.response.send_message(
        "مينفعش تعمل كده مع العضو ده.", ephemeral=True
    )
    return
  await member.timeout(timedelta(minutes=minutes), reason=reason)
  await interaction.response.send_message(
      f"تم إعطاء **{member.display_name}** تايم أوت لمدة **{minutes}** دقيقة"
      f" | السبب: {reason}"
  )


@client.tree.command(name="فك_التايم", description="إزالة التايم أوت عن عضو")
@app_commands.describe(member="العضو", reason="السبب")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def untimeout_cmd(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "إنهاء التايم أوت",
):
  if not can_punish(interaction.user, member):
    await interaction.response.send_message(
        "مينفعش تعمل كده مع العضو ده.", ephemeral=True
    )
    return
  await member.timeout(None, reason=reason)
  await interaction.response.send_message(
      f"تم فك التايم أوت عن **{member.display_name}** | السبب: {reason}"
  )


@client.tree.command(name="وارن", description="إعطاء إنذار لعضو في الروم")
@app_commands.describe(member="العضو المطلوب إنذاره", reason="سبب الإنذار")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def warn_cmd(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "مخالفة القوانين",
):
  if not can_punish(interaction.user, member):
    await interaction.response.send_message(
        "مينفعش تعمل كده مع العضو ده.", ephemeral=True
    )
    return
  await interaction.response.defer()
  count = await client.add_warning_and_reply(
      member, interaction.channel, reason=reason
  )
  await interaction.followup.send(
      f"تم تسجيل الإنذار رقم **{count}/{WARNING_LIMIT}** على"
      f" **{member.display_name}**."
  )


@client.tree.command(
    name="حذف_انذار", description="حذف إنذار أو تصفير إنذارات عضو"
)
@app_commands.describe(
    member="العضو", reset_all="تصفير كل الإنذارات بدلاً من حذف واحد"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def remove_warn_cmd(
    interaction: discord.Interaction,
    member: discord.Member,
    reset_all: bool = False,
):
  warnings = client.user_warnings.setdefault(interaction.channel_id, {})
  current = warnings.get(member.id, 0)

  if current <= 0:
    await interaction.response.send_message(
        f"**{member.display_name}** معندوش إنذارات في الروم دي.",
        ephemeral=True,
    )
    return

  if reset_all or current == 1:
    warnings.pop(member.id, None)
    await interaction.response.send_message(
        f"تم تصفير إنذارات **{member.display_name}**."
    )
  else:
    warnings[member.id] = current - 1
    await interaction.response.send_message(
        f"تم حذف إنذار واحد من **{member.display_name}**؛ المتبقي:"
        f" **{warnings[member.id]}/{WARNING_LIMIT}**."
    )


@client.tree.command(
    name="الانذارات", description="معرفة عدد إنذارات عضو في الروم الحالية"
)
@app_commands.describe(member="العضو")
@app_commands.guild_only()
async def warnings_count_cmd(
    interaction: discord.Interaction, member: discord.Member
):
  count = client.user_warnings.get(interaction.channel_id, {}).get(member.id, 0)
  await interaction.response.send_message(
      f"إنذارات **{member.display_name}** في الروم دي:"
      f" **{count}/{WARNING_LIMIT}**.",
      ephemeral=True,
  )


@client.tree.command(
    name="تصفير_الذاكرة", description="مسح سجل الذاكرة للروم الحالية"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_messages=True)
async def clear_memory_cmd(interaction: discord.Interaction):
  client.channel_chats.pop(interaction.channel_id, None)
  await interaction.response.send_message(
      "تم مسح ذاكرة الروم الحالية.", ephemeral=True
  )


@client.tree.command(name="طيز", description="أمر إيستر إيج عشوائي")
async def taz_cmd(interaction: discord.Interaction):
  await interaction.response.send_message(random.choice(TAZ_RANDOM_OUTCOMES))


async def set_lock(interaction: discord.Interaction, locked: bool):
  if not isinstance(interaction.channel, discord.TextChannel):
    await interaction.response.send_message(
        "الأمر ده بيشتغل في رومات النصوص بس.", ephemeral=True
    )
    return
  role = interaction.guild.default_role
  overwrite = interaction.channel.overwrites_for(role)
  overwrite.send_messages = False if locked else None
  await interaction.channel.set_permissions(role, overwrite=overwrite)
  await interaction.response.send_message(
      "🔒 تم قفل الكتابة في الروم." if locked
      else "🔓 تم فتح الكتابة في الروم."
  )


@client.tree.command(name="قفل", description="قفل الكتابة في الروم الحالية")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def lock_cmd(interaction: discord.Interaction):
  await set_lock(interaction, True)


@client.tree.command(name="فتح", description="فتح الكتابة في الروم الحالية")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock_cmd(interaction: discord.Interaction):
  await set_lock(interaction, False)


@client.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
):
  if isinstance(error, app_commands.MissingPermissions):
    msg = "معندكش صلاحية تعمل الأمر ده."
  else:
    msg = f"حصل خطأ في تنفيذ الأمر: {error}"
  if interaction.response.is_done():
    await interaction.followup.send(msg, ephemeral=True)
  else:
    await interaction.response.send_message(msg, ephemeral=True)


async def handle(request):
  return web.Response(text="Bot is alive!")


async def start_server():
  app = web.Application()
  app.router.add_get("/", handle)
  runner = web.AppRunner(app)
  await runner.setup()
  port = int(os.environ.get("PORT", 8080))
  site = web.TCPSite(runner, "0.0.0.0", port)
  await site.start()


async def main():
  await start_server()
  await client.start(DISCORD_TOKEN)


asyncio.run(main())
