import discord
from discord.ext import commands
import os
import asyncio
import traceback
import sys
import datetime

TOKEN = os.getenv("DISCORD_BOT_TOKEN")
STAFF_LOG_CHANNEL_ID = int(os.getenv("STAFF_LOG_CHANNEL_ID", "0"))
ERROR_LOG_CHANNEL_ID = int(os.getenv("ERROR_LOG_CHANNEL_ID", "0"))

STAFF_TEAM_ROLE_ID = 1502699119381188820
BRONZE_ROLE_ID = 1502346041582686320

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents)

# ---------------------------------------------------------------------------
# Error logging helpers
# ---------------------------------------------------------------------------

async def send_error_embed(title: str, error: BaseException, extra: str = "") -> None:
    """Send a formatted error embed to ERROR_LOG_CHANNEL_ID. Never raises."""
    if not ERROR_LOG_CHANNEL_ID:
        return
    try:
        channel = bot.get_channel(ERROR_LOG_CHANNEL_ID)
        if channel is None:
            # Channel not in cache yet — try fetching it
            channel = await bot.fetch_channel(ERROR_LOG_CHANNEL_ID)

        tb = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        # Discord embed field values are capped at 1024 chars
        if len(tb) > 1024:
            tb = tb[-1021:] + "..."

        embed = discord.Embed(
            title=f"🚨 {title}",
            color=discord.Color.red(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        embed.add_field(name="Error", value=f"```{type(error).__name__}: {error}```", inline=False)
        embed.add_field(name="Traceback", value=f"```py\n{tb}```", inline=False)
        if extra:
            embed.add_field(name="Context", value=extra[:1024], inline=False)
        embed.set_footer(text="Llama Bot • Error Logger")

        await channel.send(embed=embed)
    except Exception:
        # Last-resort: print to stdout so Railway captures it in logs
        traceback.print_exc()


def _install_global_exception_hook() -> None:
    """Install a sys.excepthook that forwards unhandled exceptions to Discord."""
    original_hook = sys.excepthook

    def handle_exception(exc_type, exc_value, exc_tb):
        # Don't swallow KeyboardInterrupt
        if issubclass(exc_type, KeyboardInterrupt):
            original_hook(exc_type, exc_value, exc_tb)
            return
        # Log to stderr as normal
        original_hook(exc_type, exc_value, exc_tb)
        # Schedule the Discord notification on the running event loop
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(
                    send_error_embed("Unhandled Exception", exc_value)
                )
        except Exception:
            pass

    sys.excepthook = handle_exception


_install_global_exception_hook()

# ---------------------------------------------------------------------------

active_applications = {}

APPLICATION_QUESTIONS = [
    "📛 What is your **in-game name / Discord username**?",
    "🎂 How **old** are you?",
    "🕐 What is your **timezone** and roughly how many **hours per week** can you dedicate to staff?",
    "📋 Do you have any **previous moderation or staff experience**? If so, describe it.",
    "💬 Why do you want to join the **Llama Staff Team**?",
    "🚨 A member is spamming slurs in a public channel. What do you do **step by step**?",
    "🤝 How would you handle a situation where **two members are in a heated argument**?",
    "➕ Is there anything **else** you'd like us to know about you?",
]

@bot.event
async def on_ready():
    print(f"🦙 Llama Application Bot online as {bot.user}")
    if not ERROR_LOG_CHANNEL_ID:
        print("⚠️  ERROR_LOG_CHANNEL_ID is not set — error logging to Discord is disabled.")


@bot.event
async def on_error(event: str, *args, **kwargs) -> None:
    """Catch errors raised inside any event listener and forward them to Discord."""
    exc_type, exc_value, exc_tb = sys.exc_info()
    if exc_value is None:
        return
    print(f"[on_error] Unhandled exception in event '{event}':", file=sys.stderr)
    traceback.print_exc()
    await send_error_embed(
        f"Event Error: {event}",
        exc_value,
        extra=f"Event: `{event}`",
    )


@bot.event
async def on_command_error(ctx: commands.Context, error: commands.CommandError) -> None:
    """Catch unhandled command errors and forward them to Discord."""
    # Unwrap the original exception if it was wrapped by discord.py
    original = getattr(error, "original", error)

    # Silently ignore user-facing errors that don't need crash reporting
    if isinstance(error, (commands.CommandNotFound, commands.MissingPermissions,
                          commands.MissingRequiredArgument, commands.BadArgument)):
        return

    print(f"[on_command_error] Unhandled command error in '{ctx.command}':", file=sys.stderr)
    traceback.print_exception(type(original), original, original.__traceback__)

    extra = (
        f"Command: `{ctx.command}`\n"
        f"Invoked by: {ctx.author} (`{ctx.author.id}`)\n"
        f"Channel: {ctx.channel} (`{ctx.channel.id}`)"
    )
    await send_error_embed("Command Error", original, extra=extra)


@bot.event
async def on_guild_channel_create(channel):
    if isinstance(channel, discord.TextChannel) and channel.name.startswith("ticket-"):
        await asyncio.sleep(2)
        msg = await channel.send(
            "🦙 **Llama Application Bot**\n\n"
            "Is this ticket a **staff application**?\n\n"
            "React with ✅ for **Yes — Staff Application**\n"
            "React with ❌ for **No — Other ticket**"
        )
        await msg.add_reaction("✅")
        await msg.add_reaction("❌")

@bot.event
async def on_reaction_add(reaction, user):
    if user.bot:
        return
    channel = reaction.message.channel
    if not isinstance(channel, discord.TextChannel):
        return
    if not channel.name.startswith("ticket-"):
        return
    if reaction.message.author != bot.user:
        return
    if str(reaction.emoji) == "✅":
        await reaction.message.delete()
        await start_application(channel, user)
    elif str(reaction.emoji) == "❌":
        await reaction.message.delete()
        await channel.send(
            "🦙 Got it! A staff member will be with you shortly.\n"
            "If you were hoping to **rank up to Moderator**, note that moderator is not applied for — "
            "staff members earn it by being consistently helpful and active. Keep up the great work! 🌟"
        )

async def start_application(channel, user):
    active_applications[channel.id] = {"user_id": user.id, "answers": []}
    await channel.send(
        f"📋 **Staff Application — Llama Staff Team**\n\n"
        f"Hey {user.mention}! I'll walk you through the application.\n"
        f"Please answer each question in this channel. Take your time! 🦙\n\n"
        f"**Question 1/{len(APPLICATION_QUESTIONS)}:**\n{APPLICATION_QUESTIONS[0]}"
    )

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    channel = message.channel
    if any(word in message.content.lower() for word in ["how do i become moderator", "apply for moderator", "moderator application", "become a mod"]):
        await message.channel.send(
            "🦙 **Moderator isn't applied for!**\n\n"
            "The path to Moderator is through the **Llama Staff Team**. "
            "Start by applying for staff, then show you're helpful, active, and trustworthy. "
            "Moderator is earned by standing out — not by asking for it. Keep grinding! 💪"
        )
    if channel.id in active_applications:
        app = active_applications[channel.id]
        if message.author.id == app["user_id"]:
            app["answers"].append(message.content)
            answered = len(app["answers"])
            if answered < len(APPLICATION_QUESTIONS):
                await channel.send(
                    f"✅ Got it!\n\n"
                    f"**Question {answered + 1}/{len(APPLICATION_QUESTIONS)}:**\n"
                    f"{APPLICATION_QUESTIONS[answered]}"
                )
            else:
                await finish_application(channel, message.author, app["answers"])
                del active_applications[channel.id]
    await bot.process_commands(message)

async def finish_application(channel, user, answers):
    await channel.send(
        f"🎉 **Application complete, {user.mention}!**\n"
        f"Your application has been sent to the staff team for review. "
        f"You'll be notified here once a decision has been made. Hang tight! 🦙"
    )
    log_channel = bot.get_channel(STAFF_LOG_CHANNEL_ID)
    if not log_channel:
        print(f"⚠️ Staff log channel not found. Set STAFF_LOG_CHANNEL_ID correctly.")
        return
    embed = discord.Embed(
        title="📋 New Staff Application",
        color=discord.Color.gold(),
        description=f"**Applicant:** {user.mention} (`{user}`)\n**Ticket Channel:** {channel.mention}"
    )
    for i, (question, answer) in enumerate(zip(APPLICATION_QUESTIONS, answers)):
        clean_q = question.split(" ", 1)[1] if question[0] in "📛🎂🕐📋💬🚨🤝➕" else question
        embed.add_field(name=f"Q{i+1}. {clean_q}", value=answer[:1024], inline=False)
    embed.set_footer(text=f"User ID: {user.id}")
    view = ApplicationView(user_id=user.id, ticket_channel=channel)
    await log_channel.send(embed=embed, view=view)

class ApplicationView(discord.ui.View):
    def __init__(self, user_id: int, ticket_channel: discord.TextChannel):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.ticket_channel = ticket_channel

    @discord.ui.button(label="✅ Approve", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = guild.get_member(self.user_id)
        if not member:
            await interaction.response.send_message("❌ Could not find that member in the server.", ephemeral=True)
            return
        staff_role = guild.get_role(STAFF_TEAM_ROLE_ID)
        bronze_role = guild.get_role(BRONZE_ROLE_ID)
        roles_added = []
        if staff_role:
            await member.add_roles(staff_role)
            roles_added.append(staff_role.name)
        if bronze_role:
            await member.add_roles(bronze_role)
            roles_added.append(bronze_role.name)
        await interaction.response.send_message(
            f"✅ **Approved!** Gave {member.mention} the roles: {', '.join(roles_added)}",
            ephemeral=False
        )
        try:
            await self.ticket_channel.send(
                f"🎉 {member.mention} **Congratulations!** Your staff application has been **approved**.\n"
                f"You've been given the **Llama Staff Team** and **Llama Staff | Bronze tier 🥉** roles.\n"
                f"Welcome to the team! 🦙"
            )
        except Exception:
            pass
        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

    @discord.ui.button(label="❌ Deny", style=discord.ButtonStyle.danger)
    async def deny(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = guild.get_member(self.user_id)
        await interaction.response.send_message(
            f"❌ Application denied for <@{self.user_id}>.",
            ephemeral=False
        )
        try:
            await self.ticket_channel.send(
                f"😔 {member.mention if member else '<applicant>'} Unfortunately, your staff application has been **denied** at this time.\n"
                f"Don't be discouraged — you're welcome to apply again in the future! 🦙"
            )
        except Exception:
            pass
        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

bot.run(TOKEN)
