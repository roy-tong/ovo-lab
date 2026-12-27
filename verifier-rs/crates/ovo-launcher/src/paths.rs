//! Directory layout and authoritative 3+1 product registry (`Adovo`, `Verovo`, `Resovo`, `Vidovo`) for `ovo`.
use std::env;
use std::path::{Path, PathBuf};

#[derive(Clone, Debug)]
pub struct ProductSpec {
    pub id: &'static str,
    pub package: &'static str,
    pub cli_bins: &'static [&'static str],
    pub mcp_bin: &'static str,
    pub mcp_args: &'static [&'static str],
    pub mcp_server_name: &'static str,
    pub workspace_env: &'static str,
    #[allow(dead_code)]
    pub skill_name: &'static str,
}

/// Authoritative 3 Core Mainlines (`adovo`, `verovo`, `resovo`) + 1 Creator Track (`vidovo`).
pub const PRODUCTS: &[ProductSpec] = &[
    ProductSpec {
        id: "adovo",
        package: "adovo",
        cli_bins: &["adovo", "mkt"],
        mcp_bin: "adovo-mcp",
        mcp_args: &[],
        mcp_server_name: "ovo-adovo",
        workspace_env: "ADOVO_HOME",
        skill_name: "adovo",
    },
    ProductSpec {
        id: "verovo",
        package: "verovo",
        cli_bins: &["verovo", "verovo-ledger"],
        mcp_bin: "verovo-mcp",
        mcp_args: &[],
        mcp_server_name: "ovo-verovo",
        workspace_env: "VEROVO_HOME",
        skill_name: "verovo",
    },
    ProductSpec {
        id: "resovo",
        package: "resovo",
        cli_bins: &["resovo", "askovo", "folovo"],
        mcp_bin: "resovo-mcp",
        mcp_args: &[],
        mcp_server_name: "ovo-resovo",
        workspace_env: "RESOVO_HOME",
        skill_name: "resovo",
    },
    ProductSpec {
        id: "vidovo",
        package: "vidovo",
        cli_bins: &["vidovo", "uep", "360agent"],
        mcp_bin: "vidovo",
        mcp_args: &["mcp"],
        mcp_server_name: "ovo-vidovo",
        workspace_env: "VIDOVO_HOME",
        skill_name: "vidovo",
    },
];

pub fn canonical_product_id(raw: &str) -> Option<&'static str> {
    match raw.trim().to_ascii_lowercase().as_str() {
        "adovo" | "growovo" | "mkt" => Some("adovo"),
        "verovo" | "verovo-ledger" => Some("verovo"),
        "resovo" | "askovo" | "folovo" => Some("resovo"),
        "vidovo" | "uep" | "360agent" => Some("vidovo"),
        _ => None,
    }
}

pub fn user_home() -> PathBuf {
    if let Ok(h) = env::var("HOME") {
        if !h.trim().is_empty() {
            return PathBuf::from(h);
        }
    }
    if let Ok(p) = env::var("USERPROFILE") {
        if !p.trim().is_empty() {
            return PathBuf::from(p);
        }
    }
    PathBuf::from(".")
}

#[derive(Clone, Debug)]
pub struct OvoLayout {
    pub home: PathBuf,
    pub bin_dir: PathBuf,
    pub runtime_dir: PathBuf,
    pub venv_dir: PathBuf,
    pub cache_dir: PathBuf,
    pub workspaces_dir: PathBuf,
    pub strategy_dir: PathBuf,
}

impl OvoLayout {
    pub fn resolve() -> Self {
        let home = match env::var("OVO_HOME") {
            Ok(val) if !val.trim().is_empty() => PathBuf::from(val.trim()),
            _ => user_home().join(".ovo"),
        };
        let runtime_dir = home.join("runtime");
        let venv_dir = runtime_dir.join("venv");
        Self {
            bin_dir: home.join("bin"),
            cache_dir: home.join("cache").join("wheels"),
            workspaces_dir: home.join("workspaces"),
            strategy_dir: home.join("strategy"),
            runtime_dir,
            venv_dir,
            home,
        }
    }

    pub fn venv_bin_dir(&self) -> PathBuf {
        if cfg!(windows) {
            self.venv_dir.join("Scripts")
        } else {
            self.venv_dir.join("bin")
        }
    }

    pub fn venv_python(&self) -> PathBuf {
        let name = if cfg!(windows) { "python.exe" } else { "python" };
        self.venv_bin_dir().join(name)
    }

    pub fn venv_exe(&self, name: &str) -> PathBuf {
        if cfg!(windows) {
            self.venv_bin_dir().join(format!("{name}.exe"))
        } else {
            self.venv_bin_dir().join(name)
        }
    }

    pub fn shim_path(&self, name: &str) -> PathBuf {
        if cfg!(windows) {
            self.bin_dir.join(format!("{name}.cmd"))
        } else {
            self.bin_dir.join(name)
        }
    }

    pub fn workspace_for(&self, product_id: &str) -> PathBuf {
        let canonical = canonical_product_id(product_id).unwrap_or(product_id);
        self.workspaces_dir.join(canonical)
    }

    pub fn ensure_dirs(&self) -> Result<(), String> {
        for dir in [
            &self.home,
            &self.bin_dir,
            &self.runtime_dir,
            &self.cache_dir,
            &self.workspaces_dir,
            &self.strategy_dir,
        ] {
            std::fs::create_dir_all(dir)
                .map_err(|e| format!("failed to create {}: {e}", dir.display()))?;
        }
        for spec in PRODUCTS {
            let ws = self.workspace_for(spec.id);
            std::fs::create_dir_all(&ws)
                .map_err(|e| format!("failed to create {}: {e}", ws.display()))?;
        }
        Ok(())
    }
}

pub fn find_product(name: &str) -> Option<&'static ProductSpec> {
    if let Some(cid) = canonical_product_id(name) {
        return PRODUCTS.iter().find(|p| p.id == cid);
    }
    let lower = name.trim().to_ascii_lowercase();
    PRODUCTS
        .iter()
        .find(|p| p.id == lower || p.package == lower || p.cli_bins.contains(&lower.as_str()))
}

#[allow(dead_code)]
pub fn path_exists_or_exec(path: &Path) -> bool {
    path.is_file()
}
