//! 覆盖安装（升级）事务：备份 → 覆盖 → 提交 / 回滚。
//!
//! ## 要解决的问题
//! 原安装器对已有目录直接解包覆盖，有两个洞：
//! 1. 中途失败会留下「一半旧、一半新」的安装，用户既起不来也回不到旧版；
//! 2. 旧版本载荷里有、新版本没有的文件永远不会被删（卸载器是新版安装器的一份拷贝，
//!    它只认得新版清单），磁盘上留下一堆孤儿文件。
//!
//! ## 机制：manifest 清单 + rollback 位图
//! [`UpgradeTransaction::begin`] 把「本次安装会写入的相对路径」逐条登记为
//! [`RollbackSlot`]，每个 slot 带两位状态：
//! - `pre_existing`：覆盖前该路径在安装目录里已存在（位图 1）；
//! - `backed_up`：该文件已成功复制进备份目录（位图 2，只有 `pre_existing` 才会置位）。
//!
//! 有了这两个位，回滚不需要猜：
//! - `pre_existing && backed_up` → 从备份**还原**原文件；
//! - `!pre_existing` → 是本次新建的文件，回滚时**删除**；
//! - 备份根目录在提交/回滚后一律删除，异常残留不会堆积。
//!
//! 备份候选集 = 本次载荷清单路径 ∪ 上次已安装清单路径（`installed-payload-manifest.json`）
//! ∪ {卸载器名, 已安装清单名}——后两者也会被覆盖，必须一起备份。
//!
//! ## 生命周期（`commands::start_installation` 内）
//! 1. 校验完载荷、拿到清单后立刻 `begin`（**任何写入之前**）；
//! 2. 照常解包覆盖安装目录；
//! 3. 全部步骤成功 → `commit`：删「旧有今无」的残留、落盘新已安装清单、删备份；
//! 4. 任一步失败 → `rollback`：按位图还原/删除，然后走原有的注册表与快捷方式回滚。
//!
//! 首次升级（旧版没有已安装清单）拿不到旧路径全集，此时只做备份/回滚、不做残留
//! 清理——不清总比误删安全，下一次升级起即有差集可用。

use crate::ProductConfig;
use crate::installer::paths::paths_equal_for_platform;
use crate::installer::payload::{self, PayloadManifest};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

/// 一个待覆盖路径的回滚状态（位图的一格）。
#[derive(Debug, Clone)]
pub(crate) struct RollbackSlot {
    /// 相对安装根目录的路径。
    pub(crate) relative_path: PathBuf,
    /// 覆盖前已存在（位 1）。
    pub(crate) pre_existing: bool,
    /// 已复制到备份目录（位 2）。
    pub(crate) backed_up: bool,
}

/// 回滚结果（测试与日志消费）。
#[derive(Debug, Default, Clone)]
pub(crate) struct UpgradeRollbackReport {
    /// 从备份还原回安装目录的文件。
    pub(crate) restored: Vec<PathBuf>,
    /// 回滚时删除的「本次新增」文件。
    pub(crate) removed_new: Vec<PathBuf>,
    /// 非致命错误（例如文件被占用），已记录、不中断回滚。
    pub(crate) errors: Vec<String>,
}

/// 提交结果（测试与日志消费）。
#[derive(Debug, Default, Clone)]
pub(crate) struct UpgradeCommitReport {
    /// 旧载荷有、新载荷没有，因此被删掉的残留文件。
    pub(crate) removed_stale: Vec<PathBuf>,
    /// 非致命错误（删除失败/写清单失败），已记录。
    pub(crate) warnings: Vec<String>,
}

/// 一次覆盖安装的升级事务。
#[derive(Debug)]
pub(crate) struct UpgradeTransaction {
    config: ProductConfig,
    install_root: PathBuf,
    backup_root: PathBuf,
    slots: Vec<RollbackSlot>,
    /// 上次安装的载荷路径全集；`None` = 首次升级（无旧清单）。
    previous_paths: Option<Vec<PathBuf>>,
    /// 本次载荷路径全集。
    new_paths: Vec<PathBuf>,
    /// 本次载荷清单原文（提交时落盘为已安装清单）。
    new_manifest_raw: String,
}

impl UpgradeTransaction {
    /// 在任何写入之前调用：读旧清单、算候选集、把已存在的文件备份走。
    ///
    /// 备份失败会返回 `Err` 让安装整体中止——带着「无法回滚」的状态去覆盖用户既有
    /// 安装是不可接受的。
    pub(crate) fn begin(
        install_root: &Path,
        config: &ProductConfig,
        manifest: &PayloadManifest,
    ) -> Result<Self, String> {
        let new_paths = manifest.relative_paths()?;
        let previous_paths = payload::read_installed_manifest_paths(install_root);
        let backup_root = upgrade_backup_root(config);

        // 候选集 = 本次载荷 ∪ 上次载荷 ∪ {卸载器, 已安装清单}（后两者也会被覆盖）。
        let mut raw_candidates: Vec<PathBuf> = new_paths.clone();
        raw_candidates.extend(previous_paths.iter().flatten().cloned());
        raw_candidates.push(PathBuf::from(config.uninstall_exe_name));
        raw_candidates.push(PathBuf::from(payload::INSTALLED_MANIFEST_FILE));

        let mut candidates: Vec<PathBuf> = Vec::new();
        for path in raw_candidates {
            if candidates
                .iter()
                .any(|existing| paths_equal_for_platform(existing, &path))
            {
                continue;
            }
            candidates.push(path);
        }

        let mut slots = Vec::with_capacity(candidates.len());
        for relative_path in candidates {
            let installed_path = install_root.join(&relative_path);
            let pre_existing = installed_path.is_file();
            let mut backed_up = false;

            if pre_existing {
                let backup_path = backup_root.join(&relative_path);
                copy_file(&installed_path, &backup_path).map_err(|err| {
                    format!(
                        "Failed to back up existing install file {} before upgrade: {}",
                        installed_path.display(),
                        err
                    )
                })?;
                backed_up = true;
            }

            slots.push(RollbackSlot {
                relative_path,
                pre_existing,
                backed_up,
            });
        }

        let backups = slots.iter().filter(|slot| slot.backed_up).count();
        log::info!(
            "upgrade transaction prepared: install_root={}, candidates={}, backups={}, previous_manifest={}",
            install_root.display(),
            slots.len(),
            backups,
            previous_paths.is_some()
        );

        Ok(Self {
            config: *config,
            install_root: install_root.to_path_buf(),
            backup_root,
            slots,
            previous_paths,
            new_paths,
            new_manifest_raw: manifest.raw().to_string(),
        })
    }

    /// 备份目录（测试断言其已删除）。
    #[cfg(test)]
    pub(crate) fn backup_root(&self) -> &Path {
        &self.backup_root
    }

    /// 位图（测试断言备份范围）。
    #[cfg(test)]
    pub(crate) fn slots(&self) -> &[RollbackSlot] {
        &self.slots
    }

    /// 安装全部成功后调用：清理旧载荷残留、落盘已安装清单、删备份目录。
    ///
    /// 一律不返回 `Err`：此时文件已经装好，残留清理失败不应把成功安装报成失败。
    pub(crate) fn commit(&self) -> UpgradeCommitReport {
        let mut report = UpgradeCommitReport::default();

        if let Some(previous) = &self.previous_paths {
            for relative in previous {
                if self
                    .new_paths
                    .iter()
                    .any(|new_path| paths_equal_for_platform(new_path, relative))
                {
                    continue;
                }
                // 卸载器与已安装清单由安装器自己写（不受载荷清单管辖），永远不算残留。
                if is_installer_owned(&self.config, relative) {
                    continue;
                }
                let stale_path = self.install_root.join(relative);
                if !stale_path.is_file() {
                    continue;
                }
                match fs::remove_file(&stale_path) {
                    Ok(()) => {
                        log::info!("Removed stale payload file {}", stale_path.display());
                        report.removed_stale.push(relative.clone());
                    }
                    Err(err) => report.warnings.push(format!(
                        "Failed to remove stale payload file {}: {}",
                        stale_path.display(),
                        err
                    )),
                }
            }
            prune_empty_dirs(&self.install_root, &report.removed_stale);
        }

        if let Err(err) =
            payload::write_installed_manifest(&self.install_root, &self.new_manifest_raw)
        {
            report.warnings.push(err);
        }

        if let Err(err) = fs::remove_dir_all(&self.backup_root)
            && self.backup_root.exists()
        {
            report.warnings.push(format!(
                "Failed to remove upgrade backup directory {}: {}",
                self.backup_root.display(),
                err
            ));
        }

        for warning in &report.warnings {
            log::warn!("{warning}");
        }
        report
    }

    /// 安装失败时调用：按位图还原旧文件、删除新增文件、清掉备份目录。
    pub(crate) fn rollback(&self) -> UpgradeRollbackReport {
        let mut report = UpgradeRollbackReport::default();

        for slot in &self.slots {
            if !slot.pre_existing {
                continue;
            }
            let target = self.install_root.join(&slot.relative_path);
            let backup = self.backup_root.join(&slot.relative_path);
            if !slot.backed_up {
                // begin 阶段复制失败会直接中止安装，正常不会走到这里。
                report.errors.push(format!(
                    "No backup available to restore {}",
                    target.display()
                ));
                continue;
            }
            match restore_file(&backup, &target) {
                Ok(()) => report.restored.push(slot.relative_path.clone()),
                Err(err) => report.errors.push(format!(
                    "Failed to restore {} from {}: {}",
                    target.display(),
                    backup.display(),
                    err
                )),
            }
        }

        for slot in &self.slots {
            if slot.pre_existing {
                continue;
            }
            let target = self.install_root.join(&slot.relative_path);
            if !target.is_file() {
                continue;
            }
            match fs::remove_file(&target) {
                Ok(()) => report.removed_new.push(slot.relative_path.clone()),
                Err(err) => report.errors.push(format!(
                    "Failed to remove new file {} during rollback: {}",
                    target.display(),
                    err
                )),
            }
        }

        prune_empty_dirs(&self.install_root, &report.removed_new);

        if let Err(err) = fs::remove_dir_all(&self.backup_root)
            && self.backup_root.exists()
        {
            report.errors.push(format!(
                "Failed to remove upgrade backup directory {}: {}",
                self.backup_root.display(),
                err
            ));
        }

        log::warn!(
            "upgrade rollback: restored={}, removed_new={}, errors={}",
            report.restored.len(),
            report.removed_new.len(),
            report.errors.len()
        );
        for error in &report.errors {
            log::warn!("{error}");
        }
        report
    }
}

/// 安装器自有文件（卸载器、已安装清单）：由安装器自己写，不属于载荷清单的残留判定范围。
fn is_installer_owned(config: &ProductConfig, relative_path: &Path) -> bool {
    paths_equal_for_platform(relative_path, Path::new(config.uninstall_exe_name))
        || paths_equal_for_platform(relative_path, Path::new(payload::INSTALLED_MANIFEST_FILE))
}

/// 备份根目录：系统临时目录下按产品命名空间分目录，进程与时间戳保证唯一。
fn upgrade_backup_root(config: &ProductConfig) -> PathBuf {
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_nanos())
        .unwrap_or(0);
    std::env::temp_dir().join(format!(
        "{}-upgrade-{}-{}",
        config.temp_file_prefix,
        std::process::id(),
        stamp
    ))
}

fn copy_file(source: &Path, target: &Path) -> std::io::Result<()> {
    if let Some(parent) = target.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::copy(source, target)?;
    Ok(())
}

fn restore_file(backup: &Path, target: &Path) -> std::io::Result<()> {
    if !backup.is_file() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::NotFound,
            "backup file is missing",
        ));
    }
    copy_file(backup, target)
}

/// 删掉因文件删除而变空的子目录（不动安装根目录本身）。
fn prune_empty_dirs(install_root: &Path, relative_paths: &[PathBuf]) {
    for relative in relative_paths {
        let mut current = relative.parent().map(|parent| install_root.join(parent));
        while let Some(dir) = current {
            if paths_equal_for_platform(&dir, install_root) {
                break;
            }
            if fs::remove_dir(&dir).is_err() {
                break;
            }
            current = dir.parent().map(Path::to_path_buf);
        }
    }
}
