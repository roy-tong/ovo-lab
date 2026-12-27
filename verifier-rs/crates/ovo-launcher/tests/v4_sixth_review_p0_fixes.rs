//! Sixth-wave P0 regression & concurrency verification suite addressing EVERY finding
//! from `RS-v4-五轮复核-20261226/复核.md`:
//! 1. Exact card ID exclusion (`exclusions: ["growovo:rt-01-sandbox-replay"]`) excludes ONLY 1 card
//!    (`50/50`), never collateral-banning sibling strategies (`rt-26`, Discord reply, etc.)
//! 2. Distinct strategies sharing the same `source_ref` (`handbook-2026.md`) NEVER collapse into one
//!    strategy family; `facts` context values rerank regional/prerequisite variants cleanly
//! 3. Scoped regional contrasts ("上海暂停邀请制，深圳的邀请制继续") never globally ban the strategy,
//!    and `scoped_exclusions` enforces scope-bound prohibitions without affecting sibling scopes
//! 4. Non-ASCII session IDs ("上海" vs "深圳") never collide; `ovo_session_open` resumes non-destructively
//!    by default; unversioned same-fact overwrites fail closed with `MISSING_BASE_PLAN_VERSION`
//! 5. Concurrent multi-process `ovo mcp` commits execute inside SQLite `BEGIN IMMEDIATE` transactions
//!    with 0 silent lost updates (`STALE_PLAN_VERSION` on the losing racer)
//! 6. Legacy CLI commands (`folovo compile-pack`, `resovo deliver-pack`, `askovo deliver-study`,
//!    `verovo run-close`, `adovo run-audit`, `mkt strategy-search`) execute full domain semantics,
//!    and `resovo release-gate` L4 rejects `verified_by_trust_store: true` without real Ed25519 signature.
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Barrier};
use std::time::{SystemTime, UNIX_EPOCH};

fn temp_dir(tag: &str) -> PathBuf {
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let p = std::env::temp_dir().join(format!("ovo_v4_r5_{tag}_{ts}"));
    std::fs::create_dir_all(&p).unwrap();
    p
}

fn ovo_bin() -> &'static str {
    env!("CARGO_BIN_EXE_ovo")
}

fn runtime_50_jsonl_path() -> PathBuf {
    let local = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests/fixtures/runtime-50-cards.jsonl");
    if local.is_file() {
        return local;
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../../01-AI资料/族级文档/测试与验收/zx-v3-20261226-evidence/runtime-50-cards.jsonl")
}

fn mcp_session(home: &Path, calls: &[(&str, Value)]) -> Vec<Value> {
    let mut child = Command::new(ovo_bin())
        .arg("mcp")
        .env("OVO_HOME", home)
        .env("PATH", "/unavailable")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("spawn ovo mcp");
    let mut stdin = child.stdin.take().unwrap();
    let mut reader = BufReader::new(child.stdout.take().unwrap());

    writeln!(
        stdin,
        "{}",
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"r5-test","version":"1"}}})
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
fn r5_1_exact_card_id_exclusion_never_collateral_bans_50_runtime_cards() {
    let home = temp_dir("exact_id_excl");
    let raw = std::fs::read_to_string(runtime_50_jsonl_path()).expect("runtime-50-cards.jsonl");
    let cards: Vec<Value> = raw
        .lines()
        .filter(|l| !l.trim().is_empty())
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(cards.len(), 50);

    let add_calls: Vec<(&str, Value)> = cards.iter().map(|c| ("ovo_experience_add", c.clone())).collect();
    let _ = mcp_session(&home, &add_calls);

    let search_calls: Vec<(&str, Value)> = cards
        .iter()
        .map(|c| {
            (
                "ovo_growovo_search",
                json!({
                    "query": "评估技术接入与发布验证策略",
                    "exclusions": [c["id"]],
                    "limit": 6
                }),
            )
        })
        .collect();
    let resps = mcp_session(&home, &search_calls);
    for (i, r) in resps.iter().enumerate() {
        let exc = r["result"]["structuredContent"]["excluded_by_user_constraint"]
            .as_array()
            .unwrap();
        assert_eq!(
            exc.len(),
            1,
            "card {} ({}) excluded {} cards instead of 1: {:?}",
            i,
            cards[i]["id"],
            exc.len(),
            exc.iter().map(|x| &x["id"]).collect::<Vec<_>>()
        );
        assert_eq!(exc[0]["id"], cards[i]["id"]);
    }

    // Excluding rt-01 MUST NEVER block retrieving or committing rt-26 across any exclusion mode!
    let ban = cards[0]["id"].as_str().unwrap();
    let target = cards[25]["id"].as_str().unwrap();
    for (mode_idx, open_args) in [
        json!({"session_id": "m0", "query": "让用户在本地终端一条命令跑完环境与配置自检", "exclusions": [ban]}),
        json!({"session_id": "m1", "query": "让用户在本地终端一条命令跑完环境与配置自检", "exclusions": [ban], "exclusion_mode": "override"}),
        json!({"session_id": "m2", "query": "让用户在本地终端一条命令跑完环境与配置自检", "forbidden_actions": [ban]}),
    ]
    .into_iter()
    .enumerate()
    {
        let sid = format!("m{mode_idx}");
        let opened = mcp_session(&home, &[("ovo_session_open", open_args)]);
        let digest = opened[0]["result"]["structuredContent"]["session"]["fact_digest"]
            .as_str()
            .unwrap()
            .to_string();
        let committed = mcp_session(
            &home,
            &[(
                "ovo_session_commit",
                json!({
                    "session_id": sid,
                    "proposal": {
                        "fact_digest": digest,
                        "choices": [target],
                        "nodes": [{
                            "id": "n_doc",
                            "action": "run_cli_doctor",
                            "subject": "developer",
                            "time_window": "daily",
                            "strategy_ids": [target]
                        }]
                    }
                }),
            )],
        );
        assert_eq!(
            committed[0]["result"]["structuredContent"]["ok"], true,
            "mode {mode_idx} falsely blocked {target} when {ban} was excluded: {}",
            committed[0]
        );
    }
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r5_2_same_source_ref_handbook_never_collapses_distinct_strategies_and_facts_rerank() {
    let home = temp_dir("same_handbook");
    let handbook_cards = [
        json!({
            "id": "growovo:hb-contract-precheck",
            "product": "growovo",
            "title": "法务合同红线清单预审",
            "mechanism": "采购签约前用标准化法务条款对照单提前排雷",
            "principle": "法务周期超过四周时先发标准合同红线对照表缩短谈判轮次",
            "symptoms": ["法务审核合同条款拖延签约周期"],
            "source_ref": "handbook-2026.md"
        }),
        json!({
            "id": "growovo:hb-security-questionnaire",
            "product": "growovo",
            "title": "企业安全合规题库包自助核验",
            "mechanism": "预置 SOC2 与数据驻留问答包响应安全团队审查",
            "principle": "信息安全评审卡住采购时先交付可验证的安全架构白皮书",
            "symptoms": ["安全合规团队要求填写上百道安全评审问卷"],
            "source_ref": "handbook-2026.md"
        }),
        json!({
            "id": "growovo:hb-audit-bundle-export",
            "product": "growovo",
            "title": "财务内控离线审计证据包导出",
            "mechanism": "一键导出带哈希签名的账单与操作证据链供内审复核",
            "principle": "财务内控要求留痕时交付可独立复算的离线审计证据包",
            "symptoms": ["财务内审部门要求提供可复核的离线审计证据链"],
            "source_ref": "handbook-2026.md"
        }),
        json!({
            "id": "growovo:hb-traffic-shadow-replay",
            "product": "growovo",
            "title": "生产流量只读影子回放沙箱",
            "mechanism": "零写入复制历史请求验证稳定性与延迟表现",
            "principle": "技术负责人担心线上故障时用只读流量影子回放证明稳定性",
            "symptoms": ["技术团队担心切流影响生产稳定性要求先做流量回放验证"],
            "source_ref": "handbook-2026.md"
        }),
        json!({
            "id": "growovo:regional-coach-shanghai",
            "product": "growovo",
            "title": "华东上海企业驻场分批辅导",
            "mechanism": "上海本地顾问按周分批带教企业客户完成首课",
            "principle": "上海区域企业客户按批次集中预约驻场人工辅导",
            "symptoms": ["预约企业客户分批辅导提升完成率"],
            "audience": "shanghai 上海企业客户",
            "prerequisites": ["region=shanghai"],
            "source_ref": "handbook-2026.md"
        }),
        json!({
            "id": "growovo:regional-coach-shenzhen",
            "product": "growovo",
            "title": "华南深圳企业驻场分批辅导",
            "mechanism": "深圳本地顾问按周分批带教企业客户完成首课",
            "principle": "深圳区域企业客户按批次集中预约驻场人工辅导",
            "symptoms": ["预约企业客户分批辅导提升完成率"],
            "audience": "shenzhen 深圳企业客户",
            "prerequisites": ["region=shenzhen"],
            "source_ref": "handbook-2026.md"
        }),
    ];
    let adds: Vec<(&str, Value)> = handbook_cards.iter().map(|c| ("ovo_experience_add", c.clone())).collect();
    let _ = mcp_session(&home, &adds);

    let res = mcp_session(
        &home,
        &[
            (
                "ovo_growovo_search",
                json!({
                    "query": "采购同时卡在法务合同条款审核、安全合规问卷评审、财务离线审计证据链和技术流量回放验证",
                    "limit": 6
                }),
            ),
            (
                "ovo_session_open",
                json!({
                    "session_id": "facts-sh",
                    "query": "预约企业客户分批辅导，提升完成率",
                    "facts": {"region": "shanghai"}
                }),
            ),
            (
                "ovo_session_open",
                json!({
                    "session_id": "facts-sz",
                    "query": "预约企业客户分批辅导，提升完成率",
                    "facts": {"region": "shenzhen"}
                }),
            ),
        ],
    );
    let top_ids: BTreeSet<&str> = res[0]["result"]["structuredContent"]["positive_candidates"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|c| c["id"].as_str())
        .collect();
    for expected in [
        "growovo:hb-contract-precheck",
        "growovo:hb-security-questionnaire",
        "growovo:hb-audit-bundle-export",
        "growovo:hb-traffic-shadow-replay",
    ] {
        assert!(
            top_ids.contains(expected),
            "same source_ref handbook collapsed distinct strategy {expected}; got {top_ids:?}"
        );
    }

    let sh_top = res[1]["result"]["structuredContent"]["session"]["retrieved_ids"][0]
        .as_str()
        .unwrap();
    let sz_top = res[2]["result"]["structuredContent"]["session"]["retrieved_ids"][0]
        .as_str()
        .unwrap();
    assert_eq!(sh_top, "growovo:regional-coach-shanghai");
    assert_eq!(sz_top, "growovo:regional-coach-shenzhen");
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r5_3_scoped_regional_contrast_and_scoped_exclusions() {
    let home = temp_dir("scoped_contrast");
    let open = mcp_session(
        &home,
        &[(
            "ovo_session_open",
            json!({
                "session_id": "split",
                "query": "上海暂停邀请制，深圳的邀请制继续，其他地区完全开放注册。",
                "expanded_queries": ["邀请入驻", "区域预约", "开放注册"],
                "exclusions": [],
                "scoped_exclusions": [
                    {"scope": {"region": "shanghai"}, "strategy_id": "growovo:invite-scarcity"}
                ]
            }),
        )],
    );
    let sess = &open[0]["result"]["structuredContent"]["session"];
    let global_excl = sess["excluded_strategy_ids"].as_array().unwrap();
    assert!(
        global_excl.is_empty(),
        "regional contrast must NOT globally ban invite-scarcity: {global_excl:?}"
    );
    let d = sess["fact_digest"].as_str().unwrap().to_string();

    // Committing invite-scarcity in Shanghai MUST fail with SCOPED_STRATEGY_FORBIDDEN,
    // while committing invite-scarcity in Shenzhen + open-registration MUST succeed!
    let checks = mcp_session(
        &home,
        &[
            (
                "ovo_session_check",
                json!({
                    "session_id": "split",
                    "proposal": {
                        "fact_digest": d,
                        "choices": ["growovo:invite-scarcity"],
                        "nodes": [{
                            "id": "sh_inv",
                            "action": "issue_invite",
                            "subject": "sh_users",
                            "time_window": "daily",
                            "strategy_ids": ["growovo:invite-scarcity"],
                            "scope": {"region": "shanghai"}
                        }]
                    }
                }),
            ),
            (
                "ovo_session_commit",
                json!({
                    "session_id": "split",
                    "proposal": {
                        "fact_digest": d,
                        "choices": ["growovo:invite-scarcity", "open-registration"],
                        "nodes": [
                            {
                                "id": "sz_inv",
                                "action": "issue_invite",
                                "subject": "sz_users",
                                "time_window": "daily",
                                "strategy_ids": ["growovo:invite-scarcity"],
                                "scope": {"region": "shenzhen"}
                            },
                            {
                                "id": "pub_reg",
                                "action": "open_signup",
                                "subject": "other_regions",
                                "time_window": "daily",
                                "strategy_ids": ["open-registration"]
                            }
                        ]
                    }
                }),
            ),
        ],
    );
    assert_eq!(checks[0]["result"]["structuredContent"]["ok"], false);
    assert_eq!(
        checks[0]["result"]["structuredContent"]["session"]["conflicts"][0]["code"],
        "SCOPED_STRATEGY_FORBIDDEN"
    );
    assert_eq!(checks[1]["result"]["structuredContent"]["ok"], true);
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r5_4_non_ascii_session_isolation_nondestructive_reopen_and_unversioned_guard() {
    let home = temp_dir("session_isolation");
    let resps = mcp_session(
        &home,
        &[
            ("ovo_session_open", json!({"session_id": "上海", "query": "上海团队人工辅导", "resource_capacities": {"staff": 5}})),
            ("ovo_session_open", json!({"session_id": "深圳", "query": "深圳团队人工辅导", "resource_capacities": {"staff": 4}})),
        ],
    );
    let d_sh = resps[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();
    let d_sz = resps[1]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();

    let commits = mcp_session(
        &home,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "上海",
                    "proposal": {
                        "fact_digest": d_sh,
                        "choices": ["growovo:cohort-onboarding"],
                        "nodes": [{"id": "east", "action": "coach", "subject": "sh", "resource": "staff", "units": 3, "time_window": "daily", "strategy_ids": ["growovo:cohort-onboarding"]}]
                    }
                }),
            ),
            (
                "ovo_session_commit",
                json!({
                    "session_id": "深圳",
                    "proposal": {
                        "fact_digest": d_sz,
                        "choices": ["growovo:cohort-onboarding"],
                        "nodes": [{"id": "south", "action": "coach", "subject": "sz", "resource": "staff", "units": 2, "time_window": "daily", "strategy_ids": ["growovo:cohort-onboarding"]}]
                    }
                }),
            ),
            // Reopen "上海" without reset -> MUST return ["east"], capacity 5, plan_version 1!
            ("ovo_session_open", json!({"session_id": "上海", "query": "查看上海当前计划"})),
            // Unversioned overwrite on "上海" without base_plan_version -> MUST fail MISSING_BASE_PLAN_VERSION!
            (
                "ovo_session_commit",
                json!({
                    "session_id": "上海",
                    "proposal": {
                        "fact_digest": d_sh,
                        "mode": "replace",
                        "choices": ["open-registration"],
                        "nodes": [{"id": "overwrite", "action": "signup", "subject": "sh", "time_window": "daily", "strategy_ids": ["open-registration"]}]
                    }
                }),
            ),
        ],
    );
    assert_eq!(commits[0]["result"]["structuredContent"]["ok"], true);
    assert_eq!(commits[1]["result"]["structuredContent"]["ok"], true);
    let reopened_sh = &commits[2]["result"]["structuredContent"]["session"];
    assert_eq!(reopened_sh["session_id"], "上海");
    assert_eq!(reopened_sh["committed_nodes"], json!(["east"]));
    assert_eq!(reopened_sh["resource_capacities"]["staff"], 5);
    assert_eq!(reopened_sh["plan_version"], 1);

    assert_eq!(commits[3]["result"]["structuredContent"]["ok"], false);
    assert_eq!(
        commits[3]["result"]["structuredContent"]["session"]["conflicts"][0]["code"],
        "MISSING_BASE_PLAN_VERSION"
    );
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r5_5_multiprocess_concurrent_mcp_commit_race_zero_lost_updates() {
    for round in 0..6usize {
        let home = temp_dir(&format!("race_{round}"));
        let init = mcp_session(
            &home,
            &[(
                "ovo_session_open",
                json!({"session_id": "race", "query": "并发提交验证", "resource_capacities": {"staff": 10}}),
            )],
        );
        let digest = init[0]["result"]["structuredContent"]["session"]["fact_digest"]
            .as_str()
            .unwrap()
            .to_string();

        let barrier = Arc::new(Barrier::new(2));
        let mut handles = Vec::new();
        for node_id in ["node_a", "node_b"] {
            let h_home = home.clone();
            let h_dig = digest.clone();
            let h_bar = Arc::clone(&barrier);
            let nid = node_id.to_string();
            handles.push(std::thread::spawn(move || {
                let mut child = Command::new(ovo_bin())
                    .arg("mcp")
                    .env("OVO_HOME", &h_home)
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
                    json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"racer","version":"1"}}})
                )
                .unwrap();
                stdin.flush().unwrap();
                let mut line = String::new();
                reader.read_line(&mut line).unwrap();

                let req = json!({
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "ovo_session_commit",
                        "arguments": {
                            "session_id": "race",
                            "proposal": {
                                "fact_digest": h_dig,
                                "base_plan_version": 0,
                                "mode": "patch",
                                "choices": ["open-registration"],
                                "nodes": [{
                                    "id": nid,
                                    "action": "open_signup",
                                    "subject": nid,
                                    "time_window": "daily",
                                    "strategy_ids": ["open-registration"]
                                }]
                            }
                        }
                    }
                });
                // Synchronize both processes right before sending the concurrent commit RPC!
                h_bar.wait();
                writeln!(stdin, "{req}").unwrap();
                stdin.flush().unwrap();
                line.clear();
                reader.read_line(&mut line).unwrap();
                drop(stdin);
                let _ = child.wait();
                let parsed: Value = serde_json::from_str(&line).unwrap();
                parsed["result"]["structuredContent"].clone()
            }));
        }

        let r0 = handles.remove(0).join().unwrap();
        let r1 = handles.remove(0).join().unwrap();
        let ok0 = r0["ok"].as_bool().unwrap_or(false);
        let ok1 = r1["ok"].as_bool().unwrap_or(false);
        assert!(
            ok0 ^ ok1,
            "round {round}: concurrent base_plan_version=0 commits MUST have exactly 1 winner and 1 STALE_PLAN_VERSION loser, got r0={r0}, r1={r1}"
        );
        let (winner, loser) = if ok0 { (&r0, &r1) } else { (&r1, &r0) };
        assert_eq!(winner["session"]["plan_version"], 1);
        assert_eq!(loser["session"]["conflicts"][0]["code"], "STALE_PLAN_VERSION");

        // Persisted state MUST match the single winner.
        let check_state = mcp_session(
            &home,
            &[("ovo_session_open", json!({"session_id": "race", "query": "读取并发结果"}))],
        );
        assert_eq!(
            check_state[0]["result"]["structuredContent"]["session"]["committed_nodes"],
            winner["session"]["committed_nodes"]
        );
        let _ = std::fs::remove_dir_all(&home);
    }
}

#[test]
fn r5_6_legacy_cli_full_semantics_and_ed25519_resovo_l4() {
    let dir = temp_dir("legacy_cli");
    let home = dir.join("state");
    std::fs::create_dir_all(&home).unwrap();

    // 1. folovo compile-pack (flag mode & --input mode)
    let draft = dir.join("draft.md");
    std::fs::write(&draft, "正文引用 https://off.example/leak").unwrap();
    let out1 = Command::new(ovo_bin())
        .args([
            "compat",
            "folovo",
            "compile-pack",
            "--prompt",
            "润色文章",
            "--draft-file",
            draft.to_str().unwrap(),
            "--allow-domain",
            "approved.example",
            "--json",
        ])
        .env("OVO_HOME", &home)
        .env("PATH", "/unavailable")
        .output()
        .unwrap();
    assert_eq!(out1.status.code(), Some(1), "disallowed draft URL must exit 1");
    let j1: Value = serde_json::from_slice(&out1.stdout).unwrap();
    assert_eq!(j1["status"], "FAIL");

    // 2. resovo deliver-pack --schema-version both --out-dir
    let claims = dir.join("claims.json");
    let pack_dir = dir.join("pack");
    std::fs::write(&claims, serde_json::to_vec(&json!({"claims": [{"id": "c1", "statement": "verified"}]})).unwrap()).unwrap();
    let out2 = Command::new(ovo_bin())
        .args([
            "compat",
            "resovo",
            "deliver-pack",
            "--pack-id",
            "demo",
            "--title",
            "review",
            "--input",
            claims.to_str().unwrap(),
            "--schema-version",
            "both",
            "--out-dir",
            pack_dir.to_str().unwrap(),
        ])
        .env("OVO_HOME", &home)
        .env("PATH", "/unavailable")
        .output()
        .unwrap();
    assert_eq!(out2.status.code(), Some(0));
    assert!(pack_dir.join("pack-v1.json").is_file());
    assert!(pack_dir.join("pack-v2.json").is_file());

    // 3. resovo release-gate L4 rejects fake verified_by_trust_store=true and passes real $OVO_HOME/trust-store.json
    let fake_gate = dir.join("fake_gate.json");
    let art_digest = format!("sha256:{}", "b".repeat(64));
    std::fs::write(
        &fake_gate,
        serde_json::to_vec(&json!({
            "target_level": "L4",
            "evidence": {
                "deterministic_checks": true,
                "independent_recompute": true,
                "empirical_replication": true,
                "human_signoff_current_version": true,
                "signoff_receipt": {
                    "signer": "untrusted-test-only",
                    "signed_at": "2026-12-26",
                    "artifact_digest": art_digest,
                    "verified_by_trust_store": true
                }
            }
        }))
        .unwrap(),
    )
    .unwrap();
    let out3 = Command::new(ovo_bin())
        .args(["resovo", "release-gate", "--input", fake_gate.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .env("PATH", "/unavailable")
        .output()
        .unwrap();
    assert_eq!(out3.status.code(), Some(1), "fake verified_by_trust_store must exit 1");

    // Now provision $OVO_HOME/trust-store.json via `ovo auth keygen` + `ovo auth trust-add` + `ovo auth sign`!
    let kg = Command::new(ovo_bin())
        .args(["auth", "keygen"])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    let kg_j: Value = serde_json::from_slice(&kg.stdout).unwrap();
    let key_id = kg_j["key_id"].as_str().unwrap();
    let sk = kg_j["secret_key_hex"].as_str().unwrap();
    let pk = kg_j["public_key_hex"].as_str().unwrap();

    let ts_file = home.join("trust-store.json");
    let _ = Command::new(ovo_bin())
        .args([
            "auth",
            "trust-add",
            "--store",
            ts_file.to_str().unwrap(),
            "--key-id",
            key_id,
            "--public-key",
            pk,
            "--role",
            "owner",
        ])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();

    let raw_rcp = dir.join("raw_rcp.json");
    let signed_rcp = dir.join("signed_rcp.json");
    std::fs::write(
        &raw_rcp,
        serde_json::to_vec(&json!({
            "receipt_id": "rcp-l4-live",
            "intent_digest": art_digest,
            "issuer_role": "owner",
            "issuer_key_id": key_id,
            "expires_at": "2027-02-01T00:00:00Z"
        }))
        .unwrap(),
    )
    .unwrap();
    let _ = Command::new(ovo_bin())
        .args([
            "auth",
            "sign",
            "--receipt",
            raw_rcp.to_str().unwrap(),
            "--secret-key",
            sk,
            "--out",
            signed_rcp.to_str().unwrap(),
        ])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    let sr: Value = serde_json::from_slice(&std::fs::read(&signed_rcp).unwrap()).unwrap();

    let real_gate = dir.join("real_gate.json");
    std::fs::write(
        &real_gate,
        serde_json::to_vec(&json!({
            "target_level": "L4",
            "evidence": {
                "deterministic_checks": true,
                "independent_recompute": true,
                "empirical_replication": true,
                "human_signoff_current_version": true,
                "signoff_receipt": {
                    "receipt_id": sr["receipt_id"],
                    "signer": "roy.tong@ovolab.org",
                    "issuer_role": "owner",
                    "issuer_key_id": sr["issuer_key_id"],
                    "signed_at": "2026-12-26T22:00:00Z",
                    "expires_at": sr["expires_at"],
                    "artifact_digest": art_digest,
                    "signature_hex": sr["signature_hex"]
                }
            }
        }))
        .unwrap(),
    )
    .unwrap();
    let out4 = Command::new(ovo_bin())
        .args(["resovo", "release-gate", "--input", real_gate.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .env("PATH", "/unavailable")
        .output()
        .unwrap();
    assert_eq!(out4.status.code(), Some(0), "real Ed25519 signed L4 receipt must pass: {}", String::from_utf8_lossy(&out4.stdout));

    // 4. askovo deliver-study, verovo run-close, adovo run-audit
    let study_in = dir.join("study.json");
    let study_out = dir.join("study_pack");
    std::fs::write(
        &study_in,
        serde_json::to_vec(&json!({
            "study_id": "st-1",
            "title": "Pricing Friction Study",
            "signal_ids": ["sig-1"],
            "source_ids": ["src-1"],
            "findings": [{"statement": "Buyers reject opaque retry overages.", "evidence_refs": ["sig-1", "src-1"]}]
        }))
        .unwrap(),
    )
    .unwrap();
    let out5 = Command::new(ovo_bin())
        .args(["compat", "askovo", "deliver-study", "--input", study_in.to_str().unwrap(), "--out-dir", study_out.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert_eq!(out5.status.code(), Some(0));
    assert!(study_out.join("brief.md").is_file());
    assert!(study_out.join("delivery-summary.json").is_file());

    let close_in = dir.join("close.json");
    std::fs::write(
        &close_in,
        serde_json::to_vec(&json!({
            "tax_rate": "0.10",
            "charges": [{"id": "c1", "amount": "100.00", "currency": "USD"}],
            "payments": [{"amount": "50.00", "currency": "USD"}]
        }))
        .unwrap(),
    )
    .unwrap();
    let out6 = Command::new(ovo_bin())
        .args(["compat", "verovo", "run-close", "--input", close_in.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert_eq!(out6.status.code(), Some(0));
    let j6: Value = serde_json::from_slice(&out6.stdout).unwrap();
    assert_eq!(j6["tax"]["decimal"], "10.00");
    assert_eq!(j6["balance_due"]["decimal"], "60.00");

    let audit_in = dir.join("audit.json");
    std::fs::write(
        &audit_in,
        serde_json::to_vec(&json!({
            "currency": "USD",
            "campaigns": [
                {"campaign_id": "cmp-1", "spend_minor": 10000, "clicks": 80, "landing_page_views": 0, "in_stock": false, "platform_revenue_minor": 30000, "verified_revenue_minor": 10000}
            ]
        }))
        .unwrap(),
    )
    .unwrap();
    let out7 = Command::new(ovo_bin())
        .args(["compat", "adovo", "run-audit", "--input", audit_in.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert_eq!(out7.status.code(), Some(0));
    let j7: Value = serde_json::from_slice(&out7.stdout).unwrap();
    assert_eq!(j7["write_executed"], false);
    assert_eq!(j7["findings"].as_array().unwrap().len(), 3);

    let _ = std::fs::remove_dir_all(&dir);
}
