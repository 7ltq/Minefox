//! Defaults for the unmodified signed website-color extension, before first startup.
use std::{fs, path::Path};

pub fn seed(profile: &Path) -> Result<(), String> {
    const ID: &str = "addon@darkreader.org";
    // Existing extension settings belong to the user, including IDB-backed ones.
    if let Ok(bytes) = fs::read(profile.join("extensions.json")) {
        if let Ok(data) = serde_json::from_slice::<serde_json::Value>(&bytes) {
            if data["addons"].as_array().is_some_and(|addons| addons.iter().any(|a| a["id"] == ID)) {
                return Ok(());
            }
        } else { return Ok(()); }
    }
    let directory = profile.join("browser-extension-data").join(ID);
    let destination = directory.join("storage.js");
    if destination.exists() { return Ok(()); }
    fs::create_dir_all(&directory).map_err(|e| e.to_string())?;
    let data = serde_json::json!({
        "schemeVersion": 2, "enabled": true, "enabledByDefault": true,
        "syncSettings": false, "syncSitesFixes": false, "fetchNews": false,
        "disabledFor": ["/^file:/"],
        "changeBrowserTheme": false, "enableForPDF": false,
        "theme": {"mode":1,"darkSchemeBackgroundColor":"#000000","darkSchemeTextColor":"#e8e8e8"}
    });
    use std::io::Write;
    let mut file = fs::OpenOptions::new().write(true).create_new(true).open(destination)
        .map_err(|e| e.to_string())?;
    file.write_all(&serde_json::to_vec(&data).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    fs::write(profile.join("minefox-dark-mode-seeded.json"),b"{\"version\":1}").map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn black_defaults_are_local_and_existing_preferences_are_preserved() {
        let root = std::env::temp_dir().join(format!("minefox-dark-mode-{}",crate::waterfox::identifier()));
        seed(&root).unwrap();
        let file=root.join("browser-extension-data/addon@darkreader.org/storage.js");
        let value:serde_json::Value=serde_json::from_slice(&fs::read(&file).unwrap()).unwrap();
        assert_eq!(value["theme"]["darkSchemeBackgroundColor"],"#000000");
        assert_eq!(value["syncSettings"],false);
        fs::write(&file,b"user choice").unwrap();seed(&root).unwrap();
        assert_eq!(fs::read(&file).unwrap(),b"user choice");
        let _=fs::remove_dir_all(root);
    }
}
