use ovo_engine::{
    build_lineage_report, run_dag, DagNode, ExperienceLibrary, WalLog,
};
use serde_json::json;
use std::fs;
use std::sync::atomic::AtomicBool;
use std::sync::Arc;
use std::time::{Duration, Instant};

#[test]
fn dag_runs_independent_nodes_in_parallel_and_skips_unmet_condition() {
    let nodes = vec![
        DagNode {
            id: "a".into(),
            depends_on: vec![],
            condition_met: true,
            run: Box::new(|| {
                std::thread::sleep(Duration::from_millis(60));
                Ok(json!({"branch": "a"}))
            }),
        },
        DagNode {
            id: "b".into(),
            depends_on: vec![],
            condition_met: true,
            run: Box::new(|| {
                std::thread::sleep(Duration::from_millis(60));
                Ok(json!({"branch": "b"}))
            }),
        },
        DagNode {
            id: "skipped".into(),
            depends_on: vec!["a".into()],
            condition_met: false,
            run: Box::new(|| Ok(json!({"should_not_run": true}))),
        },
        DagNode {
            id: "fail_root".into(),
            depends_on: vec![],
            condition_met: true,
            run: Box::new(|| Err("boom".into())),
        },
        DagNode {
            id: "after_fail".into(),
            depends_on: vec!["fail_root".into()],
            condition_met: true,
            run: Box::new(|| Ok(json!({}))),
        },
    ];
    let t0 = Instant::now();
    let out = run_dag(nodes, 4, Arc::new(AtomicBool::new(false)));
    let elapsed = t0.elapsed();
    // Parallel execution finishes well under sequential 120ms.
    assert!(elapsed < Duration::from_millis(115), "expected parallel speedup, got {elapsed:?}");
    assert_eq!(out[0].status, "PASS");
    assert_eq!(out[1].status, "PASS");
    assert_eq!(out[2].status, "SKIPPED_CONDITION");
    assert_eq!(out[3].status, "FAIL");
    assert_eq!(out[4].status, "SKIPPED_UPSTREAM_FAIL");
}

#[test]
fn wal_hash_chain_verifies_and_pinpoints_tampered_line() {
    let dir = std::env::temp_dir().join(format!("ovo-wal-test-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    let path = dir.join("tx.wal.jsonl");
    let wal = WalLog::new(&path);

    wal.append("open", json!({"s": 1})).unwrap();
    wal.append("commit", json!({"s": 1})).unwrap();
    wal.append("observe", json!({"s": 2})).unwrap();

    let ok = wal.verify_chain();
    assert_eq!(ok["status"], "PASS");
    assert_eq!(ok["entries"], 3);

    // Tamper line 2 payload.
    let raw = fs::read_to_string(&path).unwrap();
    let mut lines: Vec<String> = raw.lines().map(str::to_string).collect();
    lines[1] = lines[1].replace("commit", "tampered");
    fs::write(&path, lines.join("\n") + "\n").unwrap();

    let bad = wal.verify_chain();
    assert_eq!(bad["status"], "FAIL");
    assert_eq!(bad["tampered_line"], 2);
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn lineage_report_identifies_never_exposed_cards_as_unknown() {
    let dir = std::env::temp_dir().join(format!("ovo-lin-test-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let log = dir.join("lineage.jsonl");
    fs::write(
        &log,
        format!(
            "{}\n{}\n",
            json!({"event":"open","session":{"session_id":"s1","retrieved_ids":["c1"],"chosen_ids":[]}}),
            json!({"event":"commit","session":{"session_id":"s1","retrieved_ids":["c1"],"chosen_ids":["c1"],"conflicts":[],"observations_count":0}})
        ),
    )
    .unwrap();
    let lib = ExperienceLibrary::from_json_value(&json!({
        "cards": [
            {"id":"c1","product":"growovo","title":"Card 1"},
            {"id":"c2","product":"growovo","title":"Card 2"}
        ]
    }))
    .unwrap();
    let rep = build_lineage_report(&log, &lib);
    assert_eq!(rep["exposed_unique_count"], 1);
    assert_eq!(rep["chosen_unique_count"], 1);
    assert_eq!(rep["never_exposed_count"], 1);
    assert_eq!(rep["commits_without_outcome_unknown"], 1);
    let _ = fs::remove_dir_all(&dir);
}
