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
    ("╭─ 🌴 ━━ الاستقبال ━━ 🌴 ─╮", [
        ("👋・حياكم-الله", "text", True, False),
        ("📜・القوانين", "text", True, False),
        ("📣・الإعلانات", "text", True, False),
    ]),
    ("╭─ 💬 ━━ العام ━━ 💬 ─╮", [
        ("💬・شات-عام", "text", False, False),
        ("📿・معرض-السبح", "text", False, False),
        ("📸・صور-ومقاطع", "text", False, False),
        ("🤖・أوامر-البوت", "text", False, False),
        ("🔊・صوتي-عام", "voice", False, False),
    ]),
    ("╭─ 🎮 ━━ اللعبة ━━ 🎮 ─╮", [
        ("🔥・أخبار-اللعبة", "text", True, False),
        ("💡・الاقتراحات", "forum", False, False),
    ]),
    ("╭─ 🛎️ ━━ الدعم ━━ 🛎️ ─╮", [
        ("🎫・الدعم-والتذاكر", "text", True, False),
    ]),
    ("╭─ 🔒 ━━ الإدارة ━━ 🔒 ─╮", [
        ("🛡️・الحماية", "text", True, True),
        ("👑・غرفة-الإدارة", "text", False, True),
        ("🧾・سجل-الإشراف", "text", False, True),
        ("🗂️・سجلات", "text", False, True),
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

TICKET_FORMS = {
    "تقديم مختبر": [
        ("اسمك في Roblox", "مثال: Gaber_311", False, True),
        ("جهازك", "جوال / كمبيوتر / آيباد؟ ووش نوعه؟", False, True),
        ("كم ساعة تلعب يومياً؟", "مثال: ساعتين بعد المدرسة", False, True),
        ("ليش تبغى تكون مختبر؟", "وش بيضيف وجودك للعبة؟", True, True),
        ("خبرتك باكتشاف الأخطاء", "لعبت ألعاب قبل الإطلاق؟ اذكرها", True, False),
    ],
    "تقديم مشرف": [
        ("عمرك وبلدك", "مثال: 14، السعودية", False, True),
        ("خبرتك بالإشراف", "سيرفرات أشرفت عليها وكم مدة؟", True, True),
        ("كم ساعة تقدر تتواجد يومياً؟", "وبأي أوقات؟", False, True),
        ("عضو يسب ويرفض يوقف، وش تسوي؟", "اشرح خطواتك", True, True),
        ("ليش أنت مناسب؟", "اقنعنا باختصار", True, True),
    ],
    "شكاوي": [
        ("ضد مين الشكوى؟", "اسم العضو أو المشرف", False, True),
        ("وش صار بالضبط؟", "اشرح الموقف كامل", True, True),
        ("متى صار؟", "اليوم والوقت تقريباً", False, True),
        ("عندك دليل؟", "رابط صورة/مقطع أو اكتب: أرسله هنا", True, False),
    ],
    "بلاغ عن لاعب": [
        ("اسم اللاعب المخالف", "في Roblox أو ديسكورد", False, True),
        ("وش المخالفة؟", "غش / سب / استغلال ثغرة…", False, True),
        ("اشرح اللي صار", "وين ومتى باللعبة؟", True, True),
        ("عندك دليل؟", "رابط أو: أرسله هنا", True, False),
    ],
    "صانع محتوى وشراكة": [
        ("رابط قناتك أو حسابك", "يوتيوب / تيك توك / تويتش", False, True),
        ("عدد متابعينك", "تقريباً", False, True),
        ("وش نوع المحتوى؟", "مقاطع لعب؟ بثوث؟ مراجعات؟", True, True),
        ("وش فكرة الشراكة؟", "وش تبغى منا ووش تقدم؟", True, True),
    ],
    "استفسارات": [
        ("سؤالك باختصار", "مثال: متى تنزل اللعبة؟", False, True),
        ("اشرح سؤالك", "أي تفاصيل تساعدنا نجاوبك صح", True, True),
        ("اسمك في Roblox (اختياري)", "", False, False),
    ],
    "دعم عام": [
        ("الموضوع باختصار", "مثال: ما وصلني الحجر النادر", False, True),
        ("اشرح المشكلة بالتفصيل", "وش صار؟ ومتى؟", True, True),
        ("اسمك في Roblox (اختياري)", "", False, False),
    ],
}
TICKET_CATEGORIES = {
    "استفسارات": "╭─ ❓ ━━ تذاكر الاستفسارات ━━ ❓ ─╮",
    "شكاوي": "╭─ 📢 ━━ تذاكر الشكاوي ━━ 📢 ─╮",
    "دعم عام": "╭─ 🛎️ ━━ تذاكر الدعم ━━ 🛎️ ─╮",
    "بلاغ عن لاعب": "╭─ 🚨 ━━ تذاكر البلاغات ━━ 🚨 ─╮",
    "تقديم مختبر": "╭─ 🧪 ━━ تقديمات المختبرين ━━ 🧪 ─╮",
    "تقديم مشرف": "╭─ 🛡️ ━━ تقديمات المشرفين ━━ 🛡️ ─╮",
    "صانع محتوى وشراكة": "╭─ 🎬 ━━ الشراكات ━━ 🎬 ─╮",
}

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
        self.fields = []
        for q, placeholder, paragraph, required in TICKET_FORMS.get(label, []):
            item = discord.ui.TextInput(
                label=q[:45], placeholder=placeholder[:100] or None,
                style=discord.TextStyle.paragraph if paragraph
                else discord.TextStyle.short,
                required=required, max_length=1000 if paragraph else 120)
            self.fields.append((q, item))
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        answers = [(q, str(item)) for q, item in self.fields if str(item).strip()]
        text = " ".join(v for _, v in answers)
        if any(w in text for w in ("اختراق", "سرقة", "انسرق", "عاجل", "حسابي راح")):
            priority = "🚨 عاجلة"
        elif self.label in ("بلاغ عن لاعب", "شكاوي"):
            priority = "⚡ مهمة"
        else:
            priority = "🌴 عادية"
        await open_ticket(interaction, self.label, answers=answers,
                          priority=priority)


class TicketSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=label, emoji=emoji, description=desc)
                   for label, emoji, desc in TICKET_TYPES]
        super().__init__(placeholder="اختر قسم التذكرة المناسب…",
                         options=options, custom_id="ticket:select")

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(TicketModal(self.values[0]))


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
    def __init__(self, guild=None):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())
        if guild:
            rules = find_channel(guild, "القوانين")
            if rules:
                self.add_item(discord.ui.Button(
                    label="القوانين", emoji="📜",
                    style=discord.ButtonStyle.link, url=rules.jump_url, row=1))

    @discord.ui.button(label="أوقات العمل", emoji="⏰",
                       style=discord.ButtonStyle.secondary,
                       custom_id="ticket:hours_btn", row=1)
    async def hours(self, interaction: discord.Interaction, button):
        await interaction.response.send_message(
            "⏰ الإدارة ترد عادة خلال ساعات، والتذاكر العاجلة لها أولوية.",
            ephemeral=True)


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


async def open_ticket(interaction: discord.Interaction, label: str, answers=None, priority="عادية"):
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
    cat_name = TICKET_CATEGORIES.get(label, "")
    category = discord.utils.get(guild.categories, name=cat_name)
    if category is None:
        category = await guild.create_category(
            cat_name, overwrites={
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                guild.me: discord.PermissionOverwrite(view_channel=True)})
    ch = await guild.create_text_channel(
        name, overwrites=overwrites, category=category,
        topic=f"{label} — {interaction.user} ({interaction.user.id})")
    import random as _r
    code = f"SUBAH-{_r.randint(1000, 9999)}"
    faq = ""
    text_all = " ".join(v for _, v in (answers or []))
    if any(w in text_all for w in ("رابط", "العب", "ألعب", "دخول")):
        faq = "\n\n💡 **رد ذكي:** رابط اللعبة بينزل في 📣・الإعلانات أول ما تفتح اللعبة."
    elif any(w in text_all for w in ("سبحة", "سبح", "حبة")):
        faq = "\n\n💡 **رد ذكي:** السبح تنصنع بالورشة (33 أو 99 حبة) وتنباع بكشك السوق بس."
    elif any(w in text_all for w in ("حجر", "أحجار", "مزاد")):
        faq = "\n\n💡 **رد ذكي:** الأحجار تنكسر بالفأس في البرّ، والنادرة تنباع بالمزاد داخل اللعبة."
    await ch.send(
        content=interaction.user.mention,
        embed=embed(f"🎫 {label}",
                    f"**رقم التذكرة:** `{code}` | **الأولوية:** {priority} | 🔒 سرية\n\n"
                    + "\n".join(f"**{q}:** {v}" for q, v in (answers or []))
                    + f"{faq}\n\nأهلاً بك في واحة الدعم 🌴 ذي التذكرة سرية، "
                      "تشوفها أنت والإدارة بس. لا ترسل كلمة مرورك أبداً.",
                    SAND),
        view=CloseTicketView())
    await interaction.response.send_message(
        f"✅ انفتحت تذكرتك: {ch.mention}", ephemeral=True)
    try:
        await smart_ticket_assistant(ch, interaction.user, label, answers)
    except Exception:
        pass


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
    W, H = 1200, 420
    try:
        bg = Image.open(os.path.join(ASSETS, "ticket-banner.jpg")).convert("RGB")
        bg = bg.resize((W, int(W * bg.height / bg.width)))
        top = max(0, (bg.height - H) // 2)
        img = bg.crop((0, top, W, top + H))
    except Exception:
        img = Image.new("RGB", (W, H), (8, 44, 54))
    overlay = Image.new("RGBA", (W, H), (4, 30, 38, 165))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([18, 18, W - 18, H - 18], 28, outline=(18, 165, 184, 160), width=3)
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
        av = Image.open(io.BytesIO(raw)).convert("RGB").resize((230, 230))
        mask = Image.new("L", (230, 230), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, 230, 230], fill=255)
        import math
        for i in range(33):
            ang = 2 * math.pi * i / 33
            bx, by = 175 + 132 * math.cos(ang), 190 + 132 * math.sin(ang)
            col = (18, 165, 184) if i % 2 == 0 else (217, 160, 91)
            d.ellipse([bx - 9, by - 9, bx + 9, by + 9], fill=col)
        d.ellipse([55, 70, 295, 310], outline=(244, 237, 225), width=4)
        img.paste(av, (60, 75), mask)
    except Exception:
        d.ellipse([60, 75, 290, 305], fill=(18, 165, 184))
    d.ellipse([238, 262, 318, 342], fill=(217, 160, 91))
    d.text((278, 282), str(level), font=font(38, True), fill=(20, 40, 48), anchor="ma")
    d.text((278, 326), "LEVEL", font=font(13, True), fill=(20, 40, 48), anchor="ma")
    name = member.display_name
    d.text((355, 58), name, font=font(56, True), fill=(244, 237, 225))
    d.rounded_rectangle([355, 130, 720, 172], 21, fill=(18, 165, 184, 70))
    d.text((378, 140), "SUBAH STUDIO  —  RANK CARD", font=font(20, True),
           fill=(217, 160, 91))
    for x, label, value in [(820, "LEVEL", str(level)), (995, "RANK", f"#{rank}")]:
        d.rounded_rectangle([x, 52, x + 155, 168], 20, fill=(4, 30, 38, 150),
                            outline=(18, 165, 184), width=2)
        d.text((x + 77, 70), label, font=font(18, True), fill=(160, 220, 228), anchor="ma")
        d.text((x + 77, 100), value, font=font(52, True), fill=(244, 237, 225), anchor="ma")
    pct = int(cur / need * 100) if need else 0
    d.text((355, 205), "PROGRESS TO NEXT LEVEL", font=font(19, True), fill=(160, 220, 228))
    d.text((1150, 198), f"{pct}%", font=font(30, True), fill=(244, 237, 225), anchor="ra")
    d.rounded_rectangle([355, 238, 1150, 274], 18, fill=(255, 255, 255, 35))
    fill_w = int(795 * cur / need) if need else 0
    if fill_w > 30:
        d.rounded_rectangle([355, 238, 355 + fill_w, 274], 18, fill=(18, 165, 184))
        d.ellipse([355 + fill_w - 15, 241, 355 + fill_w + 15, 271], fill=(217, 160, 91))
    chips = [f"{cur} / {need} XP", f"TOTAL {total} XP", f"{msgs} MESSAGES",
             f"{need - cur} XP TO LEVEL {level + 1}"]
    x = 355
    for chip in chips:
        w = int(d.textlength(chip, font=font(17, True))) + 28
        d.rounded_rectangle([x, 300, x + w, 344], 22, fill=(4, 30, 38, 150))
        d.text((x + 14, 311), chip, font=font(17, True), fill=(244, 237, 225))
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
import json as _json, os as _os
_WARN_FILE = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "warnings.json")
try:
    _warnings = _json.load(open(_WARN_FILE))
except Exception:
    _warnings = {}
VIOLATION_LEVELS = {1: "🟢 مستوى 1 — تنبيه", 2: "🟡 مستوى 2 — كتم 10 دقائق",
                    3: "🟠 مستوى 3 — كتم ساعة", 4: "🔴 مستوى 4 — طرد",
                    5: "⛔ مستوى 5 — حظر نهائي"}
MILD_WORDS = ["غبي", "حمار", "كلب", "تافه", "حقير", "وسخ", "زبالة", "stupid", "idiot"]


def level_for_points(points):
    if points >= 10:
        return 5
    if points >= 8:
        return 4
    if points >= 6:
        return 3
    if points >= 4:
        return 2
    return 1


def save_warnings():
    try:
        _json.dump(_warnings, open(_WARN_FILE, "w"))
    except Exception:
        pass
_joins = []

def normalize(text):
    t = text.lower()
    for a, b in [("أ","ا"),("إ","ا"),("آ","ا"),("ة","ه"),("ى","ي"),
                 ("0","o"),("1","i"),("3","e"),("4","a"),("@","a"),("$","s")]:
        t = t.replace(a, b)
    return re.sub(r"[^a-z\u0600-\u06FF]", "", t)

async def punish(message, reason, kind="خفيفة"):
    key = f"{message.guild.id}:{message.author.id}"
    rec = _warnings.get(key)
    if not isinstance(rec, dict):
        rec = {"قوية": 0, "متوسطة": 0, "خفيفة": 0, "history": []}
    rec[kind] = rec.get(kind, 0) + 1
    rec.setdefault("history", []).append(
        {"kind": kind, "reason": reason, "text": message.content[:150],
         "at": datetime.now(timezone.utc).isoformat()})
    _warnings[key] = rec
    save_warnings()
    n = rec[kind]
    # punishment by type + count of same type
    if kind == "قوية":
        lvl = 5 if n >= 3 else 4 if n == 2 else 3
    elif kind == "متوسطة":
        lvl = 4 if n >= 4 else 3 if n == 3 else 2 if n == 2 else 1
    else:
        lvl = 3 if n >= 5 else 2 if n >= 3 else 1
    level = VIOLATION_LEVELS[lvl]
    log = find_channel(message.guild, "سجل-الإشراف")
    if lvl >= 5:
        try:
            await message.author.ban(reason=f"SUBAH protection: {reason} x{n}")
            action = "🚫 انحظر نهائياً (باند)"
        except discord.HTTPException:
            action = "⚠️ تعذر الحظر (رتبته أعلى من البوت؟)"
    elif lvl == 4:
        try:
            await message.author.kick(reason=f"SUBAH protection: {reason} x{n}")
            action = "👢 انطرد من السيرفر"
        except discord.HTTPException:
            action = "⚠️ تعذر الطرد"
    elif lvl == 3:
        try:
            await message.author.timeout(
                discord.utils.utcnow() + timedelta(hours=1),
                reason=f"SUBAH protection: {reason}")
            action = "🔇 كتم ساعة كاملة"
        except discord.HTTPException:
            action = "⚠️ تعذر الكتم"
    elif lvl == 2:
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
        f"🛡️ {message.author.mention} {reason} — {action} ({level}، {kind} ×{n})")
    await warn.delete(delay=8)
    if log:
        await log.send(embed=embed(
            "🛡️ إجراء حماية",
            f"العضو: {message.author.mention} (`{message.author.id}`)\n"
            f"السبب: {reason}\nالرسالة: {message.content[:200]}\n"
            f"الروم: {message.channel.mention}\nالإجراء: {action}\n"
            f"المستوى: {level} ({kind} ×{n})", AMBER))


# ---------- Smart system ----------
SMART_FAQ = [
    (("متى تنزل", "متى اللعبة", "موعد", "نزول اللعبة"),
     "🌴 اللعبة قيد التطوير في SUBAH STUDIO، وأول خبر رسمي بينزل في 🔥・أخبار-اللعبة."),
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
    if "شات-عام" not in message.channel.name:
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
        ch = find_channel(guild, "شات-عام")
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
        # auto raid mode: slowmode + lock general, alert staff
        general = find_channel(member.guild, "شات-عام")
        if general:
            try:
                await general.edit(slowmode_delay=30)
                await general.set_permissions(
                    member.guild.default_role, send_messages=False)
                await general.send(
                    "@everyone 🛡️ فُعّلت حماية الغارات تلقائياً، "
                    "شات-عام مقفل مؤقتاً.")
            except discord.HTTPException:
                pass
        log = find_channel(member.guild, "سجل-الإشراف")
        if log:
            await log.send(embed=embed(
                "🚨 غارة محتملة — فُعّلت الحماية",
                f"دخل {len(_joins)} أعضاء خلال دقيقة! آخرهم {member.mention}.\n"
                "قُفل شات-عام وتبطيء 30 ثانية تلقائياً. "
                "افتحوها من لوحة الحماية بعد ما تهدأ.",
                0xD95763))
    age_days = (datetime.now(timezone.utc) - member.created_at).days
    if age_days < 3:
        log = find_channel(member.guild, "سجل-الإشراف")
        if log:
            await log.send(embed=embed(
                "⚠️ حساب جديد جداً",
                f"{member.mention} عمر حسابه {age_days} يوم بس — راقبوه.",
                0xD95763))
    role = discord.utils.get(member.guild.roles, name="🌴 عضو الواحة")
    if role:
        try:
            await member.add_roles(role, reason="Auto role")
        except discord.HTTPException:
            pass
    ch = find_channel(member.guild, "حياكم-الله")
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
            await punish(message, "سب قوي وبذيء", kind="قوية")
            return
        if any(normalize(w) in norm for w in MILD_WORDS):
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            await punish(message, "إهانة / سب خفيف", kind="خفيفة")
            return
        if len(message.mentions) >= 5:
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            await punish(message, "منشن جماعي مزعج", kind="متوسطة")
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
    if message.author.id in _afk and not message.content.lower().startswith("afk"):
        del _afk[message.author.id]
        await message.channel.send(f"👋 حياك {message.author.mention}، رجعت من AFK.")
    for m in message.mentions:
        if m.id in _afk:
            await message.channel.send(f"💤 {m.display_name} AFK: {_afk[m.id]}")
    # anti-repeat + anti-caps for non-staff
    if not staff:
        words = message.content.split()
        if len(words) >= 4 and len(set(words)) == 1:
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            await punish(message, "تكرار مزعج", kind="خفيفة")
            return
    await award_xp(message)
    if await handle_beads(message, text) or await handle_extra_commands(message):
        return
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

    @discord.ui.button(label="قفل شات-عام", emoji="🔒",
                       style=discord.ButtonStyle.danger, custom_id="prot:lock")
    async def lock(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "شات-عام")
        if ch:
            await ch.set_permissions(interaction.guild.default_role,
                                     send_messages=False)
            await ch.send("@everyone 🔒 قُفل شات-عام مؤقتاً بقرار الإدارة العليا.")
        await interaction.response.send_message("🔒 قُفل المجلس العام.", ephemeral=True)

    @discord.ui.button(label="فتح شات-عام", emoji="🔓",
                       style=discord.ButtonStyle.success, custom_id="prot:unlock")
    async def unlock(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "شات-عام")
        if ch:
            await ch.set_permissions(interaction.guild.default_role,
                                     send_messages=True)
            await ch.send("@everyone 🔓 فُتح شات-عام، حياكم الله 🌴")
        await interaction.response.send_message("🔓 فُتح المجلس العام.", ephemeral=True)

    @discord.ui.button(label="تنظيف آخر 50 رسالة", emoji="🧹",
                       style=discord.ButtonStyle.secondary, custom_id="prot:clean")
    async def clean(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "شات-عام")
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
            if "الحماية" in ch.name or "غرفة-الإدارة" in ch.name:
                continue
            try:
                await ch.set_permissions(interaction.guild.default_role,
                                         send_messages=False)
                n += 1
            except discord.HTTPException:
                pass
        general = find_channel(interaction.guild, "شات-عام")
        if general:
            await general.send("@everyone 🚨 قُفلت كل الرومات مؤقتاً بقرار الإدارة العليا.")
        await interaction.response.send_message(f"🚨 قُفلت {n} روم.", ephemeral=True)

    @discord.ui.button(label="فتح كل الرومات", emoji="✅",
                       style=discord.ButtonStyle.success, custom_id="prot:unlockall", row=1)
    async def unlockall(self, interaction, button):
        if not await self._guard(interaction):
            return
        readonly = ("حياكم", "القوانين", "الإعلانات", "أخبار-اللعبة", "الدعم-والتذاكر")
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
        general = find_channel(interaction.guild, "شات-عام")
        if general:
            await general.send("@everyone ✅ فُتحت الرومات، حياكم 🌴")
        await interaction.response.send_message(f"✅ فُتحت {n} روم.", ephemeral=True)

    @discord.ui.button(label="وضع الغارة", emoji="🛡️",
                       style=discord.ButtonStyle.danger, custom_id="prot:raid", row=2)
    async def raid(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "شات-عام")
        if ch:
            await ch.edit(slowmode_delay=30)
            await ch.send("@everyone 🛡️ فُعّل وضع الغارة: رسالة كل 30 ثانية.")
        await interaction.response.send_message("🛡️ وضع الغارة شغال.", ephemeral=True)

    @discord.ui.button(label="إلغاء وضع الغارة", emoji="🌴",
                       style=discord.ButtonStyle.success, custom_id="prot:unraid", row=2)
    async def unraid(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "شات-عام")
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


    @discord.ui.button(label="تبطيء شات-عام", emoji="🐌",
                       style=discord.ButtonStyle.secondary, custom_id="prot:slow", row=4)
    async def slow(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "شات-عام")
        if ch:
            new = 0 if ch.slowmode_delay else 10
            await ch.edit(slowmode_delay=new)
            await interaction.response.send_message(
                f"🐌 تبطيء شات-عام: {'10 ثوانٍ' if new else 'ملغي'}", ephemeral=True)

    @discord.ui.button(label="فحص السيرفر", emoji="🔍",
                       style=discord.ButtonStyle.secondary, custom_id="prot:check", row=4)
    async def check(self, interaction, button):
        if not await self._guard(interaction):
            return
        g = interaction.guild
        bots = sum(1 for m in g.members if m.bot)
        await interaction.response.send_message(embed=embed(
            "🔍 فحص السيرفر",
            f"الأعضاء: {g.member_count} (بوتات {bots})\n"
            f"الرومات: {len(g.channels)} | الرتب: {len(g.roles)}\n"
            f"مستوى التحقق: {g.verification_level}\n"
            f"المخالفات المسجلة: {sum(_warnings.values())}", TEAL), ephemeral=True)

    @discord.ui.button(label="تنبيه الإدارة", emoji="🔔",
                       style=discord.ButtonStyle.primary, custom_id="prot:pingstaff", row=4)
    async def pingstaff(self, interaction, button):
        if not await self._guard(interaction):
            return
        ch = find_channel(interaction.guild, "غرفة-الإدارة")
        roles = [r for r in interaction.guild.roles
                 if r.name in ("👑 إدارة عليا", "🛡️ إداري")]
        if ch:
            await ch.send(" ".join(r.mention for r in roles) +
                          f" 🔔 {interaction.user.mention} يحتاجكم في الحماية.")
        await interaction.response.send_message("🔔 نُبّهت الإدارة.", ephemeral=True)



def protection_embed():
    return embed(
        "🛡️ لوحة الحماية — الإدارة العليا",
        "🔒 روم خاص بالإدارة العليا والإداريين بس.\n\n"
        "اختر الإجراء من الأزرار تحت 👇\n"
        "الحماية التلقائية شغالة دايماً: فلتر سب، حذف دعوات، كتم سبام، تنبيه غارات، وسجل إشراف كامل.",
        TEAL)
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

    rename_map = {
        "👋・الترحيب": "👋・حياكم-الله", "💬・المجلس-العام": "💬・شات-عام",
        "💬・الديوانية": "💬・شات-عام",
        "🔊・ديوانية-صوتية": "🔊・صوتي-عام",
        "✨・عرض-السبح": "📿・معرض-السبح", "🎬・مقاطع-وصور": "📸・صور-ومقاطع",
        "🤖・الأوامر": "🤖・أوامر-البوت",
        "🔥・التسريبات-والأخبار": "🔥・أخبار-اللعبة",
        "🔥・التسريبات": "🔥・أخبار-اللعبة",
        "🎫・افتح-تذكرة": "🎫・الدعم-والتذاكر",
        "👑・مجلس-الإدارة": "👑・غرفة-الإدارة",
        "🔊・مجلس-الواحة": "🔊・صوتي-عام",
    }
    for ch in guild.channels:
        if ch.name in rename_map:
            try:
                await ch.edit(name=rename_map[ch.name])
            except discord.HTTPException:
                pass
    cat_rename = {
        "╭─ 🌴 ━━ الواحة ━━ 🌴 ─╮": "╭─ 🌴 ━━ الاستقبال ━━ 🌴 ─╮",
        "╭─ 📿 ━━ المجلس ━━ 📿 ─╮": "╭─ 💬 ━━ العام ━━ 💬 ─╮",
        "╭─ ⛏️ ━━ البرّ ━━ ⛏️ ─╮": "╭─ 🎮 ━━ اللعبة ━━ 🎮 ─╮",
    }
    for cat in guild.categories:
        if cat.name in cat_rename:
            try:
                await cat.edit(name=cat_rename[cat.name])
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


    topics = {
        "حياكم-الله": "🌴 حياكم الله في تاجر السبح — ابدأ من القوانين",
        "القوانين": "📜 قوانين السيرفر — اقرأها قبل ما تسولف",
        "الإعلانات": "📣 إعلانات رسمية من SUBAH STUDIO",
        "شات-عام": "☕ سوالف أهل الواحة — حياك تفضّل",
        "معرض-السبح": "📿 اعرض سبحتك وقيّم سبح غيرك",
        "صور-ومقاطع": "📸 صور ومقاطع من اللعبة والمجتمع",
        "أوامر-البوت": "🤖 اكتب مستواي أو P لتشوف بطاقة لفلّك",
        "أخبار-اللعبة": "🔥 أخبار وتسريبات تاجر السبح أول بأول",
        "الاقتراحات": "💡 اقترح فكرة وصوّت على أفكار غيرك",
        "الدعم-والتذاكر": "🎫 اختر نوع التذكرة وبيفتح لك روم سري",
    }
    for frag, topic in topics.items():
        ch = find_channel(guild, frag)
        if ch and ch.topic != topic:
            try:
                await ch.edit(topic=topic)
            except discord.HTTPException:
                pass
    welcome_ch = find_channel(guild, "حياكم-الله")
    if welcome_ch:
        async for m in welcome_ch.history(limit=20):
            if m.author == guild.me:
                try:
                    await m.delete()
                except discord.HTTPException:
                    pass
        e = embed("🌴 حياكم الله في تاجر السبح",
                  "أهلاً بك في ديوانية **SUBAH STUDIO** 📿\n\n"
                  "📜 اقرأ **القوانين** أول\n"
                  "☕ سوّلف معنا في **شات-عام**\n"
                  "🔥 تابع **أخبار-اللعبة** والتسريبات\n"
                  "🎫 تحتاج شي؟ افتح تذكرة من **الدعم-والتذاكر**\n"
                  "🤖 اكتب **مستواي** في أوامر-البوت لتشوف لفلّك", TEAL)
        e.set_image(url="attachment://ticket-banner.jpg")
        await welcome_ch.send(embed=e, file=ticket_banner_file())
    help_ch = find_channel(guild, "أوامر-البوت")
    if help_ch:
        async for m in help_ch.history(limit=20):
            if m.author == guild.me and m.embeds and "أوامر البوت" in (m.embeds[0].title or ""):
                try:
                    await m.delete()
                except discord.HTTPException:
                    pass
        msg = await help_ch.send(embed=embed(
            "🤖 أوامر البوت",
            "📿 **مستواي** أو **P** — بطاقة لفلّك\n"
            "🏆 **مستواي @عضو** — بطاقة عضو ثاني\n"
            "⭐ تكسب XP من سوالفك في شات-عام\n"
            "🎫 الدعم من روم **الدعم-والتذاكر**", TEAL))
        try:
            await msg.pin()
        except discord.HTTPException:
            pass
    rules_ch = find_channel(guild, "القوانين")
    if rules_ch and not [m async for m in rules_ch.history(limit=1)]:
        await rules_ch.send(embed=rules_embed())
    ticket_ch = find_channel(guild, "الدعم-والتذاكر")
    if ticket_ch:
        async for m in ticket_ch.history(limit=20):
            if m.author == guild.me:
                try:
                    await m.delete()
                except discord.HTTPException:
                    pass
        await ticket_ch.send(embed=ticket_embed(), view=TicketView(guild), file=ticket_banner_file())
    leaks_ch = find_channel(guild, "أخبار-اللعبة")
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
    for cat_name in TICKET_CATEGORIES.values():
        if not discord.utils.get(guild.categories, name=cat_name):
            try:
                await guild.create_category(cat_name, overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    guild.me: discord.PermissionOverwrite(view_channel=True)})
            except discord.HTTPException:
                pass

    # dedupe + order: remove duplicate structure channels, set positions
    wanted = [ch_name for _, chans in STRUCTURE for ch_name, *_ in chans]
    for cat_name in [c for c, _ in STRUCTURE] + list(TICKET_CATEGORIES.values()):
        dupes = [c for c in guild.categories if c.name == cat_name]
        for extra in dupes[1:]:
            for ch in list(extra.channels):
                try:
                    await ch.edit(category=dupes[0])
                except discord.HTTPException:
                    pass
            try:
                await extra.delete(reason="duplicate category cleanup")
            except discord.HTTPException:
                pass
    for name in wanted:
        dupes = [c for c in guild.channels if c.name == name]
        for extra in dupes[1:]:
            try:
                await extra.delete(reason="duplicate cleanup")
            except discord.HTTPException:
                pass
    pos = 0
    for cat_name, chans in STRUCTURE:
        cat = discord.utils.get(guild.categories, name=cat_name)
        if cat:
            try:
                if cat.position != pos:
                    await cat.edit(position=pos)
                    await asyncio.sleep(0.5)
            except discord.HTTPException:
                pass
            pos += 1
            for ch_name, *_ in chans:
                ch = discord.utils.get(guild.channels, name=ch_name)
                if ch:
                    try:
                        if ch.category_id != cat.id or ch.position != pos:
                            await ch.edit(category=cat, position=pos)
                            await asyncio.sleep(0.5)
                    except discord.HTTPException:
                        pass
                    pos += 1
    for cat_name in TICKET_CATEGORIES.values():
        cat = discord.utils.get(guild.categories, name=cat_name)
        if cat:
            try:
                if cat.position != pos:
                    await cat.edit(position=pos)
                    await asyncio.sleep(0.5)
            except discord.HTTPException:
                pass
            pos += 1

    # custom emoji pack (32) in logo colours
    try:
        import urllib.request, zipfile
        pack = os.path.join(ASSETS, "emojis.zip")
        if not os.path.exists(pack):
            urllib.request.urlretrieve(
                "https://muse.ai/files/1583791678146156/1890509849069403/9vqgvd4ilmicmp6qj9apco7y/emojis.zip",
                pack)
        existing = {e.name for e in guild.emojis}
        with zipfile.ZipFile(pack) as z:
            for name in z.namelist():
                if not name.endswith(".png"):
                    continue
                emoji_name = "subah_" + os.path.splitext(os.path.basename(name))[0]
                if emoji_name in existing:
                    continue
                try:
                    await guild.create_custom_emoji(
                        name=emoji_name, image=z.read(name),
                        reason="SUBAH STUDIO emoji pack")
                    await asyncio.sleep(2)
                except discord.HTTPException as e:
                    print("emoji upload failed", emoji_name, e)
    except Exception as e:
        print("emoji pack failed", e)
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
    e = embed("", "🎫 اختر قسم التذكرة المناسب من القائمة تحت.",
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
    ch = find_channel(interaction.guild, "الدعم-والتذاكر") or interaction.channel
    await ch.send(embed=ticket_embed(), view=TicketView(guild), file=ticket_banner_file())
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


@bot.event
async def on_guild_channel_delete(channel):
    log = find_channel(channel.guild, "سجل-الإشراف")
    if log:
        await log.send(embed=embed(
            "🗑️ حُذف روم", f"حُذف `{channel.name}` — راجعوا سجل التدقيق فوراً.",
            0xD95763))


@bot.event
async def on_guild_role_delete(role):
    log = find_channel(role.guild, "سجل-الإشراف")
    if log:
        await log.send(embed=embed(
            "🗑️ حُذفت رتبة", f"حُذفت رتبة `{role.name}` — راجعوا سجل التدقيق فوراً.",
            0xD95763))


@bot.event
async def on_member_ban(guild, user):
    log = find_channel(guild, "سجل-الإشراف")
    if log:
        await log.send(embed=embed(
            "🚫 حظر عضو", f"حُظر {user} (`{user.id}`)", 0xD95763))


# ---------- Extra features ----------
_daily_claimed = {}
_afk = {}


async def handle_extra_commands(message):
    text = message.content.strip()
    low = text.lower()
    if low in ("توب", "المتصدرين", "top", "leaderboard"):
        data = load_xp()
        top = sorted(data.items(), key=lambda kv: -kv[1].get("xp", 0))[:10]
        lines = []
        for i, (uid, rec) in enumerate(top, 1):
            m = message.guild.get_member(int(uid))
            name = m.display_name if m else uid
            lines.append(f"**{i}.** {name} — لفل {rec.get('level', 1)} "
                         f"({rec.get('xp', 0)} XP)")
        await message.channel.send(embed=embed(
            "🏆 متصدرين تاجر السبح", "\n".join(lines) or "لسا ما فيه أحد", SAND))
        return True
    if low in ("يومي", "daily"):
        today = datetime.now(timezone.utc).date().isoformat()
        if _daily_claimed.get(message.author.id) == today:
            await message.channel.send("🌴 أخذت مكافأتك اليوم، تعال بكرة.")
        else:
            _daily_claimed[message.author.id] = today
            data = load_xp()
            rec = data.setdefault(str(message.author.id), {"xp": 0, "level": 1})
            bonus = random.randint(50, 100)
            rec["xp"] += bonus
            save_xp(data)
            await message.channel.send(
                f"📿 {message.author.mention} مكافأة يومية: **+{bonus} XP**")
        return True
    if low.startswith("afk") or text.startswith("مشغول"):
        reason = text.split(" ", 1)[1] if " " in text else "مشغول شوي"
        _afk[message.author.id] = reason
        await message.channel.send(f"💤 {message.author.mention} صار AFK: {reason}")
        return True
    if text == "تجديد الهيكل" and is_staff(message.author):
        await message.channel.send("🔄 جاري تجديد الهيكل من الصفر…")
        await rebuild_from_zero(message.guild)
        return True
    if text.startswith("سجل"):
        target = message.mentions[0] if message.mentions else message.author
        msg = await message.channel.send("🖨️ جاري طباعة الورقة…")
        for frame in ("🖨️ جاري طباعة الورقة.  ", "🖨️ جاري طباعة الورقة.. ",
                      "🖨️ جاري طباعة الورقة..."):
            await asyncio.sleep(0.6)
            try:
                await msg.edit(content=frame)
            except discord.HTTPException:
                pass
        rec = _warnings.get(f"{message.guild.id}:{target.id}", {})
        if not isinstance(rec, dict):
            rec = {}
        try:
            card = make_record_card(target, rec)
            await message.channel.send(
                file=discord.File(card, filename="record.png"))
        except Exception as e:
            print("record card failed", e)
            joined = target.joined_at.strftime("%Y-%m-%d") if target.joined_at else "-"
            await message.channel.send(embed=embed(
                f"🗂️ سجل {target.display_name}",
                f"الحساب: {target.name}\nدخل السيرفر: {joined}\n"
                f"إنشاء الحساب: {target.created_at:%Y-%m-%d}\n"
                f"🔴 قوية: {rec.get('قوية', 0)} | 🟡 متوسطة: {rec.get('متوسطة', 0)} "
                f"| 🟢 خفيفة: {rec.get('خفيفة', 0)}", SAND))
        return True
    if text.startswith("مخالفات"):
        target = message.mentions[0] if message.mentions else message.author
        rec = _warnings.get(f"{message.guild.id}:{target.id}", {})
        if not isinstance(rec, dict):
            rec = {}
        await message.channel.send(embed=embed(
            "🛡️ سجل المخالفات",
            f"{target.mention}\n🔴 قوية: {rec.get('قوية', 0)} | "
            f"🟡 متوسطة: {rec.get('متوسطة', 0)} | 🟢 خفيفة: {rec.get('خفيفة', 0)}",
            AMBER))
        return True
    if low in ("احصائيات", "إحصائيات", "stats"):
        g = message.guild
        online = sum(1 for m in g.members if m.status != discord.Status.offline)
        await message.channel.send(embed=embed(
            "📊 إحصائيات السيرفر",
            f"👥 الأعضاء: {g.member_count}\n🟢 متصلين: {online}\n"
            f"💬 الرومات: {len(g.channels)}\n🎭 الرتب: {len(g.roles)}", TEAL))
        return True
    return False


@bot.tree.command(name="poll", description="تصويت سريع")
@app_commands.describe(question="سؤال التصويت")
async def poll(interaction: discord.Interaction, question: str):
    msg = await interaction.channel.send(embed=embed(
        "🗳️ تصويت", question + "\n\n✅ نعم   ❌ لا", TEAL))
    await msg.add_reaction("✅")
    await msg.add_reaction("❌")
    await interaction.response.send_message("✅ نُشر التصويت.", ephemeral=True)


def make_record_card(member, rec):
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1000, 640
    img = Image.new("RGB", (W, H), (244, 237, 225))
    d = ImageDraw.Draw(img)
    font_path = os.path.join(ASSETS, "arabic-bold.ttf")
    if not os.path.exists(font_path):
        try:
            import urllib.request, socket
            socket.setdefaulttimeout(10)
            urllib.request.urlretrieve(
                "https://github.com/google/fonts/raw/main/ofl/notosansarabic/NotoSansArabic%5Bwdth%2Cwght%5D.ttf",
                font_path)
        except Exception:
            pass
    def F(size):
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            return ImageFont.load_default()
    d.rectangle([0, 0, W, 110], fill=(11, 59, 69))
    d.text((W - 40, 55), "سجل عضو — SUBAH STUDIO", font=F(40),
           fill=(244, 237, 225), anchor="rm", direction="rtl", language="ar")
    joined = member.joined_at.strftime("%Y-%m-%d") if member.joined_at else "-"
    created = member.created_at.strftime("%Y-%m-%d")
    lines = [
        f"الاسم: {member.display_name}",
        f"الحساب: {member.name}",
        f"دخل السيرفر: {joined}",
        f"إنشاء الحساب: {created}",
        f"مخالفات قوية: {rec.get('قوية', 0)}",
        f"مخالفات متوسطة: {rec.get('متوسطة', 0)}",
        f"مخالفات خفيفة: {rec.get('خفيفة', 0)}",
    ]
    y = 160
    for line in lines:
        d.text((W - 50, y), line, font=F(34), fill=(20, 40, 48),
               anchor="rm", direction="rtl", language="ar")
        y += 58
    hist = rec.get("history", [])[-3:]
    if hist:
        d.text((W - 50, y + 10), "آخر المخالفات:", font=F(32),
               fill=(201, 123, 45), anchor="rm", direction="rtl", language="ar")
        y += 70
        for h in hist:
            d.text((W - 50, y), f"- {h.get('kind')}: {h.get('reason')}",
                   font=F(28), fill=(20, 40, 48), anchor="rm",
                   direction="rtl", language="ar")
            y += 48
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf



async def make_welcome_card(member):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    path = os.path.join(ASSETS, "welcome-template.jpg")
    if not os.path.exists(path):
        import urllib.request
        urllib.request.urlretrieve(
            "https://muse.ai/files/1583791678146156/1655785562522709/0zfrvp2mjlskeezcgwhukzcf/welcome-template.jpg",
            path)
    img = Image.open(path).convert("RGB")
    W, H = img.size
    # circular avatar in the round frame (left side)
    cx, cy, r = int(W * 0.315), int(H * 0.50), int(H * 0.27)
    try:
        data = await member.display_avatar.with_size(512).read()
        av = Image.open(io.BytesIO(data)).convert("RGB")
        av = ImageOps.fit(av, (r * 2, r * 2))
        mask = Image.new("L", (r * 2, r * 2), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, r * 2, r * 2], fill=255)
        img.paste(av, (cx - r, cy - r), mask)
    except Exception:
        pass
    # username in the plate under أهلاً بك
    d = ImageDraw.Draw(img)
    font_path = os.path.join(ASSETS, "arabic-bold.ttf")
    if not os.path.exists(font_path):
        try:
            import urllib.request
            urllib.request.urlretrieve(
                "https://github.com/google/fonts/raw/main/ofl/notosansarabic/NotoSansArabic%5Bwdth%2Cwght%5D.ttf",
                font_path)
        except Exception:
            pass
    try:
        font = ImageFont.truetype(font_path, int(H * 0.055))
    except Exception:
        font = ImageFont.load_default()
    d.text((int(W * 0.715), int(H * 0.775)), member.display_name,
           font=font, fill=(90, 55, 20), anchor="mm",
           direction="rtl", language="ar")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf




@bot.event
async def on_message_delete(message):
    if message.author.bot or not message.guild:
        return
    log = find_channel(message.guild, "سجل-الإشراف")
    if log:
        try:
            await log.send(embed=embed(
                "🗑️ رسالة محذوفة",
                f"{message.author.mention} في {message.channel.mention}\n"
                f"{message.content[:300] or '(بدون نص)'}", 0xE74C3C))
        except discord.HTTPException:
            pass


@bot.event
async def on_message_edit(before, after):
    if before.author.bot or not before.guild or before.content == after.content:
        return
    log = find_channel(before.guild, "سجل-الإشراف")
    if log:
        try:
            await log.send(embed=embed(
                "✏️ رسالة معدّلة",
                f"{before.author.mention} في {before.channel.mention}\n"
                f"قبل: {before.content[:200]}\nبعد: {after.content[:200]}", SAND))
        except discord.HTTPException:
            pass


_beads = {}


async def handle_beads(message, text):
    key = f"{message.guild.id}:{message.author.id}"
    if text in ("خرز", "خرزي", "beads"):
        await message.channel.send(embed=embed(
            "📿 خرزك", f"{message.author.mention} عندك **{_beads.get(key, 0)} خرزة**", SAND))
        return True
    if text.startswith("هدية خرز") and message.mentions:
        target = message.mentions[0]
        tkey = f"{message.guild.id}:{target.id}"
        _beads[tkey] = _beads.get(tkey, 0) + 10
        await message.channel.send(
            f"🎁 {target.mention} وصلك 10 خرزات من {message.author.mention}")
        return True
    return False


async def rebuild_from_zero(guild):
    for ch in list(guild.channels):
        try:
            await ch.delete(reason="SUBAH STUDIO rebuild")
            await asyncio.sleep(0.7)
        except discord.HTTPException:
            pass
    await build_server(guild)


SMART_TICKET_Q = {
    "استفسارات": "وش سؤالك بالضبط؟ وإذا عن اللعبة، عن أي جزء؟",
    "شكاوي": "مين الطرف الثاني؟ ومتى صار الموضوع؟",
    "دعم عام": "وش المشكلة بالضبط؟ ومتى بدت؟",
    "بلاغ عن لاعب": "وش اسم اللاعب؟ وعندك صورة أو دليل؟",
    "تقديم مختبر": "كم ساعة تلعب يومياً؟ وعلى أي جهاز؟",
    "تقديم مشرف": "كم عمرك؟ وكم ساعة تقدر تتواجد يومياً؟",
    "صانع محتوى وشراكة": "وش رابط قناتك؟ وكم عدد متابعينك؟",
}


async def smart_ticket_assistant(channel, member, kind, answers):
    q = SMART_TICKET_Q.get(kind, "عطنا تفاصيل أكثر عشان نساعدك أسرع.")
    await channel.send(embed=embed(
        "🤖 المساعد الذكي",
        f"{member.mention} قبل ما يرد الإداري، جاوبني:\n**{q}**\n"
        "إجابتك بتساعدنا نحلّل طلبك ونحدد أولويته.", TURQUOISE))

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
