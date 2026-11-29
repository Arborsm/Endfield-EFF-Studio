//! Native desktop helper commands: Explorer file/folder reveal and async DDS decoding.

use std::path::PathBuf;
use std::process::Command;

use crate::dds::{decode_dds_to_cache_sync, DecodedTexInfo};

#[tauri::command]
pub fn open_path(path: String) -> Result<(), String> {
    let trimmed = path.trim();
    if trimmed.is_empty() {
        return Err("empty path".to_string());
    }
    let p = PathBuf::from(trimmed);
    let target = if p.exists() {
        p
    } else if let Some(parent) = p.parent() {
        if parent.exists() {
            parent.to_path_buf()
        } else {
            return Err(format!("path does not exist: {trimmed}"));
        }
    } else {
        return Err(format!("path does not exist: {trimmed}"));
    };

    #[cfg(target_os = "windows")]
    {
        if target.is_file() {
            Command::new("explorer.exe")
                .arg(format!("/select,{}", target.display()))
                .spawn()
                .map_err(|e| format!("failed to launch explorer: {e}"))?;
        } else {
            Command::new("explorer.exe")
                .arg(target)
                .spawn()
                .map_err(|e| format!("failed to launch explorer: {e}"))?;
        }
        Ok(())
    }

    #[cfg(not(target_os = "windows"))]
    {
        Err(format!("unsupported platform for open_path: {}", target.display()))
    }
}

#[tauri::command]
pub async fn decode_eff_dds(
    package_dir: String,
    dds_rel: String,
    cache_dir: String,
    max_size: Option<u32>,
    flip_y: Option<bool>,
) -> Result<DecodedTexInfo, String> {
    let pkg = PathBuf::from(package_dir);
    let cache = PathBuf::from(cache_dir);
    let limit = max_size.unwrap_or(2048);
    let flip = flip_y.unwrap_or(true);
    tauri::async_runtime::spawn_blocking(move || {
        decode_dds_to_cache_sync(&pkg, &dds_rel, &cache, limit, flip)
    })
    .await
    .map_err(|e| format!("decode task join error: {e}"))?
}
