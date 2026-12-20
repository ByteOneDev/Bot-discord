"""Configuration lue depuis l'environnement (fichier .env en local)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

log = logging.getLogger(__name__)


class ConfigError(RuntimeError):
    """Configuration absente ou invalide."""


def _parse_ids(raw: str) -> frozenset[int]:
    """\"123, 456;789\" -> {123, 456, 789}. Les entrees invalides sont signalees."""
    ids = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        # isascii() : "²".isdigit() est vrai mais int("²") echoue.
        if part.isascii() and part.isdigit():
            ids.add(int(part))
        else:
            log.warning("ADMIN_IDS : entree ignoree %r (ID numerique attendu).", part)
    return frozenset(ids)


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)  # jamais dans les logs
    admin_ids: frozenset[int]
    data_dir: Path
    port: int | None

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()

        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise ConfigError(
                "DISCORD_TOKEN manquant. En local, renseigne-le dans .env ; "
                "sur Railway, ajoute-le dans l'onglet Variables du service."
            )

        raw_port = os.getenv("PORT", "").strip()
        port: int | None = None
        if raw_port:
            if not (raw_port.isascii() and raw_port.isdigit()) or not 1 <= int(raw_port) <= 65535:
                raise ConfigError(f"PORT invalide : {raw_port!r} (entier 1-65535 attendu).")
            port = int(raw_port)

        return cls(
            token=token,
            admin_ids=_parse_ids(os.getenv("ADMIN_IDS", "")),
            data_dir=Path(os.getenv("DATA_DIR", "").strip() or "data"),
            port=port,
        )
