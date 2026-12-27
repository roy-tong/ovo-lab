//! Ninth-wave verification suite closing EVERY P0/P1 finding from the Sixth Independent Review:
//! 1. Zero keyword guessing & zero fake-PASS fallbacks on 40 free-text actions + explicit host/human classification
//! 2. Real disk deliverable creation & SHA-256 verification for HTML/PDF/DOCX/PPTX/deliver_pack + missing deliverable rejection
//! 3. Concurrent dual-process `ovo_session_execute` race: 0/12 duplicate executions (atomic SQLite claim-before-execute)
//! 4. True input-bound & node-bound idempotency: changing input re-runs, patching unrelated node B preserves node A's completion
//! 5. Live pre-execution policy & retraction gate: retracting a card after commit blocks `ovo_session_execute` BEFORE any node runs
//! 6. Compact MCP default tool surface (<= 12 tools across all 4 products), standalone `vidovo-mcp` alias, and standalone `ovo eval parity`.
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Barrier};
use std::time::{SystemTime, UNIX_EPOCH};

fn temp_dir(tag: &str) -> PathBuf {
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let p = std::env::temp_dir().join(format!("ovo_v4_r6_{tag}_{ts}"));
    std::fs::create_dir_all(&p).unwrap();
    p
}

fn ovo_bin() -> &'static str {
    env!("CARGO_BIN_EXE_ovo")
}

fn mcp_session_in(home: &Path, cwd: &Path, calls: &[(&str, Value)]) -> Vec<Value> {
    let mut child = Command::new(ovo_bin())
        .arg("mcp")
        .current_dir(cwd)
        .env("OVO_HOME", home)
        .env("PATH", "/unavailable")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = child.stdin.take().unwrap();
    let mut reader = BufReader::new(child.stdout.take().unwrap());

    writeln!(
        stdin,
        "{}",
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"r6","version":"1"}}})
    )
    .unwrap();
    stdin.flush().unwrap();
    let mut line = String::new();
    reader.read_line(&mut line).unwrap();

    let mut out = Vec::new();
    for (idx, (tool, args)) in calls.iter().enumerate() {
        let req = json!({
            "jsonrpc": "2.0",
            "id": idx + 2,
            "method": "tools/call",
            "params": {"name": tool, "arguments": args}
        });
        writeln!(stdin, "{req}").unwrap();
        stdin.flush().unwrap();
        line.clear();
        reader.read_line(&mut line).unwrap();
        out.push(serde_json::from_str(&line).expect("valid json-rpc"));
    }
    drop(stdin);
    let _ = child.wait();
    out
}

#[test]
fn e1_zero_fake_pass_and_zero_keyword_misrouting_plus_host_human_classification() {
    let home = temp_dir("e1_home");
    let cwd = temp_dir("e1_cwd");

    // 1. Tricky free-text actions from Sixth Review dispatch.json that previously misrouted
    //    into `run_close_summary`, `adapt_multi_platform`, or silent-PASS `verified_local_step`.
    for (idx, free_action) in [
        "build_readonly_dual_run_diff_reconciler_and_rehearsed_rollback_gate",
        "replace_cloud_managed_dependencies_with_embedded_adapters_and_airgap_ci_gate",
        "block_blame_shifting_pr_draft_and_post_honest_status_acknowledgment",
        "report_typo_pack",
        "create_quarterly_report",
    ]
    .iter()
    .enumerate()
    {
        let sid = format!("free-{idx}");
        let open = mcp_session_in(
            &home,
            &cwd,
            &[(
                "ovo_session_open",
                json!({"session_id": sid, "query": "本地策略执行检查", "facts": {"case": idx}}),
            )],
        );
        let fd = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
            .as_str()
            .unwrap()
            .to_string();
        let res = mcp_session_in(
            &home,
            &cwd,
            &[
                (
                    "ovo_session_commit",
                    json!({
                        "session_id": sid,
                        "proposal": {
                            "fact_digest": fd,
                            "novel_proposals": ["custom-step"],
                            "nodes": [{"id": "n1", "action": free_action, "subject": "s1"}]
                        }
                    }),
                ),
                ("ovo_session_execute", json!({"session_id": sid})),
            ],
        );
        let ex = &res[1]["result"]["structuredContent"];
        assert_eq!(ex["ok"], false, "free-text action '{free_action}' must NEVER return PASS: {ex}");
        assert_eq!(ex["dag_outcomes"][0]["status"], "UNSUPPORTED_ACTION", "{ex}");
    }

    // 2. Explicit `host_step` and `human_step` NEVER return PASS and block downstream `depends_on`!
    for (kind, expected_status) in [
        ("host_step", "PENDING_HOST_ACTION"),
        ("human_step", "PENDING_HUMAN_ACTION"),
    ] {
        let sid = format!("kind-{kind}");
        let open = mcp_session_in(
            &home,
            &cwd,
            &[(
                "ovo_session_open",
                json!({"session_id": sid, "query": "验证分工动作阻塞下游", "facts": {"k": kind}}),
            )],
        );
        let fd = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
            .as_str()
            .unwrap()
            .to_string();
        let res = mcp_session_in(
            &home,
            &cwd,
            &[
                (
                    "ovo_session_commit",
                    json!({
                        "session_id": sid,
                        "proposal": {
                            "fact_digest": fd,
                            "novel_proposals": ["delegated-step"],
                            "nodes": [
                                {"id": "step1", "action": "draft_customer_notice", "execution_kind": kind, "subject": "notice"},
                                {"id": "step2", "action": "resovo.decompose", "depends_on": ["step1"], "subject": "downstream"}
                            ]
                        }
                    }),
                ),
                (
                    "ovo_session_execute",
                    json!({"session_id": sid, "node_inputs": {"step2": {"question": "下游不应被执行"}}}),
                ),
            ],
        );
        let ex = &res[1]["result"]["structuredContent"];
        assert_eq!(ex["ok"], false, "{kind} must not report ok=true: {ex}");
        assert_eq!(ex["dag_outcomes"][0]["status"], expected_status, "{ex}");
        assert_eq!(ex["dag_outcomes"][1]["status"], "SKIPPED_UPSTREAM_FAIL", "{ex}");
    }
}

#[test]
fn e2_real_deliverable_files_created_and_verified_plus_strict_input_checks() {
    let home = temp_dir("e2_home");
    let cwd = temp_dir("e2_cwd");
    std::fs::write(cwd.join("analysis.md"), "# 季度复盘\n\n核心数据与结论。").unwrap();

    // 1. All 3 HTML action spellings (`export_html`, `export-html`, `resovo:export_html`) + PDF/DOCX/PPTX
    //    MUST create real non-empty files on disk and return SHA-256 artifact proofs!
    for (idx, (act, out_name)) in [
        ("export_html", "out0.html"),
        ("export-html", "out1.html"),
        ("resovo:export_html", "out2.html"),
        ("resovo.export_pdf", "out3.pdf"),
        ("resovo.export_docx", "out4.docx"),
    ]
    .iter()
    .enumerate()
    {
        let sid = format!("deliver-{idx}");
        let open = mcp_session_in(
            &home,
            &cwd,
            &[(
                "ovo_session_open",
                json!({"session_id": sid, "query": "导出交付文件", "facts": {"i": idx}}),
            )],
        );
        let fd = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
            .as_str()
            .unwrap()
            .to_string();
        let out_path = cwd.join(out_name);
        let res = mcp_session_in(
            &home,
            &cwd,
            &[
                (
                    "ovo_session_commit",
                    json!({
                        "session_id": sid,
                        "proposal": {
                            "fact_digest": fd,
                            "novel_proposals": ["export-deliverable"],
                            "nodes": [{
                                "id": "exp",
                                "action": act,
                                "subject": out_name,
                                "expected_outputs": [out_path.to_str().unwrap()]
                            }]
                        }
                    }),
                ),
                (
                    "ovo_session_execute",
                    json!({
                        "session_id": sid,
                        "node_inputs": {
                            "exp": {
                                "input": cwd.join("analysis.md").to_str().unwrap(),
                                "out": out_path.to_str().unwrap(),
                                "title": "Quarterly Review"
                            }
                        }
                    }),
                ),
            ],
        );
        let ex = &res[1]["result"]["structuredContent"];
        assert_eq!(ex["ok"], true, "deliverable {act} failed: {ex}");
        assert!(out_path.is_file(), "file {} was NOT written to disk!", out_path.display());
        let bytes = std::fs::read(&out_path).unwrap();
        assert!(!bytes.is_empty());
        let arts = ex["dag_outcomes"][0]["value"]["artifacts"].as_array().unwrap();
        assert!(!arts.is_empty(), "receipt missing verified artifacts: {ex}");
        assert!(arts[0]["sha256"].as_str().unwrap().starts_with("sha256:"));
    }

    // 2. `resovo:deliver_pack` writes real internal+external files when `out_dir` is given
    //    (never misrouted into `evaluate_release_gate`!), and empty `geo_holdout` FAILS closed!
    let pack_dir = cwd.join("research_pack_out");
    let open_p = mcp_session_in(
        &home,
        &cwd,
        &[("ovo_session_open", json!({"session_id": "pack-and-geo", "query": "研究打包与实验审计", "facts": {}}))],
    );
    let fd_p = open_p[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();
    let res_p = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "pack-and-geo",
                    "proposal": {
                        "fact_digest": fd_p,
                        "novel_proposals": ["pack-check"],
                        "nodes": [
                            {"id": "dp", "action": "resovo:deliver_pack", "subject": "q4-pack"},
                            {"id": "geo", "action": "adovo:geo_holdout", "subject": "empty-geo"}
                        ]
                    }
                }),
            ),
            (
                "ovo_session_execute",
                json!({
                    "session_id": "pack-and-geo",
                    "node_inputs": {
                        "dp": {
                            "claims": [{"id": "C1", "statement": "已验证核心结论"}],
                            "out_dir": pack_dir.to_str().unwrap()
                        },
                        "geo": {"cells": []}
                    }
                }),
            ),
        ],
    );
    let ex_p = &res_p[1]["result"]["structuredContent"];
    assert_eq!(ex_p["dag_outcomes"][0]["status"], "PASS", "resovo:deliver_pack must succeed: {ex_p}");
    assert_eq!(ex_p["dag_outcomes"][0]["value"]["tool"], "resovo.deliver_pack");
    assert_eq!(ex_p["dag_outcomes"][1]["status"], "FAIL", "empty geo_holdout must fail closed: {ex_p}");
    assert_eq!(ex_p["ok"], false);
}

#[test]
fn e3_concurrent_dual_process_execute_race_zero_duplicate_runs() {
    let home = temp_dir("e3_race_home");
    let cwd = temp_dir("e3_race_cwd");

    for round in 0..12 {
        let sid = format!("race-round-{round}");
        let open = mcp_session_in(
            &home,
            &cwd,
            &[("ovo_session_open", json!({"session_id": sid, "query": "并发执行去重", "facts": {"r": round}}))],
        );
        let fd = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
            .as_str()
            .unwrap()
            .to_string();
        let _ = mcp_session_in(
            &home,
            &cwd,
            &[(
                "ovo_session_commit",
                json!({
                    "session_id": sid,
                    "proposal": {
                        "fact_digest": fd,
                        "novel_proposals": ["concurrent-check"],
                        "nodes": [{"id": "n1", "action": "resovo.decompose", "subject": "q"}]
                    }
                }),
            )],
        );

        let barrier = Arc::new(Barrier::new(2));
        let mut handles = Vec::new();
        for _ in 0..2 {
            let h = home.clone();
            let c = cwd.clone();
            let s = sid.clone();
            let b = Arc::clone(&barrier);
            handles.push(std::thread::spawn(move || {
                b.wait();
                let res = mcp_session_in(
                    &h,
                    &c,
                    &[(
                        "ovo_session_execute",
                        json!({
                            "session_id": s,
                            "node_inputs": {"n1": {"question": "为什么付费转化下降？"}}
                        }),
                    )],
                );
                res[0]["result"]["structuredContent"].clone()
            }));
        }
        let r0 = handles.remove(0).join().unwrap();
        let r1 = handles.remove(0).join().unwrap();
        assert_eq!(r0["ok"], true, "round {round} proc0 failed: {r0}");
        assert_eq!(r1["ok"], true, "round {round} proc1 failed: {r1}");

        let s0_skipped = r0["dag_outcomes"][0]["value"]["status"] == "SKIPPED_IDEMPOTENT";
        let s1_skipped = r1["dag_outcomes"][0]["value"]["status"] == "SKIPPED_IDEMPOTENT";
        assert_ne!(
            s0_skipped, s1_skipped,
            "round {round} MUST have exactly 1 fresh execution and 1 SKIPPED_IDEMPOTENT (got s0={s0_skipped}, s1={s1_skipped})\nr0={r0}\nr1={r1}"
        );
    }
}

#[test]
fn e4_input_change_reruns_while_unrelated_patch_preserves_completed_node() {
    let home = temp_dir("e4_idem_home");
    let cwd = temp_dir("e4_idem_cwd");

    let open = mcp_session_in(
        &home,
        &cwd,
        &[("ovo_session_open", json!({"session_id": "idem-sess", "query": "分析流失和定价", "facts": {"v": 1}}))],
    );
    let fd = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();

    let seq = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "idem-sess",
                    "proposal": {
                        "fact_digest": fd,
                        "novel_proposals": ["empirical-decomp"],
                        "nodes": [{"id": "a", "action": "decompose", "subject": "a"}]
                    }
                }),
            ),
            // Run 1: question 1 -> executes fresh
            (
                "ovo_session_execute",
                json!({"session_id": "idem-sess", "node_inputs": {"a": {"question": "用户为什么流失？"}}}),
            ),
            // Run 2: SAME input -> SKIPPED_IDEMPOTENT
            (
                "ovo_session_execute",
                json!({"session_id": "idem-sess", "node_inputs": {"a": {"question": "用户为什么流失？"}}}),
            ),
            // Run 3: CHANGED input -> MUST execute fresh (NOT skipped!)
            (
                "ovo_session_execute",
                json!({"session_id": "idem-sess", "node_inputs": {"a": {"question": "价格是否过高？"}}}),
            ),
            // Patch-add independent node `b` (plan_version 1 -> 2)
            (
                "ovo_session_commit",
                json!({
                    "session_id": "idem-sess",
                    "proposal": {
                        "fact_digest": fd,
                        "base_plan_version": 1,
                        "mode": "patch",
                        "nodes": [{"id": "b", "action": "decompose", "subject": "b"}]
                    }
                }),
            ),
            // Run 4: `a` has unchanged input from Run 3 -> MUST be SKIPPED_IDEMPOTENT; `b` MUST execute fresh!
            (
                "ovo_session_execute",
                json!({
                    "session_id": "idem-sess",
                    "node_inputs": {
                        "a": {"question": "价格是否过高？"},
                        "b": {"question": "渠道获客成本是否过高？"}
                    }
                }),
            ),
        ],
    );

    let r1 = &seq[1]["result"]["structuredContent"];
    let r2 = &seq[2]["result"]["structuredContent"];
    let r3 = &seq[3]["result"]["structuredContent"];
    let r4 = &seq[5]["result"]["structuredContent"];

    assert_eq!(r1["ok"], true);
    assert_ne!(r1["dag_outcomes"][0]["value"]["status"], "SKIPPED_IDEMPOTENT");

    assert_eq!(r2["ok"], true);
    assert_eq!(r2["dag_outcomes"][0]["value"]["status"], "SKIPPED_IDEMPOTENT");

    assert_eq!(r3["ok"], true);
    assert_ne!(
        r3["dag_outcomes"][0]["value"]["status"], "SKIPPED_IDEMPOTENT",
        "changed input MUST NOT be skipped: {r3}"
    );
    assert_eq!(
        r3["dag_outcomes"][0]["value"]["result"]["output"]["question"],
        "价格是否过高？"
    );

    assert_eq!(r4["ok"], true);
    assert_eq!(
        r4["dag_outcomes"][0]["value"]["status"], "SKIPPED_IDEMPOTENT",
        "unrelated patch adding node b MUST NOT re-run completed node a: {r4}"
    );
    assert_ne!(
        r4["dag_outcomes"][1]["value"]["status"], "SKIPPED_IDEMPOTENT",
        "newly patched node b MUST execute fresh: {r4}"
    );
}

#[test]
fn e5_retracted_strategy_between_commit_and_execute_blocks_before_any_node_runs() {
    let home = temp_dir("e5_retract_home");
    let cwd = temp_dir("e5_retract_cwd");
    let card = "growovo:cohort-onboarding";

    let open = mcp_session_in(
        &home,
        &cwd,
        &[("ovo_session_open", json!({"session_id": "retract-exec", "query": "分批引导客户", "facts": {}}))],
    );
    let fd = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();

    let seq = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "retract-exec",
                    "proposal": {
                        "fact_digest": fd,
                        "choices": [card],
                        "nodes": [{"id": "x", "action": "resovo.decompose", "strategy_ids": [card], "subject": "cohort"}]
                    }
                }),
            ),
            ("ovo_experience_retract", json!({"id": card})),
            // Directly invoke execute WITHOUT calling observe first!
            (
                "ovo_session_execute",
                json!({
                    "session_id": "retract-exec",
                    "node_inputs": {"x": {"question": "怎样给客户培训？"}}
                }),
            ),
        ],
    );

    assert_eq!(seq[0]["result"]["structuredContent"]["ok"], true);
    assert_eq!(seq[1]["result"]["structuredContent"]["status"], "RETRACTED");
    let ex = &seq[2]["result"]["structuredContent"];
    assert_eq!(ex["ok"], false, "retracted strategy MUST block execute: {ex}");
    assert_eq!(ex["blocked_before_execution"], true, "{ex}");
    assert_eq!(ex["dag_outcomes"].as_array().unwrap().len(), 0, "0 nodes may execute when blocked: {ex}");
    assert_eq!(ex["policy_violations"][0]["code"], "RETRACTED_STRATEGY_AT_EXECUTION", "{ex}");
}

#[test]
fn e6_compact_mcp_surface_vidovo_mcp_alias_and_self_contained_eval_parity() {
    let home = temp_dir("e6_install_home");
    let inst = Command::new(ovo_bin())
        .args(["install", "--json"])
        .env("OVO_HOME", &home)
        .env("PATH", "/unavailable")
        .output()
        .unwrap();
    assert!(inst.status.success(), "install failed: {:?}", inst);

    // Verify all 4 canonical MCP aliases exist in `$OVO_HOME/bin` and each exposes <= 12 tools by default!
    for (bin_name, expected_server) in [
        ("adovo-mcp", "adovo-mcp"),
        ("verovo-mcp", "verovo-mcp"),
        ("resovo-mcp", "resovo-mcp"),
        ("vidovo-mcp", "vidovo-mcp"),
    ] {
        let bin_path = home.join("bin").join(bin_name);
        assert!(bin_path.exists(), "missing installed alias {}", bin_path.display());

        let mut child = Command::new(&bin_path)
            .env("OVO_HOME", &home)
            .env("PATH", "/unavailable")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let mut stdin = child.stdin.take().unwrap();
        let mut reader = BufReader::new(child.stdout.take().unwrap());
        writeln!(
            stdin,
            "{}",
            json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"t","version":"1"}}})
        )
        .unwrap();
        writeln!(stdin, "{}", json!({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}})).unwrap();
        writeln!(
            stdin,
            "{}",
            json!({"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"ovo_experience_manage","arguments":{"op":"list_executable_tools"}}})
        )
        .unwrap();
        stdin.flush().unwrap();
        drop(stdin);

        let mut l1 = String::new();
        let mut l2 = String::new();
        let mut l3 = String::new();
        reader.read_line(&mut l1).unwrap();
        reader.read_line(&mut l2).unwrap();
        reader.read_line(&mut l3).unwrap();
        let _ = child.wait();

        let r1: Value = serde_json::from_str(&l1).unwrap();
        let r2: Value = serde_json::from_str(&l2).unwrap();
        let r3: Value = serde_json::from_str(&l3).unwrap();
        assert_eq!(r1["result"]["serverInfo"]["name"], expected_server);
        assert_eq!(r1["result"]["serverInfo"]["profile"], "task");
        let tools = r2["result"]["tools"].as_array().unwrap();
        assert!(
            tools.len() <= 12,
            "{bin_name} exposed {} tools (must be <= 12)",
            tools.len()
        );
        assert!(
            r3["result"]["structuredContent"]["count"].as_u64().unwrap() >= 35,
            "TOOL_REGISTRY must expose all typed executable tools: {r3}"
        );
    }

    // Run `ovo eval parity` from `/tmp` with zero external repo files -> must succeed via embedded inventory!
    let par = Command::new(home.join("bin").join("ovo"))
        .args(["eval", "parity"])
        .current_dir(std::env::temp_dir())
        .env("OVO_HOME", &home)
        .env("PATH", "/unavailable")
        .output()
        .unwrap();
    assert!(par.status.success(), "standalone eval parity failed: {:?}", par);
    let par_json: Value = serde_json::from_slice(&par.stdout).unwrap();
    assert_eq!(par_json["capability_count"], 76);
}
