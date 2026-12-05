//! 安装器内的依赖准备：只调度载荷里的 `efmi2eff-cli`，依赖规则仍由 Studio 现有 resolver 决定。
//!
//! 依赖失败不回滚主程序安装。网络、交互安装器或游戏目录问题都可能失败；安装器把
//! 它们作为可恢复警告返回，用户之后可在 Studio 的依赖页重试。

use super::types::{DependencyInstallOptions, InstallProgress};
use serde_json::Value;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use tauri::{Emitter, Window};

#[derive(Debug, Clone)]
struct DependencyStep {
    action: &'static str,
    label: &'static str,
}

fn emit_progress(window: &Window, step: &str, percent: u32, message: &str) {
    let progress = InstallProgress {
        step: step.to_string(),
        percent,
        message: message.to_string(),
    };
    if let Err(error) = window.emit("install-progress", &progress) {
        log::warn!("install progress emit failed: {error}");
    }
    log::info!("[{percent}%] {step}: {message}");
}

fn silent_command(program: &Path) -> Command {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        let mut command = Command::new(program);
        command.creation_flags(CREATE_NO_WINDOW);
        command
    }
    #[cfg(not(target_os = "windows"))]
    {
        Command::new(program)
    }
}

pub(crate) fn cli_path_for_install(install_path: &Path) -> PathBuf {
    #[cfg(target_os = "windows")]
    {
        install_path.join("efmi2eff-cli.exe")
    }
    #[cfg(not(target_os = "windows"))]
    {
        install_path.join("efmi2eff-cli")
    }
}

pub(crate) fn probe_dependency_status(cli: &Path, game_dir: Option<&str>) -> Option<Value> {
    let mut command = silent_command(cli);
    command.args(["--deps-action", "probe", "--yes"]);
    if let Some(game) = game_dir.filter(|value| !value.trim().is_empty()) {
        command.arg("--game").arg(game);
    }
    let output = command.output().ok()?;
    if !output.status.success() {
        return None;
    }
    let text = String::from_utf8_lossy(&output.stdout);
    let start = text.find('{')?;
    serde_json::from_str(&text[start..]).ok()
}

fn probe_game_directory(probe: Option<&Value>) -> Option<String> {
    let game = probe?.get("game_dir")?;
    if !game.get("ok").and_then(Value::as_bool).unwrap_or(false) {
        return None;
    }
    game.get("path")?.as_str().map(str::to_string)
}

fn dependency_probe_key(action: &str) -> Option<&'static str> {
    match action {
        "install-blender" => Some("blender"),
        "install-addon" => Some("eff_addon"),
        "install-animestudio" => Some("animestudio"),
        "install-shared-tools" => Some("shared_tools"),
        "install-eff-runtime" => Some("eff_runtime"),
        "install-switcher" => Some("eff_switcher"),
        "download-index" => Some("eff_index"),
        "install-xxmi" => Some("xxmi_launcher"),
        "install-bem-tools" => Some("bem_tools"),
        "install-be-runtime" => Some("be_runtime"),
        _ => None,
    }
}

fn dependency_action_ready(probe: Option<&Value>, action: &str) -> bool {
    let Some(key) = dependency_probe_key(action) else {
        return false;
    };
    probe
        .and_then(|value| value.get(key))
        .and_then(|entry| entry.get("ok"))
        .and_then(Value::as_bool)
        .unwrap_or(false)
}

fn dependency_plan(
    modules: &[String],
    install_game_runtime: bool,
    game_dir: Option<&str>,
) -> Result<(Vec<DependencyStep>, Vec<String>), String> {
    let mut normalized: Vec<String> = Vec::new();
    for module in modules {
        let id = module.trim().to_ascii_lowercase();
        if id.is_empty() {
            continue;
        }
        if !matches!(id.as_str(), "eff" | "efmi" | "bem") {
            return Err(format!("Unknown installer module: {module}"));
        }
        if !normalized.iter().any(|existing| existing == &id) {
            normalized.push(id);
        }
    }

    let mut steps: Vec<DependencyStep> = Vec::new();
    let mut warnings: Vec<String> = Vec::new();
    let mut push = |action: &'static str, label: &'static str| {
        if !steps.iter().any(|step| step.action == action) {
            steps.push(DependencyStep { action, label });
        }
    };

    for module in &normalized {
        match module.as_str() {
            "eff" => {
                push("install-blender", "Blender 5.2 portable");
                push("install-addon", "EFF Blender add-on");
                push("install-animestudio", "AnimeStudio");
                push("install-shared-tools", "EFF shared native tools");
                if game_dir.is_some() {
                    if install_game_runtime {
                        push("install-eff-runtime", "EFF runtime");
                        push("install-switcher", "EFF Mod Switcher");
                    }
                    push("download-index", "Endfield asset index");
                } else {
                    warnings.push(
                        "EFF game-dependent components were skipped because no Endfield game directory was detected; install them later from Studio's Dependencies page.".to_string(),
                    );
                }
            }
            "efmi" => push("install-xxmi", "XXMI Launcher"),
            "bem" => {
                push("install-bem-tools", "BEM-Tools");
                push("install-be-runtime", "Better Endfield Next installer");
            }
            _ => unreachable!(),
        }
    }
    Ok((steps, warnings))
}

fn run_dependency_action(
    window: &Window,
    cli: &Path,
    step: &DependencyStep,
    game_dir: Option<&str>,
    index: usize,
    total: usize,
) -> Result<(), String> {
    emit_progress(
        window,
        "deps",
        5 + ((index as u32 * 91) / total.max(1) as u32),
        &format!("Installing {} ({}/{})", step.label, index + 1, total),
    );

    let mut command = silent_command(cli);
    command
        .args([
            "--deps-action",
            "install-all",
            "--components",
            step.action,
            "--yes",
        ])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(game) = game_dir {
        command.args(["--game", game]);
    }

    let mut child = command
        .spawn()
        .map_err(|err| format!("failed to start dependency installer: {err}"))?;
    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| "dependency installer stdout unavailable".to_string())?;
    let stderr = child
        .stderr
        .take()
        .ok_or_else(|| "dependency installer stderr unavailable".to_string())?;
    let stderr_tail = Arc::new(Mutex::new(String::new()));
    let stderr_writer = Arc::clone(&stderr_tail);
    let stderr_thread = std::thread::spawn(move || {
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            let mut guard = stderr_writer.lock().unwrap_or_else(|err| err.into_inner());
            if guard.len() < 4096 {
                guard.push_str(&line);
                guard.push('\n');
            }
        }
    });

    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
        if let Some(raw) = line.strip_prefix("[PROGRESS] ") {
            if let Ok(value) = serde_json::from_str::<Value>(raw) {
                let part = value.get("percent").and_then(Value::as_f64).unwrap_or(-1.0);
                let name = value
                    .get("name")
                    .and_then(Value::as_str)
                    .unwrap_or(step.label);
                if part >= 0.0 {
                    let base = 5.0 + (index as f64 * 91.0 / total.max(1) as f64);
                    let span = 91.0 / total.max(1) as f64;
                    let percent = (base + span * (part.min(100.0) / 100.0)).round() as u32;
                    emit_progress(
                        window,
                        "deps",
                        percent.min(95),
                        &format!("{} · {}", step.label, name),
                    );
                }
            }
        } else if line.starts_with("READY ") {
            log::info!("dependency step {}: {}", step.action, line);
        }
    }

    let status = child
        .wait()
        .map_err(|err| format!("failed to wait for dependency installer: {err}"))?;
    let _ = stderr_thread.join();
    if status.success() {
        emit_progress(
            window,
            "deps",
            5 + (((index + 1) as u32 * 91) / total.max(1) as u32),
            &format!("{} ready ({}/{})", step.label, index + 1, total),
        );
        return Ok(());
    }
    let stderr_text = stderr_tail
        .lock()
        .unwrap_or_else(|err| err.into_inner())
        .trim()
        .to_string();
    if stderr_text.is_empty() {
        Err(format!(
            "dependency action {} exited with {}",
            step.action, status
        ))
    } else {
        Err(format!(
            "dependency action {} exited with {}: {}",
            step.action, status, stderr_text
        ))
    }
}

pub(crate) fn install_selected_dependencies(
    window: &Window,
    install_path: &Path,
    options: &DependencyInstallOptions,
) -> (Vec<String>, u32, u32) {
    if options.modules.is_empty() {
        return (Vec::new(), 0, 0);
    }
    let cli = cli_path_for_install(install_path);
    if !cli.is_file() {
        return (
            vec![format!(
                "Dependency installer CLI is missing at {}",
                cli.display()
            )],
            0,
            0,
        );
    }

    emit_progress(
        window,
        "deps",
        4,
        "Detecting game directory and dependency state...",
    );
    let explicit_game = options.game_dir.trim();
    let probe = probe_dependency_status(
        &cli,
        if explicit_game.is_empty() {
            None
        } else {
            Some(explicit_game)
        },
    );
    let probed = probe_game_directory(probe.as_ref());
    let game_dir = if explicit_game.is_empty() {
        probed
    } else {
        Some(explicit_game.to_string())
    };

    let (steps, mut warnings) = match dependency_plan(
        &options.modules,
        options.install_game_runtime,
        game_dir.as_deref(),
    ) {
        Ok(plan) => plan,
        Err(err) => return (vec![err], 0, 0),
    };
    let mut pending_steps = Vec::new();
    let mut ready_count = 0u32;
    for step in steps {
        if dependency_action_ready(probe.as_ref(), step.action) {
            ready_count += 1;
        } else {
            pending_steps.push(step);
        }
    }
    if ready_count > 0 {
        emit_progress(
            window,
            "deps",
            8,
            &format!("{ready_count} dependency action(s) already ready; skipping reinstall"),
        );
    }
    if pending_steps.is_empty() {
        emit_progress(
            window,
            "deps",
            100,
            "All selected dependencies are already ready",
        );
        return (warnings, 0, ready_count);
    }

    let total = pending_steps.len();
    let mut ran = 0u32;
    for (index, step) in pending_steps.iter().enumerate() {
        ran += 1;
        if let Err(err) =
            run_dependency_action(window, &cli, step, game_dir.as_deref(), index, total)
        {
            warnings.push(format!(
                "{} was not installed automatically ({}). Retry it later from Studio's Dependencies page.",
                step.label, err
            ));
        }
    }
    emit_progress(window, "deps", 100, "Dependency preparation finished");
    (warnings, ran, ready_count)
}

#[cfg(test)]
mod tests {
    use super::{dependency_action_ready, dependency_plan};
    use serde_json::json;

    fn modules(ids: &[&str]) -> Vec<String> {
        ids.iter().map(|id| (*id).to_string()).collect()
    }

    #[test]
    fn eff_without_game_skips_game_dependent_steps_with_warning() {
        let (steps, warnings) = dependency_plan(&modules(&["eff"]), true, None).unwrap();
        let actions: Vec<_> = steps.iter().map(|step| step.action).collect();
        assert_eq!(
            actions,
            [
                "install-blender",
                "install-addon",
                "install-animestudio",
                "install-shared-tools"
            ]
        );
        assert_eq!(warnings.len(), 1);
    }

    #[test]
    fn eff_with_game_includes_runtime_switcher_and_index() {
        let (steps, warnings) =
            dependency_plan(&modules(&["eff"]), true, Some("E:/Games/Endfield")).unwrap();
        let actions: Vec<_> = steps.iter().map(|step| step.action).collect();
        assert!(actions.contains(&"install-eff-runtime"));
        assert!(actions.contains(&"install-switcher"));
        assert!(actions.contains(&"download-index"));
        assert!(warnings.is_empty());
    }

    #[test]
    fn bem_includes_tools_and_interactive_runtime() {
        let (steps, _) = dependency_plan(&modules(&["bem"]), true, None).unwrap();
        let actions: Vec<_> = steps.iter().map(|step| step.action).collect();
        assert_eq!(actions, ["install-bem-tools", "install-be-runtime"]);
    }

    #[test]
    fn ready_probe_entries_skip_reinstall_actions() {
        let probe = json!({
            "blender": { "ok": true },
            "eff_addon": { "ok": true },
            "animestudio": { "ok": false },
            "xxmi_launcher": { "ok": true },
            "be_runtime": { "ok": false }
        });
        assert!(dependency_action_ready(Some(&probe), "install-blender"));
        assert!(dependency_action_ready(Some(&probe), "install-addon"));
        assert!(!dependency_action_ready(
            Some(&probe),
            "install-animestudio"
        ));
        assert!(dependency_action_ready(Some(&probe), "install-xxmi"));
        assert!(!dependency_action_ready(Some(&probe), "install-be-runtime"));
        assert!(!dependency_action_ready(None, "install-blender"));
    }

    #[test]
    fn unknown_module_is_rejected() {
        assert!(dependency_plan(&modules(&["other"]), true, None).is_err());
    }
}
