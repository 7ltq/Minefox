#![cfg_attr(
    all(target_os = "windows", not(debug_assertions)),
    windows_subsystem = "windows"
)]

use std::{
    env,
    ffi::OsString,
    fs,
    path::{Path, PathBuf},
    process::{Command, ExitCode},
};

mod dark_mode;
mod first_run;
mod waterfox;

const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Default, PartialEq)]
struct Options {
    profile: Option<PathBuf>,
    private: bool,
    check: bool,
    version: bool,
    import_waterfox: bool,
    import_only: bool,
    source_profile: Option<PathBuf>,
    pages: Vec<OsString>,
}

impl Options {
    fn parse(args: impl IntoIterator<Item = OsString>) -> Result<Self, String> {
        let mut options = Self::default();
        let mut args = args.into_iter();
        while let Some(arg) = args.next() {
            match arg.to_str() {
                Some("--profile-dir") => {
                    let value = args.next().ok_or("--profile-dir needs a directory")?;
                    if value.is_empty() {
                        return Err("The profile directory cannot be empty".into());
                    }
                    options.profile = Some(value.into());
                }
                Some("--private-window") => options.private = true,
                Some("--check-runtime") => options.check = true,
                Some("--version") => options.version = true,
                Some("--import-waterfox") => options.import_waterfox = true,
                Some("--import-only") => options.import_only = true,
                Some("--source-profile") => {
                    let value = args.next().ok_or("--source-profile needs a directory")?;
                    if value.is_empty() {
                        return Err("The source profile directory cannot be empty".into());
                    }
                    options.source_profile = Some(value.into());
                }
                Some("--") => {
                    options.pages.extend(args);
                    break;
                }
                Some(value) if value.starts_with('-') => {
                    return Err(format!("Unknown option: {value}"))
                }
                _ => options.pages.push(arg),
            }
        }
        // Pages are passed as separate process arguments, never through a shell.
        // Do not allow flags to enter through the '--' separator either.
        if options
            .pages
            .iter()
            .any(|page| page.to_string_lossy().starts_with('-'))
        {
            return Err("Browser flags cannot be supplied as page addresses".into());
        }
        if (options.import_only || options.source_profile.is_some()) && !options.import_waterfox {
            return Err("--import-only and --source-profile require --import-waterfox".into());
        }
        Ok(options)
    }
}

fn runtime_at(directory: &Path) -> PathBuf {
    directory.join("runtime")
}

fn check_runtime(runtime: &Path) -> Result<serde_json::Value, String> {
    for name in [
        "MinefoxRuntime.exe",
        "xul.dll",
        "mozglue.dll",
        "browser/minefox.ini",
        "minefox/home/index.html",
        "minefox/frontend-manifest.json",
        "distribution/distribution.ini",
    ] {
        if !runtime.join(name).is_file() {
            return Err(format!(
                "A runtime file is missing: {name}. Extract the complete Minefox package."
            ));
        }
    }
    let app = fs::read_to_string(runtime.join("browser/minefox.ini"))
        .map_err(|error| error.to_string())?;
    if !app.lines().any(|line| line.trim() == "Name=Minefox")
        || !app
            .lines()
            .any(|line| line.trim() == "RemotingName=minefox")
    {
        return Err("The runtime does not have the Minefox application identity".into());
    }
    let manifest: serde_json::Value = serde_json::from_slice(
        &fs::read(runtime.join("minefox/runtime.json")).map_err(|error| error.to_string())?,
    )
    .map_err(|error| error.to_string())?;
    if manifest["engine"] != "Gecko" || manifest["application"] != "Minefox" {
        return Err("Unsupported runtime manifest".into());
    }
    if manifest["version"] != VERSION {
        return Err("The launcher and browser versions differ. Reinstall the complete Minefox package.".into());
    }
    Ok(manifest)
}

fn profile_path(options: &Options) -> Result<PathBuf, String> {
    let path = options
        .profile
        .clone()
        .or_else(|| {
            env::var_os("MINEFOX_PROFILE_DIR")
                .filter(|value| !value.is_empty())
                .map(PathBuf::from)
        })
        .or_else(|| {
            env::var_os("LOCALAPPDATA")
                .filter(|value| !value.is_empty())
                .map(|base| {
                    let base = PathBuf::from(base).join("Minefox");
                    waterfox::selected_profile(&base).unwrap_or_else(|| base.join("Profile"))
                })
        })
        .ok_or("Cannot find your local profile directory. Set MINEFOX_PROFILE_DIR.")?;
    if path.is_absolute() {
        Ok(path)
    } else {
        env::current_dir()
            .map(|directory| directory.join(path))
            .map_err(|error| error.to_string())
    }
}

fn browser_arguments(runtime: &Path, profile: &Path, options: &Options) -> Vec<OsString> {
    let mut args = vec![
        "-app".into(),
        runtime.join("browser/minefox.ini").into_os_string(),
        "--profile".into(),
        profile.as_os_str().to_owned(),
    ];
    if options.private {
        args.push("--private-window".into());
    }
    args.extend(options.pages.iter().cloned());
    args
}

fn run() -> Result<(), String> {
    let options = Options::parse(env::args_os().skip(1))?;
    if options.version {
        println!("Minefox {VERSION}");
        return Ok(());
    }
    let executable = env::current_exe().map_err(|error| error.to_string())?;
    let directory = executable
        .parent()
        .ok_or("Cannot locate the Minefox directory")?;
    let runtime = runtime_at(directory);
    let manifest = check_runtime(&runtime)?;
    if options.check {
        println!(
            "Minefox {VERSION}; Gecko/Firefox {}; runtime configuration valid.",
            manifest["firefox_version"].as_str().unwrap_or("unknown")
        );
        return Ok(());
    }
    let mut profile = if options.import_waterfox {
        let source = if let Some(path) = &options.source_profile {
            path.clone()
        } else {
            let roaming =
                env::var_os("APPDATA").ok_or("Cannot find Waterfox. Set --source-profile.")?;
            waterfox::discover(&PathBuf::from(roaming).join("Waterfox"))?
        };
        let base = PathBuf::from(
            env::var_os("LOCALAPPDATA").ok_or("Cannot find your Minefox profile directory")?,
        )
        .join("Minefox");
        let relative =
            PathBuf::from("Profiles").join(format!("Waterfox-{}", waterfox::identifier()));
        let destination = if options.profile.is_some() {
            profile_path(&options)?
        } else {
            base.join(&relative)
        };
        let report = waterfox::import(&source, &destination)?;
        if options.profile.is_none() {
            waterfox::select_profile(&base, &relative)?;
        }
        println!(
            "{}",
            serde_json::to_string(&report).map_err(|e| e.to_string())?
        );
        if options.import_only {
            return Ok(());
        }
        destination
    } else {
        profile_path(&options)?
    };
    let mut native_import = false;
    if !options.import_waterfox
        && !options.private
        && options.profile.is_none()
        && env::var_os("MINEFOX_PROFILE_DIR").is_none()
        && first_run::needs_setup(&profile)
    {
        let roaming =
            PathBuf::from(env::var_os("APPDATA").ok_or("Cannot locate browser profiles")?);
        let base = PathBuf::from(env::var_os("LOCALAPPDATA").ok_or("Cannot locate Minefox data")?)
            .join("Minefox");
        let sources = first_run::sources(&roaming);
        let choice = first_run::ask(&sources)?;
        let outcome = first_run::apply(choice, &sources, &base, &profile)?;
        if outcome.cancelled {
            return Ok(());
        }
        profile = outcome.profile;
        native_import = outcome.native_import;
    }
    fs::create_dir_all(&profile).map_err(|error| format!("Cannot create your profile: {error}"))?;
    dark_mode::seed(&profile)?;
    let cache_version = profile.join("minefox-runtime-version");
    let purge_caches = fs::read_to_string(&cache_version).ok().as_deref() != Some(VERSION);
    let mut browser = Command::new(runtime.join("MinefoxRuntime.exe"));
    if purge_caches { browser.env("MOZ_PURGE_CACHES", "1"); }

    browser
        .args(browser_arguments(&runtime, &profile, &options))
        .current_dir(&runtime)
        .env_remove("XUL_APP_FILE")
        .env("MOZ_CRASHREPORTER_DISABLE", "1")
        .env("MINEFOX_OPEN_IMPORT", if native_import { "1" } else { "" })
        .spawn()
        .map_err(|error| format!("Could not start Gecko: {error}"))?;
    Ok(())
}

fn report_error(message: &str, dialog: bool) {
    eprintln!("Minefox: {message}");
    #[cfg(windows)]
    if dialog {
        #[link(name = "user32")]
        extern "system" {
            fn MessageBoxW(
                window: *mut std::ffi::c_void,
                text: *const u16,
                caption: *const u16,
                flags: u32,
            ) -> i32;
        }
        let text: Vec<u16> = message.encode_utf16().chain(Some(0)).collect();
        let title: Vec<u16> = "Minefox".encode_utf16().chain(Some(0)).collect();
        unsafe {
            MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), 0x10);
        }
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            report_error(&error, !env::args_os().any(|arg| arg == "--import-only" || arg == "--check-runtime"));
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn profile_and_addresses_remain_separate_arguments() {
        let options = Options::parse(
            [
                "--profile-dir",
                "C:/Mole profiles/A",
                "https://example.com/a?x=a&y=b",
            ]
            .map(OsString::from),
        )
        .unwrap();
        let args = browser_arguments(
            Path::new("C:/Mole Browser/runtime"),
            options.profile.as_ref().unwrap(),
            &options,
        );
        assert_eq!(
            args[1].to_string_lossy().replace('\\', "/"),
            "C:/Mole Browser/runtime/browser/minefox.ini"
        );
        assert_eq!(args[3], OsString::from("C:/Mole profiles/A"));
        assert_eq!(args[4], OsString::from("https://example.com/a?x=a&y=b"));
        assert!(!args.iter().any(|arg| arg == "--new-instance"));
    }

    #[test]
    fn rejects_missing_profile_and_injected_engine_flags() {
        for args in [
            vec!["--profile-dir"],
            vec!["--profile-dir", ""],
            vec!["--allow-system-access"],
            vec!["--", "--marionette"],
        ] {
            assert!(Options::parse(args.into_iter().map(OsString::from)).is_err());
        }
    }

    #[test]
    fn private_mode_is_optional_without_discarding_the_regular_profile() {
        let options =
            Options::parse(["--private-window", "https://example.com/"].map(OsString::from))
                .unwrap();
        assert!(options.private);
        let args = browser_arguments(Path::new("runtime"), Path::new("profile"), &options);
        assert_eq!(args[4], "--private-window");
        assert_eq!(args[5], "https://example.com/");
    }

    #[test]
    fn missing_runtime_fails_before_creating_a_profile() {
        assert!(check_runtime(Path::new("this-runtime-does-not-exist")).is_err());
    }
}
