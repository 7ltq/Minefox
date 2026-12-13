//! Explicit browser choices persist; visited URLs, tabs, cookies and form data do not.
use crate::{network_policy::NetworkPolicy, preferences::BrowserPreferences, BrowserState};
use serde::{Deserialize, Serialize};
use std::{
    fs,
    io::{self, Write},
    path::{Path, PathBuf},
};
use url::Url;

const MAX_PROFILE_BYTES: u64 = 2 * 1024 * 1024;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Profile {
    pub version: u32,
    pub preferences: BrowserPreferences,
    pub bookmarks: Vec<Url>,
    pub scroll_speed: f32,
    pub block_known_domains: bool,
    pub blocked_domains: Vec<String>,
}

impl Default for Profile {
    fn default() -> Self {
        Self {
            version: 1,
            preferences: BrowserPreferences::default(),
            bookmarks: Vec::new(),
            scroll_speed: 1.0,
            block_known_domains: true,
            blocked_domains: Vec::new(),
        }
    }
}

impl Profile {
    fn normalize(&mut self) {
        self.preferences.max_tabs = self
            .preferences
            .max_tabs
            .clamp(1, crate::native_tabs::MAX_TABS);
        self.scroll_speed = if self.scroll_speed.is_finite() {
            self.scroll_speed.clamp(0.5, 3.0)
        } else {
            1.0
        };
        let shortcuts = std::mem::take(&mut self.preferences.shortcuts);
        for shortcut in shortcuts {
            let _ = self
                .preferences
                .add_shortcut(&shortcut.label, shortcut.url.as_str());
        }
        let mut bookmarks = Vec::new();
        for url in std::mem::take(&mut self.bookmarks) {
            if BrowserState::validate_web_url(&url).is_ok() && !bookmarks.contains(&url) {
                bookmarks.push(url);
            }
            if bookmarks.len() == 128 {
                break;
            }
        }
        self.bookmarks = bookmarks;
        let mut policy = NetworkPolicy::default();
        for domain in &self.blocked_domains {
            let _ = policy.add_domain(domain);
        }
        self.blocked_domains = policy.custom_domains().to_vec();
    }
}

pub struct ProfileStore {
    path: PathBuf,
}

impl ProfileStore {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }
    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn for_user() -> io::Result<Self> {
        if let Some(directory) = std::env::var_os("LUTRA_PROFILE_DIR") {
            return Ok(Self::new(PathBuf::from(directory).join("profile.json")));
        }
        let base = std::env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .or_else(|| std::env::var_os("XDG_CONFIG_HOME").map(PathBuf::from))
            .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))
            .ok_or_else(|| io::Error::other("Cannot locate your settings directory"))?;
        Ok(Self::new(base.join("Lutra").join("profile.json")))
    }

    pub fn load(&self) -> io::Result<Profile> {
        let file = match fs::File::open(&self.path) {
            Ok(file) => file,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Profile::default()),
            Err(error) => return Err(error),
        };
        if file.metadata()?.len() > MAX_PROFILE_BYTES {
            return Err(io::Error::other("Settings file is too large"));
        }
        let mut profile: Profile = serde_json::from_reader(file).map_err(io::Error::other)?;
        if profile.version != 1 {
            return Err(io::Error::other("Unsupported settings version"));
        }
        profile.normalize();
        Ok(profile)
    }

    pub fn save(&self, profile: &Profile) -> io::Result<()> {
        let bytes = serde_json::to_vec_pretty(profile).map_err(io::Error::other)?;
        if bytes.len() as u64 >= MAX_PROFILE_BYTES {
            return Err(io::Error::other("Settings file is too large"));
        }
        let parent = self
            .path
            .parent()
            .ok_or_else(|| io::Error::other("Invalid settings path"))?;
        fs::create_dir_all(parent)?;
        let mut temp = tempfile::NamedTempFile::new_in(parent)?;
        temp.write_all(&bytes)?;
        temp.write_all(b"\n")?;
        temp.as_file().sync_all()?;
        temp.persist(&self.path).map_err(|error| error.error)?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn settings_and_explicit_bookmarks_survive_restart_and_atomic_replacement() {
        let dir = tempfile::tempdir().unwrap();
        let store = ProfileStore::new(dir.path().join("nested/profile.json"));
        assert_eq!(store.load().unwrap(), Profile::default());
        let mut profile = Profile::default();
        profile.preferences.search = crate::preferences::SearchProvider::Brave;
        profile
            .bookmarks
            .push(Url::parse("https://example.com/saved").unwrap());
        store.save(&profile).unwrap();
        assert_eq!(store.load().unwrap(), profile);
        profile.scroll_speed = 2.0;
        store.save(&profile).unwrap();
        assert_eq!(store.load().unwrap(), profile);
        assert_eq!(
            fs::read_dir(store.path().parent().unwrap())
                .unwrap()
                .count(),
            1
        );
    }

    #[test]
    fn corrupt_or_newer_profiles_are_reported_and_left_intact() {
        let dir = tempfile::tempdir().unwrap();
        let store = ProfileStore::new(dir.path().join("profile.json"));
        for bytes in ["{broken", "{\"version\":99}"] {
            fs::write(store.path(), bytes).unwrap();
            assert!(store.load().is_err());
            assert_eq!(fs::read_to_string(store.path()).unwrap(), bytes);
        }
    }

    #[test]
    fn imported_settings_cannot_bypass_url_or_resource_limits() {
        let dir = tempfile::tempdir().unwrap();
        let store = ProfileStore::new(dir.path().join("profile.json"));
        let mut profile = Profile::default();
        profile.preferences.max_tabs = 500;
        profile.scroll_speed = -20.0;
        profile.bookmarks = vec![
            Url::parse("file:///private").unwrap(),
            Url::parse("https://example.com/").unwrap(),
            Url::parse("https://example.com/").unwrap(),
        ];
        profile.blocked_domains = vec!["https://unsafe.test/path".into(), "EXAMPLE.COM".into()];
        store.save(&profile).unwrap();
        let loaded = store.load().unwrap();
        assert_eq!(loaded.preferences.max_tabs, 32);
        assert_eq!(loaded.scroll_speed, 0.5);
        assert_eq!(
            loaded.bookmarks,
            vec![Url::parse("https://example.com/").unwrap()]
        );
        assert_eq!(loaded.blocked_domains, vec!["example.com"]);
    }
}
