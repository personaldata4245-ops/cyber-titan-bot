# CYBER TITAN Discord Ticket Bot — Python

## 1. Install packages

Open PowerShell in this folder:

```powershell
python -m pip install -r requirements.txt
```

## 2. Create `.env`

Copy `.env.example` to `.env` and put your bot token there:

```env
DISCORD_TOKEN=YOUR_BOT_TOKEN
GUILD_ID=YOUR_SERVER_ID
```

**Never share your bot token.**

## 3. Invite the bot

In the Discord Developer Portal, create your bot and invite it with the `bot` and `applications.commands` scopes.

Recommended permissions for this ticket bot:
- View Channels
- Send Messages
- Embed Links
- Read Message History
- Manage Channels
- Manage Messages

Also enable the **Server Members Intent** if your bot needs member-related features.

## 4. Run

```powershell
python bot.py
```

When you see `Logged in as ...`, the bot is online.

## 5. Create the ticket panel

In your Discord server, go to the channel where you want the panel (for example `#ticket-info`) and run:

```text
/setup-ticket
```

Only members with **Manage Server** can run this command.

## What it does

- Creates a professional CYBER TITAN ticket panel.
- Users choose a ticket type from a dropdown.
- Creates a private `ticket-username` channel.
- Gives access to the ticket owner and common staff roles (`ADMIN`, `OWNER`, `DEVELOPER`, `STAFF`).
- Prevents duplicate open tickets.
- Adds a **Close Ticket** button.
