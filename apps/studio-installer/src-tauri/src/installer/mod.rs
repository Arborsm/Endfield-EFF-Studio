//! 安装器实现的模块树。
//!
//! - [`commands`]：12 条 Tauri 契约命令与 Windows 安装流程编排。
//! - [`extract`]：zip / 目录载荷解包（带条目过滤）。
//! - [`paths`]：安装路径解析与 `INSTALL_PATH::` 校验码。
//! - [`payload`]：载荷清单（manifest）读取、预检、已安装清单与卸载目标。
//! - [`ui_state`]：`%APPDATA%\<data root>\app\ui-state.json` 预置（语言、主题、动效）。
//! - [`upgrade`]：覆盖安装的备份 / 回滚 / 残留清理事务（升级链）。
//! - [`registry`] / [`shortcut`]：仅 Windows 的注册表与 .lnk 写入。

pub(crate) mod commands;
mod deps_install;
mod extract;
pub(crate) mod paths;
pub(crate) mod payload;
pub(crate) mod types;
pub(crate) mod ui_state;
pub(crate) mod upgrade;

#[cfg(target_os = "windows")]
pub(crate) mod registry;
#[cfg(target_os = "windows")]
pub(crate) mod shortcut;
