"""Persistance simple des points d'experience dans un fichier JSON.

Le fichier est ecrit de maniere atomique (fichier temporaire + fsync +
os.replace) et les acces sont serialises par un verrou asyncio.

Attention : sur Railway le disque est ephemere. Pour conserver les points entre
deux deploiements, monte un volume et pointe DATA_DIR dessus (ex. /data).
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger(__name__)

# Borne de securite : evite qu'un total depasse ce que Discord/JSON gerent bien.
MAX_POINTS = 10**12


def _is_snowflake(value: object) -> bool:
    return isinstance(value, str) and value.isascii() and value.isdigit()


class ExpStore:
    """Points d'experience, indexes par serveur puis par membre."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = asyncio.Lock()
        self._data: dict[str, dict[str, int]] = {}

    async def load(self) -> None:
        async with self._lock:
            self._data = await asyncio.to_thread(self._read)
        total = sum(len(members) for members in self._data.values())
        log.info("Points d'experience charges : %d membre(s) depuis %s.", total, self._path)

    def _quarantine(self) -> None:
        """Met de cote un fichier illisible au lieu de l'ecraser a la prochaine ecriture."""
        backup = self._path.with_name(f"{self._path.name}.corrupt-{int(time.time())}")
        try:
            os.replace(self._path, backup)
            log.error("Fichier %s illisible, sauvegarde dans %s.", self._path, backup)
        except OSError:
            log.exception("Impossible de mettre de cote %s", self._path)

    def _read(self) -> dict[str, dict[str, int]]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            log.exception("Fichier %s illisible.", self._path)
            self._quarantine()
            return {}
        if not isinstance(raw, dict):
            self._quarantine()
            return {}

        data: dict[str, dict[str, int]] = {}
        skipped = 0
        for guild, members in raw.items():
            if not _is_snowflake(guild) or not isinstance(members, dict):
                skipped += 1
                continue
            clean: dict[str, int] = {}
            for user, points in members.items():
                # bool est un int en Python : on l'exclut explicitement.
                if (
                    not _is_snowflake(user)
                    or isinstance(points, bool)
                    or not isinstance(points, int)
                ):
                    skipped += 1
                    continue
                clean[user] = max(0, min(points, MAX_POINTS))
            data[guild] = clean
        if skipped:
            log.warning("%d entree(s) invalide(s) ignoree(s) dans %s.", skipped, self._path)
        return data

    @staticmethod
    def _write(path: Path, data: dict[str, dict[str, int]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)

    async def _commit(self, data: dict[str, dict[str, int]]) -> None:
        """Ecrit sur disque puis, seulement si l'ecriture reussit, met a jour la memoire."""
        await asyncio.to_thread(self._write, self._path, data)
        self._data = data

    def get(self, guild_id: int, user_id: int) -> int:
        return self._data.get(str(guild_id), {}).get(str(user_id), 0)

    async def add(self, guild_id: int, user_id: int, points: int) -> int:
        """Ajoute des points et renvoie le nouveau total."""
        if points <= 0:
            raise ValueError("points doit etre strictement positif")
        async with self._lock:
            data = copy.deepcopy(self._data)
            members = data.setdefault(str(guild_id), {})
            total = min(members.get(str(user_id), 0) + points, MAX_POINTS)
            members[str(user_id)] = total
            await self._commit(data)
            return total

    async def reset(self, guild_id: int, user_id: int) -> None:
        async with self._lock:
            data = copy.deepcopy(self._data)
            members = data.get(str(guild_id))
            if not members or str(user_id) not in members:
                return
            del members[str(user_id)]
            if not members:
                del data[str(guild_id)]
            await self._commit(data)
