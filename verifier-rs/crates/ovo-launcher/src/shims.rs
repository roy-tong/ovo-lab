//! Fast shim creation and process dispatch into the sealed runtime.
use crate::paths::{OvoLayout, PRODUCTS};
use std::fs;
use std::process::Command;

#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;
#[cfg(unix)]
use std::os::unix::process::CommandExt;

pub fn install_shims(layout: &OvoLayout) -> Result<Vec<String>, String> {
    layout.ensure_dirs()?;
    let current_exe = std::env::current_exe()
        .map_err(|e| format!("cannot locate current ovo binary: {e}"))?;
    let ovo_bin_target = layout.bin_dir.join(if cfg!(windows) { "ovo.exe" } else { "ovo" });
    if current_exe != ovo_bin_target {
        let _ = fs::copy(&current_exe, &ovo_bin_target);
        #[cfg(unix)]
        if let Ok(meta) = fs::metadata(&ovo_bin_target) {
            let mut perms = meta.permissions();
            perms.set_mode(0o755);
            let _ = fs::set_permissions(&ovo_bin_target, perms);
        }
    }
    let mut created = Vec::new();
    for spec in PRODUCTS {
        for bin in spec.cli_bins {
            let p = write_shim(layout, bin, spec.workspace_env, spec.id)?;
            created.push(p);
        }
        if !spec.cli_bins.contains(&spec.mcp_bin) {
            let p = write_shim(layout, spec.mcp_bin, spec.workspace_env, spec.id)?;
            created.push(p);
        }
    }
    Ok(created)
}

fn canonical_cli_bin(bin_name: &str) -> &str {
    match bin_name {
        "mkt" => "adovo",
        "askovo" | "folovo" => "resovo",
        "360agent" => "vidovo",
        other => other,
    }
}

fn write_shim(
    layout: &OvoLayout,
    bin_name: &str,
    workspace_env: &str,
    product_id: &str,
) -> Result<String, String> {
    let shim = layout.shim_path(bin_name);
    let target = layout.venv_exe(canonical_cli_bin(bin_name));
    let ws = layout.workspace_for(product_id);
    if cfg!(windows) {
        let content = format!(
            "@echo off\r\nsetlocal\r\nif not defined {workspace_env} set \"{workspace_env}={}\"\r\n\"{}\" %*\r\n",
            ws.display(),
            target.display()
        );
        fs::write(&shim, content)
            .map_err(|e| format!("write shim {} failed: {e}", shim.display()))?;
    } else {
        let content = format!(
            "#!/bin/sh\nexport {workspace_env}=\"${{{workspace_env}:-{}}}\"\nexport OVO_HOME=\"${{OVO_HOME:-{}}}\"\nexec \"{}\" \"$@\"\n",
            ws.display(),
            layout.home.display(),
            target.display()
        );
        fs::write(&shim, content)
            .map_err(|e| format!("write shim {} failed: {e}", shim.display()))?;
        #[cfg(unix)]
        {
            let mut perms = fs::metadata(&shim)
                .map_err(|e| format!("stat shim {}: {e}", shim.display()))?
                .permissions();
            perms.set_mode(0o755);
            fs::set_permissions(&shim, perms)
                .map_err(|e| format!("chmod shim {}: {e}", shim.display()))?;
        }
    }
    Ok(shim.display().to_string())
}

pub fn exec_in_runtime(layout: &OvoLayout, bin_name: &str, args: &[String]) -> Result<u8, String> {
    let target = layout.venv_exe(bin_name);
    if !target.is_file() {
        return Err(format!(
            "'{bin_name}' is not installed in {}. Run: ovo install all --legacy-python",
            layout.venv_bin_dir().display()
        ));
    }
    let mut cmd = Command::new(&target);
    cmd.args(args);
    cmd.env("OVO_HOME", &layout.home);
    for spec in PRODUCTS {
        if spec.cli_bins.contains(&bin_name) || spec.mcp_bin == bin_name {
            if std::env::var_os(spec.workspace_env).is_none() {
                cmd.env(spec.workspace_env, layout.workspace_for(spec.id));
            }
            break;
        }
    }
    #[cfg(unix)]
    {
        let err = cmd.exec();
        Err(format!("exec {} failed: {err}", target.display()))
    }
    #[cfg(not(unix))]
    {
        let status = cmd
            .status()
            .map_err(|e| format!("spawn {} failed: {e}", target.display()))?;
        Ok(status.code().unwrap_or(1) as u8)
    }
}


#[cfg(test)]
mod tests {
    use super::canonical_cli_bin;

    #[test]
    fn legacy_aliases_target_installed_canonical_commands() {
        assert_eq!(canonical_cli_bin("mkt"), "adovo");
        assert_eq!(canonical_cli_bin("askovo"), "resovo");
        assert_eq!(canonical_cli_bin("folovo"), "resovo");
        assert_eq!(canonical_cli_bin("360agent"), "vidovo");
        assert_eq!(canonical_cli_bin("uep"), "uep");
        assert_eq!(canonical_cli_bin("verovo-ledger"), "verovo-ledger");
    }
}
