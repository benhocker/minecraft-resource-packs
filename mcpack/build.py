"""Build a pack from packs/<id>/ into dist/<id>-<mc version>.zip.

    python3 -m mcpack.build ore-highlight
    python3 -m mcpack.build ore-highlight --install
    python3 -m mcpack.build ore-highlight --modules minecraft,create --mods-dir ~/mods
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image

from . import ore_highlight, sources

REPO = Path(__file__).resolve().parent.parent
# <texture>_e.png holds just the outline/border pixels. OptiFine glows it by name;
# in vanilla, the generated block models draw it again with light_emission 15.
EMISSIVE_SUFFIX = "_e"


FACES = ("down", "up", "north", "south", "west", "east")
# Simple full-cube parents and which texture variable each face uses.
CUBE_PARENTS = {
    "block/cube_all": dict.fromkeys(FACES, "all"),
    "block/cube_column": {"down": "end", "up": "end", **dict.fromkeys(FACES[2:], "side")},
}


def _strip_ns(ref: str) -> str:
    return ref.split(":", 1)[1] if ":" in ref else ref


def glow_model(model: dict, ns: str, glowing: set[str]) -> dict | None:
    """Vanilla emissive version of a full-cube block model.

    Returns a model that draws the normal cube plus a second, full-bright
    (light_emission 15) cube using each face's `_e` overlay texture, so outlines
    glow in dark caves without OptiFine. None if the model isn't a simple cube
    or none of its textures has an overlay.
    """
    faces = CUBE_PARENTS.get(_strip_ns(model.get("parent", "")))
    tex = model.get("textures", {})
    if not faces or not all(isinstance(tex.get(v), str) for v in set(faces.values())):
        return None
    face_tex = {f: _strip_ns(tex[v]) for f, v in faces.items()}
    if not any(t in glowing for t in face_tex.values()):
        return None
    textures = {"particle": f"{ns}:{face_tex['north']}"}
    base_faces, glow_faces = {}, {}
    for f, t in face_tex.items():
        textures[f] = f"{ns}:{t}"
        base_faces[f] = {"texture": f"#{f}", "cullface": f}
        if t in glowing:
            textures[f"{f}_glow"] = f"{ns}:{t}{EMISSIVE_SUFFIX}"
            glow_faces[f] = {"texture": f"#{f}_glow", "cullface": f}
    return {
        "parent": "block/block",
        "textures": textures,
        "elements": [
            {"from": [0, 0, 0], "to": [16, 16, 16], "faces": base_faces},
            {"from": [0, 0, 0], "to": [16, 16, 16], "light_emission": 15, "shade": False,
             "faces": glow_faces},
        ],
    }


def load_modules(pack_dir: Path, wanted: list[str] | None) -> list[dict]:
    mods = []
    for f in sorted((pack_dir / "modules").glob("*.json")):
        m = json.loads(f.read_text())
        if wanted is None or m["namespace"] in wanted:
            mods.append(m)
    if wanted:
        missing = set(wanted) - {m["namespace"] for m in mods}
        if missing:
            sys.exit(f"No module file for: {', '.join(sorted(missing))}")
    return mods


def resolve_source(ns: str, overrides: dict[str, Path], mods_dir: Path | None,
                   mc_version: str | None = None, download: bool = False):
    if ns in overrides:
        return sources.Source(ns, overrides[ns])
    if ns == "minecraft":
        # Order: launcher's versions folder, then jars cached by an earlier --download.
        jar = sources.find_minecraft_jar(version=mc_version) or sources.cached_minecraft_jar(mc_version)
        if jar is None and download:
            version = mc_version or sources.DEFAULT_MC_VERSION
            try:
                jar = sources.download_client_jar(version)
            except (OSError, RuntimeError, ValueError, KeyError) as e:
                sys.exit(f"Could not download Minecraft {version}: {e}")
        if jar is None:
            where = sources.minecraft_dir() / "versions"
            want = f"version {mc_version}" if mc_version else "a vanilla version"
            sys.exit(f"No Minecraft jar with textures for {want} in {where}.\n"
                     "Add --download to fetch the official client jar from Mojang"
                     f" (version {mc_version or sources.DEFAULT_MC_VERSION}), or start the game once\n"
                     "with that version in the launcher, or pass --jar minecraft=/path/to/<version>.jar,\n"
                     "or set MINECRAFT_DIR to your game folder.")
    else:
        jar = sources.find_mod_jar(ns, mods_dir)
    return sources.Source(ns, jar) if jar else None


def mcmeta(description: str, fmt, override: str | None) -> dict:
    if override:
        major, _, minor = override.partition(".")
        pack = {"min_format": [int(major), int(minor or 0)], "max_format": [int(major), int(minor or 0)]}
    elif fmt and fmt[0] == "min_max":
        pack = {"min_format": [fmt[1], fmt[2]], "max_format": [fmt[1], fmt[2]]}
    elif fmt and fmt[0] == "legacy":
        pack = {"pack_format": fmt[1]}
    else:
        sys.exit("Could not detect the pack format from the Minecraft jar; pass --format MAJOR[.MINOR]")
    pack["description"] = description
    return {"pack": pack}


def build(pack_id: str, args) -> Path:
    pack_dir = REPO / "packs" / pack_id
    meta = json.loads((pack_dir / "pack.json").read_text())
    overrides = {k: Path(v).expanduser() for k, v in (kv.split("=", 1) for kv in args.jar)}
    mods_dir = Path(args.mods_dir).expanduser() if args.mods_dir else None
    out_dir = REPO / "build" / pack_id
    if out_dir.exists():
        shutil.rmtree(out_dir)

    cache: dict[str, object] = {}

    def get_source(ns):
        if ns not in cache:
            cache[ns] = resolve_source(ns, overrides, mods_dir, getattr(args, "mc_version", None),
                                       getattr(args, "download", False))
        return cache[ns]

    mc_fmt = None
    icon_img = None
    emissive_used = False
    total = 0
    wanted = args.modules.split(",") if args.modules else None
    for mod in load_modules(pack_dir, wanted):
        ns = mod["namespace"]
        src = get_source(ns)
        if src is None:
            print(f"[skip] {ns}: no jar found (use --jar {ns}=PATH or --mods-dir)")
            continue
        if ns == "minecraft":
            mc_fmt = sources.resource_format(src.version_info())
        bases = {}
        count = 0
        glowing: set[str] = set()
        for ore in mod["ores"]:
            raw = src.read_texture(ore["texture"])
            if raw is None:
                print(f"[warn] {ns}: missing texture {ore['texture']}")
                continue
            mode = ore.get("mode", "overlay")
            base = None
            if mode == "overlay":
                key = ore["base"]
                if key not in bases:
                    bns, _, bpath = mod["bases"][key].rpartition(":")
                    bsrc = get_source(bns or ns)  # "minecraft:block/stone" reaches into another namespace
                    b = bsrc.read_texture(bpath) if bsrc else None
                    bases[key] = Image.open(io.BytesIO(b)) if b else None
                base = bases[key]
                if base is None:
                    print(f"[warn] {ns}: missing base {key} for {ore['texture']}")
                    continue
            style = {**meta.get("style", {}), **mod.get("style", {}), **ore.get("style", {})}
            img, painted = ore_highlight.highlight(Image.open(io.BytesIO(raw)), base, style, mode,
                                                   ore.get("glow"), return_painted=True,
                                                   frame_glow=ore.get("frame_glow"))
            dest = out_dir / src.texture_path(ore["texture"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            img.save(dest)
            if meta.get("emissive") and painted:
                # OptiFine-style emissive overlay: only the glow pixels, drawn at full brightness
                emi = Image.new("RGBA", img.size, (0, 0, 0, 0))
                ipx, epx = img.load(), emi.load()
                for xy in painted:
                    epx[xy] = ipx[xy]
                emi.save(dest.with_name(dest.stem + EMISSIVE_SUFFIX + ".png"))
                emissive_used = True
                glowing.add(ore["texture"])
            count += 1
            if f"{ns}:{ore['texture']}" == meta.get("icon"):
                icon_img = img
        models = 0
        if glowing:
            for mid, model in src.block_models().items():
                gm = glow_model(model, ns, glowing)
                if gm:
                    mdest = out_dir / "assets" / ns / "models" / f"{mid}.json"
                    mdest.parent.mkdir(parents=True, exist_ok=True)
                    mdest.write_text(json.dumps(gm, indent=2))
                    models += 1
        print(f"[ok]   {ns}: {count} textures, {models} glowing models from {src.jar.name}")
        total += count

    if total == 0:
        sys.exit("Nothing was built (no textures found).")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "pack.mcmeta").write_text(json.dumps(mcmeta(meta["description"], mc_fmt, args.format), indent=2))
    if emissive_used:
        props = out_dir / "assets" / "minecraft" / "optifine" / "emissive.properties"
        props.parent.mkdir(parents=True, exist_ok=True)
        props.write_text(f"suffix.emissive={EMISSIVE_SUFFIX}\n")
    if icon_img:
        icon_img.resize((128, 128), Image.NEAREST).save(out_dir / "pack.png")

    dist = REPO / "dist"
    dist.mkdir(exist_ok=True)
    zip_path = dist / f"{pack_id}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out_dir.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out_dir).as_posix())
    print(f"Built {zip_path} ({total} textures)")
    return zip_path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack", help="pack id, i.e. a directory under packs/")
    ap.add_argument("--modules", help="comma-separated namespaces (default: all modules with a jar found)")
    ap.add_argument("--jar", action="append", default=[], metavar="NS=PATH", help="explicit jar for a namespace")
    ap.add_argument("--mods-dir", help="folder of mod jars (default: <minecraft dir>/mods)")
    ap.add_argument("--mc-version", default=os.environ.get("MC_VERSION"),
                    help="vanilla version to read textures from, e.g. 26.4.1 (default: $MC_VERSION or newest)")
    ap.add_argument("--download", action="store_true",
                    help="if no vanilla jar is found, download the official client jar from Mojang "
                         f"(--mc-version, default {sources.DEFAULT_MC_VERSION}) into a cache folder")
    ap.add_argument("--format", help="resource pack format MAJOR[.MINOR] if it can't be detected")
    ap.add_argument("--install", action="store_true", help="copy the zip into <minecraft dir>/resourcepacks")
    args = ap.parse_args(argv)
    zip_path = build(args.pack, args)
    if args.install:
        game = sources.minecraft_dir()
        print(f"Game folder: {game}  (set MINECRAFT_DIR to use another)")
        fresh = not game.is_dir()
        dest = game / "resourcepacks"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(zip_path, dest / zip_path.name)
        print(f"Installed to {dest / zip_path.name}")
        if fresh:
            print(f"Note: {game} didn't exist yet, so it was created. If your launcher uses another\n"
                  "folder, set MINECRAFT_DIR and run again. Start the game, then turn the pack on in\n"
                  "Options -> Resource Packs.")


if __name__ == "__main__":
    main()
