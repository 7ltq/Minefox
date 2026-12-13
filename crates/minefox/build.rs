fn main() {
    #[cfg(windows)]
    {
        let mut resource = winres::WindowsResource::new();
        resource.set("ProductName", "Minefox");
        resource.set("FileDescription", "Minefox — Gecko desktop browser");
        resource.set("OriginalFilename", "Minefox.exe");
        resource.set("InternalName", "Minefox");
        resource.set("LegalCopyright", "Minefox contributors");
        let icon = "../../gecko/branding/minefox.ico";
        println!("cargo:rerun-if-changed={icon}");
        if std::path::Path::new(icon).is_file() {
            resource.set_icon(icon);
        }
        resource
            .compile()
            .expect("Could not compile the Minefox Windows resources");
    }
}
