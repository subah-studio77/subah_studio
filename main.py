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
    ("🌴 الواحة — ابدأ هنا", [
        ("👋・الترحيب", "text", True, False),
        ("📜・القوانين", "text", True, False),
        ("📣・الإعلانات", "text", True, False),
        ("🔗・روابط-اللعبة", "text", True, False),
        ("❓・الأسئلة-الشائعة", "text", True, False),
        ("🎭・اختر-رتبك", "text", True, False),
    ]),
    ("⛏️ البرّ — تطوير اللعبة", [
        ("🔥・التسريبات", "text", True, False),
        ("🛠️・يوميات-التطوير", "text", True, False),
        ("🧪・أخبار-المختبرين", "text", True, False),
        ("💡・الاقتراحات", "forum", False, False),
        ("🐞・بلاغات-الأخطاء", "forum", False, False),
    ]),
    ("📿 السوق — المجتمع", [
        ("💬・المجلس-العام", "text", False, False),
        ("📿・عرض-السبح", "text", False, False),
        ("💎・الأحجار-النادرة", "text", False, False),
        ("🎬・مقاطع-وصور", "text", False, False),
        ("🤖・أوامر-البوتات", "text", False, False),
        ("مجلس الواحة", "voice", False, False),
        ("رحلة البرّ", "voice", False, False),
    ]),
    ("🎉 الفعاليات", [
        ("🏆・المسابقات", "text", False, False),
        ("🎁・السحوبات", "text", True, False),
        ("🗳️・التصويتات", "text", False, False),
    ]),
    ("🛎️ الدعم", [
        ("🎫・افتح-تذكرة", "text", True, False),
    ]),
    ("🔒 الإدارة", [
        ("👑・مجلس-الإدارة", "text", False, True),
        ("🧾・سجل-الإشراف", "text", False, True),
        ("🤖・سجل-البوتات", "text", False, True),
        ("📥・التقديمات", "text", False, True),
        ("🎫・التذاكر", "text", False, True),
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


class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for label, emoji, _ in TICKET_TYPES:
            btn = discord.ui.Button(
                label=label, emoji=emoji,
                style=discord.ButtonStyle.secondary,
                custom_id=f"ticket:{label}",
            )
            btn.callback = self._make_callback(label)
            self.add_item(btn)

    def _make_callback(self, label):
        async def callback(interaction: discord.Interaction):
            await open_ticket(interaction, label)
        return callback


class CloseTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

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


async def open_ticket(interaction: discord.Interaction, label: str):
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
    category = discord.utils.get(guild.categories, name="🔒 الإدارة")
    ch = await guild.create_text_channel(
        name, overwrites=overwrites, category=category,
        topic=f"{label} — {interaction.user} ({interaction.user.id})")
    await ch.send(
        content=interaction.user.mention,
        embed=embed(f"🎫 {label}",
                    "أهلاً بك في واحة الدعم 🌴\nاشرح موضوعك بالتفصيل، "
                    "وفريقنا بيرد عليك بأسرع وقت. لا ترسل كلمة مرورك أبداً.",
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
        await self.tree.sync()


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
    await bot.process_commands(message)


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
    e.set_image(url="attachment://ticket-banner.webp")
    return e


def ticket_banner_file():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "assets", "ticket-banner.webp")
    return discord.File(path, filename="ticket-banner.webp") if os.path.exists(path) else None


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
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN environment variable is not set.")
    bot.run(token)
