//! Optional native first-launch import. No source is read until the user chooses it.
use crate::waterfox;
use std::{
    fs,
    path::{Path, PathBuf},
};

const MARKER: &str = "minefox-first-run.json";

#[derive(Debug, Clone)]
pub struct Source {
    pub browser: &'static str,
    pub profile: PathBuf,
}

#[derive(Debug, PartialEq)]
pub enum Choice {
    Profile(usize),
    Other,
    Fresh,
    Cancel,
}

pub struct Outcome {
    pub profile: PathBuf,
    pub native_import: bool,
    pub cancelled: bool,
}

pub fn needs_setup(profile: &Path) -> bool {
    ![
        MARKER,
        "prefs.js",
        "places.sqlite",
        "cookies.sqlite",
        "logins.json",
    ]
    .iter()
    .any(|name| profile.join(name).exists())
}

pub fn sources(roaming: &Path) -> Vec<Source> {
    let mut result = Vec::new();
    for (browser, directory) in [
        ("Firefox", roaming.join("Mozilla/Firefox")),
        ("Waterfox", roaming.join("Waterfox")),
    ] {
        if let Ok(profiles) = waterfox::profiles(&directory) {
            for profile in profiles {
                result.push(Source { browser, profile });
            }
        }
    }
    result.truncate(8);
    result
}

pub fn apply(
    choice: Choice,
    sources: &[Source],
    base: &Path,
    original: &Path,
) -> Result<Outcome, String> {
    if choice == Choice::Cancel {
        return Ok(Outcome {
            profile: original.to_owned(),
            native_import: false,
            cancelled: true,
        });
    }
    let profile = if let Choice::Profile(index) = choice {
        let source = sources
            .get(index)
            .ok_or("The selected browser profile is unavailable")?;
        let relative = PathBuf::from("Profiles").join(format!(
            "{}-{}",
            source.browser,
            waterfox::identifier()
        ));
        let destination = base.join(&relative);
        waterfox::import_from(source.browser, &source.profile, &destination)?;
        waterfox::select_profile(base, &relative)?;
        destination
    } else {
        original.to_owned()
    };
    fs::create_dir_all(&profile).map_err(|error| error.to_string())?;
    let marker = serde_json::json!({"version":1,"choice":match choice {Choice::Other=>"native-import",Choice::Profile(_)=>"gecko-import",_=>"fresh"}});
    fs::write(
        profile.join(MARKER),
        serde_json::to_vec_pretty(&marker).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())?;
    Ok(Outcome {
        profile,
        native_import: choice == Choice::Other,
        cancelled: false,
    })
}

#[cfg(windows)]
pub fn ask(sources: &[Source]) -> Result<Choice, String> {
    use windows_sys::Win32::UI::Controls::{
        TaskDialogIndirect, TASKDIALOGCONFIG, TASKDIALOG_BUTTON, TDF_ALLOW_DIALOG_CANCELLATION,
    };
    let wide = |text: &str| text.encode_utf16().chain(Some(0)).collect::<Vec<_>>();
    let title = wide("Welcome to Minefox");
    let heading = wide("Import browser data");
    let content = wide("Import bookmarks, history, cookies and saved passwords, or start fresh. The original browser stays unchanged.\n\nFirefox and Waterfox extensions are not copied. A Primary Password is required if one is set. Other browsers use the built-in import assistant.");
    let mut labels: Vec<Vec<u16>> = sources
        .iter()
        .map(|source| {
            let name = source
                .profile
                .file_name()
                .unwrap_or_default()
                .to_string_lossy();
            let name: String = name.chars().filter(|c| !c.is_control()).take(120).collect();
            wide(&format!("{} ({})", source.browser, name))
        })
        .collect();
    labels.push(wide("Chrome, Edge or another browser"));
    labels.push(wide("Start fresh"));
    let buttons: Vec<TASKDIALOG_BUTTON> = labels
        .iter()
        .enumerate()
        .map(|(index, label)| TASKDIALOG_BUTTON {
            nButtonID: 1000 + index as i32,
            pszButtonText: label.as_ptr(),
        })
        .collect();
    // All UTF-16 buffers and button pointers outlive this synchronous native call.
    let mut config: TASKDIALOGCONFIG = unsafe { std::mem::zeroed() };
    config.cbSize = std::mem::size_of::<TASKDIALOGCONFIG>() as u32;
    config.hInstance =
        unsafe { windows_sys::Win32::System::LibraryLoader::GetModuleHandleW(std::ptr::null()) };
    // MAKEINTRESOURCEW(1): Win32 interprets this as a resource ID, not memory.
    config.Anonymous1.pszMainIcon = std::ptr::without_provenance(1);
    config.dwFlags = TDF_ALLOW_DIALOG_CANCELLATION;
    config.pszWindowTitle = title.as_ptr();
    config.pszMainInstruction = heading.as_ptr();
    config.pszContent = content.as_ptr();
    let continue_label = wide("Continue");
    let cancel_label = wide("Cancel");
    let actions = [
        TASKDIALOG_BUTTON {
            nButtonID: 1,
            pszButtonText: continue_label.as_ptr(),
        },
        TASKDIALOG_BUTTON {
            nButtonID: 2,
            pszButtonText: cancel_label.as_ptr(),
        },
    ];
    config.cButtons = actions.len() as u32;
    config.pButtons = actions.as_ptr();
    config.cRadioButtons = buttons.len() as u32;
    config.pRadioButtons = buttons.as_ptr();
    config.nDefaultRadioButton = 1001 + sources.len() as i32;
    config.nDefaultButton = 1;
    config.cxWidth = 320;
    let mut selected = 0;
    let mut radio = 0;
    let result =
        unsafe { TaskDialogIndirect(&config, &mut selected, &mut radio, std::ptr::null_mut()) };
    if result < 0 {
        return Err(format!(
            "The welcome dialog could not open (0x{:08x})",
            result as u32
        ));
    }
    if selected != 1 {
        return Ok(Choice::Cancel);
    }
    Ok(match radio - 1000 {
        n if n >= 0 && (n as usize) < sources.len() => Choice::Profile(n as usize),
        n if n == sources.len() as i32 => Choice::Other,
        n if n == sources.len() as i32 + 1 => Choice::Fresh,
        _ => Choice::Cancel,
    })
}

#[cfg(not(windows))]
pub fn ask(_: &[Source]) -> Result<Choice, String> {
    Ok(Choice::Fresh)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn temporary() -> PathBuf {
        let p = std::env::temp_dir().join(format!("minefox-first-run-{}", waterfox::identifier()));
        fs::create_dir_all(&p).unwrap();
        p
    }
    #[test]
    fn fresh_and_other_choices_persist_and_cancel_leaves_no_marker() {
        let base = temporary();
        let profile = base.join("Profile");
        assert!(needs_setup(&profile));
        assert!(
            apply(Choice::Cancel, &[], &base, &profile)
                .unwrap()
                .cancelled
        );
        assert!(needs_setup(&profile));
        assert!(
            apply(Choice::Other, &[], &base, &profile)
                .unwrap()
                .native_import
        );
        assert!(!needs_setup(&profile));
        fs::remove_dir_all(base).unwrap();
    }
    #[test]
    fn existing_profiles_are_not_prompted_and_sources_are_explicit() {
        let base = temporary();
        fs::write(base.join("prefs.js"), b"// Existing user").unwrap();
        assert!(!needs_setup(&base));
        assert!(apply(Choice::Profile(0), &[], &base, &base.join("New")).is_err());
        fs::remove_dir_all(base).unwrap();
    }
    #[test]
    fn firefox_import_preserves_original_and_selects_a_separate_profile() {
        let base = temporary();
        let source = base.join("Firefox");
        fs::create_dir(&source).unwrap();
        let db = rusqlite::Connection::open(source.join("cookies.sqlite")).unwrap();
        db.execute("CREATE TABLE probe(value TEXT)", []).unwrap();
        db.execute("INSERT INTO probe VALUES ('synthetic')", [])
            .unwrap();
        drop(db);
        let original = fs::read(source.join("cookies.sqlite")).unwrap();
        let outcome = apply(
            Choice::Profile(0),
            &[Source {
                browser: "Firefox",
                profile: source.clone(),
            }],
            &base.join("Minefox"),
            &base.join("Minefox/Profile"),
        )
        .unwrap();
        assert_ne!(outcome.profile, source);
        assert_eq!(fs::read(source.join("cookies.sqlite")).unwrap(), original);
        assert_eq!(
            waterfox::selected_profile(&base.join("Minefox")),
            Some(outcome.profile.clone())
        );
        assert!(!needs_setup(&outcome.profile));
        fs::remove_dir_all(base).unwrap();
    }
}
