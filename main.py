"""SUBAH STUDIO bot — تاجر السبح Discord server bot.

Features:
- /setup-server  : creates all roles, categories and channels (idempotent)
- /post-rules, /post-welcome, /ticket-panel
- Welcome message + auto role on join
- Ticket system with buttons (5 types), close button, transcript log
- Basic protection: invite-link & spam filter, mod log
- /ping, /server, /userinfo, /clear

Token is read from the DISCORD_TOKEN environment variable only.
Never put the token in code or chat.
"""
import os
import re
import asyncio
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

# ---------- Identity ----------
TEAL_DARK = 0x0B3B45
TEAL = 0x12A5B8
SAND = 0xD9A05B
AMBER = 0xC97B2D
IVORY = 0xF4EDE1

ROLES = [  # (name, colour, hoist) top -> bottom
    ("👑 إدارة عليا", 0xC97B2D, True),
    ("🛡️ إداري", 0x12A5B8, True),
    ("👑 المؤسس", TEAL, True),
    ("🛠️ فريق التطوير", 0x0E7C86, True),
    ("🛡️ المشرفون", 0x2E9E6B, True),
    ("🧪 المختبرون", 0x7C5CBF, True),
    ("🎬 صناع المحتوى", 0xD95763, True),
    ("🚀 الداعمون", 0xE07BB5, True),
    ("📿 تاجر موثّق", SAND, True),
    ("🌴 عضو الواحة", 0x9FB3B8, False),
    ("🔔 إشعارات-التحديثات", None, False),
    ("🔇 مكتوم", 0x555555, False),
]

# category -> [(channel, kind, readonly, hidden)]  kind: text/voice/forum
STRUCTURE = [
    ("╭─ 🌴 ━━ الواحة ━━ 🌴 ─╮", [
        ("👋・الترحيب", "text", True, False),
        ("📜・القوانين", "text", True, False),
        ("📣・الإعلانات", "text", True, False),
    ]),
    ("╭─ 📿 ━━ المجلس ━━ 📿 ─╮", [
        ("💬・المجلس-العام", "text", False, False),
        ("✨・عرض-السبح", "text", False, False),
        ("🎬・مقاطع-وصور", "text", False, False),
        ("🤖・الأوامر", "text", False, False),
        ("🔊・مجلس-الواحة", "voice", False, False),
    ]),
    ("╭─ ⛏️ ━━ البرّ ━━ ⛏️ ─╮", [
        ("🔥・التسريبات-والأخبار", "text", True, False),
        ("💡・الاقتراحات", "forum", False, False),
    ]),
    ("╭─ 🛎️ ━━ الدعم ━━ 🛎️ ─╮", [
        ("🎫・افتح-تذكرة", "text", True, False),
    ]),
    ("╭─ 🔒 ━━ الإدارة ━━ 🔒 ─╮", [
        ("🛡️・الحماية", "text", True, True),
        ("👑・مجلس-الإدارة", "text", False, True),
        ("🧾・سجل-الإشراف", "text", False, True),
        ("🤖・سجل-البوتات", "text", False, True),
    ]),
]

WELCOME_TEXT = (
    "🌴 أهلاً بك في واحة **تاجر السبح** يا {user}!\n"
    "هنا مجتمع SUBAH STUDIO: تسريبات التطوير، الاقتراحات، المسابقات، والدعم.\n"
    "ابدأ من 📜・القوانين، واربط حساب Roblox عشان تاخذ رتبة 📿 تاجر موثّق، "
    "واختر إشعاراتك من 🎭・اختر-رتبك.\n"
    "رحلتك: البرّ ⛏️ ← الورشة 📿 ← الكشك 🏪"
)

RULES = [
    "الاحترام أولاً: لا سب، لا تنمر، لا عنصرية.",
    "ممنوع السبام والروابط والدعوات لسيرفرات ثانية بدون إذن الإدارة.",
    "ممنوع بيع/شراء الحسابات أو Robux أو أي تعامل مالي خارج اللعبة. المزاد داخل اللعبة مخصص للأحجار النادرة فقط.",
    "لا تنتحل شخصية الإدارة أو المطورين، ولا تطلب كلمات مرور أبداً — الإدارة ما تطلبها.",
    "الاقتراحات في 💡・الاقتراحات، والأخطاء في 🐞・بلاغات-الأخطاء، والمشاكل الخاصة في التذاكر.",
    "المحتوى مناسب للجميع: لا محتوى مسيء أو صادم.",
    "قرار المشرف نهائي، والاعتراض يكون بتذكرة بهدوء.",
]

TICKET_TYPES = [
    ("استفسارات", "❓", "عندك سؤال عن اللعبة أو السيرفر؟ اسألنا هنا"),
    ("شكاوي", "📢", "شكوى على لاعب أو مشرف أو مشكلة باللعبة"),
    ("دعم عام", "🛎️", "سؤال أو مشكلة عامة"),
    ("بلاغ عن لاعب", "🚨", "بلّغ عن لاعب مخالف"),
    ("تقديم مختبر", "🧪", "قدّم لتجربة اللعبة قبل الإطلاق"),
    ("تقديم مشرف", "🛡️", "قدّم للإشراف على المجتمع"),
    ("صانع محتوى وشراكة", "🎬", "شراكات وصناعة محتوى"),
]

INVITE_RE = re.compile(r"(discord\.gg|discord\.com/invite|discordapp\.com/invite)/\S+", re.I)


def embed(title, description, colour=TEAL):
    e = discord.Embed(title=title, description=description, colour=colour)
    e.set_footer(text="SUBAH STUDIO | تاجر السبح")
    e.timestamp = datetime.now(timezone.utc)
    return e


def find_channel(guild, fragment):
    for ch in guild.text_channels:
        if fragment in ch.name:
            return ch
    return None


class TicketModal(discord.ui.Modal):
    def __init__(self, label, priority="عادية"):
        super().__init__(title=f"🎫 {label}")
        self.label = label
        self.priority = priority
        self.subject = discord.ui.TextInput(
            label="الموضوع باختصار", placeholder="مثال: ما وصلني الحجر النادر",
            max_length=80)
        self.details = discord.ui.TextInput(
            label="اشرح بالتفصيل", style=discord.TextStyle.paragraph,
            placeholder="وش صار بالضبط؟ ومتى؟", max_length=1000)
        self.roblox = discord.ui.TextInput(
            label="اسمك في Roblox (اختياري)", required=False, max_length=40)
        self.add_item(self.subject)
        self.add_item(self.roblox)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction):
        await open_ticket(interaction, self.label,
                          str(self.subject), str(self.details),
                          self.priority, str(self.roblox))


class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=label, emoji=emoji, description=desc)
                   for label, emoji, desc in TICKET_TYPES]
        super().__init__(placeholder="🌴 اختر نوع التذكرة…",
                         options=options, custom_id="ticket:select")

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "⚡ وش أولوية تذكرتك؟", view=PriorityView(self.values[0]),
            ephemeral=True)


class PriorityView(discord.ui.View):
    def __init__(self, label):
        super().__init__(timeout=120)
        self.label = label
        for name, emoji, style in [
                ("عادية", "🌴", discord.ButtonStyle.secondary),
                ("مهمة", "⚡", discord.ButtonStyle.primary),
                ("عاجلة", "🚨", discord.ButtonStyle.danger)]:
            btn = discord.ui.Button(label=name, emoji=emoji, style=style)
            btn.callback = self._cb(name)
            self.add_item(btn)

    def _cb(self, priority):
        async def callback(interaction: discord.Interaction):
            await interaction.response.send_modal(
                TicketModal(self.label, priority))
        return callback


class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())


class CloseTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="استلام التذكرة", emoji="🙋",
                       style=discord.ButtonStyle.success, custom_id="ticket:claim")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_staff_member(interaction.user):
            await interaction.response.send_message("ذا الزر للإدارة بس.", ephemeral=True)
            return
        button.disabled = True
        button.label = f"استلمها {interaction.user.display_name}"
        await interaction.response.edit_message(view=self)
        await interaction.channel.send(
            f"🙋 {interaction.user.mention} استلم التذكرة وبيتابع معك.")

    @discord.ui.button(label="إغلاق التذكرة", emoji="🔒",
                       style=discord.ButtonStyle.danger, custom_id="ticket:close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        ch = interaction.channel
        await interaction.response.send_message("🔒 تُغلق التذكرة بعد 5 ثوانٍ…")
        log = find_channel(interaction.guild, "سجل-الإشراف")
        if log:
            await log.send(embed=embed(
                "🎫 أُغلقت تذكرة",
                f"القناة: `{ch.name}`\nأغلقها: {interaction.user.mention}"))
        await asyncio.sleep(5)
        try:
            await ch.delete(reason="Ticket closed")
        except discord.HTTPException:
            pass


async def open_ticket(interaction: discord.Interaction, label: str, subject="", details="", priority="عادية", roblox=""):
    guild = interaction.guild
    name = f"تذكرة-{interaction.user.name}".lower()[:90]
    for ch in guild.text_channels:
        if ch.name == name:
            await interaction.response.send_message(
                f"عندك تذكرة مفتوحة أصلاً: {ch.mention}", ephemeral=True)
            return
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        interaction.user: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
    }
    for role_name in ("🛡️ المشرفون", "🛠️ فريق التطوير", "👑 المؤسس", "🛡️ إداري", "👑 إدارة عليا"):
        role = discord.utils.get(guild.roles, name=role_name)
        if role:
            overwrites[role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True)
    category = next((c for c in guild.categories if "الإدارة" in c.name), None)
    ch = await guild.create_text_channel(
        name, overwrites=overwrites, category=category,
        topic=f"{label} — {interaction.user} ({interaction.user.id})")
    import random as _r
    code = f"SUBAH-{_r.randint(1000, 9999)}"
    faq = ""
    text_all = (subject + " " + details)
    if any(w in text_all for w in ("رابط", "العب", "ألعب", "دخول")):
        faq = "\n\n💡 **رد ذكي:** رابط اللعبة بينزل في 📣・الإعلانات أول ما تفتح اللعبة."
    elif any(w in text_all for w in ("سبحة", "سبح", "حبة")):
        faq = "\n\n💡 **رد ذكي:** السبح تنصنع بالورشة (33 أو 99 حبة) وتنباع بكشك السوق بس."
    elif any(w in text_all for w in ("حجر", "أحجار", "مزاد")):
        faq = "\n\n💡 **رد ذكي:** الأحجار تنكسر بالفأس في البرّ، والنادرة تنباع بالمزاد داخل اللعبة."
    await ch.send(
        content=interaction.user.mention,
        embed=embed(f"🎫 {label} — {subject}" if subject else f"🎫 {label}",
                    (f"**رقم التذكرة:** `{code}` | **الأولوية:** {priority}"
                     + (f" | **Roblox:** {roblox}" if roblox else "")
                     + f"\n**الموضوع:** {subject}\n**التفاصيل:** {details}{faq}\n\n" if subject else "")
                    + "أهلاً بك في واحة الدعم 🌴 فريق الإدارة بيرد عليك هنا. "
                      "لا ترسل كلمة مرورك أبداً.",
                    SAND),
        view=CloseTicketView())
    await interaction.response.send_message(
        f"✅ انفتحت تذكرتك: {ch.mention}", ephemeral=True)


class SubahBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)
        self.msg_times = defaultdict(lambda: deque(maxlen=6))

    async def setup_hook(self):
        self.add_view(TicketView())
        self.add_view(CloseTicketView())
        self.add_view(ProtectionView())
        if not daily_tip.is_running():
            daily_tip.start()
        await self.tree.sync()


# ---------- XP / Rank (P) ----------
import io, json, random
XP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xp.json")
_xp = {}
_last_xp = {}

def load_xp():
    global _xp
    try:
        _xp = json.load(open(XP_FILE))
    except Exception:
        _xp = {}

def save_xp():
    try:
        json.dump(_xp, open(XP_FILE, "w"))
    except Exception:
        pass

def xp_needed(level):
    return 100 + level * 50

def level_of(total):
    level, remaining = 0, total
    while remaining >= xp_needed(level):
        remaining -= xp_needed(level)
        level += 1
    return level, remaining, xp_needed(level)

async def award_xp(message):
    key = f"{message.guild.id}:{message.author.id}"
    now = datetime.now(timezone.utc).timestamp()
    if now - _last_xp.get(key, 0) < 60:
        return
    _last_xp[key] = now
    entry = _xp.setdefault(key, {"xp": 0, "messages": 0})
    before, _, _ = level_of(entry["xp"])
    entry["xp"] += random.randint(15, 25)
    entry["messages"] += 1
    after, _, _ = level_of(entry["xp"])
    save_xp()
    if after > before:
        await message.channel.send(
            f"🎉 {message.author.mention} وصل **لفل {after}**! 📿 كمّل يا تاجر السبح")

async def make_rank_card(member, guild):
    from PIL import Image, ImageDraw, ImageFont
    key = f"{guild.id}:{member.id}"
    entry = _xp.get(key, {"xp": 0, "messages": 0})
    total, msgs = entry["xp"], entry["messages"]
    level, cur, need = level_of(total)
    guild_entries = sorted(
        ((int(k.split(":")[1]), v["xp"]) for k, v in _xp.items()
         if k.startswith(f"{guild.id}:")),
        key=lambda x: -x[1])
    rank = next((i + 1 for i, (uid, _) in enumerate(guild_entries)
                 if uid == member.id), len(guild_entries) + 1)
    W, H = 1000, 320
    img = Image.new("RGB", (W, H), (11, 59, 69))
    d = ImageDraw.Draw(img, "RGBA")
    # gradient-ish bands + beads decoration
    for i in range(W):
        t = i / W
        d.line([(i, 0), (i, H)], fill=(int(11 + 10 * t), int(59 + 40 * t), int(69 + 45 * t)))
    for i in range(14):
        x = 40 + i * 70
        col = (18, 165, 184) if i % 2 == 0 else (217, 160, 91)
        d.ellipse([x, H - 34, x + 18, H - 16], fill=col + (200,))
    def font(size, bold=False):
        paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
                 else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
        for p in paths:
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
        return ImageFont.load_default()
    # avatar
    try:
        raw = await member.display_avatar.replace(size=256).read()
        av = Image.open(io.BytesIO(raw)).convert("RGB").resize((190, 190))
        mask = Image.new("L", (190, 190), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, 190, 190], fill=255)
        d.ellipse([38, 48, 238, 248], outline=(18, 165, 184), width=6)
        img.paste(av, (43, 53), mask)
    except Exception:
        d.ellipse([43, 53, 233, 243], fill=(18, 165, 184))
    d.ellipse([196, 206, 252, 262], fill=(244, 237, 225))
    d.text((224, 222), str(level), font=font(30, True), fill=(11, 59, 69), anchor="ma")
    d.text((224, 252), "LEVEL", font=font(11, True), fill=(11, 59, 69), anchor="ma")
    name = member.display_name
    d.text((275, 52), name, font=font(44, True), fill=(244, 237, 225))
    d.rounded_rectangle([275, 112, 560, 146], 17, fill=(255, 255, 255, 28))
    d.text((292, 119), "SUBAH STUDIO  —  RANK CARD", font=font(17, True),
           fill=(217, 160, 91))
    for x, label, value in [(690, "LEVEL", str(level)), (845, "RANK", f"#{rank}")]:
        d.rounded_rectangle([x, 48, x + 135, 140], 16, fill=(255, 255, 255, 24),
                            outline=(18, 165, 184), width=2)
        d.text((x + 67, 62), label, font=font(16, True), fill=(160, 220, 228), anchor="ma")
        d.text((x + 67, 88), value, font=font(40, True), fill=(244, 237, 225), anchor="ma")
    pct = int(cur / need * 100) if need else 0
    d.text((275, 168), "PROGRESS TO NEXT LEVEL", font=font(16, True), fill=(160, 220, 228))
    d.text((980, 164), f"{pct}%", font=font(24, True), fill=(244, 237, 225), anchor="ra")
    d.rounded_rectangle([275, 196, 980, 226], 15, fill=(255, 255, 255, 30))
    fill_w = int(705 * cur / need) if need else 0
    if fill_w > 30:
        d.rounded_rectangle([275, 196, 275 + fill_w, 226], 15, fill=(18, 165, 184))
        d.ellipse([275 + fill_w - 12, 199, 275 + fill_w + 12, 223], fill=(217, 160, 91))
    chips = [f"{cur} / {need} XP", f"TOTAL {total} XP", f"{msgs} MESSAGES",
             f"{need - cur} XP TO LEVEL {level + 1}"]
    x = 275
    for chip in chips:
        w = int(d.textlength(chip, font=font(15, True))) + 28
        d.rounded_rectangle([x, 244, x + w, 278], 17, fill=(255, 255, 255, 24))
        d.text((x + 14, 252), chip, font=font(15, True), fill=(244, 237, 225))
        x += w + 12
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return discord.File(buf, filename="rank-card.png")


load_xp()
# ---------- Protection: swear filter, warnings, ban system ----------
BAD_WORDS = [
    "كس", "طيز", "زب", "شرموط", "قحبة", "عاهرة", "منيوك", "خول",
    "fuck", "shit", "bitch", "asshole", "dick", "pussy", "whore",
    "nigger", "faggot", "retard",
]
_warnings = {}
_joins = []

def normalize(text):
    t = text.lower()
    for a, b in [("أ","ا"),("إ","ا"),("آ","ا"),("ة","ه"),("ى","ي"),
                 ("0","o"),("1","i"),("3","e"),("4","a"),("@","a"),("$","s")]:
        t = t.replace(a, b)
    return re.sub(r"[^a-z\u0600-\u06FF]", "", t)

async def punish(message, reason):
    key = f"{message.guild.id}:{message.author.id}"
    _warnings[key] = _warnings.get(key, 0) + 1
    n = _warnings[key]
    log = find_channel(message.guild, "سجل-الإشراف")
    if n >= 5:
        try:
            await message.author.ban(reason=f"SUBAH protection: {reason} x{n}")
            action = "🚫 انحظر نهائياً (باند)"
        except discord.HTTPException:
            action = "⚠️ تعذر الحظر (رتبته أعلى من البوت؟)"
    elif n == 4:
        try:
            await message.author.kick(reason=f"SUBAH protection: {reason} x{n}")
            action = "👢 انطرد من السيرفر"
        except discord.HTTPException:
            action = "⚠️ تعذر الطرد"
    elif n == 3:
        try:
            await message.author.timeout(
                discord.utils.utcnow() + timedelta(hours=1),
                reason=f"SUBAH protection: {reason}")
            action = "🔇 كتم ساعة كاملة"
        except discord.HTTPException:
            action = "⚠️ تعذر الكتم"
    elif n == 2:
        try:
            await message.author.timeout(
                discord.utils.utcnow() + timedelta(minutes=10),
                reason=f"SUBAH protection: {reason}")
            action = "🔇 كتم 10 دقائق"
        except discord.HTTPException:
            action = "⚠️ تعذر الكتم"
    else:
        action = "⚠️ تحذير أول"
    warn = await message.channel.send(
        f"🛡️ {message.author.mention} {reason} — {action} (مخالفة {n}/5)")
    await warn.delete(delay=8)
    if log:
        await log.send(embed=embed(
            "🛡️ إجراء حماية",
            f"العضو: {message.author.mention} (`{message.author.id}`)\n"
            f"السبب: {reason}\nالإجراء: {action}\nالمخالفات: {n}/5", AMBER))


# ---------- Smart system ----------
SMART_FAQ = [
    (("متى تنزل", "متى اللعبة", "موعد", "نزول اللعبة"),
     "🌴 اللعبة قيد التطوير في SUBAH STUDIO، وأول خبر رسمي بينزل في 🔥・التسريبات-والأخبار."),
    (("كيف العب", "كيف ألعب", "طريقة اللعب"),
     "⛏️ دورة اللعب: اخرج للبرّ واكسر الأحجار بالفأس، ارجع الورشة واصنع سبحتك، وبعها في كشكك بالسوق."),
    (("رابط اللعبة", "رابط"),
     "🔗 رابط اللعبة بينزل في 📣・الإعلانات أول ما تفتح."),
    (("سبحة", "سبح"),
     "📿 السبح 33 أو 99 حبة، تنصنع بالورشة من حجر واحد أو أحجار مدمجة."),
    (("مزاد", "حجر نادر", "أحجار نادرة"),
     "💎 الأحجار النادرة تنباع بالمزاد داخل اللعبة بين اللاعبين."),
]
_smart_cooldown = {}

async def smart_reply(message):
    if "المجلس-العام" not in message.channel.name:
        return
    now = datetime.now(timezone.utc).timestamp()
    if now - _smart_cooldown.get(message.channel.id, 0) < 30:
        return
    for keys, answer in SMART_FAQ:
        if any(k in message.content for k in keys):
            _smart_cooldown[message.channel.id] = now
            await message.reply(answer, mention_author=False)
            return

from discord.ext import tasks
TIPS = [
    "💡 نصيحة الواحة: الحجر النظيف بعد التلميع يبيع أغلى في الكشك.",
    "💡 نصيحة الواحة: كل ما بعدت في البرّ، زادت فرصة الأحجار النادرة.",
    "💡 نصيحة الواحة: سبحة 99 حبة من حجر مدمج تجذب المزايدين.",
    "💡 نصيحة الواحة: طوّر فأسك أول، بيفتح لك أحجار أصعب وأغلى.",
]

@tasks.loop(hours=24)
async def daily_tip():
    for guild in bot.guilds:
        ch = find_channel(guild, "المجلس-العام")
        if ch:
            await ch.send(random.choice(TIPS))


bot = SubahBot()


@bot.event
async def on_ready():
    print(f"SUBAH STUDIO bot online as {bot.user} in {len(bot.guilds)} guild(s)")
    for guild in bot.guilds:
        try:
            created = await build_server(guild)
            print(f"build_server({guild.name}): {len(created)} item(s) created")
        except Exception as exc:
            print(f"build_server({guild.name}) failed: {exc}")


@bot.event
async def on_guild_join(guild: discord.Guild):
    """Auto-build the whole server the moment the bot joins — no commands needed."""
    await build_server(guild)


@bot.event
async def on_member_join(member: discord.Member):
    now = datetime.now(timezone.utc).timestamp()
    _joins.append(now)
    while _joins and now - _joins[0] > 60:
        _joins.pop(0)
    if len(_joins) >= 8:
        log = find_channel(member.guild, "سجل-الإشراف")
        if log:
            await log.send(embed=embed(
                "🚨 تنبيه غارة محتملة",
                f"دخل {len(_joins)} أعضاء خلال دقيقة! آخرهم {member.mention}. "
                "راجعوا الأعضاء الجدد، واقفلوا المجلس من لوحة الحماية إذا لزم.",
                0xD95763))
    role = discord.utils.get(member.guild.roles, name="🌴 عضو الواحة")
    if role:
        try:
            await member.add_roles(role, reason="Auto role")
        except discord.HTTPException:
            pass
    ch = find_channel(member.guild, "الترحيب")
    if ch:
        await ch.send(embed=embed(
            "🌴 عضو جديد في الواحة",
            WELCOME_TEXT.format(user=member.mention)))
    log = find_channel(member.guild, "سجل-البوتات")
    if log:
        await log.send(f"➕ دخل {member.mention} (`{member.id}`)")


@bot.event
async def on_member_remove(member: discord.Member):
    log = find_channel(member.guild, "سجل-البوتات")
    if log:
        await log.send(f"➖ غادر {member} (`{member.id}`)")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return
    staff = any(r.name in ("👑 المؤسس", "🛠️ فريق التطوير", "🛡️ المشرفون", "🛡️ إداري", "👑 إدارة عليا")
                for r in getattr(message.author, "roles", []))
    if not staff:
        norm = normalize(message.content)
        if any(normalize(w) in norm for w in BAD_WORDS):
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            await punish(message, "ممنوع السب والألفاظ البذيئة")
            return
        if len(message.mentions) >= 5:
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            await punish(message, "ممنوع منشن جماعي مزعج")
            return
        if INVITE_RE.search(message.content):
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            warn = await message.channel.send(
                f"{message.author.mention} ممنوع نشر دعوات سيرفرات ثانية هنا 🌴")
            await warn.delete(delay=6)
            log = find_channel(message.guild, "سجل-الإشراف")
            if log:
                await log.send(embed=embed(
                    "🛡️ حُذفت دعوة خارجية",
                    f"من {message.author.mention} في {message.channel.mention}",
                    AMBER))
            return
        now = datetime.now(timezone.utc).timestamp()
        dq = self_times = bot.msg_times[message.author.id]
        dq.append(now)
        if len(dq) == 6 and now - dq[0] < 5:
            try:
                await message.author.timeout(
                    discord.utils.utcnow() + timedelta(minutes=5),
                    reason="Spam")
                await message.channel.send(
                    f"{message.author.mention} هدّي شوي 🌴 كتم مؤقت 5 دقائق بسبب السبام.")
            except discord.HTTPException:
                pass
            dq.clear()
    await award_xp(message)
    await smart_reply(message)
    _cmd = message.content.strip().lower()
    _cmd_word = _cmd.split()[0].strip("!/.") if _cmd.split() else ""
    if _cmd_word in ("p", "لفل", "مستواي", "مستوى", "رانك", "rank", "level", "xp"):
        target = message.mentions[0] if message.mentions else message.author
        card = await make_rank_card(target, message.guild)
        await message.channel.send(file=card)
        return
    await bot.process_commands(message)


STAFF_ROLES = ("👑 إدارة عليا", "🛡️ إداري", "👑 المؤسس",
               "🛠️ فريق التطوير", "🛡️ المشرفون")


def is_staff_member(member) -> bool:
    return getattr(member, "guild_permissions", None) is not None and (
        member.guild_permissions.manage_guild
        or any(r.name in STAFF_ROLES for r in getattr(member, "roles", [])))


class ProtectionView(discord.ui.View):
    """لوحة الحماية — أزرار الإدارة العليا في روم الحماية الخاص."""
    def __init__(self):
        super().__init__(timeout=None)

    async def _guard(self, interaction):
        if not is_staff_member(interaction.user):
            await interaction.response.send_message("🛡️ ذي اللوحة للإدارة العليا بس.",
                                                    ephemeral=True)
            return False
        return True

    @discord.ui.button(label="حالة البوت", emoji="🤖",
                       style=discord.ButtonStyle.secondary, custom_id="prot:status")
    async def status(self, interaction, button):
        if not await self._guard(interaction):
            return
        g = interaction.guild
        await interaction.response.send_message(embed=embed(
            "🤖 حالة SUBAH STUDIO",
            f"السرعة: **{round(bot.latency * 1000)}ms**\n"
            f"الأعضاء: **{g.member_count}**\nالرومات: **{len(g.channels)}**\n"
            f"الرتب: **{len(g.roles)}**"), ephemeral=True)

    @discord.ui.button(label="قفل المجلس العام", emoji="🔒",
                       style=discord.ButtonStyle.danger, custom_id="prot:lock")
    async def lock(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "المجلس-العام")
        if ch:
            await ch.set_permissions(interaction.guild.default_role,
                                     send_messages=False)
            await ch.send("@everyone 🔒 قُفل المجلس مؤقتاً بقرار الإدارة العليا.")
        await interaction.response.send_message("🔒 قُفل المجلس العام.", ephemeral=True)

    @discord.ui.button(label="فتح المجلس العام", emoji="🔓",
                       style=discord.ButtonStyle.success, custom_id="prot:unlock")
    async def unlock(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "المجلس-العام")
        if ch:
            await ch.set_permissions(interaction.guild.default_role,
                                     send_messages=True)
            await ch.send("@everyone 🔓 فُتح المجلس، حياكم في الواحة 🌴")
        await interaction.response.send_message("🔓 فُتح المجلس العام.", ephemeral=True)

    @discord.ui.button(label="تنظيف آخر 50 رسالة", emoji="🧹",
                       style=discord.ButtonStyle.secondary, custom_id="prot:clean")
    async def clean(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "المجلس-العام")
        deleted = await ch.purge(limit=50) if ch else []
        await interaction.response.send_message(
            f"🧹 حُذفت {len(deleted)} رسالة من المجلس العام.", ephemeral=True)

    @discord.ui.button(label="قفل كل الرومات", emoji="🚨",
                       style=discord.ButtonStyle.danger, custom_id="prot:lockall", row=1)
    async def lockall(self, interaction, button):
        if not await self._guard(interaction):
            return
        n = 0
        for ch in interaction.guild.text_channels:
            if "الحماية" in ch.name or "مجلس-الإدارة" in ch.name:
                continue
            try:
                await ch.set_permissions(interaction.guild.default_role,
                                         send_messages=False)
                n += 1
            except discord.HTTPException:
                pass
        general = find_channel(interaction.guild, "المجلس-العام")
        if general:
            await general.send("@everyone 🚨 قُفلت كل الرومات مؤقتاً بقرار الإدارة العليا.")
        await interaction.response.send_message(f"🚨 قُفلت {n} روم.", ephemeral=True)

    @discord.ui.button(label="فتح كل الرومات", emoji="✅",
                       style=discord.ButtonStyle.success, custom_id="prot:unlockall", row=1)
    async def unlockall(self, interaction, button):
        if not await self._guard(interaction):
            return
        readonly = ("الترحيب", "القوانين", "الإعلانات", "التسريبات", "افتح-تذكرة")
        n = 0
        for ch in interaction.guild.text_channels:
            if any(r in ch.name for r in readonly):
                continue
            try:
                await ch.set_permissions(interaction.guild.default_role,
                                         send_messages=True)
                n += 1
            except discord.HTTPException:
                pass
        general = find_channel(interaction.guild, "المجلس-العام")
        if general:
            await general.send("@everyone ✅ فُتحت الرومات، حياكم 🌴")
        await interaction.response.send_message(f"✅ فُتحت {n} روم.", ephemeral=True)

    @discord.ui.button(label="وضع الغارة", emoji="🛡️",
                       style=discord.ButtonStyle.danger, custom_id="prot:raid", row=2)
    async def raid(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "المجلس-العام")
        if ch:
            await ch.edit(slowmode_delay=30)
            await ch.send("@everyone 🛡️ فُعّل وضع الغارة: رسالة كل 30 ثانية.")
        await interaction.response.send_message("🛡️ وضع الغارة شغال.", ephemeral=True)

    @discord.ui.button(label="إلغاء وضع الغارة", emoji="🌴",
                       style=discord.ButtonStyle.success, custom_id="prot:unraid", row=2)
    async def unraid(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "المجلس-العام")
        if ch:
            await ch.edit(slowmode_delay=0)
            await ch.send("@everyone 🌴 أُلغي وضع الغارة، رجعنا طبيعي.")
        await interaction.response.send_message("🌴 أُلغي وضع الغارة.", ephemeral=True)

    @discord.ui.button(label="إعلان طوارئ", emoji="📣",
                       style=discord.ButtonStyle.primary, custom_id="prot:alert", row=3)
    async def alert(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "الإعلانات")
        if ch:
            await ch.send("@everyone", embed=embed(
                "📣 تنبيه من الإدارة العليا",
                "انتبهوا يا أهل الواحة 🌴 فيه تحديث مهم جاي، تابعوا الإعلانات.", AMBER))
        await interaction.response.send_message("📣 نُشر إعلان الطوارئ.", ephemeral=True)

    @discord.ui.button(label="مسح كل المخالفات", emoji="🧽",
                       style=discord.ButtonStyle.secondary, custom_id="prot:clearwarn", row=3)
    async def clearwarn(self, interaction, button):
        if not await self._guard(interaction):
            return
        _warnings.clear()
        await interaction.response.send_message("🧽 مُسحت كل المخالفات، صفحة جديدة.", ephemeral=True)

    @discord.ui.button(label="أعلى المخالفين", emoji="📊",
                       style=discord.ButtonStyle.secondary, custom_id="prot:topwarn", row=3)
    async def topwarn(self, interaction, button):
        if not await self._guard(interaction):
            return
        items = sorted(_warnings.items(), key=lambda x: -x[1])[:10]
        body = "\n".join(f"<@{k.split(':')[1]}> — {v}/5" for k, v in items) or "ما فيه مخالفات 🎉"
        await interaction.response.send_message(
            embed=embed("📊 أعلى المخالفين", body, AMBER), ephemeral=True)



def protection_embed():
    e = embed("🛡️ لوحة الحماية — الإدارة العليا",
              "روم خاص بالإدارة العليا والإداريين بس 🔒\n\n"
              "🤖 **حالة البوت** — سرعة وأعداد السيرفر\n"
              "🔒 **قفل المجلس العام** — وقت الطوارئ والسبام\n"
              "🔓 **فتح المجلس العام** — رجوع الوضع الطبيعي\n"
              "🧹 **تنظيف** — حذف آخر 50 رسالة من المجلس\n"
              "🚨 **قفل/فتح كل الرومات** — طوارئ شاملة مع منشن عام\n"
              "🛡️ **وضع الغارة** — تبطيء المجلس 30 ثانية\n"
              "📣 **إعلان طوارئ** — تنبيه @everyone في الإعلانات\n"
              "🧽 **مسح المخالفات** و📊 **أعلى المخالفين**\n\n"
              "الحماية التلقائية شغالة دايماً: حذف دعوات السيرفرات، "
              "كتم السبام، وسجل إشراف كامل.",
              TEAL_DARK)
    e.set_image(url="attachment://ticket-banner.jpg")
    return e


def is_staff(interaction: discord.Interaction) -> bool:
    return interaction.user.guild_permissions.manage_guild or \
        interaction.user.id == interaction.guild.owner_id


async def build_server(guild: discord.Guild):
    """Create all roles/channels. Idempotent. Returns list of created items."""
    created = []

    for name, colour, hoist in ROLES:
        if not discord.utils.get(guild.roles, name=name):
            await guild.create_role(
                name=name, hoist=hoist,
                colour=discord.Colour(colour) if colour else discord.Colour.default(),
                reason="SUBAH STUDIO setup")
            created.append(f"رتبة {name}")

    staff_roles = [discord.utils.get(guild.roles, name=n)
                   for n in ("👑 المؤسس", "🛠️ فريق التطوير", "🛡️ المشرفون", "🛡️ إداري", "👑 إدارة عليا")]
    for cat_name, channels in STRUCTURE:
        category = discord.utils.get(guild.categories, name=cat_name)
        if not category:
            category = await guild.create_category(cat_name, reason="SUBAH STUDIO setup")
            created.append(f"تصنيف {cat_name}")
        for ch_name, kind, readonly, hidden in channels:
            existing = discord.utils.get(guild.channels, name=ch_name)
            if existing:
                if existing.category_id != category.id:
                    try:
                        await existing.edit(category=category)
                        created.append(f"نُقل {ch_name}")
                    except discord.HTTPException:
                        pass
                continue
            overwrites = {}
            if hidden:
                overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=False)
                for r in staff_roles:
                    if r:
                        overwrites[r] = discord.PermissionOverwrite(view_channel=True)
            elif readonly:
                overwrites[guild.default_role] = discord.PermissionOverwrite(
                    send_messages=False, add_reactions=True)
                for r in staff_roles:
                    if r:
                        overwrites[r] = discord.PermissionOverwrite(send_messages=True)
            if kind == "voice":
                await guild.create_voice_channel(ch_name, category=category,
                                                 overwrites=overwrites)
            elif kind == "forum":
                try:
                    await guild.create_forum(ch_name, category=category,
                                             overwrites=overwrites)
                except discord.HTTPException:
                    await guild.create_text_channel(ch_name, category=category,
                                                    overwrites=overwrites)
            else:
                await guild.create_text_channel(ch_name, category=category,
                                                overwrites=overwrites)
            created.append(f"قناة {ch_name}")

    for ch in guild.text_channels:
        if ch.name.endswith("التسريبات"):
            try:
                await ch.edit(name="🔥・التسريبات-والأخبار")
            except discord.HTTPException:
                pass
    # تنظيف الرومات الزايدة من الهيكل القديم
    obsolete = ["روابط-اللعبة", "الأسئلة-الشائعة", "اختر-رتبك", "يوميات-التطوير",
                "أخبار-المختبرين", "بلاغات-الأخطاء", "الأحجار-النادرة",
                "رحلة البرّ", "المسابقات", "السحوبات",
                "التصويتات", "التقديمات", "🎫・التذاكر"]
    for ch in list(guild.channels):
        if any(o in ch.name for o in obsolete):
            try:
                await ch.delete(reason="SUBAH STUDIO lean structure")
                created.append(f"حُذف {ch.name}")
            except discord.HTTPException:
                pass
    for ch in list(guild.channels):
        if ch.name.lower() in ("general",) and ch.category is None:
            try:
                await ch.delete(reason="SUBAH STUDIO lean structure")
                created.append(f"حُذف {ch.name}")
            except discord.HTTPException:
                pass
    for cat in list(guild.categories):
        if "━" not in cat.name and not any(
                c.name in [n for n, *_ in sum([v for _, v in STRUCTURE], [])]
                for c in cat.channels):
            for ch in list(cat.channels):
                try:
                    await ch.delete(reason="SUBAH STUDIO lean structure")
                except discord.HTTPException:
                    pass
            try:
                await cat.delete(reason="SUBAH STUDIO lean structure")
                created.append(f"حُذف قسم {cat.name}")
            except discord.HTTPException:
                pass

    rules_ch = find_channel(guild, "القوانين")
    if rules_ch and not [m async for m in rules_ch.history(limit=1)]:
        await rules_ch.send(embed=rules_embed())
    ticket_ch = find_channel(guild, "افتح-تذكرة")
    if ticket_ch:
        async for m in ticket_ch.history(limit=20):
            if m.author == guild.me:
                try:
                    await m.delete()
                except discord.HTTPException:
                    pass
        await ticket_ch.send(embed=ticket_embed(), view=TicketView(), file=ticket_banner_file())
    leaks_ch = find_channel(guild, "التسريبات")
    if leaks_ch and not [m async for m in leaks_ch.history(limit=5)
                         if m.author == guild.me]:
        e = embed("🔥 التسريبات والأخبار — تاجر السبح",
                  "🌴 هنا أول مكان توصله أخبار اللعبة قبل الكل:\n\n"
                  "⛏️ **البرّ:** أحجار خام تنتظر فأسك\n"
                  "📿 **الورشة:** قصّ ولمّع وركّب سبحتك 33 أو 99 حبة\n"
                  "🏪 **الكشك:** بع إنتاجك في السوق وطوّر معداتك\n"
                  "💎 **المزاد:** الأحجار النادرة لأعلى سعر\n\n"
                  "اللعبة قيد التطوير في SUBAH STUDIO… ترقبوا أول تسريب قريب 👀",
                  TEAL)
        e.set_image(url="attachment://ticket-banner.jpg")
        msg = await leaks_ch.send(embed=e, file=ticket_banner_file())
        try:
            await msg.pin()
        except discord.HTTPException:
            pass
    prot_ch = find_channel(guild, "الحماية")
    if prot_ch:
        async for m in prot_ch.history(limit=20):
            if m.author == guild.me:
                try:
                    await m.delete()
                except discord.HTTPException:
                    pass
        await prot_ch.send(embed=protection_embed(), view=ProtectionView(),
                           file=ticket_banner_file())

    return created


@bot.tree.command(name="setup-server", description="إنشاء رتب وقنوات سيرفر تاجر السبح كاملة")
async def setup_server(interaction: discord.Interaction):
    if not is_staff(interaction):
        await interaction.response.send_message("ذا الأمر للإدارة فقط.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    created = await build_server(interaction.guild)
    summary = "\n".join(f"• {c}" for c in created) if created else "كل شي موجود أصلاً ✅"
    await interaction.followup.send(
        embed=embed("✅ اكتمل إعداد السيرفر", summary[:3900]), ephemeral=True)


def rules_embed():
    body = "\n".join(f"**{i}.** {r}" for i, r in enumerate(RULES, 1))
    return embed("📜 قوانين واحة تاجر السبح", body, TEAL_DARK)


def ticket_embed():
    lines = "\n".join(f"{e} **{label}** — {desc}" for label, e, desc in TICKET_TYPES)
    e = embed("🎫 مركز دعم تاجر السبح",
              "🌴 أهلاً بك في واحة الدعم! اختر نوع التذكرة من الأزرار تحت، "
              "وبيفتح لك روم خاص بينك وبين فريق الإدارة.\n\n" + lines +
              "\n\n⏰ نرد عادة خلال ساعات. لا ترسل كلمة مرورك أبداً — الإدارة ما تطلبها.",
              SAND)
    e.set_image(url="attachment://ticket-banner.jpg")
    return e


def ticket_banner_file():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "assets", "ticket-banner.jpg")
    return discord.File(path, filename="ticket-banner.jpg") if os.path.exists(path) else None


@bot.tree.command(name="post-rules", description="نشر القوانين في قناتها")
async def post_rules(interaction: discord.Interaction):
    if not is_staff(interaction):
        await interaction.response.send_message("للإدارة فقط.", ephemeral=True)
        return
    ch = find_channel(interaction.guild, "القوانين") or interaction.channel
    await ch.send(embed=rules_embed())
    await interaction.response.send_message(f"✅ نُشرت القوانين في {ch.mention}", ephemeral=True)


@bot.tree.command(name="ticket-panel", description="نشر لوحة التذاكر")
async def ticket_panel(interaction: discord.Interaction):
    if not is_staff(interaction):
        await interaction.response.send_message("للإدارة فقط.", ephemeral=True)
        return
    ch = find_channel(interaction.guild, "افتح-تذكرة") or interaction.channel
    await ch.send(embed=ticket_embed(), view=TicketView(), file=ticket_banner_file())
    await interaction.response.send_message(f"✅ نُشرت لوحة التذاكر في {ch.mention}", ephemeral=True)


@bot.tree.command(name="announce", description="إعلان رسمي في قناة الإعلانات")
@app_commands.describe(title="عنوان الإعلان", text="نص الإعلان")
async def announce(interaction: discord.Interaction, title: str, text: str):
    if not is_staff(interaction):
        await interaction.response.send_message("للإدارة فقط.", ephemeral=True)
        return
    ch = find_channel(interaction.guild, "الإعلانات") or interaction.channel
    role = discord.utils.get(interaction.guild.roles, name="🔔 إشعارات-التحديثات")
    await ch.send(content=role.mention if role else None,
                  embed=embed(f"📣 {title}", text, TEAL))
    await interaction.response.send_message("✅ نُشر الإعلان.", ephemeral=True)


@bot.tree.command(name="clear", description="حذف عدد من الرسائل")
@app_commands.describe(amount="عدد الرسائل (1-100)")
async def clear(interaction: discord.Interaction, amount: int):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("ما عندك صلاحية.", ephemeral=True)
        return
    amount = max(1, min(amount, 100))
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"🧹 حُذفت {len(deleted)} رسالة.", ephemeral=True)


@bot.tree.command(name="ban", description="حظر عضو نهائياً")
@app_commands.describe(member="العضو", reason="السبب")
async def ban_cmd(interaction, member: discord.Member, reason: str = "بدون سبب"):
    if not is_staff_member(interaction.user):
        await interaction.response.send_message("للإدارة بس 🛡️", ephemeral=True)
        return
    await member.ban(reason=reason)
    await interaction.response.send_message(f"🚫 انحظر {member} — {reason}", ephemeral=True)


@bot.tree.command(name="kick", description="طرد عضو")
@app_commands.describe(member="العضو", reason="السبب")
async def kick_cmd(interaction, member: discord.Member, reason: str = "بدون سبب"):
    if not is_staff_member(interaction.user):
        await interaction.response.send_message("للإدارة بس 🛡️", ephemeral=True)
        return
    await member.kick(reason=reason)
    await interaction.response.send_message(f"👢 انطرد {member} — {reason}", ephemeral=True)


@bot.tree.command(name="mute", description="كتم عضو بالدقائق")
@app_commands.describe(member="العضو", minutes="الدقائق", reason="السبب")
async def mute_cmd(interaction, member: discord.Member, minutes: int,
                   reason: str = "بدون سبب"):
    if not is_staff_member(interaction.user):
        await interaction.response.send_message("للإدارة بس 🛡️", ephemeral=True)
        return
    await member.timeout(discord.utils.utcnow() + timedelta(minutes=minutes),
                         reason=reason)
    await interaction.response.send_message(
        f"🔇 انكتم {member} لمدة {minutes} دقيقة — {reason}", ephemeral=True)


@bot.tree.command(name="unmute", description="فك كتم عضو")
@app_commands.describe(member="العضو")
async def unmute_cmd(interaction, member: discord.Member):
    if not is_staff_member(interaction.user):
        await interaction.response.send_message("للإدارة بس 🛡️", ephemeral=True)
        return
    await member.timeout(None)
    await interaction.response.send_message(f"🔊 انفك كتم {member}", ephemeral=True)


@bot.tree.command(name="warnings", description="عدد مخالفات عضو")
@app_commands.describe(member="العضو")
async def warnings_cmd(interaction, member: discord.Member):
    n = _warnings.get(f"{interaction.guild.id}:{member.id}", 0)
    await interaction.response.send_message(
        f"🛡️ مخالفات {member.mention}: **{n}/5**", ephemeral=True)


@bot.tree.command(name="ping", description="فحص سرعة البوت")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(
        f"🏓 {round(bot.latency * 1000)}ms", ephemeral=True)


@bot.tree.command(name="server", description="معلومات السيرفر")
async def server(interaction: discord.Interaction):
    g = interaction.guild
    await interaction.response.send_message(embed=embed(
        f"🌴 {g.name}",
        f"الأعضاء: **{g.member_count}**\nالقنوات: **{len(g.channels)}**\n"
        f"الرتب: **{len(g.roles)}**\nالمالك: {g.owner.mention if g.owner else '—'}"))


@bot.tree.command(name="userinfo", description="معلومات عضو")
@app_commands.describe(member="العضو")
async def userinfo(interaction: discord.Interaction, member: discord.Member):
    roles = "، ".join(r.name for r in member.roles[1:]) or "بدون رتب"
    await interaction.response.send_message(embed=embed(
        f"👤 {member.display_name}",
        f"انضم للسيرفر: {member.joined_at:%Y-%m-%d}\nالرتب: {roles}"))


if __name__ == "__main__":
    token = os.environ.get("DISCORD_TOKEN") or os.environ.get("TOKEN")
    if not token:
        env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        try:
            for line in open(env_path):
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    if k.strip() in ("DISCORD_TOKEN", "TOKEN"):
                        token = v.strip().strip('"').strip("'")
        except OSError:
            pass
    if not token:
        raise SystemExit("DISCORD_TOKEN environment variable is not set.")
    bot.run(token)
