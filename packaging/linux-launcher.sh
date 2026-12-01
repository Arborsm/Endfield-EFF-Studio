#!/usr/bin/env bash
# Convenience launcher for the portable Linux build.
#
# Reuses a migrated Windows toolchain and the game's Wine prefix when the
# corresponding variables are not already set, then starts the Tauri host.
# Everything it finds is optional: without results the host falls back to
# downloading its own toolchain and to the automatic prefix discovery.
set -u

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
APP="$HERE/Endfield-EFF-Studio"
if [[ ! -x "$APP" ]]; then
    echo "error: Endfield-EFF-Studio binary not found next to $0" >&2
    exit 1
fi

have_nativepack() {
    [[ -f "$1/nativepack/eff_author_assets.dll" && -f "$1/nativepack/eff_author_core.dll" ]]
}

# Offline seed: a pre-downloaded shared-tools archive shipped next to the app.
if [[ -z "${EFMI2EFF_NATIVE_TOOLS_ARCHIVE:-}" && -f "$HERE/native-tools.zip" \
    && -f "$HERE/native-tools.zip.sha256" ]]; then
    export EFMI2EFF_NATIVE_TOOLS_ARCHIVE="$HERE/native-tools.zip"
    export EFMI2EFF_NATIVE_TOOLS_SHA256="$(tr -d '[:space:]' < "$HERE/native-tools.zip.sha256")"
    echo "[launcher] offline native tools: $EFMI2EFF_NATIVE_TOOLS_ARCHIVE"
fi

if [[ -z "${EFMI2EFF_DEPS_DIR:-}" ]]; then
    for root in "$HOME"/Games/* "$HOME"/games/* "$HOME/.local/share"/Endfield-EFF-Studio*; do
        [[ -d "$root" ]] || continue
        tools_root="$root/dependencies/eff-resources/tools"
        [[ -d "$tools_root" ]] || continue
        for tools in "$tools_root"/*; do
            if [[ -d "$tools" ]] && have_nativepack "$tools"; then
                export EFMI2EFF_DEPS_DIR="$root/dependencies"
                echo "[launcher] EFMI2EFF_DEPS_DIR=$EFMI2EFF_DEPS_DIR"
                break 2
            fi
        done
    done
fi

if [[ -z "${WINEPREFIX:-}" && -z "${EFMI_WINE_PREFIX:-}" ]]; then
    for prefix in "$HOME/.wine" "$HOME"/Games/* "$HOME"/games/*; do
        [[ -d "$prefix/drive_c" ]] || continue
        if [[ -d "$prefix/drive_c/Program Files/Hypergryph Launcher/games" \
            || -d "$prefix/drive_c/Program Files/GRYPHLINK/games" \
            || -n "$(compgen -G "$prefix/drive_c/*/games/*" || true)" ]]; then
            export WINEPREFIX="$prefix"
            echo "[launcher] WINEPREFIX=$WINEPREFIX"
            break
        fi
    done
fi

exec "$APP" "$@"
