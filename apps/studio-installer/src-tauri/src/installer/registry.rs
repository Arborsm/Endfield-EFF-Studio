//! Windows 注册表写入：卸载项、安装位置、自启、文件关联。
//!
//! - 卸载项 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\<...>`（Add/Remove Programs）
//! - 安装位置 `HKCU\Software\{manufacturer}\{product_name}`（镜像 Tauri NSIS `MANUPRODUCTKEY`）
//! - 自启 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`
//! - 文件关联 `HKCU\Software\Classes`（仅当 [`FileAssociation`] 非空，即仅 Launcher 的 `.mfpack`）
//!
//! 所有键/值名都来自 [`ProductConfig`]，本文件不再出现任何产品字面量。

use anyhow::{Context, Result};
use std::path::Path;
use winreg::RegKey;
use winreg::enums::*;

use crate::ProductConfig;

fn quote_windows_path(path: &Path) -> String {
    format!("\"{}\"", path.display())
}

fn normalize_registry_path(value: &str) -> Option<String> {
    let trimmed = value.trim();
    let unquoted = trimmed
        .strip_prefix('"')
        .and_then(|v| v.strip_suffix('"'))
        .unwrap_or(trimmed)
        .trim();
    if unquoted.is_empty() {
        None
    } else {
        Some(unquoted.to_string())
    }
}

/// 在 Add/Remove Programs 注册卸载项。
///
/// `version` 必须是**被装产品版本**（取载荷 manifest），不是安装器版本。
pub(crate) fn register_uninstall_entry(
    config: &ProductConfig,
    install_path: &Path,
    version: &str,
    uninstall_command: &str,
) -> Result<()> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let (key, _) = hkcu
        .create_subkey(config.uninstall_key)
        .with_context(|| "Failed to create uninstall registry key")?;

    let exe_path = install_path.join(config.main_app_exe);

    key.set_value("DisplayName", &config.app_display_name)?;
    key.set_value("DisplayVersion", &version)?;
    key.set_value("Publisher", &config.manufacturer)?;
    key.set_value("MainBinaryName", &config.main_app_exe)?;
    key.set_value("InstallLocation", &quote_windows_path(install_path))?;
    key.set_value("DisplayIcon", &quote_windows_path(&exe_path))?;
    key.set_value("UninstallString", &uninstall_command)?;
    key.set_value("QuietUninstallString", &uninstall_command)?;
    key.set_value("NoModify", &1u32)?;
    key.set_value("NoRepair", &1u32)?;

    log::info!("Registered uninstall entry at {}", config.uninstall_key);
    Ok(())
}

/// 与 Tauri NSIS `MANUPRODUCTKEY` 默认值写法（默认安装目录 / 升级判据）同形。
pub(crate) fn register_tauri_install_location(
    config: &ProductConfig,
    install_path: &Path,
) -> Result<()> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let path = config.manufacturer_product_key();
    let (key, _) = hkcu
        .create_subkey(&path)
        .with_context(|| format!("Failed to create registry key {path}"))?;
    let dir = install_path.to_string_lossy();
    key.set_value("", &dir.as_ref())?;
    log::info!("Registered Tauri install location at {}", path);
    Ok(())
}

/// 读上次安装写入的安装目录（`MANUPRODUCTKEY` 默认值）。
pub(crate) fn read_tauri_install_location(config: &ProductConfig) -> Option<String> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let path = config.manufacturer_product_key();
    let key = hkcu.open_subkey(&path).ok()?;
    let value: String = key.get_value("").ok()?;
    normalize_registry_path(&value)
}

/// 删除 `MANUPRODUCTKEY`（HKCU 与 HKLM，对应 Tauri NSIS 的每用户/每机器）。
pub(crate) fn remove_tauri_install_location(config: &ProductConfig) -> Result<()> {
    let path = config.manufacturer_product_key();
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    if hkcu.delete_subkey_all(&path).is_ok() {
        log::info!("Removed HKCU Tauri install location key {}", path);
    }
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    if hklm.delete_subkey_all(&path).is_ok() {
        log::info!("Removed HKLM Tauri install location key {}", path);
    }
    Ok(())
}

/// 删除 Add/Remove Programs 项（每用户 + 每机器都试）。
pub(crate) fn remove_uninstall_entry(config: &ProductConfig) -> Result<()> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    if hkcu.delete_subkey_all(config.uninstall_key).is_ok() {
        log::info!("Removed HKCU uninstall key {}", config.uninstall_key);
    }
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    if hklm.delete_subkey_all(config.uninstall_key).is_ok() {
        log::info!("Removed HKLM uninstall key {}", config.uninstall_key);
    }
    Ok(())
}

/// 删除本产品的 `Run` 自启值。
pub(crate) fn remove_autostart_run_entry(config: &ProductConfig) -> Result<()> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let key = hkcu.open_subkey_with_flags(
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        KEY_READ | KEY_WRITE,
    );
    if let Ok(key) = key {
        let _ = key.delete_value(config.app_display_name);
        log::info!("Removed Run registry value for {}", config.app_display_name);
    }
    Ok(())
}

/// 注册每用户 `Run` 自启值，指向已安装主程序。
pub(crate) fn register_autostart_run_entry(
    config: &ProductConfig,
    install_path: &Path,
) -> Result<()> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let (key, _) = hkcu
        .create_subkey(r"Software\Microsoft\Windows\CurrentVersion\Run")
        .with_context(|| "Failed to open Run registry key")?;
    let exe_path = install_path.join(config.main_app_exe);
    key.set_value(config.app_display_name, &quote_windows_path(&exe_path))?;
    log::info!(
        "Registered Run autostart value for {} -> {}",
        config.app_display_name,
        exe_path.display()
    );
    Ok(())
}

/// `Uninstall\<...>` 里读出的数据（本安装器写的卸载项）。
#[derive(Debug, Clone)]
pub(crate) struct UninstallRegistryData {
    pub install_location: String,
    pub display_version: Option<String>,
    pub uninstall_string: Option<String>,
    pub hive: &'static str,
}

fn read_uninstall_key(
    config: &ProductConfig,
    root: RegKey,
    hive_name: &'static str,
) -> Option<UninstallRegistryData> {
    let key = root.open_subkey(config.uninstall_key).ok()?;
    let install_location: String = key.get_value("InstallLocation").ok()?;
    let display_version: Option<String> = key.get_value("DisplayVersion").ok();
    let uninstall_string: Option<String> = key.get_value("UninstallString").ok();
    Some(UninstallRegistryData {
        install_location: normalize_registry_path(&install_location)?,
        display_version,
        uninstall_string,
        hive: hive_name,
    })
}

/// 通过卸载注册表键探测既有安装（HKCU 优先，再 HKLM）。
pub(crate) fn read_existing_install_from_uninstall_registry(
    config: &ProductConfig,
) -> Option<UninstallRegistryData> {
    read_uninstall_key(config, RegKey::predef(HKEY_CURRENT_USER), "hkcu")
        .or_else(|| read_uninstall_key(config, RegKey::predef(HKEY_LOCAL_MACHINE), "hklm"))
}

/// 注册文件关联并通知外壳刷新。
///
/// 每个 [`crate::FileAssociation`] 写三处：
/// 1. `Classes\.<ext>` 默认值 = ProgId、`Content Type` = MIME；
/// 2. `Classes\.<ext>\OpenWithProgids` 增加同名值（「打开方式」里出现本产品）；
/// 3. `Classes\<ProgId>` 默认值 = 显示名、`DefaultIcon` = 主程序图标、
///    `shell\open\command` = 引号包住的主程序加 `"%1"`（双击 .mfpack 走本产品）。
///
/// 返回实际注册的条目数（配置为空时 0，不碰注册表）。
pub(crate) fn register_file_associations(
    config: &ProductConfig,
    install_path: &Path,
) -> Result<usize> {
    if config.file_associations.is_empty() {
        return Ok(0);
    }

    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let exe_path = install_path.join(config.main_app_exe);

    for association in config.file_associations {
        let extension_key = format!(r"Software\Classes\.{}", association.extension);
        let (extension, _) = hkcu
            .create_subkey(&extension_key)
            .with_context(|| format!("Failed to create registry key {extension_key}"))?;
        extension.set_value("", &association.prog_id)?;
        extension.set_value("Content Type", &association.mime_type)?;
        let (open_with, _) = extension
            .create_subkey("OpenWithProgids")
            .with_context(|| format!("Failed to create OpenWithProgids under {extension_key}"))?;
        open_with.set_value(association.prog_id, &"")?;

        let prog_id_key = format!(r"Software\Classes\{}", association.prog_id);
        let (prog_id, _) = hkcu
            .create_subkey(&prog_id_key)
            .with_context(|| format!("Failed to create registry key {prog_id_key}"))?;
        prog_id.set_value("", &association.description)?;
        let (icon, _) = prog_id
            .create_subkey("DefaultIcon")
            .with_context(|| format!("Failed to create DefaultIcon under {prog_id_key}"))?;
        icon.set_value("", &format!("{},0", quote_windows_path(&exe_path)))?;
        let (command, _) = prog_id
            .create_subkey(r"shell\open\command")
            .with_context(|| format!("Failed to create shell open command under {prog_id_key}"))?;
        command.set_value("", &format!("{} \"%1\"", quote_windows_path(&exe_path)))?;

        log::info!(
            "Registered file association .{} -> {} ({})",
            association.extension,
            association.prog_id,
            association.mime_type
        );
    }

    notify_shell_association_changed();
    Ok(config.file_associations.len())
}

/// 注销文件关联：删扩展名默认值/OpenWithProgids 值，并整体删掉本产品的 ProgId 键。
///
/// 只动本产品自己写的值——扩展名键本身保留（用户可能还有别的处理程序）。
pub(crate) fn remove_file_associations(config: &ProductConfig) -> Result<()> {
    if config.file_associations.is_empty() {
        return Ok(());
    }

    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    for association in config.file_associations {
        let extension_key = format!(r"Software\Classes\.{}", association.extension);
        if let Ok(extension) = hkcu.open_subkey_with_flags(&extension_key, KEY_READ | KEY_WRITE) {
            let _ = extension.delete_value("");
            let _ = extension.delete_value("Content Type");
            if let Ok(open_with) =
                extension.open_subkey_with_flags("OpenWithProgids", KEY_READ | KEY_WRITE)
            {
                let _ = open_with.delete_value(association.prog_id);
            }
            log::info!("Removed file association .{}", association.extension);
        }

        let prog_id_key = format!(r"Software\Classes\{}", association.prog_id);
        if hkcu.delete_subkey_all(&prog_id_key).is_ok() {
            log::info!("Removed ProgId key {}", prog_id_key);
        }
    }

    notify_shell_association_changed();
    Ok(())
}

/// 通知 shell 关联已变化（资源管理器图标/「打开方式」即时刷新）。
fn notify_shell_association_changed() {
    use std::ffi::c_void;

    const SHCNE_ASSOCCHANGED: i32 = 0x0800_0000;
    const SHCNF_IDLIST: u32 = 0x0000;

    // SAFETY(声明): shell32 导出符号，签名取自 Win32 头文件；调用点在 unsafe 块内。
    #[link(name = "shell32")]
    unsafe extern "system" {
        fn SHChangeNotify(
            w_event_id: i32,
            u_flags: u32,
            dw_item1: *const c_void,
            dw_item2: *const c_void,
        );
    }

    // SAFETY: SHChangeNotify with SHCNF_IDLIST + SHCNE_ASSOCCHANGED takes two null
    // ITEMIDLIST pointers by contract and owns no memory we hand over.
    unsafe {
        SHChangeNotify(
            SHCNE_ASSOCCHANGED,
            SHCNF_IDLIST,
            std::ptr::null(),
            std::ptr::null(),
        );
    }
}
