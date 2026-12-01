#!/usr/bin/env bash
# Portable Linux release assembly (the shell counterpart of
# build_tauri_release.ps1).
#
# Produces a portable directory with:
#   Endfield-EFF-Studio                            Tauri host (the shell)
#   studio_backend-<target-triple>                 frozen JSON-RPC sidecar
#   efmi2eff-cli                                   conversion CLI
# plus the resource tree (studio/, tools/, locales/, config/, assets/,
# plugins/, addon-scripts/, docs). User data (dependencies/, inputs/,
# outputs/, work/) is not part of the package.
#
# Requirements: python3 with requirements.txt installed, pnpm, rustup/cargo,
# and the Tauri Linux build dependencies (libwebkit2gtk-4.1-dev, libgtk-3-dev,
# libsoup-3.0-dev, librsvg2-dev). See docs/linux.md.
#
# Usage:
#   packaging/build_tauri_release.sh [--version 1.0.8] [--output DIR] [--zip]
#                                    [--skip-freeze] [--skip-frontend]
#                                    [--skip-plugin] [--clean-data]
#                                    [--seed-native-tools ZIP]
#
# --seed-native-tools bundles a pre-downloaded EFF shared-tools archive and its
# SHA256 next to the launcher; Endfield-EFF-Studio.sh then exports
# EFMI2EFF_NATIVE_TOOLS_ARCHIVE/_SHA256 so the first dependency install works
# offline.
#
# Rebuilding into an existing portable directory keeps its user data
# (dependencies/, inputs/, outputs/, work/, cache/, reports/) unless
# --clean-data is given: the portable layout uses the output directory as the
# data root, so wiping it would discard the downloaded toolchain.
#
# The in-game overlay DLL (plugins/eff-mod-switcher/bin/eff_mod_switcher.dll) is
# a Windows binary loaded by the game process; it is shipped as-is and must be
# rebuilt on Windows (build.bat) when its sources change.
set -euo pipefail

VERSION=""
OUTPUT=""
ZIP=0
SKIP_FREEZE=0
SKIP_FRONTEND=0
SKIP_PLUGIN=0
CLEAN_DATA=0
SEED_NATIVE_TOOLS=""
ADDON_SOURCE="${EFF_ADDON_SOURCE:-}"

usage() {
    sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --version) VERSION="${2:?}"; shift 2 ;;
        --output) OUTPUT="${2:?}"; shift 2 ;;
        --addon-source) ADDON_SOURCE="${2:?}"; shift 2 ;;
        --zip) ZIP=1; shift ;;
        --skip-freeze) SKIP_FREEZE=1; shift ;;
        --skip-frontend) SKIP_FRONTEND=1; shift ;;
        --skip-plugin) SKIP_PLUGIN=1; shift ;;
        --clean-data) CLEAN_DATA=1; shift ;;
        --seed-native-tools) SEED_NATIVE_TOOLS="${2:?}"; shift 2 ;;
        -h|--help) usage 0 ;;
        *) echo "unknown option: $1" >&2; usage 2 ;;
    esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-python3}"
if [[ -x ".venv/bin/python" ]] && .venv/bin/python -c 'import PyInstaller' >/dev/null 2>&1; then
    PY=".venv/bin/python"
fi
if [[ -z "$VERSION" ]]; then
    VERSION="$("$PY" -c 'from studio.version import APP_VERSION; print(APP_VERSION)' | tr -d '[:space:]')"
fi
PKG="$("$PY" -c 'from studio.version import PACKAGE_NAME; print(PACKAGE_NAME)' | tr -d '[:space:]')"
TARGET_TRIPLE="$("$PY" - <<'PY'
import platform
machine = platform.machine().lower()
arch = {'x86_64': 'x86_64', 'amd64': 'x86_64', 'aarch64': 'aarch64', 'arm64': 'aarch64'}.get(machine, machine)
print(f'{arch}-unknown-linux-gnu')
PY
)"
if [[ -z "$OUTPUT" ]]; then
    OUTPUT="release/$PKG-v$VERSION-linux-x64-tauri"
fi

echo "=== Version $VERSION, package $PKG, target $TARGET_TRIPLE ==="

if [[ $SKIP_PLUGIN -eq 0 ]]; then
    SWITCHER="plugins/eff-mod-switcher/bin/eff_mod_switcher.dll"
    if [[ ! -f "$SWITCHER" ]]; then
        echo "error: bundled plugin DLL not found: $SWITCHER" >&2
        exit 1
    fi
fi

if [[ $SKIP_FREEZE -eq 0 ]]; then
    echo "=== Freezing studio_backend ==="
    "$PY" -m PyInstaller --noconfirm --clean studio-backend.spec
    echo "=== Freezing efmi2eff-cli ==="
    "$PY" -m PyInstaller --noconfirm --clean --onefile --console --name efmi2eff-cli \
        --specpath build --hidden-import=configparser --hidden-import=dataclasses --hidden-import=ast \
        --hidden-import=numpy --hidden-import=PIL --hidden-import=PIL.Image \
        --paths=. tools/convert_mod.py
fi

if [[ $SKIP_FRONTEND -eq 0 ]]; then
    echo "=== Building Tauri host (release, no bundle) ==="
    ( cd apps/studio-desktop && pnpm exec tauri build --no-bundle )
else
    echo "=== Skipping Tauri rebuild; reusing existing release binary ==="
fi
HOST="apps/studio-desktop/src-tauri/target/release/studio-desktop"
if [[ ! -f "$HOST" ]]; then
    echo "error: Tauri host binary missing: $HOST" >&2
    exit 1
fi

echo "=== Assembling portable layout at $OUTPUT ==="
mkdir -p "$OUTPUT"
# The portable layout keeps its data root inside the output directory; only the
# program files below are owned by this script.
DATA_DIRS=(dependencies inputs outputs work cache reports)
if [[ $CLEAN_DATA -eq 1 ]]; then
    for dir in "${DATA_DIRS[@]}"; do
        rm -rf "$OUTPUT/$dir"
    done
else
    for dir in "${DATA_DIRS[@]}"; do
        [[ -d "$OUTPUT/$dir" ]] && echo "    preserving user data: $dir/"
    done
fi
rm -f "$OUTPUT/$PKG" "$OUTPUT/studio_backend" "$OUTPUT/studio_backend-"* "$OUTPUT/efmi2eff-cli"
rm -rf "$OUTPUT/studio" "$OUTPUT/tools" "$OUTPUT/locales" "$OUTPUT/config" \
       "$OUTPUT/assets" "$OUTPUT/blender_addons" "$OUTPUT/plugins" \
       "$OUTPUT/reference" "$OUTPUT/docs"

copy_tree() {
    local src="$1" dst="$2"
    mkdir -p "$dst"
    tar -C "$src" \
        --exclude '__pycache__' --exclude '*.pyc' --exclude '*.zip' \
        -cf - . | tar -C "$dst" -xf -
}

cp -f "$HOST" "$OUTPUT/$PKG"
cp -f "dist/studio_backend" "$OUTPUT/studio_backend-$TARGET_TRIPLE"
cp -f "dist/studio_backend" "$OUTPUT/studio_backend"
cp -f "dist/efmi2eff-cli" "$OUTPUT/efmi2eff-cli"
chmod +x "$OUTPUT/$PKG" "$OUTPUT/studio_backend-$TARGET_TRIPLE" \
    "$OUTPUT/studio_backend" "$OUTPUT/efmi2eff-cli"
if [[ -f packaging/linux-launcher.sh ]]; then
    cp -f packaging/linux-launcher.sh "$OUTPUT/$PKG.sh"
    chmod +x "$OUTPUT/$PKG.sh"
fi
if [[ -n "$SEED_NATIVE_TOOLS" ]]; then
    if [[ ! -f "$SEED_NATIVE_TOOLS" ]]; then
        echo "error: --seed-native-tools file not found: $SEED_NATIVE_TOOLS" >&2
        exit 1
    fi
    cp -f "$SEED_NATIVE_TOOLS" "$OUTPUT/native-tools.zip"
    if command -v sha256sum >/dev/null; then
        sha256sum "$OUTPUT/native-tools.zip" | awk '{print $1}' > "$OUTPUT/native-tools.zip.sha256"
    else
        shasum -a 256 "$OUTPUT/native-tools.zip" | awk '{print $1}' > "$OUTPUT/native-tools.zip.sha256"
    fi
    echo "    seeded native tools: native-tools.zip ($(cat "$OUTPUT/native-tools.zip.sha256"))"
fi

for dir in studio tools locales config; do
    if [[ -d "$dir" ]]; then
        copy_tree "$dir" "$OUTPUT/$dir"
    fi
done

mkdir -p "$OUTPUT/assets"
cp -f assets/app_icon.svg assets/app_icon.ico "$OUTPUT/assets/" 2>/dev/null || true
if [[ -d assets/character_icons ]]; then
    copy_tree assets/character_icons "$OUTPUT/assets/character_icons"
fi

if [[ $SKIP_PLUGIN -eq 0 ]]; then
    mkdir -p "$OUTPUT/plugins/eff-mod-switcher/bin"
    cp -f plugins/eff-mod-switcher/bin/eff_mod_switcher.dll "$OUTPUT/plugins/eff-mod-switcher/bin/"
    [[ -f plugins/eff-mod-switcher/README.md ]] && \
        cp -f plugins/eff-mod-switcher/README.md "$OUTPUT/plugins/eff-mod-switcher/"
fi

if [[ -d blender_addons ]]; then
    copy_tree blender_addons "$OUTPUT/blender_addons"
    PREVIEW_ADDON="blender_addons/eff_preview_materials.py"
    if [[ -f "$PREVIEW_ADDON" ]] && command -v zip >/dev/null; then
        rm -f "$OUTPUT/blender_addons/eff_preview_materials_addon.zip"
        ( cd blender_addons && zip -q -9 "$ROOT/$OUTPUT/blender_addons/eff_preview_materials_addon.zip" eff_preview_materials.py ) \
            2>/dev/null || true
    fi
fi

if [[ -d reference/upstream/EFF-blender ]]; then
    mkdir -p "$OUTPUT/reference/upstream"
    copy_tree reference/upstream/EFF-blender "$OUTPUT/reference/upstream/EFF-blender"
fi

if [[ -z "$ADDON_SOURCE" ]]; then
    for candidate in \
        "${EFMI2EFF_DEPS_DIR:-}/addon-scripts/addons/EFF_Blender" \
        "$ROOT/dependencies/addon-scripts/addons/EFF_Blender"; do
        if [[ -d "$candidate" ]]; then
            ADDON_SOURCE="$candidate"
            break
        fi
    done
fi
if [[ -n "$ADDON_SOURCE" && -d "$ADDON_SOURCE" ]]; then
    copy_tree "$ADDON_SOURCE" "$OUTPUT/addon-scripts/addons/EFF_Blender"
fi

for file in README.md README.zh-CN.md CHANGELOG.md LICENSE; do
    [[ -f "$file" ]] && cp -f "$file" "$OUTPUT/"
done
[[ -d docs ]] && copy_tree docs "$OUTPUT/docs"

if [[ $ZIP -eq 1 ]]; then
    # Resolve to an absolute path first: the zip runs after ``cd`` into the
    # output's parent, so a relative "$OUTPUT.zip" would be looked up twice.
    OUTPUT_DIR="$(cd "$(dirname "$OUTPUT")" && pwd)"
    ZIP_PATH="$OUTPUT_DIR/$(basename "$OUTPUT").zip"
    rm -f "$ZIP_PATH"
    ( cd "$OUTPUT_DIR" && zip -q -9 -r "$(basename "$ZIP_PATH")" "$(basename "$OUTPUT")" )
    echo "ZIP_WRITTEN $ZIP_PATH"
fi

echo "RELEASE_WRITTEN $OUTPUT"
