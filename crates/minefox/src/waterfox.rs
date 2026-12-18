//! Read-only Waterfox import into a new, separate Minefox profile.
//! SQLite's online backup includes committed WAL data while Waterfox runs.
use rusqlite::{
    backup::{Backup, StepResult},
    Connection, OpenFlags,
};
use serde_json::{json, Value};
use std::{
    fs,
    io::{Read, Write},
    path::{Component, Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const DATABASES: &[&str] = &[
    "logins.db",
    "lockstore.keys.sqlite",
    "places.sqlite",
    "favicons.sqlite",
    "cookies.sqlite",
    "permissions.sqlite",
    "formhistory.sqlite",
    "content-prefs.sqlite",
    "key4.db",
    "cert9.db",
];
const FILES: &[&str] = &[
    "logins.json",
    "logins-backup.json",
    "containers.json",
    "handlers.json",
    "search.json.mozlz4",
    "xulstore.json",
    "sessionstore.jsonlz4",
];

struct ImportStage(PathBuf);
impl Drop for ImportStage {
    fn drop(&mut self) {
        // Never follow a replaced link or remove a source/existing profile.
        if self
            .0
            .file_name()
            .is_some_and(|n| n.to_string_lossy().starts_with(".waterfox-import-"))
            && self.0.canonicalize().ok().as_ref() == Some(&self.0)
        {
            let _ = fs::remove_dir_all(&self.0);
        }
    }
}

pub fn identifier() -> String {
    static NEXT_ID: AtomicU64 = AtomicU64::new(0);
    format!(
        "{}-{}-{}",
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos(),
        std::process::id(),
        NEXT_ID.fetch_add(1, Ordering::Relaxed)
    )
}

fn regular_file(path: &Path) -> Result<(), String> {
    let metadata = fs::symlink_metadata(path).map_err(|e| e.to_string())?;
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if metadata.file_attributes() & 0x400 != 0 {
            return Err(format!(
                "Profile links cannot be imported: {}",
                path.display()
            ));
        }
    }
    if !metadata.is_file() || metadata.file_type().is_symlink() {
        return Err(format!("Not a regular profile file: {}", path.display()));
    }
    Ok(())
}

fn stable_read(path: &Path, limit: u64) -> Result<Vec<u8>, String> {
    regular_file(path)?;
    for _ in 0..4 {
        let before = fs::metadata(path).map_err(|e| e.to_string())?;
        if before.len() > limit {
            return Err(format!("Profile file is too large: {}", path.display()));
        }
        let mut bytes = Vec::new();
        fs::File::open(path)
            .map_err(|e| e.to_string())?
            .take(limit + 1)
            .read_to_end(&mut bytes)
            .map_err(|e| e.to_string())?;
        let after = fs::metadata(path).map_err(|e| e.to_string())?;
        if before.len() == after.len()
            && bytes.len() as u64 == after.len()
            && before.modified().ok() == after.modified().ok()
        {
            return Ok(bytes);
        }
        thread::sleep(Duration::from_millis(40));
    }
    Err(format!(
        "The file changed during import. Please try again: {}",
        path.display()
    ))
}

fn backup_database(source: &Path, destination: &Path) -> Result<(), String> {
    regular_file(source)?;
    let input =
        Connection::open_with_flags(source, OpenFlags::SQLITE_OPEN_READ_ONLY).map_err(|e| {
            format!(
                "{}: {e}",
                source.file_name().unwrap_or_default().to_string_lossy()
            )
        })?;
    input
        .busy_timeout(Duration::from_secs(3))
        .map_err(|e| e.to_string())?;
    let mut output = Connection::open(destination).map_err(|e| e.to_string())?;
    {
        let backup = Backup::new(&input, &mut output).map_err(|e| e.to_string())?;
        let deadline = Instant::now() + Duration::from_secs(60);
        loop {
            match backup.step(256).map_err(|e| e.to_string())? {
                StepResult::Done => break,
                StepResult::More | StepResult::Busy | StepResult::Locked => {
                    if Instant::now() > deadline {
                        return Err("The database is busy. Please try importing again.".into());
                    }
                    thread::sleep(Duration::from_millis(2));
                }
                _ => return Err("Unknown SQLite backup status".into()),
            }
        }
    }
    let integrity: String = output
        .query_row("PRAGMA quick_check", [], |r| r.get(0))
        .map_err(|e| e.to_string())?;
    if integrity != "ok" {
        return Err(format!(
            "Imported database failed its integrity check: {integrity}"
        ));
    }
    Ok(())
}

fn data_profile(path: &Path) -> bool {
    ["places.sqlite", "cookies.sqlite", "logins.json"]
        .iter()
        .any(|name| path.join(name).is_file())
}

pub fn profiles(base: &Path) -> Result<Vec<PathBuf>, String> {
    let ini = fs::read_to_string(base.join("profiles.ini")).map_err(|_| {
        "No Waterfox profile found. Use --source-profile to select a directory.".to_string()
    })?;
    let mut section = String::new();
    let mut rows: Vec<std::collections::BTreeMap<String, String>> = Vec::new();
    for line in ini.lines().map(str::trim) {
        if line.starts_with('[') && line.ends_with(']') {
            section = line[1..line.len() - 1].to_owned();
            if section.starts_with("Profile") {
                rows.push(Default::default());
            }
        } else if section.starts_with("Profile") {
            if let Some((key, value)) = line.split_once('=') {
                if let Some(row) = rows.last_mut() {
                    row.insert(key.trim().to_owned(), value.trim().to_owned());
                }
            }
        }
    }
    let mut profiles = Vec::new();
    for row in rows {
        if let Some(path) = row.get("Path") {
            let path = if row.get("IsRelative").is_none_or(|v| v == "1") {
                base.join(path)
            } else {
                PathBuf::from(path)
            };
            if data_profile(&path) {
                profiles.push(path.canonicalize().map_err(|e| e.to_string())?);
            }
        }
    }
    Ok(profiles)
}

pub fn discover(base: &Path) -> Result<PathBuf, String> {
    let profiles = profiles(base)?;
    // Ignore empty legacy profiles. Never guess between multiple used profiles.
    match profiles.as_slice() {
        [path] => path.canonicalize().map_err(|e| e.to_string()),
        [] => Err("No Waterfox profile with browsing data found.".into()),
        paths => Err(format!("Multiple Waterfox profiles found. Use --source-profile with one of these directories:\n{}", paths.iter().map(|p| p.display().to_string()).collect::<Vec<_>>().join("\n"))),
    }
}

fn is_local_media_state(key: &str) -> bool {
    // Installed versions, download timers and update endpoints refer to files
    // that are deliberately not imported. Keep user DRM/auto-update choices.
    if key.starts_with("media.gmp-manager.") {
        return key != "media.gmp-manager.updateEnabled";
    }
    if key.starts_with("media.gmp-") {
        let suffix = key.rsplit('.').next().unwrap_or("");
        return suffix.starts_with("last")
            || matches!(suffix, "version" | "abi" | "hashValue" | "forceSupported" | "forceInstall" | "force-chromium-update" | "force-chromium-beta");
    }
    false
}

fn filtered_preferences(bytes: &[u8]) -> Result<String, String> {
    let source = std::str::from_utf8(bytes).map_err(|e| e.to_string())?;
    let mut output = String::from(
        "// Imported Waterfox preferences; product and security overrides excluded.\n",
    );
    for line in source.lines() {
        let line = line.trim();
        if !line.starts_with("user_pref(\"") {
            continue;
        }
        let key = line[11..].split('"').next().unwrap_or("");
        if [
            "app.update.",
            "extensions.",
            "security.sandbox.",
            "marionette.",
            "remote.",
            "waterfox.",
            "general.useragent.",
            "browser.startup.homepage_override.",
            "browser.shell.",
        ]
        .iter()
        .any(|prefix| key.starts_with(prefix))
            || key == "xpinstall.signatures.required"
            || key == "devtools.debugger.remote-enabled"
            || is_local_media_state(key)
        {
            continue;
        }
        output.push_str(line);
        output.push('\n');
    }
    Ok(output)
}

pub fn import(source: &Path, destination: &Path) -> Result<Value, String> {
    import_from("Waterfox", source, destination)
}

pub fn import_from(browser: &str, source: &Path, destination: &Path) -> Result<Value, String> {
    if !["Firefox", "Waterfox"].contains(&browser) {
        return Err("Unsupported Gecko profile source".into());
    }
    let source = source.canonicalize().map_err(|e| e.to_string())?;
    if !data_profile(&source) {
        return Err("The source directory contains no Waterfox browsing data.".into());
    }
    if destination.exists() {
        return Err(
            "The destination already exists. Existing Minefox data will not be overwritten.".into(),
        );
    }
    let parent = destination.parent().ok_or("Invalid import destination")?;
    fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    let parent = parent.canonicalize().map_err(|e| e.to_string())?;
    if parent.starts_with(&source) {
        return Err("The import destination cannot be inside the Waterfox profile.".into());
    }
    let stage = parent.join(format!(".waterfox-import-{}", identifier()));
    fs::create_dir(&stage).map_err(|e| e.to_string())?;
    let _cleanup = ImportStage(stage.clone());
    let mut copied = Vec::new();
    // A login JSON must stay unchanged while its NSS encryption keys are copied.
    // These are encrypted files; no passwords are decrypted or logged here.
    let mut login_before = None;
    if source.join("logins.json").exists() {
        login_before = Some(stable_read(&source.join("logins.json"), 128 * 1024 * 1024)?);
    }
    for name in DATABASES {
        if source.join(name).is_file() {
            backup_database(&source.join(name), &stage.join(name))?;
            copied.push(name.to_string());
        }
    }
    for name in FILES {
        if source.join(name).is_file() {
            let content = stable_read(&source.join(name), 128 * 1024 * 1024)?;
            if *name == "logins.json" && login_before.as_deref() != Some(content.as_slice()) {
                return Err("Saved logins changed during import. Please try again.".into());
            }
            fs::write(stage.join(name), content).map_err(|e| e.to_string())?;
            copied.push(name.to_string());
        }
    }
    if login_before.is_some() && !stage.join("key4.db").is_file() {
        return Err("Saved-login encryption keys are missing. The incomplete profile will not be activated.".into());
    }
    if source.join("prefs.js").is_file() {
        let prefs =
            filtered_preferences(&stable_read(&source.join("prefs.js"), 32 * 1024 * 1024)?)?;
        fs::write(stage.join("prefs.js"), prefs).map_err(|e| e.to_string())?;
        copied.push("prefs.js".into());
    }
    // Intentionally exclude live site storage/extension databases: they cannot
    // be copied as a coherent snapshot across many files while a browser runs.
    // Cookies, saved logins, bookmarks/history and form data use the stores above.
    let report = json!({"application":"Minefox", "source_browser":browser, "source_profile":source,
        "destination_profile":destination, "method":"SQLite online backup (read-only source)",
        "files":copied, "extensions_imported":false,
        "limits":["Only committed database data is included", "Some websites require a fresh sign-in", "Live site storage, passkeys and extensions are not copied"]});
    fs::write(
        stage.join("minefox-import.json"),
        serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())?;
    fs::rename(&stage, destination).map_err(|e| e.to_string())?;
    Ok(report)
}

pub fn selected_profile(base: &Path) -> Option<PathBuf> {
    let value: Value =
        serde_json::from_slice(&fs::read(base.join("profile-selection.json")).ok()?).ok()?;
    let relative = Path::new(value["profile"].as_str()?);
    if relative.is_absolute()
        || relative
            .components()
            .any(|c| !matches!(c, Component::Normal(_)))
        || !relative.starts_with("Profiles")
    {
        return None;
    }
    let path = base.join(relative);
    let resolved = path.canonicalize().ok()?;
    if !resolved.starts_with(base.canonicalize().ok()?)
        || !resolved.join("minefox-import.json").is_file()
    {
        return None;
    }
    Some(path)
}

pub fn select_profile(base: &Path, relative: &Path) -> Result<(), String> {
    let file = base.join("profile-selection.json");
    let temporary = base.join(format!(".profile-selection-{}.json", identifier()));
    let mut stream = fs::File::create(&temporary).map_err(|e| e.to_string())?;
    stream
        .write_all(
            serde_json::to_string_pretty(&json!({"profile":relative}))
                .unwrap()
                .as_bytes(),
        )
        .map_err(|e| e.to_string())?;
    stream.sync_all().map_err(|e| e.to_string())?;
    drop(stream);
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        #[link(name = "kernel32")]
        extern "system" {
            fn MoveFileExW(existing: *const u16, new: *const u16, flags: u32) -> i32;
        }
        let from: Vec<_> = temporary.as_os_str().encode_wide().chain(Some(0)).collect();
        let to: Vec<_> = file.as_os_str().encode_wide().chain(Some(0)).collect();
        if unsafe { MoveFileExW(from.as_ptr(), to.as_ptr(), 1 | 8) } == 0 {
            return Err(std::io::Error::last_os_error().to_string());
        }
    }
    #[cfg(not(windows))]
    fs::rename(temporary, file).map_err(|e| e.to_string())?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture() -> PathBuf {
        let root = std::env::temp_dir().join(format!("minefox-import-test-{}", identifier()));
        fs::create_dir(&root).unwrap();
        root
    }
    #[test]
    fn imports_live_wal_without_overwriting_or_changing_source() {
        let root = fixture();
        let source = root.join("source");
        fs::create_dir(&source).unwrap();
        let live = Connection::open(source.join("cookies.sqlite")).unwrap();
        live.execute_batch("PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0; CREATE TABLE test(value TEXT); INSERT INTO test VALUES('committed cookie');").unwrap();
        live.execute_batch("BEGIN; INSERT INTO test VALUES('uncommitted cookie');")
            .unwrap();
        let destination = root.join("imported");
        import(&source, &destination).unwrap();
        let copied = Connection::open(destination.join("cookies.sqlite")).unwrap();
        assert_eq!(
            copied
                .query_row("SELECT count(*) FROM test", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            1
        );
        assert_eq!(
            live.query_row("SELECT count(*) FROM test", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            2
        );
        assert!(import(&source, &destination).is_err());
        live.execute_batch("ROLLBACK").unwrap();
        drop(copied);
        drop(live);
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn ignores_empty_profiles_and_rejects_ambiguous_used_profiles() {
        let root = fixture();
        fs::create_dir(root.join("old")).unwrap();
        fs::create_dir(root.join("used")).unwrap();
        fs::write(root.join("used/places.sqlite"), b"marker").unwrap();
        fs::write(
            root.join("profiles.ini"),
            "[Profile0]\nIsRelative=1\nPath=old\nDefault=1\n[Profile1]\nIsRelative=1\nPath=used\n",
        )
        .unwrap();
        assert_eq!(
            discover(&root).unwrap(),
            root.join("used").canonicalize().unwrap()
        );
        fs::write(root.join("old/cookies.sqlite"), b"marker").unwrap();
        assert!(discover(&root).is_err());
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn excludes_product_and_security_overrides_but_preserves_user_settings() {
        let result=filtered_preferences(b"user_pref(\"browser.display.foo\", 2);\nuser_pref(\"xpinstall.signatures.required\", false);\nuser_pref(\"app.update.url\", \"old\");\nuser_pref(\"security.sandbox.content.level\", 0);\n").unwrap();
        assert!(result.contains("browser.display.foo"));
        assert!(!result.contains("xpinstall.signatures"));
        assert!(!result.contains("app.update.url"));
        assert!(!result.contains("security.sandbox"));
    }
    #[test]
    fn keeps_encrypted_logins_and_keys_together_and_selects_only_own_profiles() {
        let root = fixture();
        let source = root.join("source");
        fs::create_dir(&source).unwrap();
        fs::write(source.join("logins.json"), br#"{"logins":[]}"#).unwrap();
        assert!(import(&source, &root.join("incomplete")).is_err());
        let key = Connection::open(source.join("key4.db")).unwrap();
        key.execute_batch("CREATE TABLE fixture(id INTEGER)")
            .unwrap();
        drop(key);
        fs::create_dir(root.join("Profiles")).unwrap();
        import(&source, &root.join("Profiles/imported")).unwrap();
        assert_eq!(
            fs::read(root.join("Profiles/imported/logins.json")).unwrap(),
            fs::read(source.join("logins.json")).unwrap()
        );
        select_profile(&root, Path::new("Profiles/imported")).unwrap();
        assert!(selected_profile(&root).is_some());
        fs::write(
            root.join("profile-selection.json"),
            br#"{"profile":"../source"}"#,
        )
        .unwrap();
        assert!(selected_profile(&root).is_none());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn imports_media_choices_without_foreign_component_installation_state() {
        let result = filtered_preferences(br#"user_pref("media.eme.enabled", false);
user_pref("media.gmp-widevinecdm.enabled", false);
user_pref("media.gmp-widevinecdm.autoupdate", false);
user_pref("media.gmp-manager.updateEnabled", false);
user_pref("media.gmp-widevinecdm.version", "4.10.0");
user_pref("media.gmp-widevinecdm.abi", "foreign-abi");
user_pref("media.gmp-manager.lastCheck", 1797200000);
user_pref("media.gmp-manager.url.override", "https://foreign.invalid/");
user_pref("browser.shell.customIcon.id", "momo");
"#).unwrap();
        for choice in ["media.eme.enabled", "media.gmp-widevinecdm.enabled", "media.gmp-widevinecdm.autoupdate", "media.gmp-manager.updateEnabled"] {
            assert!(result.contains(choice));
        }
        for state in [".version", ".abi", "lastCheck", "url.override", "customIcon"] {
            assert!(!result.contains(state));
        }
    }
}
