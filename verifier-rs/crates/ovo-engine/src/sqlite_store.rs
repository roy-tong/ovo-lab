//! Real SQLite 3 WAL transactional persistence backed by system `libsqlite3`.
//! Zero external crate dependencies; strictly parameterized SQL queries.
#[cfg(all(feature = "sqlite", unix))]
mod imp {
    use serde_json::{json, Value};
    use std::ffi::{c_char, c_int, c_void, CStr, CString};
    use std::path::Path;
    use std::ptr;

    #[repr(C)]
    struct Sqlite3 {
        _private: [u8; 0],
    }

    #[repr(C)]
    struct Sqlite3Stmt {
        _private: [u8; 0],
    }

    const SQLITE_OK: c_int = 0;
    const SQLITE_ROW: c_int = 100;
    const SQLITE_DONE: c_int = 101;
    const SQLITE_OPEN_READWRITE: c_int = 0x0000_0002;
    const SQLITE_OPEN_CREATE: c_int = 0x0000_0004;
    const SQLITE_OPEN_FULLMUTEX: c_int = 0x0001_0000;
    const SQLITE_TRANSIENT: isize = -1;

    #[link(name = "sqlite3")]
    extern "C" {
        fn sqlite3_libversion() -> *const c_char;
        fn sqlite3_open_v2(
            filename: *const c_char,
            pp_db: *mut *mut Sqlite3,
            flags: c_int,
            z_vfs: *const c_char,
        ) -> c_int;
        fn sqlite3_close(db: *mut Sqlite3) -> c_int;
        fn sqlite3_errmsg(db: *mut Sqlite3) -> *const c_char;
        fn sqlite3_free(ptr: *mut c_void);
        fn sqlite3_busy_timeout(db: *mut Sqlite3, ms: c_int) -> c_int;
        fn sqlite3_exec(
            db: *mut Sqlite3,
            sql: *const c_char,
            callback: Option<extern "C" fn(*mut c_void, c_int, *mut *mut c_char, *mut *mut c_char) -> c_int>,
            arg: *mut c_void,
            errmsg: *mut *mut c_char,
        ) -> c_int;
        fn sqlite3_prepare_v2(
            db: *mut Sqlite3,
            z_sql: *const c_char,
            n_byte: c_int,
            pp_stmt: *mut *mut Sqlite3Stmt,
            pz_tail: *mut *const c_char,
        ) -> c_int;
        fn sqlite3_bind_text(
            stmt: *mut Sqlite3Stmt,
            index: c_int,
            val: *const c_char,
            n: c_int,
            destructor: isize,
        ) -> c_int;
        fn sqlite3_bind_int64(stmt: *mut Sqlite3Stmt, index: c_int, val: i64) -> c_int;
        fn sqlite3_step(stmt: *mut Sqlite3Stmt) -> c_int;
        fn sqlite3_column_text(stmt: *mut Sqlite3Stmt, col: c_int) -> *const u8;
        fn sqlite3_column_bytes(stmt: *mut Sqlite3Stmt, col: c_int) -> c_int;
        fn sqlite3_column_int64(stmt: *mut Sqlite3Stmt, col: c_int) -> i64;
        fn sqlite3_finalize(stmt: *mut Sqlite3Stmt) -> c_int;
        fn sqlite3_changes(db: *mut Sqlite3) -> c_int;
    }

    #[link(name = "c")]
    extern "C" {
        fn kill(pid: i32, sig: c_int) -> c_int;
    }

    fn pid_is_alive(pid: u64) -> bool {
        if pid == 0 || pid > i32::MAX as u64 {
            return false;
        }
        // `kill(pid, 0)` returns 0 if the process exists and we can signal it,
        // or -1 with EPERM (1) if it exists under another uid; ESRCH (3) means dead.
        let rc = unsafe { kill(pid as i32, 0) };
        if rc == 0 {
            return true;
        }
        let err = std::io::Error::last_os_error().raw_os_error().unwrap_or(0);
        err == 1 // EPERM -> alive
    }

    #[derive(Debug, Clone)]
    pub enum IdempotencyClaim {
        Acquired,
        AlreadyCommitted(Value),
        InFlightByPeer(Value),
        BlockedReconcile(Value),
    }

    pub struct SqliteStore {
        db: *mut Sqlite3,
        path: String,
    }

    unsafe impl Send for SqliteStore {}

    impl Drop for SqliteStore {
        fn drop(&mut self) {
            if !self.db.is_null() {
                unsafe {
                    sqlite3_close(self.db);
                }
                self.db = ptr::null_mut();
            }
        }
    }

    struct StmtGuard(*mut Sqlite3Stmt);
    impl Drop for StmtGuard {
        fn drop(&mut self) {
            if !self.0.is_null() {
                unsafe {
                    sqlite3_finalize(self.0);
                }
            }
        }
    }

    pub fn sqlite_version() -> String {
        unsafe { CStr::from_ptr(sqlite3_libversion()).to_string_lossy().into_owned() }
    }

    const SCHEMA_SQL: &str = r#"
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = FULL;
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS schema_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        INSERT OR IGNORE INTO schema_meta(key, value) VALUES ('schema_version', '1');

        CREATE TABLE IF NOT EXISTS tasks (
            task_id TEXT PRIMARY KEY,
            product TEXT NOT NULL,
            status TEXT NOT NULL,
            facts_version INTEGER NOT NULL DEFAULT 1,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            decision_type TEXT NOT NULL,
            card_id TEXT,
            outcome TEXT NOT NULL,
            detail_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS revocations (
            target_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            reason TEXT NOT NULL,
            revoked_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS idempotency_keys (
            action_key TEXT PRIMARY KEY,
            nonce TEXT NOT NULL,
            status TEXT NOT NULL,
            receipt_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS experience_overlay (
            card_id TEXT PRIMARY KEY,
            product TEXT NOT NULL,
            retracted INTEGER NOT NULL DEFAULT 0,
            card_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS quota_reservations (
            reservation_id TEXT PRIMARY KEY,
            account TEXT NOT NULL,
            action TEXT NOT NULL,
            amount INTEGER NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            plan_version INTEGER NOT NULL DEFAULT 0,
            fact_version INTEGER NOT NULL DEFAULT 1,
            state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS strategy_outcomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            verdict TEXT NOT NULL,
            observed_metric TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
    "#;

    impl SqliteStore {
        pub fn open(path: &Path) -> Result<Self, String> {
            if let Some(parent) = path.parent() {
                if !parent.as_os_str().is_empty() {
                    std::fs::create_dir_all(parent)
                        .map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
                }
            }
            let c_path = CString::new(path.to_string_lossy().as_bytes())
                .map_err(|_| "sqlite path contains NUL byte".to_string())?;
            let mut db: *mut Sqlite3 = ptr::null_mut();
            let rc = unsafe {
                sqlite3_open_v2(
                    c_path.as_ptr(),
                    &mut db,
                    SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX,
                    ptr::null(),
                )
            };
            if rc != SQLITE_OK || db.is_null() {
                let msg = if db.is_null() {
                    format!("sqlite3_open_v2 failed (rc={rc})")
                } else {
                    let m = unsafe { CStr::from_ptr(sqlite3_errmsg(db)).to_string_lossy().into_owned() };
                    unsafe { sqlite3_close(db) };
                    m
                };
                return Err(msg);
            }
            unsafe {
                sqlite3_busy_timeout(db, 10000);
            }
            let store = Self {
                db,
                path: path.display().to_string(),
            };
            store.exec(SCHEMA_SQL)?;
            Ok(store)
        }

        pub fn open_memory() -> Result<Self, String> {
            Self::open(Path::new(":memory:"))
        }

        fn last_err(&self) -> String {
            unsafe { CStr::from_ptr(sqlite3_errmsg(self.db)).to_string_lossy().into_owned() }
        }

        pub fn exec(&self, sql: &str) -> Result<(), String> {
            let c_sql = CString::new(sql).map_err(|_| "SQL contains NUL byte".to_string())?;
            let mut errmsg: *mut c_char = ptr::null_mut();
            let rc = unsafe { sqlite3_exec(self.db, c_sql.as_ptr(), None, ptr::null_mut(), &mut errmsg) };
            if rc != SQLITE_OK {
                let msg = if !errmsg.is_null() {
                    let s = unsafe { CStr::from_ptr(errmsg).to_string_lossy().into_owned() };
                    unsafe { sqlite3_free(errmsg as *mut c_void) };
                    s
                } else {
                    self.last_err()
                };
                return Err(format!("sqlite exec error ({rc}): {msg}"));
            }
            Ok(())
        }

        fn prepare(&self, sql: &str) -> Result<StmtGuard, String> {
            let c_sql = CString::new(sql).map_err(|_| "SQL contains NUL byte".to_string())?;
            let mut stmt: *mut Sqlite3Stmt = ptr::null_mut();
            let rc = unsafe { sqlite3_prepare_v2(self.db, c_sql.as_ptr(), -1, &mut stmt, ptr::null_mut()) };
            if rc != SQLITE_OK || stmt.is_null() {
                return Err(format!("sqlite prepare error ({rc}): {}", self.last_err()));
            }
            Ok(StmtGuard(stmt))
        }

        fn bind_text(stmt: &StmtGuard, idx: c_int, val: &str) -> Result<(), String> {
            let rc = unsafe {
                sqlite3_bind_text(
                    stmt.0,
                    idx,
                    val.as_ptr() as *const c_char,
                    val.len() as c_int,
                    SQLITE_TRANSIENT,
                )
            };
            if rc != SQLITE_OK {
                return Err(format!("sqlite bind_text({idx}) failed: {rc}"));
            }
            Ok(())
        }

        fn col_text(stmt: &StmtGuard, col: c_int) -> String {
            unsafe {
                let ptr = sqlite3_column_text(stmt.0, col);
                if ptr.is_null() {
                    return String::new();
                }
                let len = sqlite3_column_bytes(stmt.0, col).max(0) as usize;
                let slice = std::slice::from_raw_parts(ptr, len);
                String::from_utf8_lossy(slice).into_owned()
            }
        }

        pub fn transaction<T, F>(&self, f: F) -> Result<T, String>
        where
            F: FnOnce(&Self) -> Result<T, String>,
        {
            let mut last_err = String::new();
            let mut began = false;
            for attempt in 0..40u64 {
                match self.exec("BEGIN IMMEDIATE;") {
                    Ok(()) => {
                        began = true;
                        break;
                    }
                    Err(e) if e.contains("(5)") || e.contains("locked") || e.contains("busy") => {
                        last_err = e;
                        std::thread::sleep(std::time::Duration::from_millis(5 + (attempt % 7) * 4));
                    }
                    Err(e) => return Err(e),
                }
            }
            if !began {
                return Err(format!("BEGIN IMMEDIATE busy timeout: {last_err}"));
            }
            match f(self) {
                Ok(v) => {
                    self.exec("COMMIT;")?;
                    Ok(v)
                }
                Err(e) => {
                    let _ = self.exec("ROLLBACK;");
                    Err(e)
                }
            }
        }

        pub fn upsert_task(
            &self,
            task_id: &str,
            product: &str,
            status: &str,
            facts_version: i64,
            payload: &Value,
            updated_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO tasks(task_id, product, status, facts_version, payload_json, updated_at)
                 VALUES(?1, ?2, ?3, ?4, ?5, ?6)
                 ON CONFLICT(task_id) DO UPDATE SET
                   product=excluded.product,
                   status=excluded.status,
                   facts_version=excluded.facts_version,
                   payload_json=excluded.payload_json,
                   updated_at=excluded.updated_at;",
            )?;
            let body = serde_json::to_string(payload).map_err(|e| e.to_string())?;
            Self::bind_text(&stmt, 1, task_id)?;
            Self::bind_text(&stmt, 2, product)?;
            Self::bind_text(&stmt, 3, status)?;
            unsafe { sqlite3_bind_int64(stmt.0, 4, facts_version) };
            Self::bind_text(&stmt, 5, &body)?;
            Self::bind_text(&stmt, 6, updated_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("upsert_task failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        pub fn get_task(&self, task_id: &str) -> Result<Option<Value>, String> {
            let stmt = self.prepare(
                "SELECT task_id, product, status, facts_version, payload_json, updated_at
                 FROM tasks WHERE task_id = ?1;",
            )?;
            Self::bind_text(&stmt, 1, task_id)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc == SQLITE_ROW {
                let payload_str = Self::col_text(&stmt, 4);
                let payload: Value = serde_json::from_str(&payload_str).unwrap_or(Value::Null);
                return Ok(Some(json!({
                    "task_id": Self::col_text(&stmt, 0),
                    "product": Self::col_text(&stmt, 1),
                    "status": Self::col_text(&stmt, 2),
                    "facts_version": unsafe { sqlite3_column_int64(stmt.0, 3) },
                    "payload": payload,
                    "updated_at": Self::col_text(&stmt, 5),
                })));
            }
            if rc == SQLITE_DONE {
                return Ok(None);
            }
            Err(format!("get_task failed ({rc}): {}", self.last_err()))
        }

        pub fn list_tasks(&self, limit: i64) -> Result<Vec<Value>, String> {
            let stmt = self.prepare(
                "SELECT task_id, product, status, facts_version, payload_json, updated_at
                 FROM tasks ORDER BY updated_at DESC LIMIT ?1;",
            )?;
            unsafe { sqlite3_bind_int64(stmt.0, 1, limit.max(1)) };
            let mut out = Vec::new();
            loop {
                let rc = unsafe { sqlite3_step(stmt.0) };
                if rc == SQLITE_ROW {
                    let payload: Value =
                        serde_json::from_str(&Self::col_text(&stmt, 4)).unwrap_or(Value::Null);
                    out.push(json!({
                        "task_id": Self::col_text(&stmt, 0),
                        "product": Self::col_text(&stmt, 1),
                        "status": Self::col_text(&stmt, 2),
                        "facts_version": unsafe { sqlite3_column_int64(stmt.0, 3) },
                        "payload": payload,
                        "updated_at": Self::col_text(&stmt, 5),
                    }));
                } else if rc == SQLITE_DONE {
                    break;
                } else {
                    return Err(format!("list_tasks failed ({rc}): {}", self.last_err()));
                }
            }
            Ok(out)
        }

        pub fn insert_decision(
            &self,
            session_id: &str,
            decision_type: &str,
            card_id: Option<&str>,
            outcome: &str,
            detail: &Value,
            created_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO decisions(session_id, decision_type, card_id, outcome, detail_json, created_at)
                 VALUES(?1, ?2, ?3, ?4, ?5, ?6);",
            )?;
            let body = serde_json::to_string(detail).map_err(|e| e.to_string())?;
            Self::bind_text(&stmt, 1, session_id)?;
            Self::bind_text(&stmt, 2, decision_type)?;
            Self::bind_text(&stmt, 3, card_id.unwrap_or(""))?;
            Self::bind_text(&stmt, 4, outcome)?;
            Self::bind_text(&stmt, 5, &body)?;
            Self::bind_text(&stmt, 6, created_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("insert_decision failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        pub fn record_revocation(
            &self,
            target_id: &str,
            kind: &str,
            reason: &str,
            revoked_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO revocations(target_id, kind, reason, revoked_at)
                 VALUES(?1, ?2, ?3, ?4)
                 ON CONFLICT(target_id) DO UPDATE SET
                   kind=excluded.kind, reason=excluded.reason, revoked_at=excluded.revoked_at;",
            )?;
            Self::bind_text(&stmt, 1, target_id)?;
            Self::bind_text(&stmt, 2, kind)?;
            Self::bind_text(&stmt, 3, reason)?;
            Self::bind_text(&stmt, 4, revoked_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("record_revocation failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        pub fn is_revoked(&self, target_id: &str) -> Result<bool, String> {
            let stmt = self.prepare("SELECT 1 FROM revocations WHERE target_id = ?1 LIMIT 1;")?;
            Self::bind_text(&stmt, 1, target_id)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            Ok(rc == SQLITE_ROW)
        }

        pub fn record_idempotency(
            &self,
            action_key: &str,
            nonce: &str,
            status: &str,
            receipt: &Value,
            updated_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO idempotency_keys(action_key, nonce, status, receipt_json, updated_at)
                 VALUES(?1, ?2, ?3, ?4, ?5)
                 ON CONFLICT(action_key) DO UPDATE SET
                   nonce=excluded.nonce,
                   status=excluded.status,
                   receipt_json=excluded.receipt_json,
                   updated_at=excluded.updated_at;",
            )?;
            let body = serde_json::to_string(receipt).map_err(|e| e.to_string())?;
            Self::bind_text(&stmt, 1, action_key)?;
            Self::bind_text(&stmt, 2, nonce)?;
            Self::bind_text(&stmt, 3, status)?;
            Self::bind_text(&stmt, 4, &body)?;
            Self::bind_text(&stmt, 5, updated_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("record_idempotency failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        /// Atomically reserve an idempotency key under `BEGIN IMMEDIATE` + `INSERT OR IGNORE`.
        /// Returns `Ok(true)` to the single winning writer and `Ok(false)` to all concurrent duplicates.
        pub fn try_reserve_idempotency(
            &self,
            action_key: &str,
            nonce: &str,
            receipt: &Value,
            updated_at: &str,
        ) -> Result<bool, String> {
            self.transaction(|tx| {
                let stmt = tx.prepare(
                    "INSERT OR IGNORE INTO idempotency_keys(action_key, nonce, status, receipt_json, updated_at)
                     VALUES(?1, ?2, 'reserved', ?3, ?4);",
                )?;
                let body = serde_json::to_string(receipt).map_err(|e| e.to_string())?;
                Self::bind_text(&stmt, 1, action_key)?;
                Self::bind_text(&stmt, 2, nonce)?;
                Self::bind_text(&stmt, 3, &body)?;
                Self::bind_text(&stmt, 4, updated_at)?;
                let rc = unsafe { sqlite3_step(stmt.0) };
                if rc != SQLITE_DONE {
                    return Err(format!("try_reserve_idempotency failed ({rc}): {}", tx.last_err()));
                }
                let changed = unsafe { sqlite3_changes(tx.db) };
                Ok(changed > 0)
            })
        }

        pub fn get_idempotency_status(&self, action_key: &str) -> Result<Option<String>, String> {
            let stmt = self.prepare("SELECT status FROM idempotency_keys WHERE action_key = ?1;")?;
            Self::bind_text(&stmt, 1, action_key)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc == SQLITE_ROW {
                return Ok(Some(Self::col_text(&stmt, 0)));
            }
            if rc == SQLITE_DONE {
                return Ok(None);
            }
            Err(format!("get_idempotency_status failed ({rc}): {}", self.last_err()))
        }

        pub fn get_idempotency_record(&self, action_key: &str) -> Result<Option<(String, Value, String)>, String> {
            let stmt = self.prepare(
                "SELECT status, receipt_json, updated_at FROM idempotency_keys WHERE action_key = ?1;",
            )?;
            Self::bind_text(&stmt, 1, action_key)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc == SQLITE_ROW {
                let status = Self::col_text(&stmt, 0);
                let receipt_raw = Self::col_text(&stmt, 1);
                let updated_at = Self::col_text(&stmt, 2);
                let receipt = serde_json::from_str(&receipt_raw).unwrap_or(Value::Null);
                return Ok(Some((status, receipt, updated_at)));
            }
            if rc == SQLITE_DONE {
                return Ok(None);
            }
            Err(format!("get_idempotency_record failed ({rc}): {}", self.last_err()))
        }

        /// Atomically claim an execution slot BEFORE running any domain kernel.
        /// Guarantees that across concurrent processes/threads, AT MOST ONE writer executes
        /// `action_key`; peers observe `InFlightByPeer` or `AlreadyCommitted`, and crashed
        /// external writes transition deterministically to `UnknownNeedsReconcile`.
        pub fn claim_idempotency_execution(
            &self,
            action_key: &str,
            nonce: &str,
            owner_info: &Value,
            is_external_write: bool,
            now: &str,
        ) -> Result<IdempotencyClaim, String> {
            self.transaction(|tx| {
                if let Some((status, receipt, _updated_at)) = tx.get_idempotency_record(action_key)? {
                    match status.as_str() {
                        "Committed" => return Ok(IdempotencyClaim::AlreadyCommitted(receipt)),
                        "UnknownNeedsReconcile" => {
                            return Ok(IdempotencyClaim::BlockedReconcile(receipt));
                        }
                        "InFlight" | "reserved" => {
                            let owner_pid = receipt
                                .get("owner_pid")
                                .and_then(Value::as_u64)
                                .unwrap_or(0);
                            let peer_alive = owner_pid > 0 && pid_is_alive(owner_pid);
                            if peer_alive {
                                return Ok(IdempotencyClaim::InFlightByPeer(receipt));
                            }
                            // Owner process crashed mid-flight:
                            if is_external_write {
                                let mut rec = receipt.clone();
                                if let Some(m) = rec.as_object_mut() {
                                    m.insert("crash_recovered_to_reconcile".into(), json!(true));
                                    m.insert("detected_at".into(), json!(now));
                                }
                                tx.record_idempotency(
                                    action_key,
                                    nonce,
                                    "UnknownNeedsReconcile",
                                    &rec,
                                    now,
                                )?;
                                return Ok(IdempotencyClaim::BlockedReconcile(rec));
                            }
                            // Pure local step from a dead PID: reclaim atomically!
                            tx.record_idempotency(action_key, nonce, "InFlight", owner_info, now)?;
                            return Ok(IdempotencyClaim::Acquired);
                        }
                        "Failed" => {
                            if is_external_write {
                                return Ok(IdempotencyClaim::BlockedReconcile(receipt));
                            }
                            tx.record_idempotency(action_key, nonce, "InFlight", owner_info, now)?;
                            return Ok(IdempotencyClaim::Acquired);
                        }
                        _ => {}
                    }
                }
                tx.record_idempotency(action_key, nonce, "InFlight", owner_info, now)?;
                Ok(IdempotencyClaim::Acquired)
            })
        }

        /// Release or quarantine an `InFlight` idempotency claim after a failed execution.
        pub fn release_idempotency_failure(
            &self,
            action_key: &str,
            nonce: &str,
            is_external_write: bool,
            err_msg: &str,
            now: &str,
        ) -> Result<(), String> {
            let status = if is_external_write {
                "UnknownNeedsReconcile"
            } else {
                "Failed"
            };
            let payload = json!({
                "error": err_msg,
                "failed_at": now,
                "external_write": is_external_write,
            });
            self.transaction(|tx| tx.record_idempotency(action_key, nonce, status, &payload, now))
        }

        /// Atomically reclaim a `"Committed"` local (non-external-write) idempotency row whose
        /// on-disk deliverables were modified or deleted externally. Returns `Ok(true)` to the
        /// single winning reclaimer (`status -> 'InFlight'`) and `Ok(false)` to concurrent peers.
        pub fn reclaim_stale_local_idempotency(
            &self,
            action_key: &str,
            nonce: &str,
            owner_info: &Value,
            now: &str,
        ) -> Result<bool, String> {
            self.transaction(|tx| {
                let stmt = tx.prepare(
                    "UPDATE idempotency_keys
                     SET nonce=?2, status='InFlight', receipt_json=?3, updated_at=?4
                     WHERE action_key=?1 AND status='Committed';",
                )?;
                let body = serde_json::to_string(owner_info).map_err(|e| e.to_string())?;
                Self::bind_text(&stmt, 1, action_key)?;
                Self::bind_text(&stmt, 2, nonce)?;
                Self::bind_text(&stmt, 3, &body)?;
                Self::bind_text(&stmt, 4, now)?;
                let rc = unsafe { sqlite3_step(stmt.0) };
                if rc != SQLITE_DONE {
                    return Err(format!(
                        "reclaim_stale_local_idempotency failed ({rc}): {}",
                        tx.last_err()
                    ));
                }
                let changed = unsafe { sqlite3_changes(tx.db) };
                Ok(changed > 0)
            })
        }

        /// Record a closed-loop business/execution outcome against a strategy card (`accepted`,
        /// `rejected_inapplicable`, `failed_execution`, `metric_improved`, `rolled_back`).
        pub fn record_strategy_outcome(
            &self,
            session_id: &str,
            card_id: &str,
            verdict: &str,
            observed_metric: &str,
            notes: &str,
            created_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO strategy_outcomes(session_id, card_id, verdict, observed_metric, notes, created_at)
                 VALUES(?1, ?2, ?3, ?4, ?5, ?6);",
            )?;
            Self::bind_text(&stmt, 1, session_id)?;
            Self::bind_text(&stmt, 2, card_id)?;
            Self::bind_text(&stmt, 3, verdict)?;
            Self::bind_text(&stmt, 4, observed_metric)?;
            Self::bind_text(&stmt, 5, notes)?;
            Self::bind_text(&stmt, 6, created_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("record_strategy_outcome failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        /// Summarize persisted closed-loop execution & business outcomes per strategy card.
        pub fn get_strategy_outcome_stats(&self, card_id: Option<&str>) -> Result<Value, String> {
            let (sql, bind_cid) = if let Some(cid) = card_id.filter(|s| !s.trim().is_empty()) {
                (
                    "SELECT card_id, verdict, COUNT(*), MAX(created_at)
                     FROM strategy_outcomes WHERE card_id = ?1 GROUP BY card_id, verdict ORDER BY card_id;",
                    Some(cid),
                )
            } else {
                (
                    "SELECT card_id, verdict, COUNT(*), MAX(created_at)
                     FROM strategy_outcomes GROUP BY card_id, verdict ORDER BY card_id;",
                    None,
                )
            };
            let stmt = self.prepare(sql)?;
            if let Some(cid) = bind_cid {
                Self::bind_text(&stmt, 1, cid)?;
            }
            let mut by_card: std::collections::BTreeMap<String, serde_json::Map<String, Value>> =
                std::collections::BTreeMap::new();
            loop {
                let rc = unsafe { sqlite3_step(stmt.0) };
                if rc == SQLITE_ROW {
                    let cid = Self::col_text(&stmt, 0);
                    let verdict = Self::col_text(&stmt, 1);
                    let cnt = unsafe { sqlite3_column_int64(stmt.0, 2) };
                    let last_at = Self::col_text(&stmt, 3);
                    let entry = by_card.entry(cid).or_default();
                    entry.insert(verdict, json!(cnt));
                    entry.insert("last_recorded_at".into(), json!(last_at));
                } else if rc == SQLITE_DONE {
                    break;
                } else {
                    return Err(format!("get_strategy_outcome_stats failed ({rc}): {}", self.last_err()));
                }
            }
            let cards: Vec<Value> = by_card
                .into_iter()
                .map(|(cid, m)| json!({"card_id": cid, "outcomes": Value::Object(m)}))
                .collect();
            Ok(json!({"count": cards.len(), "stats": cards}))
        }

        pub fn upsert_experience_overlay(
            &self,
            card_id: &str,
            product: &str,
            retracted: bool,
            card_json: &Value,
            updated_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO experience_overlay(card_id, product, retracted, card_json, updated_at)
                 VALUES(?1, ?2, ?3, ?4, ?5)
                 ON CONFLICT(card_id) DO UPDATE SET
                   product=excluded.product,
                   retracted=excluded.retracted,
                   card_json=excluded.card_json,
                   updated_at=excluded.updated_at;",
            )?;
            let body = serde_json::to_string(card_json).map_err(|e| e.to_string())?;
            Self::bind_text(&stmt, 1, card_id)?;
            Self::bind_text(&stmt, 2, product)?;
            unsafe { sqlite3_bind_int64(stmt.0, 3, if retracted { 1 } else { 0 }) };
            Self::bind_text(&stmt, 4, &body)?;
            Self::bind_text(&stmt, 5, updated_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("upsert_experience_overlay failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        pub fn get_session_json(&self, session_id: &str) -> Result<Option<Value>, String> {
            let stmt = self.prepare("SELECT state_json FROM sessions WHERE session_id = ?1;")?;
            Self::bind_text(&stmt, 1, session_id)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc == SQLITE_ROW {
                let raw = Self::col_text(&stmt, 0);
                let val: Value = serde_json::from_str(&raw)
                    .map_err(|e| format!("corrupt session json for {session_id}: {e}"))?;
                return Ok(Some(val));
            }
            if rc == SQLITE_DONE {
                return Ok(None);
            }
            Err(format!("get_session_json failed ({rc}): {}", self.last_err()))
        }

        pub fn put_session_json(
            &self,
            session_id: &str,
            plan_version: u64,
            fact_version: u64,
            state: &Value,
            updated_at: &str,
        ) -> Result<(), String> {
            let stmt = self.prepare(
                "INSERT INTO sessions(session_id, plan_version, fact_version, state_json, updated_at)
                 VALUES(?1, ?2, ?3, ?4, ?5)
                 ON CONFLICT(session_id) DO UPDATE SET
                   plan_version=excluded.plan_version,
                   fact_version=excluded.fact_version,
                   state_json=excluded.state_json,
                   updated_at=excluded.updated_at;",
            )?;
            let body = serde_json::to_string(state).map_err(|e| e.to_string())?;
            Self::bind_text(&stmt, 1, session_id)?;
            unsafe {
                sqlite3_bind_int64(stmt.0, 2, plan_version as i64);
                sqlite3_bind_int64(stmt.0, 3, fact_version as i64);
            }
            Self::bind_text(&stmt, 4, &body)?;
            Self::bind_text(&stmt, 5, updated_at)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc != SQLITE_DONE {
                return Err(format!("put_session_json failed ({rc}): {}", self.last_err()));
            }
            Ok(())
        }

        fn count_table(&self, table: &str) -> Result<i64, String> {
            let sql = format!("SELECT COUNT(*) FROM {table};");
            let stmt = self.prepare(&sql)?;
            let rc = unsafe { sqlite3_step(stmt.0) };
            if rc == SQLITE_ROW {
                Ok(unsafe { sqlite3_column_int64(stmt.0, 0) })
            } else {
                Err(format!("count {table} failed ({rc}): {}", self.last_err()))
            }
        }

        pub fn stats(&self) -> Result<Value, String> {
            let mode_stmt = self.prepare("PRAGMA journal_mode;")?;
            let journal_mode = if unsafe { sqlite3_step(mode_stmt.0) } == SQLITE_ROW {
                Self::col_text(&mode_stmt, 0)
            } else {
                "unknown".into()
            };
            Ok(json!({
                "engine": "system-libsqlite3",
                "sqlite_version": sqlite_version(),
                "path": self.path,
                "journal_mode": journal_mode,
                "tables": {
                    "tasks": self.count_table("tasks")?,
                    "sessions": self.count_table("sessions")?,
                    "decisions": self.count_table("decisions")?,
                    "revocations": self.count_table("revocations")?,
                    "idempotency_keys": self.count_table("idempotency_keys")?,
                    "experience_overlay": self.count_table("experience_overlay")?,
                    "quota_reservations": self.count_table("quota_reservations")?,
                }
            }))
        }
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn sqlite_wal_transaction_commit_and_rollback() {
            let dir = std::env::temp_dir().join(format!("ovo_sqlite_test_{}", std::process::id()));
            let db_path = dir.join("state.db");
            let _ = std::fs::remove_dir_all(&dir);
            let db = SqliteStore::open(&db_path).unwrap();

            db.transaction(|tx| {
                tx.upsert_task("t1", "adovo", "open", 1, &json!({"k":"v1"}), "2026-12-26T00:00:00Z")?;
                tx.record_revocation("rcp-99", "receipt", "owner_revoked", "2026-12-26T00:01:00Z")?;
                tx.record_idempotency("act-1", "n-1", "Committed", &json!({"ok":true}), "2026-12-26T00:01:00Z")?;
                Ok(())
            })
            .unwrap();

            // Rolled-back transaction must leave zero trace.
            let rb: Result<(), String> = db.transaction(|tx| {
                tx.upsert_task("t-rb", "verovo", "open", 1, &json!({}), "2026-12-26T00:02:00Z")?;
                Err("simulated crash".into())
            });
            assert!(rb.is_err());
            assert!(db.get_task("t-rb").unwrap().is_none());
            assert!(db.get_task("t1").unwrap().is_some());
            assert!(db.is_revoked("rcp-99").unwrap());
            assert_eq!(db.get_idempotency_status("act-1").unwrap().as_deref(), Some("Committed"));

            let st = db.stats().unwrap();
            assert_eq!(st["journal_mode"], "wal");
            assert_eq!(st["tables"]["tasks"], 1);
            drop(db);
            let _ = std::fs::remove_dir_all(&dir);
        }
    }
}

#[cfg(all(feature = "sqlite", unix))]
pub use imp::{sqlite_version, IdempotencyClaim, SqliteStore};
