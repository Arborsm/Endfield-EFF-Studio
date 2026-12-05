# Endfield Studio

**English** | [简体中文](README.zh-CN.md)

[![Release](https://img.shields.io/github/v/release/Arborsm/Endfield-Studio?label=Release)](https://github.com/Arborsm/Endfield-Studio/releases/latest)
[![CI Check](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml)
[![Nightly](https://github.com/Arborsm/Endfield-Studio/actions/workflows/nightly.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/releases/tag/nightly)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Linux%20x64%20%2B%20Wine-informational)](docs/linux.md)

Desktop mod workbench for *Arknights: Endfield* covering **EFF**, **EFMI (XXMI)**, and **BEM (Better Endfield Next)** — manage loaders, convert mods, preview in 3D offline, browse GameBanana, and switch skins in-game.

<img src="docs/screenshots/01-home.png" width="860" alt="Endfield Studio home overview">

## Quick Start

1. Download the latest Windows custom installer `Endfield-Studio-Installer-v*-win64.exe` from **[GitHub Releases](https://github.com/Arborsm/Endfield-Studio/releases/latest)**. It supports a custom install folder, data-preserving in-place upgrades, and optional per-module dependency setup; the portable `.zip` remains available too.
2. Run **`Endfield-Studio.exe`**.
3. Open **Dependencies** to install or update your chosen mod loaders (`EFF` / `EFMI` / `BEM`), converter tools, and the in-game switcher in one click. Installer behavior is documented in **[docs/installer.md](docs/installer.md)**.

> **Linux (`x86_64` + Wine)**: the desktop app runs natively and bridges Windows-only tools through Wine. See **[docs/linux.md](docs/linux.md)**.

---

## Features

### Unified Mod Library (`EFF` · `EFMI` · `BEM`)

- Manage loaders and mod folders for all three ecosystems side by side, with automatic coexistence conflict warnings.
- Filter by character, catch multi-mod conflicts, enable per-character exclusive mode, and switch saved **Mod Profiles** in one click.
- Edit EFF switch hotkeys or downscale VRAM textures without reconverting, edit BEM presets directly, and send EFMI mods straight to conversion.

<img src="docs/screenshots/04-mod-library.png" width="860" alt="Unified Mod Library">

### Dual-Engine Mod Conversion

- **EFMI → EFF**: drop folders or `.zip` / `.7z` / `.rar` archives — auto-detects **37+ playable characters**, special/boss forms, and all **87 weapons**, preserving switches, color variants, translucency, and body sliders.
- **EFMI → BEM (Fast, No Blender)**: converts EFMI mods into `.bem` packages in seconds using pure Python, keeping option groups and shape sliders intact.
- **Batch Queue**: drag in multiple mods at once with per-item auto-detection and direct install.

<table>
<tr>
<td><img src="docs/screenshots/02-workspace.png" width="480" alt="EFF Conversion Workspace"></td>
<td><img src="docs/screenshots/03-batch-queue.png" width="480" alt="Batch Conversion Queue"></td>
</tr>
<tr>
<td align="center"><sub>Conversion Workspace</sub></td>
<td align="center"><sub>Batch Queue</sub></td>
</tr>
</table>

### Offline 3D Viewer

- Preview EFF, EFMI, and BEM mods alongside official operators, weapons, NPCs, and facilities with game-accurate toon shading.
- Plays animations, 94 facial expressions, companions (e.g. Ardelia's pink sheep), and synced multilingual audio directly from local game files, falling back online only when local assets are absent.
- Toggle switches and sliders live, click **Compare Vanilla**, or save the current angle as a `4:3` mod cover.

<img src="docs/screenshots/11-viewer.png" width="860" alt="3D Studio Viewer">

### GameBanana Browser & Download Center

- Browse *Endfield* mods by category, sort order, or character with full galleries, changelogs, and nested comments.
- Pick your target ecosystem (**EFF**, **EFMI**, or **BEM**) — downloads extract, import, or convert automatically, with one-click redeploy without re-downloading.

<table>
<tr>
<td><img src="docs/screenshots/07-gamebanana.png" width="480" alt="GameBanana mod feed"></td>
<td><img src="docs/screenshots/08-gb-detail.png" width="480" alt="GameBanana mod detail"></td>
</tr>
<tr>
<td align="center"><sub>GameBanana Feed</sub></td>
<td align="center"><sub>Mod Detail & Target Ecosystem</sub></td>
</tr>
</table>

### In-Game Mod Switcher (`END`)

- Press **`END`** in-game to open the overlay, swap skins per character with instant hot reload, or zoom covers full-screen.
- Toggle outfit switches and drag body sliders directly inside the active card, with stray physical mod hotkeys shielded by default.
- See **[plugins/eff-mod-switcher/README.md](plugins/eff-mod-switcher/README.md)** for full keybind and config options.

<table>
<tr>
<td><img src="docs/screenshots/12-switcher-overlay.png" width="590" alt="In-game Mod Switcher overlay"></td>
<td><img src="docs/screenshots/13-switcher-lightbox.png" width="370" alt="In-game cover lightbox"></td>
</tr>
<tr>
<td align="center"><sub>In-Game <code>END</code> Overlay</sub></td>
<td align="center"><sub>Full-Screen Cover Preview</sub></td>
</tr>
</table>

<details>
<summary>More Screenshots (Dependencies, Diagnostics, Comments &amp; Download Center)</summary>

<br>

<table>
<tr>
<td><img src="docs/screenshots/05-dependencies.png" width="480" alt="Dependencies and Storage"></td>
<td><img src="docs/screenshots/06-logs.png" width="480" alt="Diagnostics and Logs"></td>
</tr>
<tr>
<td align="center"><sub>Dependencies &amp; Cache Cleanup</sub></td>
<td align="center"><sub>Diagnostics &amp; Log Export</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/09-gb-comments.png" width="480" alt="GameBanana comments"></td>
<td><img src="docs/screenshots/10-download-center.png" width="480" alt="Download Center"></td>
</tr>
<tr>
<td align="center"><sub>Comment Threads</sub></td>
<td align="center"><sub>Download Center</sub></td>
</tr>
</table>

</details>

---

## CLI Usage

```powershell
# Convert an EFMI/XXMI character or weapon mod to EFF (with offline Blender audits)
python -m studio.cli.convert --mod <mod-folder> --install "<game>\plugin\mod_library" --audit --yes --non-interactive

# Convert an EFMI/XXMI mod to BEM in pure Python (no Blender)
python -m studio.cli.convert_bem --mod <mod-folder> --deploy --auto-enable
```

Run `python -m studio.cli.convert --help` or `python -m studio.cli.convert_bem --help` for all options.

## Development & Building

```powershell
git clone --recurse-submodules https://github.com/Arborsm/Endfield-Studio.git
cd Endfield-Studio
pip install -r requirements.txt
pnpm --dir apps/studio-desktop install
pnpm --dir apps/studio-desktop tauri dev
```

<details>
<summary>Repository layout &amp; release build commands</summary>

- `studio/` — Python backend, ecosystem adapters (`eff` / `efmi` / `bem`), converters, offline 3D viewer decoders, CLI, and JSON-RPC sidecar.
- `apps/studio-desktop/` — Tauri 2 + React + Three.js desktop frontend.
- `plugins/eff-mod-switcher/` — C++17 in-game overlay plugin (`eff_mod_switcher.dll`).
- `locales/` & `packaging/` — bilingual catalogs (`zh-CN` / `en-US`) and portable release scripts.

```powershell
# Build C++ in-game switcher + run tests
cmd /c plugins\eff-mod-switcher\build.bat

# Build Windows portable release ZIP
powershell -ExecutionPolicy Bypass -File packaging/build_tauri_release.ps1 -Zip
```

</details>

## Technical Documentation

- **Architecture**: [Multi-Ecosystem Architecture](docs/ecosystem-architecture.md) · [Three-Ecosystem Survey](docs/endfield-studio-ecosystem-survey.md)
- **Conversion**: [EFMI → EFF Pipeline](docs/conversion-pipeline.md) · [EFMI Input Format](docs/efmi-input-format.md) · [BEM Pure-Python Pipeline](docs/bem-pipeline.md)
- **Viewer & Guides**: [3D Viewer Notes](docs/ardelia-viewer.md) · [Linux & Wine Guide](docs/linux.md) · [Sample Status](docs/sample-status.md)
- **Other**: [In-Game Switcher Guide](plugins/eff-mod-switcher/README.md) · [Changelog](CHANGELOG.md)

## License & Credits

Released under **[GNU AGPL-3.0](LICENSE)**. Built on [EFF](https://github.com/ssice-a/EFF), [EFF-blender](https://github.com/ssice-a/EFF-blender), [AnimeStudio](https://github.com/ssice-a/AnimeStudio), [Better Endfield](https://github.com/Dr-hydra/Better-Endfield), [XXMI Launcher](https://github.com/SpectrumQT/XXMI-Launcher), [EFMI-Package](https://github.com/SpectrumQT/EFMI-Package), and [XXMITools](https://github.com/leotorrez/XXMITools). *Arknights: Endfield* assets belong to Hypergryph / GRYPHLINK; no game assets are distributed here.
