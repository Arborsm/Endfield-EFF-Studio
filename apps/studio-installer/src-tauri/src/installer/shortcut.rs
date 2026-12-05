//! Windows 快捷方式（.lnk）写入：桌面与开始菜单。
//!
//! 快捷方式名 = `<app_display_name>.lnk`，目标 = `<install_dir>/<main_app_exe>`。

use anyhow::{Context, Result};
use std::path::{Path, PathBuf};

use crate::ProductConfig;

fn shortcut_file_name(config: &ProductConfig) -> String {
    format!("{}.lnk", config.app_display_name)
}

/// 创建桌面快捷方式。
pub(crate) fn create_desktop_shortcut(config: &ProductConfig, install_path: &Path) -> Result<()> {
    let desktop = dirs::desktop_dir().with_context(|| "Cannot find Desktop directory")?;
    let shortcut_path = desktop.join(shortcut_file_name(config));
    let exe_path = install_path.join(config.main_app_exe);

    create_lnk(&shortcut_path, &exe_path, install_path)?;
    log::info!("Created desktop shortcut at {}", shortcut_path.display());
    Ok(())
}

/// 创建开始菜单快捷方式（直接平铺在 Programs 下，不建子目录）。
pub(crate) fn create_start_menu_shortcut(
    config: &ProductConfig,
    install_path: &Path,
) -> Result<()> {
    let start_menu = get_start_menu_dir()?;
    let shortcut_path = start_menu.join(shortcut_file_name(config));
    let exe_path = install_path.join(config.main_app_exe);

    create_lnk(&shortcut_path, &exe_path, install_path)?;
    log::info!("Created Start Menu shortcut at {}", shortcut_path.display());
    Ok(())
}

pub(crate) fn remove_desktop_shortcut(config: &ProductConfig) -> Result<()> {
    if let Some(desktop) = dirs::desktop_dir() {
        let shortcut_path = desktop.join(shortcut_file_name(config));
        if shortcut_path.exists() {
            std::fs::remove_file(&shortcut_path)?;
        }
    }
    Ok(())
}

pub(crate) fn remove_start_menu_shortcut(config: &ProductConfig) -> Result<()> {
    let start_menu = get_start_menu_dir()?;
    let shortcut_path = start_menu.join(shortcut_file_name(config));
    if shortcut_path.exists() {
        std::fs::remove_file(&shortcut_path)?;
    }
    Ok(())
}

/// 当前用户的 Start Menu Programs 目录。
fn get_start_menu_dir() -> Result<PathBuf> {
    let appdata =
        std::env::var("APPDATA").with_context(|| "APPDATA environment variable not set")?;
    Ok(PathBuf::from(appdata)
        .join("Microsoft")
        .join("Windows")
        .join("Start Menu")
        .join("Programs"))
}

fn create_lnk(shortcut_path: &Path, target: &Path, _working_dir: &Path) -> Result<()> {
    let lnk = mslnk::ShellLink::new(target)
        .with_context(|| format!("Failed to create shell link for {}", target.display()))?;

    // mslnk 的 API 有限；需要图标/参数/工作目录时再换 windows crate 的 IShellLink。
    lnk.create_lnk(shortcut_path)
        .with_context(|| format!("Failed to write shortcut to {}", shortcut_path.display()))?;

    log::info!(
        "Created shortcut: {} -> {}",
        shortcut_path.display(),
        target.display()
    );
    Ok(())
}
