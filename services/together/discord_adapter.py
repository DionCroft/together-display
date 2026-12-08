"""Optional, guild-scoped slash commands for the canonical board."""
import asyncio
import hashlib
import json
import os
from uuid import UUID

from .photos import MAX_UPLOAD, prepare_photo
from .protocol import topic_id

def command_for(config, guild, channel, user, invocation, operation, **data):
    if guild != config["guild_id"] or channel != config["channel_id"]:
        return None
    person = config["users"].get(str(user))
    if not person:
        return None
    device = "discord-" + person
    if not topic_id(device):
        raise ValueError("Discord participant ID is too long")
    request = str(UUID(bytes=hashlib.sha256(str(invocation).encode()).digest()[:16], version=4))
    return person, {"schema_version": 1, "request_id": request, "board_id": config["board"],
                    "device_id": device, "operation": operation, **data}


def run(bridge, path):
    import discord
    from discord import app_commands

    config = json.loads(path.read_text(encoding="utf-8-sig"))
    config["board"] = bridge.settings.board
    if not set(config["users"].values()) <= set(bridge.board.participants):
        raise ValueError("Discord users must map to provisioned participants")
    token = os.environ.get("TOGETHER_DISCORD_TOKEN")
    if not token:
        raise ValueError("set TOGETHER_DISCORD_TOKEN to enable Discord")
    guild = discord.Object(id=config["guild_id"])

    class Adapter(discord.Client):
        async def setup_hook(self):
            await tree.sync(guild=guild)

    client = Adapter(intents=discord.Intents.none(), allowed_mentions=discord.AllowedMentions.none())
    tree = app_commands.CommandTree(client)

    async def execute(interaction, operation, *, attachment=None, **data):
        entry = command_for(config, interaction.guild_id, interaction.channel_id, interaction.user.id,
                            interaction.id, operation, **data)
        if entry is None:
            await interaction.response.send_message("This command is restricted to the shared board participants.",
                                                    ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        person, command = entry
        if operation == "note.list":
            snapshot = await asyncio.to_thread(bridge.board.snapshot)
            escaped = discord.utils.escape_markdown
            await interaction.followup.send("Pinned notes" if snapshot["notes"] else "No pinned notes.",
                                            ephemeral=True)
            for index in range(0, len(snapshot["notes"]), 4):
                rows = snapshot["notes"][index:index + 4]
                await interaction.followup.send("\n".join(
                    f"{escaped(note['body'])}\n`{note['note_id']}` · revision {note['revision']} · "
                    f"Seen by {', '.join(p for p, at in note['seen_at'].items() if at) or 'nobody'}" for note in rows
                ), ephemeral=True)
            return
        photo = None
        if attachment is not None:
            if not 0 < attachment.size <= MAX_UPLOAD:
                await interaction.followup.send("Choose a JPEG or PNG under 8 MiB.", ephemeral=True)
                return
            try:
                payload = await asyncio.wait_for(attachment.read(), timeout=15)
                photo = await asyncio.to_thread(prepare_photo, payload)
            except (ValueError, OSError, discord.HTTPException):
                await interaction.followup.send("Could not read that photo. Use a single JPEG or PNG under 8 MiB.",
                                                ephemeral=True)
                return
        reply = await asyncio.to_thread(bridge.board.apply, command, command["device_id"], person, photo=photo)
        if reply["status"] == "accepted":
            await asyncio.to_thread(bridge.send_state)
            message = f"Accepted. Note ID `{reply['note_id']}`."
        else:
            message = f"Board rejected the request ({reply['error']})."
        await interaction.followup.send(message, ephemeral=True)

    @tree.command(name="together-pin", description="Pin a note to Together Display", guild=guild)
    async def pin(interaction: discord.Interaction, note: app_commands.Range[str, 1, 160]):
        await execute(interaction, "note.create", body=note)

    @tree.command(name="together-photo", description="Pin a photo to Together Display", guild=guild)
    async def photo(interaction: discord.Interaction, image: discord.Attachment,
                    caption: app_commands.Range[str, 1, 160] | None = None):
        await execute(interaction, "note.create", attachment=image, body=caption or "Photo")

    @tree.command(name="together-seen", description="Mark a pinned note as seen", guild=guild)
    async def seen(interaction: discord.Interaction, note_id: app_commands.Range[str, 36, 36]):
        await execute(interaction, "note.seen", note_id=note_id)

    @tree.command(name="together-archive", description="Archive one of your notes", guild=guild)
    async def archive(interaction: discord.Interaction, note_id: app_commands.Range[str, 36, 36],
                      revision: app_commands.Range[int, 1]):
        await execute(interaction, "note.archive", note_id=note_id, expected_revision=revision)

    @tree.command(name="together-board", description="Show your shared pinned notes", guild=guild)
    async def board(interaction: discord.Interaction):
        await execute(interaction, "note.list")

    client.run(token, log_handler=None)
