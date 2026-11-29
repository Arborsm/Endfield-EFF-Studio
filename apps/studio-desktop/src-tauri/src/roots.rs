//! Filesystem root registry shared by the sidecar proxy and the `studiofs`
//! protocol handler.
//!
//! The Python backend reports roots as `{id, path}` pairs through the
//! `fs.roots` notification/result. Only registered roots may be served; the
//! protocol layer rejects everything else with 403. Roots are canonicalized
//! at registration time so junction/symlink escapes are detected when the
//! per-request canonical path is compared against them.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::RwLock;

pub struct RootRegistry {
    roots: RwLock<HashMap<String, PathBuf>>,
}

impl RootRegistry {
    pub fn new() -> Self {
        Self {
            roots: RwLock::new(HashMap::new()),
        }
    }

    /// Register or replace a root. The stored path is canonicalized; if the
    /// path does not exist the registration is skipped and false is returned.
    pub fn register(&self, id: &str, path: &Path) -> bool {
        if !valid_root_id(id) {
            return false;
        }
        let canonical = match std::fs::canonicalize(path) {
            Ok(p) => p,
            Err(_) => return false,
        };
        if !canonical.is_dir() {
            return false;
        }
        if let Ok(mut guard) = self.roots.write() {
            guard.insert(id.to_string(), canonical);
            return true;
        }
        false
    }

    pub fn unregister_all_missing(&self) {
        if let Ok(mut guard) = self.roots.write() {
            guard.retain(|_, p| p.is_dir());
        }
    }

    pub fn resolve(&self, id: &str) -> Option<PathBuf> {
        self.roots.read().ok()?.get(id).cloned()
    }

    pub fn snapshot(&self) -> Vec<(String, PathBuf)> {
        self.roots
            .read()
            .map(|guard| {
                guard
                    .iter()
                    .map(|(k, v)| (k.clone(), v.clone()))
                    .collect()
            })
            .unwrap_or_default()
    }
}

/// Root ids are stable URL path segments: lowercase ascii, digits, dash.
pub fn valid_root_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 64
        && id
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-')
}
