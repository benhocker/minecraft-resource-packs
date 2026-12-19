# minecraft-resource-packs

A monorepo of Minecraft Java resource packs. Each pack lives in `packs/<id>/` and is built
into `dist/<id>.zip`.

**No Mojang or mod artwork is stored in this repo.** Packs are generated at build time from
the jars already on your machine (your Minecraft version jar, your mods folder).

## Packs

| Pack | What it does |
| --- | --- |
| `ore-highlight` | Leaves ores looking vanilla but draws a 1px glowing border in each ore's color round the block (copper alternates green and orange), so ores are easy to spot even in dark caves. Vein outlines and a saturation boost can be turned back on in `pack.json`. |

## Quick start

You need Python 3.9+ and Minecraft Java installed. Start the game once with the version you
play, so the launcher downloads it. Packs are built from that version's jar.

### macOS

```sh
./setup.sh                                               # makes .venv and installs Pillow
.venv/bin/python -m mcpack.build ore-highlight --install # builds dist/ore-highlight.zip, copies it to resourcepacks
.venv/bin/python -m unittest discover -s tests -t .      # tests
```

(`python3 -m pip install -r requirements.txt` and plain `python3` also work on macOS.)

### Ubuntu / Linux

Ubuntu 23.04 and later refuse a system-wide `pip install`, so use the venv that `setup.sh` makes:

```sh
sudo apt install python3 python3-venv     # once, if setup.sh says venv is missing
./setup.sh
.venv/bin/python -m mcpack.build ore-highlight --install --download
```

`--download` is only needed when the game hasn't been launched on this machine yet. It fetches the
official client jar for `--mc-version` (default 26.4.1) from Mojang's version manifest
(`piston-meta.mojang.com`), checks its SHA-1, and caches it in `~/.cache/mcpack/minecraft/`
(`~/Library/Caches/mcpack/minecraft/` on macOS), outside the launcher folder and the repo. Later
builds reuse the cached jar without `--download`. If the game folder doesn't exist yet, `--install`
creates `~/.minecraft/resourcepacks` for you.

The game folder is found automatically for the official launcher (`~/.minecraft`), the Flatpak
(`~/.var/app/com.mojang.Minecraft/.minecraft`) and the Snap (`~/snap/<snap>/<revision>/.minecraft`, e.g. `~/snap/mc-installer/665/.minecraft`).
A folder the game has actually used (it has `versions/`, `launcher_profiles.json` or `options.txt`) wins
over an empty one, and `--install` prints the folder it picked.
Anywhere else, set `MINECRAFT_DIR`:

```sh
MINECRAFT_DIR=/path/to/.minecraft .venv/bin/python -m mcpack.build ore-highlight --install
```

### Which Minecraft jar is used

The newest vanilla jar in `<game folder>/versions` that contains textures, else one cached by `--download`. Mod loader versions
(Fabric, Quilt, Forge) are skipped. To pick one, pass `--mc-version 26.4.1` (or set
`MC_VERSION`), or give a jar directly with `--jar minecraft=/path/to/26.4.1.jar`. The pack format
is read from that jar; if that fails, pass `--format MAJOR[.MINOR]`.

In game: Options → Resource Packs, move the pack to the right. After a rebuild, press F3+T to reload.

## Supporting another mod

Each pack has one JSON file per namespace in `packs/<id>/modules/`. To add a mod:

1. Copy `packs/ore-highlight/modules/example-mod.json.disabled` to `<modid>.json`.
2. Set `namespace` to the mod id and list its ore textures (paths are relative to
   `assets/<modid>/textures/`). `base` names a host block from `bases`; prefix a base path with
   `minecraft:` to borrow vanilla stone etc. Use `"mode": "whole"` for blocks that are entirely ore.
3. Build. Modules whose jar isn't found are skipped, so you can keep many modules committed and
   only the ones you have installed get built. Point at jars with `--mods-dir` or `--jar <modid>=PATH`.

Tune the look globally in `pack.json` (`style`), per module, or per ore: `boost` (vein saturation/contrast on or off), `saturation`, `contrast`,
`outline` (0..1 blend toward the glow color), `outline_width` (pixels), `diagonal`, `frame` (border
width in pixels, 0 for none), `threshold`, plus optional per-ore `glow` and `frame_glow` colors
(`frame_glow` colors the block border and defaults to `glow`; a list of colors makes a dashed border,
with `frame_dash` setting the dash length). Set `"emissive": true`
in `pack.json` to make the outlines glow in the dark: it writes `_e.png` overlays (used by OptiFine)
and, for full-cube blocks, block models that draw the overlay again at full brightness in vanilla.

## Adding a new pack

Create `packs/<new-id>/pack.json` plus a `modules/` folder. Shared tooling is in `mcpack/`
(`sources.py` reads jars, `build.py` assembles the zip); a new kind of texture effect is a new module
next to `ore_highlight.py`.

## Layout

```
mcpack/                  shared build tooling
packs/ore-highlight/     pack.json + modules/<namespace>.json
tests/
build/, dist/            generated, git-ignored
```
