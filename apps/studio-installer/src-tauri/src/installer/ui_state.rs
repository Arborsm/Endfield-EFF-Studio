//! Endfield Studio 首启设置与安装器状态。
//!
//! Studio 的用户数据固定在 `<config>/Endfield-Studio/data`；GUI 设置是
//! `data/work/gui-settings.json`。安装器只合并写入语言，绝不重建或清空既有设置。

use crate::ProductConfig;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::path::{Path, PathBuf};

const INSTALLER_STATE_FILE: &str = "installer-state.json";

#[derive(Debug, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
struct InstallerState {
    last_install_path: String,
}

fn product_root(config: &ProductConfig) -> Result<PathBuf, String> {
    Ok(dirs::config_dir()
        .ok_or_else(|| "Failed to resolve the user config directory".to_string())?
        .join(config.data_root_dir_name))
}

fn data_work_root(config: &ProductConfig) -> Result<PathBuf, String> {
    Ok(product_root(config)?.join("data").join("work"))
}

pub(crate) fn ensure_gui_settings_path(config: &ProductConfig) -> Result<PathBuf, String> {
    let work = data_work_root(config)?;
    std::fs::create_dir_all(&work).map_err(|e| {
        format!(
            "Failed to create {} settings directory: {}",
            config.app_display_name, e
        )
    })?;
    Ok(work.join("gui-settings.json"))
}

fn installer_state_path(config: &ProductConfig) -> Result<PathBuf, String> {
    let root = product_root(config)?;
    std::fs::create_dir_all(&root)
        .map_err(|e| format!("Failed to create installer state directory: {e}"))?;
    Ok(root.join(INSTALLER_STATE_FILE))
}

pub(crate) fn read_last_install_path(config: &ProductConfig) -> Option<String> {
    let state_path = installer_state_path(config).ok()?;
    let content = std::fs::read_to_string(state_path).ok()?;
    let state: InstallerState = serde_json::from_str(&content).ok()?;
    let trimmed = state.last_install_path.trim();
    (!trimmed.is_empty()).then(|| trimmed.to_string())
}

pub(crate) fn persist_last_install_path(config: &ProductConfig, install_path: &Path) {
    let Ok(state_path) = installer_state_path(config) else {
        return;
    };
    let state = InstallerState {
        last_install_path: install_path.to_string_lossy().to_string(),
    };
    if let Ok(body) = serde_json::to_string_pretty(&state) {
        let _ = std::fs::write(state_path, body);
    }
}

pub(crate) fn normalize_app_language(config: &ProductConfig, lang: &str) -> Option<&'static str> {
    let normalized = lang.trim().to_ascii_lowercase();
    if normalized.is_empty() {
        return None;
    }
    config.language_aliases.iter().find_map(|(code, alias)| {
        (normalized == *alias
            || normalized
                .strip_prefix(*alias)
                .is_some_and(|rest| rest.starts_with('-')))
        .then_some(*code)
    })
}

pub(crate) fn resolve_app_language(
    config: &ProductConfig,
    requested: &str,
) -> Result<&'static str, String> {
    if requested.trim().is_empty() {
        return Ok(config.default_app_language);
    }
    normalize_app_language(config, requested).ok_or_else(|| "Unsupported app language".to_string())
}

pub(crate) fn read_saved_app_language(config: &ProductConfig) -> Option<String> {
    let settings_file = ensure_gui_settings_path(config).ok()?;
    let content = std::fs::read_to_string(settings_file).ok()?;
    let root: Value = serde_json::from_str(&content).ok()?;
    normalize_app_language(config, root.get("language")?.as_str()?).map(str::to_string)
}

fn read_or_create_settings(path: &Path) -> Result<Value, String> {
    let mut root = if path.exists() {
        let content = std::fs::read_to_string(path)
            .map_err(|e| format!("Failed to read gui-settings.json: {e}"))?;
        serde_json::from_str(&content).unwrap_or_else(|_| Value::Object(Map::new()))
    } else {
        Value::Object(Map::new())
    };
    if !root.is_object() {
        root = Value::Object(Map::new())
    }
    Ok(root)
}

fn write_settings(path: &Path, root: &Value) -> Result<(), String> {
    let formatted = serde_json::to_string_pretty(root)
        .map_err(|e| format!("Failed to serialize gui-settings.json: {e}"))?;
    let tmp = path.with_extension("json.tmp");
    std::fs::write(&tmp, formatted)
        .map_err(|e| format!("Failed to write gui-settings.json: {e}"))?;
    std::fs::rename(&tmp, path).map_err(|e| format!("Failed to replace gui-settings.json: {e}"))
}

/// 把安装器选择的语言合并进 Studio 的持久设置；其他设置原样保留。
pub(crate) fn apply_first_launch_language(
    config: &ProductConfig,
    app_language: &str,
) -> Result<(), String> {
    let language = resolve_app_language(config, app_language)?;
    let settings_file = ensure_gui_settings_path(config)?;
    let mut root = read_or_create_settings(&settings_file)?;
    let obj = root
        .as_object_mut()
        .ok_or_else(|| "Invalid gui-settings root".to_string())?;
    obj.insert("language".to_string(), Value::String(language.to_string()));
    write_settings(&settings_file, &root)
}

/// 把安装器确认过的游戏目录合并进 Studio 设置；仅在路径看起来是有效游戏目录时调用。
pub(crate) fn apply_game_dir(config: &ProductConfig, game_dir: &Path) -> Result<(), String> {
    let settings_file = ensure_gui_settings_path(config)?;
    let mut root = read_or_create_settings(&settings_file)?;
    let obj = root
        .as_object_mut()
        .ok_or_else(|| "Invalid gui-settings root".to_string())?;
    obj.insert(
        "game_dir".to_string(),
        Value::String(game_dir.to_string_lossy().to_string()),
    );
    write_settings(&settings_file, &root)
}
