//! Idempotent host connector (`ovo connect`) for 6 AI hosts + live MCP stdio checks.
use crate::paths::{user_home, OvoLayout, PRODUCTS};
use serde_json::{json, Map, Value};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

#[derive(Clone, Debug)]
struct HostTarget {
    id: &'static str,
    detect_dir: PathBuf,
    config_path: PathBuf,
    format: &'static str, // "json_mcpServers" | "toml_mcp_servers"
    #[allow(dead_code)]
    skills_dir: PathBuf,
}

fn host_targets() -> Vec<HostTarget> {
    let h = user_home();
    let claude_desktop_cfg = if cfg!(target_os = "macos") {
        h.join("Library/Application Support/Claude/claude_desktop_config.json")
    } else if cfg!(windows) {
        PathBuf::from(std::env::var("APPDATA").unwrap_or_else(|_| h.to_string_lossy().into()))
            .join("Claude/claude_desktop_config.json")
    } else {
        h.join(".config/Claude/claude_desktop_config.json")
    };
    vec![
        HostTarget {
            id: "claude-code",
            detect_dir: h.join(".claude"),
            config_path: h.join(".claude.json"),
            format: "json_mcpServers",
            skills_dir: h.join(".claude/skills"),
        },
        HostTarget {
            id: "cursor",
            detect_dir: h.join(".cursor"),
            config_path: h.join(".cursor/mcp.json"),
            format: "json_mcpServers",
            skills_dir: h.join(".cursor/skills"),
        },
        HostTarget {
            id: "codex",
            detect_dir: h.join(".codex"),
            config_path: h.join(".codex/config.toml"),
            format: "toml_mcp_servers",
            skills_dir: h.join(".agents/skills"),
        },
        HostTarget {
            id: "kimi-code",
            detect_dir: h.join(".kimi-code"),
            config_path: h.join(".kimi-code/config.toml"),
            format: "toml_mcp_servers",
            skills_dir: h.join(".kimi-code/skills"),
        },
        HostTarget {
            id: "antigravity",
            detect_dir: h.join(".gemini/antigravity"),
            config_path: h.join(".gemini/antigravity/mcp_config.json"),
            format: "json_mcpServers",
            skills_dir: h.join(".agents/skills"),
        },
        HostTarget {
            id: "claude-desktop",
            detect_dir: claude_desktop_cfg.parent().unwrap_or(&h).to_path_buf(),
            config_path: claude_desktop_cfg,
            format: "json_mcpServers",
            skills_dir: h.join(".claude/skills"),
        },
    ]
}

fn timestamp_suffix() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}")
}

fn backup_file(path: &Path) -> Result<Option<String>, String> {
    if !path.is_file() {
        return Ok(None);
    }
    let bak = path.with_extension(format!(
        "{}.ovo.bak",
        path.extension()
            .and_then(|s| s.to_str())
            .unwrap_or("cfg")
    ));
    // Preserve the original pre-OVO snapshot forever; never overwrite it on reconnect.
    if !bak.exists() {
        fs::copy(path, &bak).map_err(|e| format!("backup {}: {e}", path.display()))?;
    }
    Ok(Some(bak.display().to_string()))
}

fn state_path(layout: &OvoLayout) -> PathBuf {
    layout.home.join("state").join("host-connections.json")
}

fn load_managed_state(layout: &OvoLayout) -> Map<String, Value> {
    let p = state_path(layout);
    let Ok(raw) = fs::read_to_string(&p) else {
        return Map::new();
    };
    serde_json::from_str::<Value>(&raw)
        .ok()
        .and_then(|v| v.as_object().cloned())
        .unwrap_or_default()
}

fn save_managed_state(layout: &OvoLayout, state: &Map<String, Value>) -> Result<(), String> {
    let p = state_path(layout);
    if let Some(parent) = p.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
    }
    let out = serde_json::to_string_pretty(&Value::Object(state.clone()))
        .map_err(|e| e.to_string())?
        + "\n";
    fs::write(&p, out).map_err(|e| format!("write {}: {e}", p.display()))
}

fn managed_set_for(state: &Map<String, Value>, config_path: &Path) -> Vec<String> {
    let key = config_path.display().to_string();
    state
        .get(&key)
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(|s| s.to_string())
                .collect()
        })
        .unwrap_or_default()
}

fn set_managed_for(state: &mut Map<String, Value>, config_path: &Path, names: Vec<String>) {
    let key = config_path.display().to_string();
    if names.is_empty() {
        state.remove(&key);
    } else {
        state.insert(key, json!(names));
    }
}

fn is_ovo_json_entry(entry: &Value, layout: &OvoLayout) -> bool {
    let Some(cmd) = entry.get("command").and_then(Value::as_str) else {
        return false;
    };
    let bin_prefix = layout.bin_dir.display().to_string();
    cmd.starts_with(&bin_prefix)
}

struct ConfigUpdateResult {
    backup_path: Option<String>,
    conflicts: Vec<String>,
    managed_names: Vec<String>,
}

fn update_json_config(
    layout: &OvoLayout,
    path: &Path,
    profile: &str,
    disconnect: bool,
    previously_managed: &[String],
) -> Result<ConfigUpdateResult, String> {
    let bak = backup_file(path)?;
    let mut doc: Value = if path.is_file() {
        let raw = fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
        if raw.trim().is_empty() {
            json!({})
        } else {
            serde_json::from_str(&raw).map_err(|e| format!("parse {}: {e}", path.display()))?
        }
    } else {
        json!({})
    };
    let root = doc
        .as_object_mut()
        .ok_or_else(|| format!("{} must be a JSON object", path.display()))?;
    let servers = root
        .entry("mcpServers".to_string())
        .or_insert_with(|| Value::Object(Map::new()))
        .as_object_mut()
        .ok_or_else(|| format!("mcpServers in {} must be an object", path.display()))?;

    let mut conflicts = Vec::new();
    let mut managed_names = Vec::new();

    // Remove only entries previously written by ovo connect (or pointing to our bin dir).
    for spec in PRODUCTS {
        let name = spec.mcp_server_name;
        if let Some(existing) = servers.get(name) {
            let owned = previously_managed.iter().any(|m| m == name)
                || is_ovo_json_entry(existing, layout);
            if owned {
                servers.remove(name);
            } else {
                conflicts.push(name.to_string());
            }
        }
    }
    if !disconnect {
        for spec in PRODUCTS {
            let name = spec.mcp_server_name;
            if conflicts.iter().any(|c| c == name) {
                continue;
            }
            let shim = layout.shim_path(spec.mcp_bin);
            let mut env = Map::new();
            env.insert(
                spec.workspace_env.to_string(),
                Value::String(layout.workspace_for(spec.id).display().to_string()),
            );
            env.insert(
                "OVO_MCP_PROFILE".to_string(),
                Value::String(profile.to_string()),
            );
            let args: Vec<Value> = spec.mcp_args.iter().map(|s| json!(s)).collect();
            servers.insert(
                name.to_string(),
                json!({
                    "command": shim.display().to_string(),
                    "args": args,
                    "env": env,
                }),
            );
            managed_names.push(name.to_string());
        }
    }
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
    }
    let out = serde_json::to_string_pretty(&doc).map_err(|e| e.to_string())? + "\n";
    fs::write(path, out).map_err(|e| format!("write {}: {e}", path.display()))?;
    Ok(ConfigUpdateResult {
        backup_path: bak,
        conflicts,
        managed_names,
    })
}

const TOML_START: &str = "# >>> ovo-lab managed mcp start >>>";
const TOML_END: &str = "# <<< ovo-lab managed mcp end <<<";

fn strip_managed_toml(raw: &str) -> String {
    if let (Some(s), Some(e)) = (raw.find(TOML_START), raw.find(TOML_END)) {
        if e >= s {
            let before = raw[..s].trim_end();
            let after = raw[e + TOML_END.len()..].trim_start();
            return match (before.is_empty(), after.is_empty()) {
                (true, true) => String::new(),
                (true, false) => format!("{after}\n"),
                (false, true) => format!("{before}\n"),
                (false, false) => format!("{before}\n\n{after}\n"),
            };
        }
    }
    raw.to_string()
}

fn toml_has_server_table(raw: &str, server_name: &str) -> bool {
    let exact = format!("[mcp_servers.{server_name}]");
    let sub_prefix = format!("[mcp_servers.{server_name}.");
    let quoted = format!("[mcp_servers.\"{server_name}\"]");
    raw.lines().any(|line| {
        let t = line.trim();
        t == exact || t.starts_with(&sub_prefix) || t == quoted
    })
}

fn update_toml_config(
    layout: &OvoLayout,
    path: &Path,
    profile: &str,
    disconnect: bool,
) -> Result<ConfigUpdateResult, String> {
    let bak = backup_file(path)?;
    let raw = if path.is_file() {
        fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?
    } else {
        String::new()
    };
    let mut base = strip_managed_toml(&raw);
    let mut conflicts = Vec::new();
    let mut managed_names = Vec::new();

    for spec in PRODUCTS {
        if toml_has_server_table(&base, spec.mcp_server_name) {
            conflicts.push(spec.mcp_server_name.to_string());
        }
    }

    if !disconnect {
        let mut block = String::new();
        for spec in PRODUCTS {
            if conflicts.iter().any(|c| c == spec.mcp_server_name) {
                continue;
            }
            let shim = layout.shim_path(spec.mcp_bin);
            let args_toml = spec
                .mcp_args
                .iter()
                .map(|a| format!("\"{a}\""))
                .collect::<Vec<_>>()
                .join(", ");
            block.push_str(&format!(
                "[mcp_servers.{}]\ncommand = \"{}\"\nargs = [{}]\n\n[mcp_servers.{}.env]\n{} = \"{}\"\nOVO_MCP_PROFILE = \"{}\"\n\n",
                spec.mcp_server_name,
                shim.display().to_string().replace('\\', "\\\\"),
                args_toml,
                spec.mcp_server_name,
                spec.workspace_env,
                layout.workspace_for(spec.id).display().to_string().replace('\\', "\\\\"),
                profile,
            ));
            managed_names.push(spec.mcp_server_name.to_string());
        }
        if !block.is_empty() {
            if !base.is_empty() && !base.ends_with('\n') {
                base.push('\n');
            }
            if !base.is_empty() {
                base.push('\n');
            }
            base.push_str(TOML_START);
            base.push('\n');
            base.push_str(&block);
            base.push_str(TOML_END);
            base.push('\n');
        }
    }
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
    }
    fs::write(path, base).map_err(|e| format!("write {}: {e}", path.display()))?;
    Ok(ConfigUpdateResult {
        backup_path: bak,
        conflicts,
        managed_names,
    })
}

pub fn probe_mcp_server(layout: &OvoLayout, bin_name: &str, args: &[&str], ws_env: &str, product_id: &str) -> Value {
    let shim = layout.shim_path(bin_name);
    let target = if shim.is_file() { shim } else { layout.venv_exe(bin_name) };
    let t0 = Instant::now();
    if !target.is_file() {
        return json!({
            "name": product_id,
            "command": target.display().to_string(),
            "args": args,
            "handshake": "FAIL",
            "tool_count": 0,
            "latency_ms": 0.0,
            "error": "binary not found"
        });
    }
    let reqs = format!(
        "{}\n{}\n{}\n",
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"ovo-connect","version":env!("CARGO_PKG_VERSION")}}}),
        json!({"jsonrpc":"2.0","method":"notifications/initialized"}),
        json!({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}})
    );
    let spawned = Command::new(&target)
        .args(args)
        .env(ws_env, layout.workspace_for(product_id))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn();
    let mut child = match spawned {
        Ok(c) => c,
        Err(e) => {
            return json!({
                "name": product_id,
                "command": target.display().to_string(),
                "args": args,
                "handshake": "FAIL",
                "tool_count": 0,
                "latency_ms": t0.elapsed().as_secs_f64() * 1000.0,
                "error": format!("spawn failed: {e}")
            });
        }
    };
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(reqs.as_bytes());
    }
    let output = match child.wait_with_output() {
        Ok(o) => o,
        Err(e) => {
            return json!({
                "name": product_id,
                "command": target.display().to_string(),
                "args": args,
                "handshake": "FAIL",
                "tool_count": 0,
                "latency_ms": t0.elapsed().as_secs_f64() * 1000.0,
                "error": format!("wait failed: {e}")
            });
        }
    };
    let stdout = String::from_utf8_lossy(&output.stdout);
    let mut init_ok = false;
    let mut tool_count = 0usize;
    for line in stdout.lines() {
        let t = line.trim();
        if !t.starts_with('{') {
            continue;
        }
        if let Ok(msg) = serde_json::from_str::<Value>(t) {
            if msg.get("id").and_then(Value::as_i64) == Some(1) && msg.get("result").is_some() {
                init_ok = true;
            }
            if msg.get("id").and_then(Value::as_i64) == Some(2) {
                tool_count = msg
                    .get("result")
                    .and_then(|r| r.get("tools"))
                    .and_then(Value::as_array)
                    .map(|a| a.len())
                    .unwrap_or(0);
            }
        }
    }
    let ok = init_ok && tool_count > 0;
    let mut row = json!({
        "name": product_id,
        "command": target.display().to_string(),
        "args": args,
        "handshake": if ok { "PASS" } else { "FAIL" },
        "tool_count": tool_count,
        "latency_ms": (t0.elapsed().as_secs_f64() * 100000.0).round() / 100.0,
    });
    if !ok {
        let err = String::from_utf8_lossy(&output.stderr).trim().to_string();
        row.as_object_mut().unwrap().insert(
            "error".to_string(),
            json!(if err.is_empty() { "missing initialize or tools/list response" } else { &err }),
        );
    }
    row
}

pub fn run_connect(
    layout: &OvoLayout,
    selected_hosts: &[String],
    profile: &str,
    auto: bool,
    disconnect: bool,
    verify_only: bool,
    skip_handshake: bool,
    json_out: bool,
) -> Result<u8, String> {
    let hosts = host_targets();
    let targets: Vec<&HostTarget> = if !selected_hosts.is_empty() {
        hosts
            .iter()
            .filter(|h| selected_hosts.iter().any(|s| s.eq_ignore_ascii_case(h.id)))
            .collect()
    } else if auto {
        hosts.iter().filter(|h| h.detect_dir.is_dir()).collect()
    } else {
        hosts.iter().filter(|h| h.detect_dir.is_dir()).collect()
    };

    let servers: Vec<Value> = if skip_handshake || disconnect {
        PRODUCTS
            .iter()
            .map(|p| {
                json!({
                    "name": p.id,
                    "command": layout.shim_path(p.mcp_bin).display().to_string(),
                    "args": p.mcp_args,
                    "handshake": "UNCHECKED",
                    "tool_count": 0,
                    "latency_ms": 0.0
                })
            })
            .collect()
    } else {
        PRODUCTS
            .iter()
            .map(|p| probe_mcp_server(layout, p.mcp_bin, p.mcp_args, p.workspace_env, p.id))
            .collect()
    };
    let all_handshakes_ok = servers
        .iter()
        .all(|s| s.get("handshake").and_then(Value::as_str) == Some("PASS"));

    let mut managed_state = load_managed_state(layout);
    let mut receipts = Vec::new();
    let mut had_error = false;
    for host in &targets {
        let update_res = if verify_only {
            ConfigUpdateResult {
                backup_path: None,
                conflicts: Vec::new(),
                managed_names: Vec::new(),
            }
        } else if host.format == "json_mcpServers" {
            let prev = managed_set_for(&managed_state, &host.config_path);
            let res = update_json_config(layout, &host.config_path, profile, disconnect, &prev)?;
            set_managed_for(
                &mut managed_state,
                &host.config_path,
                if disconnect { Vec::new() } else { res.managed_names.clone() },
            );
            res
        } else {
            let res = update_toml_config(layout, &host.config_path, profile, disconnect)?;
            set_managed_for(
                &mut managed_state,
                &host.config_path,
                if disconnect { Vec::new() } else { res.managed_names.clone() },
            );
            res
        };
        let status = if disconnect {
            "PASS"
        } else if verify_only {
            if skip_handshake || all_handshakes_ok {
                "PASS"
            } else {
                had_error = true;
                "FAIL"
            }
        } else if all_handshakes_ok && update_res.conflicts.is_empty() {
            "PASS"
        } else if skip_handshake {
            "PASS_WITH_GAP"
        } else {
            if !all_handshakes_ok {
                had_error = true;
            }
            "PASS_WITH_GAP"
        };
        receipts.push(json!({
            "schema": "ovo.host-connection/1",
            "generated_at": timestamp_suffix(),
            "host": host.id,
            "config_path": host.config_path.display().to_string(),
            "backup_path": update_res.backup_path,
            "conflicts_preserved": update_res.conflicts,
            "profile": profile,
            "status": status,
            "skills_synced": [],
            "servers": servers,
        }));
    }
    if !verify_only {
        save_managed_state(layout, &managed_state)?;
    }

    let report = json!({
        "hosts_detected": targets.len(),
        "profile": profile,
        "disconnect": disconnect,
        "verify_only": verify_only,
        "handshakes_ok": all_handshakes_ok,
        "receipts": receipts,
    });
    if json_out {
        println!("{}", serde_json::to_string_pretty(&report).unwrap());
    } else {
        println!(
            "ovo connect: {} host(s) processed (profile={profile}, disconnect={disconnect})",
            targets.len()
        );
        for r in &receipts {
            println!(
                "  - {} -> {} ({})",
                r["host"].as_str().unwrap_or("?"),
                r["config_path"].as_str().unwrap_or("?"),
                r["status"].as_str().unwrap_or("?")
            );
        }
        if !skip_handshake && !disconnect {
            for s in &servers {
                println!(
                    "  * mcp {:<8} {:<9} tools={} ({:.0} ms)",
                    s["name"].as_str().unwrap_or("?"),
                    s["handshake"].as_str().unwrap_or("?"),
                    s["tool_count"].as_u64().unwrap_or(0),
                    s["latency_ms"].as_f64().unwrap_or(0.0)
                );
            }
        }
    }
    Ok(if had_error { 1 } else { 0 })
}
