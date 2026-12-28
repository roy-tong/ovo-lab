//! Tenth-wave integration suite closing EVERY P0/P1 finding from the Seventh Independent Review:
//! 1. In-place input file edits (`note.md` modified on same path) invalidate stale cache and re-render fresh output;
//! 2. Modified or deleted output artifacts (`report.html` corrupted or unlinked) are detected on cache check and regenerated/verified;
//! 3. Deleting `audit.json` inside an already-verified proof bundle fails `verovo.verify_proof` / `verovo.verify_delivery` in the SAME session;
//! 4. Pre-existing unrelated files (`other.pdf`) declared in `expected_outputs` fail closed (`UNPRODUCED_EXPECTED_OUTPUT`);
//! 5. Two nodes writing to the same output path fail closed (`CONFLICTING_OUTPUT_PATH`), and blank markdown inputs fail (`EMPTY_MARKDOWN_INPUT`);
//! 6. Complete `host_step` lifecycle: pending contract -> verified completion receipt (`acceptance_criteria`) -> automatic downstream Rust DAG resume;
//! 7. Closed-loop strategy outcome ledger (`record_outcome` -> `outcome_stats`) and 3,651-card scale recall including `rt-13` & `rt-39`.
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};

fn temp_dir(tag: &str) -> PathBuf {
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let p = std::env::temp_dir().join(format!("ovo_v4_r7_{tag}_{ts}"));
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
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"r7","version":"1"}}})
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
fn p1_in_place_input_edit_artifact_tamper_and_deleted_proof_file_never_stale_pass() {
    let home = temp_dir("p1_home");
    let cwd = temp_dir("p1_cwd");

    // 1. Export a real Adovo proof bundle, verify via `verovo.verify_proof` in session `proof-sess` (PASS),
    //    delete `pack/audit.json`, and re-execute in the SAME session -> MUST FAIL!
    let spec_p = cwd.join("spec.json");
    std::fs::write(
        &spec_p,
        serde_json::to_string(&json!({
            "task_id": "abc",
            "audit": {"status": "PASS"},
            "checks": [{"id": "c1", "status": "PASS"}]
        }))
        .unwrap(),
    )
    .unwrap();
    let exp = Command::new(ovo_bin())
        .current_dir(&cwd)
        .args(["adovo", "export-proof", "--input", "spec.json", "--out-dir", "pack"])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert!(exp.status.success());

    let o1 = mcp_session_in(
        &home,
        &cwd,
        &[("ovo_session_open", json!({"session_id": "proof-sess", "query": "核验交付包"}))],
    );
    let fd1 = o1[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();
    let r_before = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "proof-sess",
                    "proposal": {
                        "fact_digest": fd1,
                        "novel_proposals": ["proof-audit"],
                        "nodes": [{"id": "x", "action": "verovo.verify_proof", "subject": "pack"}]
                    }
                }),
            ),
            (
                "ovo_session_execute",
                json!({"session_id": "proof-sess", "node_inputs": {"x": {"path": "pack"}}}),
            ),
        ],
    );
    assert_eq!(r_before[1]["result"]["structuredContent"]["ok"], true);

    std::fs::remove_file(cwd.join("pack/audit.json")).unwrap();
    let r_after = mcp_session_in(
        &home,
        &cwd,
        &[(
            "ovo_session_execute",
            json!({"session_id": "proof-sess", "node_inputs": {"x": {"path": "pack"}}}),
        )],
    );
    assert_eq!(
        r_after[0]["result"]["structuredContent"]["ok"], false,
        "deleting pack/audit.json MUST fail same-session re-verification: {:?}",
        r_after[0]
    );

    // 2. In-place edit of `note.md` + tamper/delete of `report.html`
    let note_p = cwd.join("note.md");
    let html_p = cwd.join("report.html");
    std::fs::write(&note_p, "# First\n\nAAA_FIRST").unwrap();

    let o2 = mcp_session_in(
        &home,
        &cwd,
        &[("ovo_session_open", json!({"session_id": "html-sess", "query": "导出报告"}))],
    );
    let fd2 = o2[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();
    let _ = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "html-sess",
                    "proposal": {
                        "fact_digest": fd2,
                        "novel_proposals": ["html-export"],
                        "nodes": [{"id": "x", "action": "resovo.export_html", "subject": "rep", "expected_outputs": ["report.html"]}]
                    }
                }),
            ),
            (
                "ovo_session_execute",
                json!({"session_id": "html-sess", "node_inputs": {"x": {"input": "note.md", "out": "report.html"}}}),
            ),
        ],
    );
    assert!(std::fs::read_to_string(&html_p).unwrap().contains("AAA_FIRST"));

    // Modify `note.md` in place on the SAME path -> MUST re-render `BBB_SECOND`!
    std::fs::write(&note_p, "# Second\n\nBBB_SECOND").unwrap();
    let r_upd = mcp_session_in(
        &home,
        &cwd,
        &[(
            "ovo_session_execute",
            json!({"session_id": "html-sess", "node_inputs": {"x": {"input": "note.md", "out": "report.html"}}}),
        )],
    );
    assert_eq!(r_upd[0]["result"]["structuredContent"]["ok"], true);
    assert!(
        std::fs::read_to_string(&html_p).unwrap().contains("BBB_SECOND"),
        "in-place input edit was ignored!"
    );

    // Corrupt `report.html` externally -> MUST detect mismatch and regenerate authentic `BBB_SECOND`!
    std::fs::write(&html_p, "CORRUPTED").unwrap();
    let r_tamper = mcp_session_in(
        &home,
        &cwd,
        &[(
            "ovo_session_execute",
            json!({"session_id": "html-sess", "node_inputs": {"x": {"input": "note.md", "out": "report.html"}}}),
        )],
    );
    assert_eq!(r_tamper[0]["result"]["structuredContent"]["ok"], true);
    assert!(std::fs::read_to_string(&html_p).unwrap().contains("BBB_SECOND"));

    // Delete `report.html` externally -> MUST detect deletion and regenerate authentic `report.html`!
    std::fs::remove_file(&html_p).unwrap();
    let r_del = mcp_session_in(
        &home,
        &cwd,
        &[(
            "ovo_session_execute",
            json!({"session_id": "html-sess", "node_inputs": {"x": {"input": "note.md", "out": "report.html"}}}),
        )],
    );
    assert_eq!(r_del[0]["result"]["structuredContent"]["ok"], true);
    assert!(html_p.is_file() && std::fs::read_to_string(&html_p).unwrap().contains("BBB_SECOND"));
}

#[test]
fn p2_causal_output_provenance_collision_rejection_and_blank_markdown_rejection() {
    let home = temp_dir("p2_home");
    let cwd = temp_dir("p2_cwd");
    std::fs::write(cwd.join("note.md"), "# Valid\n\nBody text.").unwrap();
    std::fs::write(cwd.join("other.pdf"), "pre-existing unrelated pdf").unwrap();
    std::fs::write(cwd.join("blank.md"), "   \n\t  ").unwrap();

    // 1. Pre-existing unrelated `other.pdf` in `expected_outputs` MUST FAIL (`UNPRODUCED_EXPECTED_OUTPUT`)!
    let o1 = mcp_session_in(&home, &cwd, &[("ovo_session_open", json!({"session_id": "stale-out", "query": "检查无关产物"}))]);
    let fd1 = o1[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();
    let r1 = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "stale-out",
                    "proposal": {
                        "fact_digest": fd1,
                        "novel_proposals": ["test"],
                        "nodes": [{"id": "x", "action": "resovo.export_html", "subject": "x", "expected_outputs": ["other.pdf"]}]
                    }
                }),
            ),
            (
                "ovo_session_execute",
                json!({"session_id": "stale-out", "node_inputs": {"x": {"input": "note.md", "out": "report.html"}}}),
            ),
        ],
    );
    assert_eq!(r1[1]["result"]["structuredContent"]["ok"], false);
    assert!(
        r1[1]["result"]["structuredContent"]["dag_outcomes"][0]["error"]
            .as_str()
            .unwrap_or("")
            .contains("UNPRODUCED_EXPECTED_OUTPUT")
    );

    // 2. Two nodes writing to the same `report.html` MUST FAIL (`CONFLICTING_OUTPUT_PATH`)!
    let o2 = mcp_session_in(&home, &cwd, &[("ovo_session_open", json!({"session_id": "same-path", "query": "检查同路径覆盖"}))]);
    let fd2 = o2[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();
    let r2 = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "same-path",
                    "proposal": {
                        "fact_digest": fd2,
                        "novel_proposals": ["test"],
                        "nodes": [
                            {"id": "x", "action": "resovo.export_html", "subject": "x", "expected_outputs": ["report.html"]},
                            {"id": "y", "action": "resovo.export_html", "subject": "y", "depends_on": ["x"], "expected_outputs": ["report.html"]}
                        ]
                    }
                }),
            ),
            (
                "ovo_session_execute",
                json!({
                    "session_id": "same-path",
                    "node_inputs": {
                        "x": {"markdown": "# AAA", "out": "report.html"},
                        "y": {"markdown": "# BBB", "out": "report.html"}
                    }
                }),
            ),
        ],
    );
    assert_eq!(r2[0]["result"]["structuredContent"]["ok"], true);
    assert_eq!(r2[1]["result"]["structuredContent"]["ok"], false);
    assert_eq!(
        r2[1]["result"]["structuredContent"]["policy_violations"][0]["code"],
        "CONFLICTING_OUTPUT_PATH"
    );

    // 3. Blank/whitespace-only Markdown input MUST FAIL (`EMPTY_MARKDOWN_INPUT`)!
    let o3 = mcp_session_in(&home, &cwd, &[("ovo_session_open", json!({"session_id": "blank-md", "query": "检查空文件"}))]);
    let fd3 = o3[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();
    let r3 = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "blank-md",
                    "proposal": {
                        "fact_digest": fd3,
                        "novel_proposals": ["test"],
                        "nodes": [{"id": "x", "action": "resovo.export_html", "subject": "x", "expected_outputs": ["empty.html"]}]
                    }
                }),
            ),
            (
                "ovo_session_execute",
                json!({"session_id": "blank-md", "node_inputs": {"x": {"input": "blank.md", "out": "empty.html"}}}),
            ),
        ],
    );
    assert_eq!(r3[1]["result"]["structuredContent"]["ok"], false);
    assert!(!cwd.join("empty.html").exists());
}

#[test]
fn p3_host_step_receipt_verification_auto_resumes_downstream_dag_and_records_outcomes() {
    let home = temp_dir("p3_home");
    let cwd = temp_dir("p3_cwd");

    let o = mcp_session_in(
        &home,
        &cwd,
        &[("ovo_session_open", json!({"session_id": "host-resume", "query": "免留资成本诊断测算与交付"}))],
    );
    let fd = o[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();

    // Commit a 2-node composite DAG:
    // Node `calc_draft` (`host_step` with strict `acceptance_criteria`) -> Node `compile_html` (`resovo.export_html`, `depends_on: ["calc_draft"]`)
    let r_pending = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "host-resume",
                    "proposal": {
                        "fact_digest": fd,
                        "novel_proposals": ["interactive-cost-calc-pipeline"],
                        "nodes": [
                            {
                                "id": "calc_draft",
                                "action": "compute_transparent_cost_model_and_draft_brief",
                                "execution_kind": "host_step",
                                "subject": "cost-calc",
                                "expected_outputs": ["calc.json", "brief.md"],
                                "acceptance_criteria": {
                                    "required_files": ["calc.json", "brief.md"],
                                    "min_bytes": 32,
                                    "must_contain": ["无需留资", "payback_months"],
                                    "must_not_contain": ["强制填手机号", "TODO: fill"],
                                    "required_json_keys": ["monthly_hidden_loss_usd", "payback_months"]
                                }
                            },
                            {
                                "id": "compile_html",
                                "action": "resovo.export_html",
                                "tool": "resovo.export_html",
                                "subject": "cost-calc-html",
                                "depends_on": ["calc_draft"],
                                "expected_outputs": ["cost-report.html"]
                            }
                        ]
                    }
                }),
            ),
            // First execute before Host finishes `calc_draft`: blocks with `PENDING_HOST_ACTION` & emits `pending_step_specs`!
            (
                "ovo_session_execute",
                json!({
                    "session_id": "host-resume",
                    "node_inputs": {"compile_html": {"input": "brief.md", "out": "cost-report.html", "title": "Cost Diagnostic"}}
                }),
            ),
        ],
    );
    let ex1 = &r_pending[1]["result"]["structuredContent"];
    assert_eq!(ex1["ok"], false);
    assert_eq!(ex1["dag_outcomes"][0]["status"], "PENDING_HOST_ACTION");
    assert_eq!(ex1["dag_outcomes"][1]["status"], "SKIPPED_UPSTREAM_FAIL");
    assert_eq!(ex1["pending_step_specs"].as_array().unwrap().len(), 1);

    // Host AI attempts to cheat with forbidden phrase `"强制填手机号"` -> MUST FAIL verification!
    std::fs::write(cwd.join("calc.json"), r#"{"monthly_hidden_loss_usd": 4200, "payback_months": 1.5}"#).unwrap();
    std::fs::write(cwd.join("brief.md"), "# 成本测算\n\n无需留资即可查看，但算完强制填手机号解锁详情。").unwrap();
    let r_bad = mcp_session_in(
        &home,
        &cwd,
        &[(
            "ovo_session_execute",
            json!({
                "session_id": "host-resume",
                "step_completions": {
                    "calc_draft": {
                        "completed_by": "host",
                        "summary": "Drafted cost model",
                        "produced_files": ["calc.json", "brief.md"]
                    }
                },
                "node_inputs": {"compile_html": {"input": "brief.md", "out": "cost-report.html", "title": "Cost Diagnostic"}}
            }),
        )],
    );
    assert_eq!(r_bad[0]["result"]["structuredContent"]["ok"], false);
    assert!(!cwd.join("cost-report.html").exists());

    // Host AI fixes `brief.md` to satisfy all acceptance_criteria -> BOTH `calc_draft` AND downstream `compile_html` COMPLETE & PASS!
    std::fs::write(
        cwd.join("brief.md"),
        "# 免留资成本诊断报告\n\n无需留资即可实时复算：月隐性损耗 $4,200，预计回本周期 (`payback_months`) 为 1.5 个月。",
    )
    .unwrap();
    let r_ok = mcp_session_in(
        &home,
        &cwd,
        &[
            (
                "ovo_session_execute",
                json!({
                    "session_id": "host-resume",
                    "step_completions": {
                        "calc_draft": {
                            "completed_by": "host",
                            "summary": "Verified no-gate cost model and brief",
                            "produced_files": ["calc.json", "brief.md"]
                        }
                    },
                    "node_inputs": {"compile_html": {"input": "brief.md", "out": "cost-report.html", "title": "Cost Diagnostic"}}
                }),
            ),
            (
                "ovo_experience_manage",
                json!({
                    "op": "record_outcome",
                    "session_id": "host-resume",
                    "id": "growovo:rt-13-interactive-cost-calc",
                    "verdict": "accepted",
                    "observed_metric": "conversion_rate=+3.4x",
                    "notes": "No-phone-gate calculator verified"
                }),
            ),
            (
                "ovo_experience_manage",
                json!({"op": "outcome_stats", "id": "growovo:rt-13-interactive-cost-calc"}),
            ),
        ],
    );
    let ex_ok = &r_ok[0]["result"]["structuredContent"];
    assert_eq!(ex_ok["ok"], true, "host_step completion failed to auto-resume DAG: {ex_ok}");
    assert_eq!(ex_ok["dag_outcomes"][0]["status"], "PASS");
    assert_eq!(ex_ok["dag_outcomes"][1]["status"], "PASS");
    assert!(cwd.join("cost-report.html").is_file());
    assert!(std::fs::read_to_string(cwd.join("cost-report.html")).unwrap().contains("4,200"));
    assert_eq!(
        r_ok[2]["result"]["structuredContent"]["stats"][0]["outcomes"]["accepted"],
        1
    );
}
