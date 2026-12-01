# Endfield EFF Studio For Linux

This is an attempt to migrate the tool to Linux platform.

**English** | [中文文档](README.zh-CN.md)

An all-in-one workbench for *Arknights: Endfield* mods: convert **EFMI/XXMI mods to EFF Format 3**, manage your EFF mod library, install runtime dependencies, and switch character skins in-game with the bundled END-key overlay plugin.

<img src="docs/screenshots/01-home.png" width="860" alt="Studio home page">

---

## In-game mod switcher

Press **`END`** in-game (rebindable in eff_mod_switcher.ini): pick a skin per character with one click, hot reload applies instantly, and per-part switches toggle right on the active card.

<table>
<tr>
<td><img src="docs/screenshots/12-switcher-overlay.png" width="590" alt="In-game switcher overlay"></td>
<td><img src="docs/screenshots/13-switcher-lightbox.png" width="370" alt="Preview zoom lightbox"></td>
</tr>
<tr><td align="center"><sub>3-column card panel — mutually-exclusive per character</sub></td><td align="center"><sub>Click any preview to zoom</sub></td></tr>
</table>

Full documentation: **[EFF Mod Switcher plugin docs](plugins/eff-mod-switcher/README.md)**.

## Conversion workspace & batch queue

Drop in a mod — the character is auto-detected by mesh index fingerprint; LODs, materials, transparent cloth, switches and physics are one click away, with the offline Blender audit trio running by default. Drop a whole folder of mods into the batch queue and each row resolves its own character.

<table>
<tr>
<td><img src="docs/screenshots/02-workspace.png" width="480" alt="Conversion workspace"></td>
<td><img src="docs/screenshots/03-batch-queue.png" width="480" alt="Batch queue"></td>
</tr>
<tr><td align="center"><sub>Conversion workspace</sub></td><td align="center"><sub>Batch queue with per-mod auto-detection</sub></td></tr>
</table>

## Mod library

<a href="docs/screenshots/04-mod-library.png"><img src="docs/screenshots/04-mod-library.png" width="700" alt="Mod library"></a>

- Active (`plugin\mods\`) and standby (`plugin\mod_library\`) packages in one grid: previews, character grouping, search, one-click enable (mutually exclusive per character) / disable / delete.
- Drop EFF archives or folders to import; startup scan warns about unmanaged folders and same-character conflicts.
- Auto-detects the XXMI Launcher / EFMI `Mods` folder and batch-converts anything not yet imported.
- **In-place hotkey editing** — record hotkeys or rename switches straight into `mod.ini` without reconversion.
- **Optional texture VRAM optimization** — downscale 8K/4K or uncompressed RGBA8 to 2K/1K BC7/BC5, per mod or library-wide, with backup and one-click restore.


## GameBanana mod browser & download manager

The built-in mod-site micro client: browse the Endfield catalog by category or character, open full mod pages with galleries, file notes, update logs and nested comments, and download straight into the library — EFMI archives land in the conversion staging area automatically.

<table>
<tr>
<td><img src="docs/screenshots/07-gamebanana.png" width="480" alt="GameBanana feed"></td>
<td><img src="docs/screenshots/08-gb-detail.png" width="480" alt="Mod detail page"></td>
</tr>
<tr><td align="center"><sub>Catalog with category/character filters</sub></td><td align="center"><sub>Mod page: gallery, files, scan status</sub></td></tr>
<tr>
<td><img src="docs/screenshots/09-gb-comments.png" width="480" alt="Nested comments"></td>
<td><img src="docs/screenshots/10-download-center.png" width="480" alt="Download manager"></td>
</tr>
<tr><td align="center"><sub>Comments with nested replies</sub></td><td align="center"><sub>Async downloads, persisted across restarts</sub></td></tr>
</table>

## 3D viewer

Preview EFF packages (official prefabs or converted mods) with skeletal animation, materials, expressions and stage backdrops — including companion packages on their own rigs.

<img src="docs/screenshots/11-viewer.png" width="700" alt="3D package viewer">

## Conversion core (CLI: `efmi2eff-cli.exe` / `studio/cli/convert.py`)

- **Dual input routes**: EFMI object-framework (Alpha-7/8, MergedSkeleton LOD0, VELO CrossIB, ShapeKeys) and raw XXMI / SSMT CrossIB direct-write packs.
- **Single-session fast pipeline**: cached official `.blend` files; reconstruction, bone naming, attachment, export and audits in one Blender session.
- **Unified switch parsing**: classic `[Key*]` hotkeys plus key-less menu/wheel UI variables, with automatic name cleanup and conflict-free combo-key assignment.
- **Material and rendering fixes**: `_BaseMap` vs pure-black `_EmissionMap` detection, transparent face overlay, BC1/BC3 → BC7 transcoding, hair `_DrawUnderBrow`, EFMITTL translucent-cloth donor detection.
- **Bilingual**: GUI, CLI, Blender preview add-on and the in-game switcher all ship `zh-CN` / `en-US`; CLI supports `--lang` / `EFMI2EFF_LANG` per run.

---

## Quick start

### Option 1: Download the release package (recommended)

Download `Endfield-EFF-Studio-v<version>-win64.zip` from GitHub Releases, extract it, and double-click **`Endfield-EFF-Studio.exe`**. Open the **Dependencies** page to install dependencies, the EFF framework, and the in-game switcher with one click.

### Option 2: Run from source

```powershell
# 1. Install Python dependencies (Python 3.12 / 3.13)
pip install -r requirements.txt

# 2. Start the desktop Studio
python studio/gui/main.py

# 3. Or convert one mod via CLI with the full audit trio
python studio/cli/convert.py `
  --mod inputs/efmi-mods/<mod-folder> `
  --install "E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mod_library" `
  --audit --yes --non-interactive
```

### Option 3: Linux (Wine toolchain)

The CLI export flow runs natively on Linux; Blender, AnimeStudio and `texconv.exe`
run through Wine because the EFF author add-on loads Windows-only DLLs. Point the
Studio at an existing Windows toolchain directory and a working Wine prefix:

```bash
export EFMI2EFF_DEPS_DIR="$HOME/Games/EFFStudio/dependencies"
export WINEPREFIX="$HOME/Games/endfield"
python -m studio.cli.convert --mod /path/to/EFMI/Mod --audit --yes --non-interactive
```

The desktop app also runs on Linux (Tauri 2 + WebKitGTK): build it with
`packaging/build_tauri_release.sh --zip` or run `pnpm --dir apps/studio-desktop
tauri dev` from a checkout.

See [docs/linux.md](docs/linux.md) for prerequisites, environment variables and
known limitations.

### Common CLI arguments

```text
--mod <path>                 EFMI/XXMI source mod directory (required)
--character <id>             target character id (auto-detected from mesh fingerprint/name when omitted)
--eff <path>                 official .eff source package; generated with AnimeStudio when missing
--out <path>                 output package directory (default outputs/exports/<name>)
--install <path>             copy result into this directory; targets named mod_library are written as mod.ini.off
--lods 0,1,2,3               official LOD targets to publish to
--audit                      run the Blender audit trio + mod.ini hotkey/texture checks after export
--physics off|inherit        experimental official physics inheritance
--no-switches / --no-colors  disable hotkey switches / colour variants
--no-ttl                     disable automatic TTL translucent material detection
--switch-key '$var=KEY'      override a switch hotkey (repeatable)
--switch-label '$var=Name'   override a switch display name (repeatable)
--yes --non-interactive      auto-confirm dependency downloads and never prompt
--lang system|zh-CN|en-US    override CLI progress/prompt language for this run
```

---

## Internationalization and repository layout

- Catalogs: `locales/studio/` (GUI/CLI), `locales/eff-mod-switcher/` (in-game plugin), `locales/blender-preview/` (Blender add-on) — keep `zh-CN` / `en-US` keys in sync and run `python scripts/check_i18n.py` before committing.
- `studio/` is the product runtime; `apps/studio-desktop/` holds the next-gen Tauri 2 + React + three.js desktop Studio (including the 3D viewer and GameBanana browser); `scripts/` holds research/batch/audit prototypes; `plugins/eff-mod-switcher/` is the C++ in-game plugin; `tools/` keeps only three transitional compatibility shims.

## Building and CI

```powershell
cmd /c plugins\eff-mod-switcher\build.bat                                   # in-game plugin
powershell -ExecutionPolicy Bypass -File packaging/build_tauri_release.ps1 -Zip   # full release zip
```

- [`.github/workflows/check.yml`](.github/workflows/check.yml) — every push/PR: C++ offline tests, Python unit tests, i18n validation, desktop typecheck/tests.
- [`.github/workflows/release.yml`](.github/workflows/release.yml) — `v*` tags; release notes come from [`CHANGELOG.md`](CHANGELOG.md), so update it before every version bump.
- [`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) — daily rolling pre-release.

## Documentation

- [Ardelia viewer implementation and verification notes (Chinese)](docs/ardelia-viewer.md)
- [EFF Mod Switcher plugin docs](plugins/eff-mod-switcher/README.md) · [Conversion pipeline notes](docs/conversion-pipeline.md) · [Input format facts](docs/efmi-input-format.md) · [Sample status](docs/sample-status.md)
- Screenshots are reproducible: `apps/studio-desktop/e2e/capture-readme.mjs` (desktop UI over WebView2 CDP), `scripts/dev/capture_gui_screenshots.py` (legacy Qt shell) and `eff_mod_switcher_preview.exe --screenshot` (in-game overlay).

## License and credits

**[GNU AGPL-3.0](LICENSE)** — builds on [EFF](https://github.com/ssice-a/EFF), [EFF-blender](https://github.com/ssice-a/EFF-blender), [AnimeStudio](https://github.com/ssice-a/AnimeStudio), [EFMI-Package](https://github.com/SpectrumQT/EFMI-Package), [XXMITools](https://github.com/leotorrez/XXMITools). Game assets are the property of Hypergryph; this repository does not contain any game assets.
