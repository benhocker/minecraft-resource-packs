"""Build a pack from packs/<id>/ into dist/<id>-<mc version>.zip.

    python3 -m mcpack.build ore-highlight
    python3 -m mcpack.build ore-highlight --install
    python3 -m mcpack.build ore-highlight --modules minecraft,create --mods-dir ~/mods
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image

from . import ore_highlight, sources

REPO = Path(__file__).resolve().parent.parent
EMISSIVE_SUFFIX = "_e"  # OptiFine emissive textures: <texture>_e.png glows in the dark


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


def resolve_source(ns: str, overrides: dict[str, Path], mods_dir: Path | None):
    if ns in overrides:
        return sources.Source(ns, overrides[ns])
    jar = sources.find_minecraft_jar() if ns == "minecraft" else sources.find_mod_jar(ns, mods_dir)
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
            cache[ns] = resolve_source(ns, overrides, mods_dir)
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
                                                   ore.get("glow"), return_painted=True)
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
            count += 1
            if f"{ns}:{ore['texture']}" == meta.get("icon"):
                icon_img = img
        print(f"[ok]   {ns}: {count} textures from {src.jar.name}")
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
    ap.add_argument("--format", help="resource pack format MAJOR[.MINOR] if it can't be detected")
    ap.add_argument("--install", action="store_true", help="copy the zip into <minecraft dir>/resourcepacks")
    args = ap.parse_args(argv)
    zip_path = build(args.pack, args)
    if args.install:
        dest = sources.minecraft_dir() / "resourcepacks"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(zip_path, dest / zip_path.name)
        print(f"Installed to {dest / zip_path.name}")


if __name__ == "__main__":
    main()
