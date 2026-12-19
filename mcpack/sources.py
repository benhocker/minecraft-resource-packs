"""Locate and read textures from Minecraft / mod jars.

Packs in this repo never ship Mojang or mod artwork. They derive their textures at
build time from jars already on the player's machine.
"""
from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path


def minecraft_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "minecraft"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", str(Path.home()))) / ".minecraft"
    return Path.home() / ".minecraft"


class Source:
    """One namespace (e.g. 'minecraft', 'create') backed by a jar/zip file."""

    def __init__(self, namespace: str, jar: Path):
        self.namespace = namespace
        self.jar = Path(jar)
        self._zip = zipfile.ZipFile(self.jar)

    def texture_path(self, rel: str) -> str:
        return f"assets/{self.namespace}/textures/{rel}.png"

    def read_texture(self, rel: str) -> bytes | None:
        try:
            return self._zip.read(self.texture_path(rel))
        except KeyError:
            return None

    def block_models(self) -> dict[str, dict]:
        """All block models in this namespace, keyed by id like 'block/coal_ore'."""
        prefix = f"assets/{self.namespace}/models/"
        out = {}
        for n in self._zip.namelist():
            if n.startswith(prefix + "block/") and n.endswith(".json"):
                try:
                    out[n[len(prefix):-5]] = json.loads(self._zip.read(n))
                except ValueError:
                    continue
        return out

    def version_info(self) -> dict | None:
        try:
            return json.loads(self._zip.read("version.json"))
        except (KeyError, ValueError):
            return None


def find_minecraft_jar(mc_dir: Path | None = None) -> Path | None:
    versions = (mc_dir or minecraft_dir()) / "versions"
    jars = [p for p in versions.glob("*/*.jar") if p.stem == p.parent.name]
    jars.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return jars[0] if jars else None


def find_mod_jar(namespace: str, mods_dir: Path | None = None) -> Path | None:
    mods = mods_dir or (minecraft_dir() / "mods")
    prefix = f"assets/{namespace}/"
    for jar in sorted(mods.glob("*.jar")):
        try:
            with zipfile.ZipFile(jar) as z:
                if any(n.startswith(prefix) for n in z.namelist()):
                    return jar
        except zipfile.BadZipFile:
            continue
    return None


def resource_format(version_info: dict | None):
    """Return ('min_max', major, minor) / ('legacy', n) / None from a jar's version.json."""
    pv = (version_info or {}).get("pack_version") or {}
    if "resource_major" in pv:
        return ("min_max", int(pv["resource_major"]), int(pv.get("resource_minor", 0)))
    if "resource" in pv:
        return ("legacy", int(pv["resource"]))
    return None
