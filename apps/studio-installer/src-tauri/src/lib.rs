//! Endfield Studio custom installer host.

mod config;
mod installer;
mod product_config;

pub use config::product_config;
pub use product_config::{
    ExistingInstallSource, FileAssociation, LaunchBinaryNames, ProductConfig,
};

use installer::commands;

#[derive(Debug, Clone, Copy)]
pub struct EmbeddedPayload {
    zip_bytes: &'static [u8],
    available: bool,
}

impl EmbeddedPayload {
    pub const fn new(zip_bytes: &'static [u8], available: bool) -> Self {
        Self {
            zip_bytes,
            available,
        }
    }
    pub const fn zip_bytes(&self) -> &'static [u8] {
        self.zip_bytes
    }
    pub const fn available(&self) -> bool {
        self.available
    }
}

#[derive(Debug, Clone, Copy)]
pub struct InstallerContext {
    pub config: ProductConfig,
    pub payload: EmbeddedPayload,
}

impl InstallerContext {
    pub const fn new(config: ProductConfig, payload: EmbeddedPayload) -> Self {
        Self { config, payload }
    }
}

static EMBEDDED_PAYLOAD_ZIP: &[u8] =
    include_bytes!(concat!(env!("OUT_DIR"), "/embedded_payload.zip"));

fn embedded_payload() -> EmbeddedPayload {
    EmbeddedPayload::new(
        EMBEDDED_PAYLOAD_ZIP,
        option_env!("EMBEDDED_PAYLOAD_AVAILABLE") == Some("1"),
    )
}

pub fn run() {
    let config = product_config();
    if let Err(err) = config.validate() {
        panic!("invalid Endfield Studio installer product config: {err}");
    }
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(InstallerContext::new(config, embedded_payload()))
        .invoke_handler(tauri::generate_handler![
            commands::get_launch_context,
            commands::get_default_install_path,
            commands::get_initial_install_path,
            commands::get_existing_installation,
            commands::launch_registered_uninstaller,
            commands::get_disk_space,
            commands::validate_install_path,
            commands::start_installation,
            commands::start_dependency_installation,
            commands::probe_dependencies,
            commands::uninstall,
            commands::launch_application,
            commands::close_installer,
        ])
        .run(tauri::generate_context!())
        .unwrap_or_else(|err| panic!("error while running Endfield Studio Installer: {err}"));
}
