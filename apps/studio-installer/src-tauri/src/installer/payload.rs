//! 载荷清单（`payload-manifest.json`）读取、预检、已安装清单与卸载目标。
//!
//! 清单是安装的**前置必需件**：没有清单、清单为空、或清单声明的载荷里没有主程序，
//! 一律拒绝安装。
//!
//! 已安装清单（`installed-payload-manifest.json`）是本切片新增：升级时用它算出
//! 「旧载荷有、新载荷没有」的差集，把上一版本残留文件清掉——否则 `uninstall.exe`
//! 会换成新版安装器，而新版安装器的内嵌清单里没有旧文件，它们就永远留在磁盘上。
//! 初始版本（没有这个文件）的安装升级时不做差集清理，只做备份/回滚。

use crate::EmbeddedPayload;
use crate::ProductConfig;
use serde::Deserialize;
use std::fs::File;
use std::io::{Cursor, Read};
use std::path::{Path, PathBuf};

/// 载荷清单文件名（在 payload 根，安装时不落盘）。
pub(crate) const PAYLOAD_MANIFEST_FILE: &str = "payload-manifest.json";
/// 已安装载荷清单文件名（安装在 `<install_dir>/\` 下，卸载时随目录一起删除）。
pub(crate) const INSTALLED_MANIFEST_FILE: &str = "installed-payload-manifest.json";
/// 主程序可信下限：低于 5MB 的「主程序」不是真载荷（占位文件/截断）。
const MIN_WINDOWS_APP_EXE_BYTES: u64 = 5 * 1024 * 1024;

/// 载荷清单。未知字段（`size`/`sha256`/`generatedAt` …）原样保留在 `raw` 里。
#[derive(Debug, Clone, Deserialize)]
pub(crate) struct PayloadManifest {
    #[serde(default)]
    files: Vec<PayloadManifestFile>,
    /// 被装产品版本（安装器版本 ≠ 产品版本；`DisplayVersion` 取这里）。
    #[serde(default)]
    version: Option<String>,
    /// 原始 JSON 文本；升级时原样落盘，避免丢失 producer 写入的字段。
    #[serde(skip)]
    raw: String,
}

#[derive(Debug, Clone, Deserialize)]
struct PayloadManifestFile {
    path: String,
}

impl PayloadManifest {
    pub(crate) fn raw(&self) -> &str {
        &self.raw
    }

    /// 清单声明的被装版本（去空白、空串视为未声明）。
    pub(crate) fn declared_version(&self) -> Option<&str> {
        self.version
            .as_deref()
            .map(str::trim)
            .filter(|version| !version.is_empty())
    }

    /// 清单文件条目（已按 `..` 逃逸规则消毒）。
    pub(crate) fn relative_paths(&self) -> Result<Vec<PathBuf>, String> {
        self.files
            .iter()
            .map(|entry| sanitize_manifest_relative_path(&entry.path))
            .collect()
    }
}

/// `DisplayVersion`：清单声明的被装版本；清单没声明时退回产品版本并告警。
///
/// 原实现写的是 `env!("CARGO_PKG_VERSION")`——那是**安装器**版本，跟被装产品版本
/// 无关，装 1.2.0 的产品会显示安装器自己的 0.1.0。
pub(crate) fn resolve_installed_version(
    config: &ProductConfig,
    manifest: &PayloadManifest,
) -> String {
    match manifest.declared_version() {
        Some(version) => version.to_string(),
        None => {
            log::warn!(
                "payload manifest declares no version; falling back to product version {}",
                config.product_version
            );
            config.product_version.to_string()
        }
    }
}

/// 清单条目必须是安装目录内的相对路径（拒绝绝对路径与 `..` 逃逸）。
pub(crate) fn sanitize_manifest_relative_path(raw: &str) -> Result<PathBuf, String> {
    let path = PathBuf::from(raw);
    if path.is_absolute() {
        return Err(format!("Manifest entry must be relative: {raw}"));
    }

    if path
        .components()
        .any(|component| matches!(component, std::path::Component::ParentDir))
    {
        return Err(format!("Manifest entry escapes install directory: {raw}"));
    }

    Ok(path)
}

pub(crate) fn is_payload_manifest_path(relative_path: &Path) -> bool {
    relative_path
        .file_name()
        .and_then(|name| name.to_str())
        .map(|name| name.eq_ignore_ascii_case(PAYLOAD_MANIFEST_FILE))
        .unwrap_or(false)
}

/// 载荷解包过滤器：清单本身不落盘（安装目录里只留已安装清单）。
pub(crate) fn should_install_payload_path(relative_path: &Path) -> bool {
    !is_payload_manifest_path(relative_path)
}

// ── 读取 ───────────────────────────────────────────────────────────────────

pub(crate) fn read_payload_manifest_from_zip_bytes(
    zip_bytes: &[u8],
    source_label: &str,
) -> Result<PayloadManifest, String> {
    let reader = Cursor::new(zip_bytes);
    let mut archive = zip::ZipArchive::new(reader)
        .map_err(|e| format!("Invalid zip from {source_label}: {e}"))?;
    read_payload_manifest_from_zip_archive(&mut archive, source_label)
}

pub(crate) fn read_payload_manifest_from_zip_file(
    path: &Path,
    source_label: &str,
) -> Result<PayloadManifest, String> {
    let file = File::open(path)
        .map_err(|e| format!("Failed to open payload zip ({source_label}): {e}"))?;
    let mut archive = zip::ZipArchive::new(file)
        .map_err(|e| format!("Invalid payload zip ({source_label}): {e}"))?;
    read_payload_manifest_from_zip_archive(&mut archive, source_label)
}

fn read_payload_manifest_from_zip_archive<R: Read + std::io::Seek>(
    archive: &mut zip::ZipArchive<R>,
    source_label: &str,
) -> Result<PayloadManifest, String> {
    for index in 0..archive.len() {
        let mut file = archive
            .by_index(index)
            .map_err(|e| format!("Failed to read payload entry ({source_label}): {e}"))?;
        let entry_name = file
            .name()
            .map_err(|e| format!("Payload entry name is not valid UTF-8 ({source_label}): {e}"))?;
        let file_name = zip_entry_file_name(&entry_name);
        if !file_name.eq_ignore_ascii_case(PAYLOAD_MANIFEST_FILE) {
            continue;
        }
        let mut raw = String::new();
        file.read_to_string(&mut raw)
            .map_err(|e| format!("Failed to read payload manifest ({source_label}): {e}"))?;
        return parse_payload_manifest(&raw, source_label);
    }

    Err(format!(
        "Payload manifest is missing from {source_label}. Refusing unsafe install."
    ))
}

pub(crate) fn read_payload_manifest_from_dir(
    path: &Path,
    source_label: &str,
) -> Result<PayloadManifest, String> {
    let manifest_path = path.join(PAYLOAD_MANIFEST_FILE);
    let raw = std::fs::read_to_string(&manifest_path).map_err(|e| {
        format!(
            "Failed to read payload manifest from {} ({}): {}",
            source_label,
            manifest_path.display(),
            e
        )
    })?;
    parse_payload_manifest(&raw, source_label)
}

/// 解析清单并保留原始文本；空清单（没有 files 条目）视为无效载荷。
pub(crate) fn parse_payload_manifest(
    raw: &str,
    source_label: &str,
) -> Result<PayloadManifest, String> {
    let mut manifest: PayloadManifest = serde_json::from_str(raw)
        .map_err(|e| format!("Invalid payload manifest from {source_label}: {e}"))?;
    if manifest.files.is_empty() {
        return Err(format!(
            "Payload manifest from {source_label} lists no files. Refusing unsafe install."
        ));
    }
    manifest.raw = raw.to_string();
    Ok(manifest)
}

fn zip_entry_file_name(entry_name: &str) -> &str {
    entry_name.rsplit(['/', '\\']).next().unwrap_or(entry_name)
}

// ── 预检 ───────────────────────────────────────────────────────────────────

pub(crate) fn preflight_validate_payload_zip_bytes(
    config: &ProductConfig,
    zip_bytes: &[u8],
    source_label: &str,
) -> Result<(), String> {
    let reader = Cursor::new(zip_bytes);
    let mut archive = zip::ZipArchive::new(reader)
        .map_err(|e| format!("Invalid zip from {source_label}: {e}"))?;
    preflight_validate_payload_zip_archive(config, &mut archive, source_label)
}

pub(crate) fn preflight_validate_payload_zip_file(
    config: &ProductConfig,
    path: &Path,
    source_label: &str,
) -> Result<(), String> {
    let file = File::open(path)
        .map_err(|e| format!("Failed to open payload zip ({source_label}): {e}"))?;
    let mut archive = zip::ZipArchive::new(file)
        .map_err(|e| format!("Invalid payload zip ({source_label}): {e}"))?;
    preflight_validate_payload_zip_archive(config, &mut archive, source_label)
}

fn preflight_validate_payload_zip_archive<R: Read + std::io::Seek>(
    config: &ProductConfig,
    archive: &mut zip::ZipArchive<R>,
    source_label: &str,
) -> Result<(), String> {
    let mut exe_size: Option<u64> = None;
    for index in 0..archive.len() {
        let file = archive
            .by_index(index)
            .map_err(|e| format!("Failed to read payload entry ({source_label}): {e}"))?;
        if file.is_dir() {
            continue;
        }
        let entry_name = file
            .name()
            .map_err(|e| format!("Payload entry name is not valid UTF-8 ({source_label}): {e}"))?;
        if zip_entry_file_name(&entry_name).eq_ignore_ascii_case(config.main_app_exe) {
            exe_size = Some(file.size());
            break;
        }
    }

    let size = exe_size.ok_or_else(|| {
        format!(
            "Payload from {source_label} does not contain {}",
            config.main_app_exe
        )
    })?;
    validate_payload_exe_size(config, size, source_label)
}

pub(crate) fn preflight_validate_payload_dir(
    config: &ProductConfig,
    path: &Path,
    source_label: &str,
) -> Result<(), String> {
    let app_exe = path.join(config.main_app_exe);
    let meta = std::fs::metadata(&app_exe).map_err(|_| {
        format!(
            "Payload directory from {source_label} does not contain {}",
            app_exe.display()
        )
    })?;
    validate_payload_exe_size(config, meta.len(), source_label)
}

fn validate_payload_exe_size(
    config: &ProductConfig,
    size: u64,
    source_label: &str,
) -> Result<(), String> {
    if size < MIN_WINDOWS_APP_EXE_BYTES {
        return Err(format!(
            "Payload {} from {source_label} is too small ({size} bytes)",
            config.main_app_exe
        ));
    }
    Ok(())
}

// ── 已安装清单 ─────────────────────────────────────────────────────────────

/// 落盘新载荷清单（升级时下一次安装据此做差集清理）。
pub(crate) fn write_installed_manifest(install_root: &Path, raw: &str) -> Result<(), String> {
    let manifest_path = install_root.join(INSTALLED_MANIFEST_FILE);
    std::fs::write(&manifest_path, raw).map_err(|e| {
        format!(
            "Failed to write installed payload manifest {}: {}",
            manifest_path.display(),
            e
        )
    })
}

/// 读已安装清单的文件条目；不存在/损坏时返回 `None`（首次升级，无差集可算）。
pub(crate) fn read_installed_manifest_paths(install_root: &Path) -> Option<Vec<PathBuf>> {
    let manifest_path = install_root.join(INSTALLED_MANIFEST_FILE);
    let raw = std::fs::read_to_string(&manifest_path).ok()?;
    match parse_payload_manifest(&raw, "installed payload manifest") {
        Ok(manifest) => manifest.relative_paths().ok(),
        Err(err) => {
            log::warn!("Ignoring unreadable installed payload manifest: {err}");
            None
        }
    }
}

// ── 卸载目标 ───────────────────────────────────────────────────────────────

/// 载荷清单里的文件（相对路径）。无内嵌载荷时返回空表，
/// 由 [`collect_uninstall_targets`] 退化为「只删主程序 + 卸载器 + 已安装清单」。
pub(crate) fn collect_payload_relative_paths(
    payload: &EmbeddedPayload,
) -> Result<Vec<String>, String> {
    if payload.available() {
        return Ok(read_payload_manifest_from_zip_bytes(
            payload.zip_bytes(),
            "embedded payload zip",
        )?
        .files
        .into_iter()
        .map(|entry| entry.path)
        .collect());
    }

    Ok(Vec::new())
}

/// 卸载目标 = 载荷文件 + 卸载器自身 + 已安装清单文件。
pub(crate) fn collect_uninstall_targets(
    config: &ProductConfig,
    payload: &EmbeddedPayload,
    install_path: &Path,
) -> Result<Vec<PathBuf>, String> {
    let mut relative_paths = collect_payload_relative_paths(payload)?;
    if relative_paths.is_empty() {
        relative_paths.push(config.main_app_exe.to_string());
    }
    relative_paths.push(config.uninstall_exe_name.to_string());
    relative_paths.push(INSTALLED_MANIFEST_FILE.to_string());

    let mut targets: Vec<PathBuf> = relative_paths
        .into_iter()
        .map(|entry| sanitize_manifest_relative_path(&entry))
        .collect::<Result<Vec<_>, _>>()?
        .into_iter()
        .map(|entry| install_path.join(entry))
        .collect();
    targets.sort();
    targets.dedup();
    Ok(targets)
}
