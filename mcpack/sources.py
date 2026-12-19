"""Locate and read textures from Minecraft / mod jars.

Packs in this repo never ship Mojang or mod artwork. They derive their textures at
build time from jars already on the player's machine.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

# Version used by --download when no --mc-version is given.
DEFAULT_MC_VERSION = "26.4.1"
# Mojang's official version manifest; client jars are fetched only from the URLs it lists.
VERSION_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


# Linux launchers keep the game folder in different places. Snap installs (e.g. "mc-installer")
# use ~/snap/<snap>/<revision>/.minecraft, with "current" linking to the live revision.
LINUX_DIRS = (
    ".minecraft",                                  # official launcher (.deb / tar.gz)
    ".var/app/com.mojang.Minecraft/.minecraft",    # Flatpak
)
# Files a launcher creates once the game has run; an empty folder (say, one made by an
# earlier --install) shouldn't beat a real one.
GAME_MARKERS = ("launcher_profiles.json", "versions", "options.txt")


def _linux_candidates(home: Path) -> list[Path]:
    found = [home / rel for rel in LINUX_DIRS]
    snaps = home / "snap"
    if snaps.is_dir():
        for snap in sorted(snaps.iterdir()):
            cur = snap / "current" / ".minecraft"
            if cur.is_dir():
                found.append(cur)
            revs = [d / ".minecraft" for d in snap.iterdir()
                    if d.name != "current" and (d / ".minecraft").is_dir()]
            revs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
            found.extend(revs)
    return found


def _is_game_dir(d: Path) -> bool:
    return any((d / m).exists() for m in GAME_MARKERS)


def minecraft_dir() -> Path:
    """The game folder: $MINECRAFT_DIR if set, else the launcher default for this OS.

    On Linux the first candidate that the game has actually used wins (official launcher,
    Flatpak, then Snap); failing that, the first that exists; failing that, ~/.minecraft.
    """
    env = os.environ.get("MINECRAFT_DIR")
    if env:
        return Path(env).expanduser()
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "minecraft"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", str(home))) / ".minecraft"
    candidates = _linux_candidates(home)
    for d in candidates:
        if d.is_dir() and _is_game_dir(d):
            return d
    for d in candidates:
        if d.is_dir():
            return d
    return home / LINUX_DIRS[0]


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


def _has_vanilla_textures(jar: Path) -> bool:
    try:
        with zipfile.ZipFile(jar) as z:
            return any(n.startswith("assets/minecraft/textures/") for n in z.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def find_minecraft_jar(mc_dir: Path | None = None, version: str | None = None) -> Path | None:
    """The vanilla client jar in <minecraft dir>/versions: `version` if given, else the newest.

    Mod loader version folders (Fabric, Quilt, Forge) hold jars without textures, so only
    jars that contain vanilla textures count.
    """
    versions = (mc_dir or minecraft_dir()) / "versions"
    jars = [p for p in versions.glob("*/*.jar") if p.stem == p.parent.name]
    if version:
        jars = [p for p in jars if p.stem == version]
    jars.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for jar in jars:
        if _has_vanilla_textures(jar):
            return jar
    return None


def cache_dir() -> Path:
    """Where downloaded client jars live: outside the launcher's folder and the repo."""
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Caches"
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA", str(home)))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
    return base / "mcpack" / "minecraft"


def _sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _get(url: str, opener) -> bytes:
    with opener(url) as r:
        return r.read()


def cached_minecraft_jar(version: str | None = None) -> Path | None:
    """A previously downloaded client jar: `version` if given, else the newest."""
    d = cache_dir()
    jars = [d / f"{version}.jar"] if version else sorted(d.glob("*.jar"), key=lambda p: p.stat().st_mtime,
                                                         reverse=True)
    for jar in jars:
        if jar.is_file() and _has_vanilla_textures(jar):
            return jar
    return None


def download_client_jar(version: str, opener=urllib.request.urlopen, log=print) -> Path:
    """Fetch the vanilla client jar for `version` from Mojang, check its SHA-1, cache it."""
    manifest = json.loads(_get(VERSION_MANIFEST, opener))
    entry = next((v for v in manifest.get("versions", []) if v.get("id") == version), None)
    if entry is None:
        raise RuntimeError(f"Minecraft version {version} is not in Mojang's version manifest.")
    client = json.loads(_get(entry["url"], opener))["downloads"]["client"]
    dest = cache_dir() / f"{version}.jar"
    if dest.is_file() and _sha1(dest) == client["sha1"]:
        return dest
    log(f"Downloading the Minecraft {version} client jar from Mojang ({client.get('size', 0) // 1_000_000} MB)...")
    data = _get(client["url"], opener)
    if hashlib.sha1(data).hexdigest() != client["sha1"]:
        raise RuntimeError(f"Downloaded jar for {version} failed its SHA-1 check; not saved.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    log(f"Saved {dest}")
    return dest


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
