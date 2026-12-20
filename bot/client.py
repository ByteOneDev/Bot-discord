"""Construction et demarrage du client Discord."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from .config import Config
from .storage import ExpStore

log = logging.getLogger(__name__)

EXTENSIONS = (
    "bot.cogs.citation",
    "bot.cogs.pomodoro",
    "bot.cogs.exp",
)


class StudyBot(commands.Bot):
    def __init__(self, config: Config) -> None:
        # Le bot n'utilise que des commandes slash : aucun intent privilegie
        # (Message Content, Server Members) n'est necessaire. Moindre privilege.
        intents = discord.Intents.default()
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            # Seules les mentions de membres notifient : jamais @everyone/@here ni roles.
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=True, replied_user=False
            ),
        )

        self.config = config
        self.exp_store = ExpStore(config.data_dir / "exp.json")
        self.tree.on_error = self.on_app_command_error

    async def setup_hook(self) -> None:
        """Appele par discord.py avant la connexion à la gateway."""
        await self.exp_store.load()

        for extension in EXTENSIONS:
            try:
                await self.load_extension(extension)
                log.info("Extension %s chargee.", extension)
            except Exception:
                log.exception("Echec du chargement de %s", extension)

        try:
            synced = await self.tree.sync()
            log.info("%d commande(s) slash synchronisee(s).", len(synced))
        except discord.HTTPException:
            log.exception("Erreur de synchronisation des commandes slash")

    async def on_ready(self) -> None:
        log.info("Connecte en tant que %s (%d serveur(s)).", self.user, len(self.guilds))

    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        """Repond toujours quelque chose a l'utilisateur au lieu de « l'application ne repond pas »."""
        if isinstance(error, app_commands.NoPrivateMessage):
            message = "Cette commande doit etre utilisee dans un serveur."
        elif isinstance(error, app_commands.CommandOnCooldown):
            message = f"Doucement ! Reessaie dans {error.retry_after:.0f} s."
        elif isinstance(error, app_commands.CheckFailure):
            message = "Tu n'as pas la permission d'utiliser cette commande."
        else:
            command = interaction.command.qualified_name if interaction.command else "?"
            log.error("Erreur dans /%s", command, exc_info=error)
            message = "Une erreur inattendue est survenue. Reessaie plus tard."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException:
            pass
