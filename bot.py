import os
import sqlite3
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands, tasks
from discord import app_commands


# =========================================================
# CONFIG
# =========================================================

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")

TICKET_CATEGORY = "🎫 TICKETS"

DAILY_TICKET_LIMIT = 2
TICKET_DELETE_AFTER_DAYS = 7

STAFF_ROLES = {
    "OWNER",
    "ADMIN",
    "DEVELOPER",
}

DATABASE = "tickets.db"


# =========================================================
# CHECK TOKEN
# =========================================================

if not TOKEN:
    raise RuntimeError(
        "DISCORD_TOKEN is missing. "
        "Add DISCORD_TOKEN to your hosting environment."
    )


# =========================================================
# INTENTS
# =========================================================

intents = discord.Intents.default()


# =========================================================
# BOT
# =========================================================

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)


# =========================================================
# DATABASE
# =========================================================

def database():
    return sqlite3.connect(DATABASE)


def setup_database():
    db = database()
    cursor = db.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            channel_id INTEGER PRIMARY KEY,
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS daily_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            ticket_date TEXT NOT NULL
        )
    """)

    db.commit()
    db.close()


def save_ticket(guild_id, channel_id, owner_id):
    db = database()
    cursor = db.cursor()

    now = datetime.now(timezone.utc).isoformat()
    today = datetime.now(timezone.utc).date().isoformat()

    cursor.execute("""
        INSERT INTO tickets
        (channel_id, guild_id, owner_id, created_at)
        VALUES (?, ?, ?, ?)
    """, (
        channel_id,
        guild_id,
        owner_id,
        now
    ))

    cursor.execute("""
        INSERT INTO daily_tickets
        (guild_id, user_id, ticket_date)
        VALUES (?, ?, ?)
    """, (
        guild_id,
        owner_id,
        today
    ))

    db.commit()
    db.close()


def get_today_count(guild_id, user_id):
    today = datetime.now(timezone.utc).date().isoformat()

    db = database()
    cursor = db.cursor()

    cursor.execute("""
        SELECT COUNT(*)
        FROM daily_tickets
        WHERE guild_id = ?
        AND user_id = ?
        AND ticket_date = ?
    """, (
        guild_id,
        user_id,
        today
    ))

    count = cursor.fetchone()[0]

    db.close()

    return count


# =========================================================
# HELPERS
# =========================================================

def is_staff(member: discord.Member):
    if member.guild_permissions.administrator:
        return True

    return any(
        role.name.upper() in STAFF_ROLES
        for role in member.roles
    )


def clean_name(name):
    name = name.lower().replace(" ", "-")

    name = "".join(
        character
        for character in name
        if character.isalnum() or character == "-"
    )

    return name[:18] or "user"


def get_staff_roles(guild):
    return [
        role
        for role in guild.roles
        if role.name.upper() in STAFF_ROLES
    ]


def find_existing_ticket(guild, user_id):
    for channel in guild.text_channels:
        if channel.topic == f"ticket-owner:{user_id}":
            return channel

    return None


# =========================================================
# CLOSE TICKET BUTTON
# =========================================================

class CloseTicketView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Close Ticket",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="cyber_titan_close_ticket"
    )
    async def close_ticket(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        channel = interaction.channel

        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "❌ This is not a ticket channel.",
                ephemeral=True
            )
            return

        owner_id = None

        if channel.topic and channel.topic.startswith("ticket-owner:"):
            try:
                owner_id = int(
                    channel.topic.split(":", 1)[1]
                )
            except ValueError:
                pass

        member = interaction.user

        allowed = (
            member.id == owner_id
            or member.guild_permissions.manage_channels
            or is_staff(member)
        )

        if not allowed:
            await interaction.response.send_message(
                "❌ Only the ticket owner or staff can close this ticket.",
                ephemeral=True
            )
            return

        await interaction.response.send_message(
            "🔒 Closing ticket...",
            ephemeral=True
        )

        try:
            await channel.delete(
                reason=f"Ticket closed by {member}"
            )
        except discord.Forbidden:
            print("Cannot delete ticket: Missing permissions.")
        except discord.HTTPException as error:
            print(f"Ticket delete error: {error}")


# =========================================================
# TICKET PANEL
# =========================================================

class TicketView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.select(
        custom_id="cyber_titan_ticket_select",
        placeholder="🎫 Select what you need...",
        min_values=1,
        max_values=1,
        options=[
            discord.SelectOption(
                label="General Support",
                value="general",
                emoji="💬",
                description="Questions or general help"
            ),
            discord.SelectOption(
                label="Project / Development",
                value="project",
                emoji="💻",
                description="Software, website or development"
            ),
            discord.SelectOption(
                label="Purchase / Order",
                value="purchase",
                emoji="💰",
                description="Products or orders"
            ),
            discord.SelectOption(
                label="Other",
                value="other",
                emoji="📩",
                description="Anything else"
            )
        ]
    )
    async def create_ticket(
        self,
        interaction: discord.Interaction,
        select: discord.ui.Select
    ):

        guild = interaction.guild
        member = interaction.user

        if guild is None:
            await interaction.response.send_message(
                "❌ This can only be used inside a server.",
                ephemeral=True
            )
            return

        # -------------------------------------------------
        # EXISTING TICKET
        # -------------------------------------------------

        existing = find_existing_ticket(
            guild,
            member.id
        )

        if existing:
            await interaction.response.send_message(
                f"❌ You already have an open ticket: {existing.mention}",
                ephemeral=True
            )
            return

        # -------------------------------------------------
        # DAILY LIMIT
        # -------------------------------------------------

        if not is_staff(member):

            count = get_today_count(
                guild.id,
                member.id
            )

            if count >= DAILY_TICKET_LIMIT:
                await interaction.response.send_message(
                    "❌ You reached today's ticket limit.\n\n"
                    f"Normal members can create "
                    f"**{DAILY_TICKET_LIMIT} tickets per day**.\n"
                    "OWNER, ADMIN and DEVELOPER have unlimited tickets.",
                    ephemeral=True
                )
                return

        # -------------------------------------------------
        # CATEGORY
        # -------------------------------------------------

        category = discord.utils.get(
            guild.categories,
            name=TICKET_CATEGORY
        )

        if category is None:
            try:
                category = await guild.create_category(
                    TICKET_CATEGORY,
                    reason="Creating ticket category"
                )

            except discord.Forbidden:
                await interaction.response.send_message(
                    "❌ I need **Manage Channels** permission.",
                    ephemeral=True
                )
                return

            except discord.HTTPException as error:
                print(f"Category creation error: {error}")

                await interaction.response.send_message(
                    "❌ Could not create ticket category.",
                    ephemeral=True
                )
                return

        # -------------------------------------------------
        # STAFF
        # -------------------------------------------------

        staff_roles = get_staff_roles(guild)
        bot_member = guild.me

        if bot_member is None:
            await interaction.response.send_message(
                "❌ Bot member could not be found.",
                ephemeral=True
            )
            return

        # -------------------------------------------------
        # PERMISSIONS
        # -------------------------------------------------

        overwrites = {
            guild.default_role:
                discord.PermissionOverwrite(
                    view_channel=False
                ),

            member:
                discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    attach_files=True,
                    embed_links=True
                ),

            bot_member:
                discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    manage_channels=True,
                    manage_messages=True
                )
        }

        for role in staff_roles:
            overwrites[role] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_messages=True
            )

        # -------------------------------------------------
        # CREATE CHANNEL
        # -------------------------------------------------

        username = clean_name(
            member.display_name
        )

        channel_name = (
            f"ticket-{username}-{str(member.id)[-4:]}"
        )

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                topic=f"ticket-owner:{member.id}",
                reason=f"Ticket created by {member}"
            )

        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ I cannot create the ticket channel.\n"
                "Give me **Manage Channels** permission.",
                ephemeral=True
            )
            return

        except discord.HTTPException as error:
            print(f"Channel creation error: {error}")

            await interaction.response.send_message(
                "❌ Discord rejected the ticket channel creation.",
                ephemeral=True
            )
            return

        # -------------------------------------------------
        # SAVE
        # -------------------------------------------------

        save_ticket(
            guild.id,
            channel.id,
            member.id
        )

        # -------------------------------------------------
        # TYPE
        # -------------------------------------------------

        types = {
            "general": "💬 General Support",
            "project": "💻 Project / Development",
            "purchase": "💰 Purchase / Order",
            "other": "📩 Other"
        }

        ticket_type = types.get(
            select.values[0],
            "📩 Other"
        )

        # -------------------------------------------------
        # EMBED
        # -------------------------------------------------

        embed = discord.Embed(
            title="🎫 CYBER TITAN — Support Ticket",
            description=(
                f"Welcome {member.mention}! 👋\n\n"
                f"**Ticket Type:** {ticket_type}\n\n"
                "Please explain your requirements clearly.\n"
                "A staff member will assist you shortly."
            ),
            color=discord.Color.blurple()
        )

        embed.add_field(
            name="📌 Please provide",
            value=(
                "• Requirements\n"
                "• Budget (if applicable)\n"
                "• Deadline\n"
                "• Files/details"
            ),
            inline=False
        )

        embed.add_field(
            name="🔒 Closing",
            value="Use the **Close Ticket** button when finished.",
            inline=False
        )

        embed.set_footer(
            text="CYBER TITAN • Client Support"
        )

        staff_mentions = " ".join(
            role.mention
            for role in staff_roles
        )

        try:
            await channel.send(
                content=f"{member.mention} {staff_mentions}",
                embed=embed,
                view=CloseTicketView()
            )

        except discord.HTTPException as error:
            print(f"Ticket message error: {error}")

        await interaction.response.send_message(
            f"✅ Ticket created: {channel.mention}",
            ephemeral=True
        )


# =========================================================
# AUTO DELETE OLD TICKETS
# =========================================================

@tasks.loop(hours=1)
async def ticket_cleaner():

    now = datetime.now(timezone.utc)

    for guild in bot.guilds:

        for channel in list(guild.text_channels):

            if not channel.topic:
                continue

            if not channel.topic.startswith("ticket-owner:"):
                continue

            created = channel.created_at

            if now - created >= timedelta(
                days=TICKET_DELETE_AFTER_DAYS
            ):

                try:
                    await channel.delete(
                        reason="Ticket older than 7 days"
                    )

                    print(
                        f"Deleted old ticket: {channel.name}"
                    )

                except discord.Forbidden:
                    print(
                        f"Cannot delete {channel.name}: "
                        "Missing permissions."
                    )

                except discord.HTTPException as error:
                    print(
                        f"Delete error: {error}"
                    )


@ticket_cleaner.before_loop
async def before_ticket_cleaner():
    await bot.wait_until_ready()


# =========================================================
# BOT READY
# =========================================================

@bot.event
async def on_ready():

    setup_database()

    try:
        bot.add_view(TicketView())
        bot.add_view(CloseTicketView())
    except Exception as error:
        print(f"View registration error: {error}")

    if not ticket_cleaner.is_running():
        ticket_cleaner.start()

    try:

        if GUILD_ID:

            guild = discord.Object(
                id=int(GUILD_ID)
            )

            bot.tree.copy_global_to(
                guild=guild
            )

            await bot.tree.sync(
                guild=guild
            )

            print(
                f"Slash commands synced to {GUILD_ID}"
            )

        else:

            await bot.tree.sync()

            print(
                "Global slash commands synced."
            )

    except Exception as error:

        print(
            f"Slash sync error: {error}"
        )

    print("=" * 50)
    print(f"Logged in as {bot.user}")
    print(f"Bot ID: {bot.user.id}")
    print("CYBER TITAN IS ONLINE")
    print("=" * 50)


# =========================================================
# SETUP TICKET COMMAND
# =========================================================

@bot.tree.command(
    name="setup-ticket",
    description="Create the CYBER TITAN ticket panel."
)
@app_commands.checks.has_permissions(
    manage_guild=True
)
async def setup_ticket(
    interaction: discord.Interaction
):

    embed = discord.Embed(
        title="🎫 CYBER TITAN — CLIENT SUPPORT",
        description=(
            "**Need help, want to order, or have a project?**\n\n"
            "Select an option below to create a private ticket.\n\n"
            "💬 **General Support** — Questions & help\n"
            "💻 **Project / Development** — Development work\n"
            "💰 **Purchase / Order** — Products & orders\n"
            "📩 **Other** — Anything else"
        ),
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="📋 Ticket Rules",
        value=(
            "• Normal members: **2 tickets/day**\n"
            "• OWNER / ADMIN / DEVELOPER: **Unlimited**\n"
            "• One open ticket per member\n"
            "• Tickets automatically delete after **7 days**"
        ),
        inline=False
    )

    embed.set_footer(
        text="CYBER TITAN • Client Support"
    )

    if interaction.channel is None:
        await interaction.response.send_message(
            "❌ Cannot find this channel.",
            ephemeral=True
        )
        return

    try:

        await interaction.channel.send(
            embed=embed,
            view=TicketView()
        )

        await interaction.response.send_message(
            "✅ Ticket panel created.",
            ephemeral=True
        )

    except discord.Forbidden:

        await interaction.response.send_message(
            "❌ I do not have permission to send messages here.",
            ephemeral=True
        )

    except discord.HTTPException as error:

        print(f"Setup panel error: {error}")

        await interaction.response.send_message(
            "❌ Could not create the ticket panel.",
            ephemeral=True
        )


@setup_ticket.error
async def setup_ticket_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):

    if isinstance(
        error,
        app_commands.MissingPermissions
    ):

        await interaction.response.send_message(
            "❌ You need **Manage Server** permission.",
            ephemeral=True
        )

    else:

        print(
            f"Setup error: {error}"
        )

        if not interaction.response.is_done():

            await interaction.response.send_message(
                "❌ An error occurred.",
                ephemeral=True
            )


# =========================================================
# START
# =========================================================

setup_database()

print("Starting CYBER TITAN...")

bot.run(TOKEN)
