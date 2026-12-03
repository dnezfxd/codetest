import os
import asyncio
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

TOKEN = os.getenv("MTU3ODE0ODM2NTIxMTAxMzIwMQ.GB6Hs9.qZJKChDkZgRKxqy3N_eduG3asUEF3mcT-OiGFw")
AUDIT_CHANNEL_ID = int(os.getenv("1578149324594880704", "0") or 0)

if not TOKEN:
    raise RuntimeError("Set DISCORD_BOT_TOKEN before running.")

intents = discord.Intents.default()
intents.guilds = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)


def utcnow():
    return datetime.now(timezone.utc)


def enum_name(value):
    return getattr(value, "name", str(value)).replace("_", " ").title()


def make_embed(title, description=None, color=discord.Color.blurple()):
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=utcnow()
    )
    embed.set_footer(text="Server Guardian • Safe administration only")
    return embed


async def send_audit(guild, title, description, color=discord.Color.orange()):
    if not AUDIT_CHANNEL_ID:
        return

    channel = guild.get_channel(AUDIT_CHANNEL_ID)

    if channel is None:
        return

    if not channel.permissions_for(guild.me).send_messages:
        return

    embed = make_embed(f"🛡️ {title}", description, color)
    embed.add_field(name="Server", value=f"{guild.name} (`{guild.id}`)", inline=False)

    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        pass


class ConfirmView(discord.ui.View):
    def __init__(self, author_id: int, timeout: int = 30):
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.value = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Only the command issuer can use this panel.",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.value = True
        await interaction.response.defer(ephemeral=True)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="❌")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.value = False
        await interaction.response.defer(ephemeral=True)
        self.stop()


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} ({bot.user.id})")

    try:
        await bot.tree.sync()
        print("Slash commands synced globally.")
    except Exception as exc:
        print(f"Slash command sync failed: {exc}")

    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="/guardian_status"
        )
    )


@bot.tree.command(
    name="guardian_status",
    description="Show guardian status and bot permissions"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def guardian_status(interaction: discord.Interaction):
    guild = interaction.guild
    me = guild.me

    embed = make_embed(
        "🛡️ Guardian Status",
        "Administrative overview of this server."
    )

    embed.add_field(
        name="Server",
        value=f"{guild.name}\nID: `{guild.id}`",
        inline=True
    )
    embed.add_field(name="Owner", value=str(guild.owner), inline=True)
    embed.add_field(name="Members", value=str(guild.member_count), inline=True)

    embed.add_field(
        name="Verification",
        value=enum_name(guild.verification_level),
        inline=True
    )
    embed.add_field(
        name="Explicit Filter",
        value=enum_name(guild.explicit_content_filter),
        inline=True
    )

    audit_status = (
        f"<#{AUDIT_CHANNEL_ID}>"
        if AUDIT_CHANNEL_ID and guild.get_channel(AUDIT_CHANNEL_ID)
        else "Not configured"
    )

    embed.add_field(name="Audit Channel", value=audit_status, inline=False)

    permissions = {
        "Manage Channels": me.guild_permissions.manage_channels,
        "Manage Messages": me.guild_permissions.manage_messages,
        "Manage Server": me.guild_permissions.manage_guild,
        "Ban Members": me.guild_permissions.ban_members,
        "View Audit Log": me.guild_permissions.view_audit_log,
    }

    permission_text = "\n".join(
        f"{'✅' if allowed else '❌'} {name}"
        for name, allowed in permissions.items()
    )

    embed.add_field(name="Bot Permissions", value=permission_text, inline=False)

    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(
    name="harden",
    description="Apply safe anti-raid server settings"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
@app_commands.choices(
    level=[
        app_commands.Choice(name="High - Recommended", value="high"),
        app_commands.Choice(name="Highest - Strict", value="highest"),
    ]
)
async def harden(interaction: discord.Interaction, level: str = "high"):
    guild = interaction.guild

    if not guild.me.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "I need the **Manage Server** permission to apply hardening.",
            ephemeral=True
        )
        return

    target_verification = (
        discord.VerificationLevel.high
        if level == "high"
        else discord.VerificationLevel.highest
    )
    target_filter = discord.ContentFilter.all_members

    embed = make_embed(
        "🔐 Harden Server?",
        "This applies conservative anti-raid settings. No channels or members are removed."
    )
    embed.add_field(name="Verification", value=enum_name(target_verification), inline=True)
    embed.add_field(name="Explicit Filter", value="All Members", inline=True)
    embed.add_field(
        name="Safety",
        value="Requires confirmation and writes an audit log if configured.",
        inline=False
    )

    view = ConfirmView(interaction.user.id)

    await interaction.response.send_message(
        embed=embed,
        view=view,
        ephemeral=True
    )

    await view.wait()

    if not view.value:
        await interaction.edit_original_response(
            content="❌ Hardening cancelled.",
            embed=None,
            view=None
        )
        return

    await guild.edit(
        verification_level=target_verification,
        explicit_content_filter=target_filter,
        reason=f"Server Guardian hardening by {interaction.user}"
    )

    await send_audit(
        guild,
        "Server Hardened",
        f"{interaction.user.mention} applied verification `{enum_name(target_verification)}`.",
        discord.Color.green()
    )

    await interaction.edit_original_response(
        content="✅ Hardening applied.",
        embed=embed,
        view=None
    )


@bot.tree.command(
    name="lockdown",
    description="Temporarily lock a text channel during an incident"
)
@app_commands.describe(
    channel="Text channel to lock",
    minutes="Lock duration from 1 to 120",
    reason="Audit reason"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def lockdown(
    interaction: discord.Interaction,
    channel: Optional[discord.TextChannel] = None,
    minutes: int = 10,
    reason: str = "Security incident"
):
    guild = interaction.guild
    channel = channel or interaction.channel

    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message(
            "Please select a valid text channel.",
            ephemeral=True
        )
        return

    if not channel.permissions_for(guild.me).manage_channels:
        await interaction.response.send_message(
            "I need the **Manage Channels** permission in that channel.",
            ephemeral=True
        )
        return

    minutes = max(1, min(minutes, 120))
    default_role = guild.default_role
    overwrite = channel.overwrites_for(default_role)

    if overwrite.send_messages is False:
        await interaction.response.send_message(
            f"{channel.mention} is already locked for @everyone.",
            ephemeral=True
        )
        return

    embed = make_embed(
        "🔒 Lockdown Preview",
        "This temporarily prevents @everyone from sending messages in the selected channel."
    )
    embed.add_field(name="Channel", value=channel.mention, inline=True)
    embed.add_field(name="Duration", value=f"{minutes} minute(s)", inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)
    embed.add_field(
        name="Note",
        value="Roles with explicit Send Messages permission may still be able to talk.",
        inline=False
    )

    view = ConfirmView(interaction.user.id)

    await interaction.response.send_message(
        embed=embed,
        view=view,
        ephemeral=True
    )

    await view.wait()

    if not view.value:
        await interaction.edit_original_response(
            content="❌ Lockdown cancelled.",
            embed=None,
            view=None
        )
        return

    previous_value = overwrite.send_messages

    await channel.set_permissions(
        default_role,
        send_messages=False,
        reason=f"Guardian lockdown by {interaction.user}: {reason}"
    )

    await send_audit(
        guild,
        "Channel Locked",
        f"{interaction.user.mention} locked {channel.mention} for {minutes} minute(s).\n"
        f"Reason: {reason}",
        discord.Color.orange()
    )

    await interaction.edit_original_response(
        content=f"🔒 Locked {channel.mention} for {minutes} minute(s).",
        embed=embed,
        view=None
    )

    await asyncio.sleep(minutes * 60)

    try:
        current = channel.overwrites_for(default_role)

        if current.send_messages is False:
            await channel.set_permissions(
                default_role,
                send_messages=previous_value,
                reason="Guardian automatic unlock"
            )

            await send_audit(
                guild,
                "Channel Unlocked",
                f"Automatic unlock completed for {channel.mention}.",
                discord.Color.green()
            )

    except discord.HTTPException as exc:
        await send_audit(
            guild,
            "Auto-Unlock Failed",
            f"Could not unlock {channel.mention}.\nError: {exc}",
            discord.Color.red()
        )


@bot.tree.command(
    name="unlock",
    description="Unlock a text channel locked by Guardian"
)
@app_commands.describe(
    channel="Text channel to unlock",
    reason="Audit reason"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock(
    interaction: discord.Interaction,
    channel: Optional[discord.TextChannel] = None,
    reason: str = "Security incident resolved"
):
    guild = interaction.guild
    channel = channel or interaction.channel

    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message(
            "Please select a valid text channel.",
            ephemeral=True
        )
        return

    if not channel.permissions_for(guild.me).manage_channels:
        await interaction.response.send_message(
            "I need the **Manage Channels** permission in that channel.",
            ephemeral=True
        )
        return

    embed = make_embed("🔓 Unlock Channel?", "Restore @everyone Send Messages to default.")
    embed.add_field(name="Channel", value=channel.mention, inline=True)
    embed.add_field(name="Reason", value=reason, inline=False)

    view = ConfirmView(interaction.user.id)

    await interaction.response.send_message(
        embed=embed,
        view=view,
        ephemeral=True
    )

    await view.wait()

    if not view.value:
        await interaction.edit_original_response(
            content="❌ Unlock cancelled.",
            embed=None,
            view=None
        )
        return

    await channel.set_permissions(
        guild.default_role,
        send_messages=None,
        reason=f"Guardian unlock by {interaction.user}: {reason}"
    )

    await send_audit(
        guild,
        "Channel Unlocked",
        f"{interaction.user.mention} unlocked {channel.mention}.\nReason: {reason}",
        discord.Color.green()
    )

    await interaction.edit_original_response(
        content=f"🔓 Unlocked {channel.mention}.",
        embed=embed,
        view=None
    )


@bot.tree.command(
    name="cleanup",
    description="Remove a small number of recent non-pinned messages"
)
@app_commands.describe(limit="Number of messages to remove, 1-100")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_messages=True)
async def cleanup(interaction: discord.Interaction, limit: int = 25):
    guild = interaction.guild
    channel = interaction.channel

    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message(
            "This command only works in a text channel.",
            ephemeral=True
        )
        return

    me_perms = channel.permissions_for(guild.me)

    if not me_perms.manage_messages or not me_perms.read_message_history:
        await interaction.response.send_message(
            "I need **Manage Messages** and **Read Message History** in this channel.",
            ephemeral=True
        )
        return

    limit = max(1, min(limit, 100))

    embed = make_embed(
        "🧹 Cleanup Preview",
        "This removes only recent non-pinned messages, with a hard limit."
    )
    embed.add_field(name="Channel", value=channel.mention, inline=True)
    embed.add_field(name="Limit", value=str(limit), inline=True)
    embed.add_field(
        name="Safety",
        value="Pinned messages are skipped. No channels or roles are changed.",
        inline=False
    )

    view = ConfirmView(interaction.user.id)

    await interaction.response.send_message(
        embed=embed,
        view=view,
        ephemeral=True
    )

    await view.wait()

    if not view.value:
        await interaction.edit_original_response(
            content="❌ Cleanup cancelled.",
            embed=None,
            view=None
        )
        return

    deleted = await channel.purge(
        limit=limit,
        check=lambda message: not message.pinned,
        reason=f"Guardian cleanup by {interaction.user}"
    )

    await send_audit(
        guild,
        "Messages Cleaned",
        f"{interaction.user.mention} removed {len(deleted)} message(s) from {channel.mention}.",
        discord.Color.orange()
    )

    await interaction.edit_original_response(
        content=f"🧹 Removed {len(deleted)} non-pinned message(s).",
        embed=None,
        view=None
    )


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.errors.MissingPermissions):
        missing = ", ".join(error.missing_permissions)
        message = f"You are missing required permissions: `{missing}`"

    elif isinstance(error, app_commands.errors.NoPrivateMessage):
        message = "This command can only be used inside a server."

    elif isinstance(error, app_commands.errors.CheckFailure):
        message = "You do not have permission to use this command."

    else:
        message = "Something went wrong. Check my permissions and try again."
        print(f"Command error: {error}")

    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


bot.run(TOKEN)
