//! 安装路径解析与校验（`INSTALL_PATH::` 稳定错误码）。
//!
//! 用户选的路径一律追加产品安装子目录
//! （`install_subdir_name`），末段已经是该名字时不再重复追加；目录非空且不含
//! 主程序时拒绝安装（避免误覆盖用户目录）。

use crate::ProductConfig;
use std::path::{Path, PathBuf};

/// 稳定错误码前缀；前端 `installPathErrors.ts` 按 `INSTALL_PATH::<code>` 映射本地化文案。
pub(crate) const INSTALL_PATH_ERR_PREFIX: &str = "INSTALL_PATH::";

/// 7 个冻结的稳定错误码。
///
/// `DIRECTORY_MUST_BE_EMPTY_OR_ENDFIELD` 的字符串里带产品名，但它是**冻结契约**的一部分
/// （前端按字面量匹配），抽取时必须原样保留，不得随产品改名。
pub(crate) mod codes {
    pub(crate) const NOT_ABSOLUTE: &str = "not_absolute";
    pub(crate) const FILESYSTEM_ROOT: &str = "filesystem_root";
    pub(crate) const PATH_NOT_DIRECTORY: &str = "path_not_directory";
    pub(crate) const DIRECTORY_MUST_BE_EMPTY_OR_ENDFIELD: &str =
        "directory_must_be_empty_or_endfield";
    pub(crate) const DIRECTORY_NOT_WRITABLE: &str = "directory_not_writable";
    pub(crate) const PARENT_NOT_WRITABLE: &str = "parent_not_writable";
    pub(crate) const INSPECT_DIRECTORY_FAILED: &str = "inspect_directory_failed";
}

/// 写入型可用性探针文件名（写完立刻删除，不落用户可见痕迹）。
pub(crate) const INSTALL_PATH_PROBE_FILE: &str = ".endfield_studio_install_test";

fn err(code: &str) -> String {
    format!("{INSTALL_PATH_ERR_PREFIX}{code}")
}

/// 平台默认安装路径：`<base>/<install_subdir_name>`（Windows 额外一层 `Programs`）。
pub(crate) fn default_install_path(config: &ProductConfig) -> PathBuf {
    let base = if cfg!(target_os = "windows") {
        std::env::var("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|_| {
                dirs::data_local_dir()
                    .unwrap_or_else(|| PathBuf::from(["C:", "Program Files"].join("\\")))
            })
    } else if cfg!(target_os = "macos") {
        dirs::home_dir()
            .map(|home| home.join("Applications"))
            .unwrap_or_else(|| PathBuf::from("/Applications"))
    } else {
        dirs::home_dir()
            .map(|home| home.join(".local/share"))
            .unwrap_or_else(|| PathBuf::from("/opt"))
    };

    if cfg!(target_os = "windows") {
        base.join("Programs").join(config.install_subdir_name)
    } else {
        base.join(config.install_subdir_name)
    }
}

/// 校验并规范化安装目标，返回真正要安装的目录（已追加产品子目录）。
pub(crate) fn prepare_install_target(
    config: &ProductConfig,
    requested_path: &Path,
) -> Result<PathBuf, String> {
    if !requested_path.is_absolute() {
        return Err(err(codes::NOT_ABSOLUTE));
    }

    if requested_path.parent().is_none() {
        return Err(err(codes::FILESYSTEM_ROOT));
    }

    if requested_path.exists() && !requested_path.is_dir() {
        return Err(err(codes::PATH_NOT_DIRECTORY));
    }

    let install_path = with_install_subdir(config, requested_path.to_path_buf());

    if install_path.exists() {
        if !install_path.is_dir() {
            return Err(err(codes::PATH_NOT_DIRECTORY));
        }
        if directory_has_entries(&install_path)? && !install_path.join(config.main_app_exe).exists()
        {
            return Err(err(codes::DIRECTORY_MUST_BE_EMPTY_OR_ENDFIELD));
        }
    }

    let writable_dir = if install_path.exists() {
        install_path.clone()
    } else {
        find_existing_ancestor(&install_path)
    };
    let test_file = writable_dir.join(INSTALL_PATH_PROBE_FILE);
    match std::fs::write(&test_file, "test") {
        Ok(_) => {
            let _ = std::fs::remove_file(&test_file);
            Ok(install_path)
        }
        Err(_) if install_path.exists() => Err(err(codes::DIRECTORY_NOT_WRITABLE)),
        Err(_) => Err(err(codes::PARENT_NOT_WRITABLE)),
    }
}

/// 真正安装根目录总是 `<用户选择>/<install_subdir_name>`；末段已经是该名字时不再追加。
pub(crate) fn with_install_subdir(config: &ProductConfig, path: PathBuf) -> PathBuf {
    let already_target = path
        .file_name()
        .and_then(|name| name.to_str())
        .map(|name| name.eq_ignore_ascii_case(config.install_subdir_name))
        .unwrap_or(false);
    if already_target {
        path
    } else {
        path.join(config.install_subdir_name)
    }
}

pub(crate) fn find_existing_ancestor(path: &Path) -> PathBuf {
    let mut current = path.to_path_buf();
    while !current.exists() {
        if let Some(parent) = current.parent() {
            current = parent.to_path_buf();
        } else {
            break;
        }
    }
    current
}

fn directory_has_entries(path: &Path) -> Result<bool, String> {
    let mut entries = std::fs::read_dir(path).map_err(|_| err(codes::INSPECT_DIRECTORY_FAILED))?;
    Ok(entries
        .next()
        .transpose()
        .map_err(|_| err(codes::INSPECT_DIRECTORY_FAILED))?
        .is_some())
}

/// 跨平台路径相等（Windows 大小写不敏感 + 分隔符归一）。
pub(crate) fn paths_equal_for_platform(a: &Path, b: &Path) -> bool {
    #[cfg(target_os = "windows")]
    {
        fn normalize(path: &Path) -> String {
            let mut normalized = path.to_string_lossy().replace('/', "\\").to_lowercase();
            while normalized.ends_with('\\') {
                normalized.pop();
            }
            normalized
        }
        normalize(a) == normalize(b)
    }

    #[cfg(not(target_os = "windows"))]
    {
        a == b
    }
}
