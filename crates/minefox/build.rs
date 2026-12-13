fn main() {
    #[cfg(windows)]
    {
        let mut resource = winres::WindowsResource::new();
        resource.set("ProductName", "Minefox");
        resource.set("FileDescription", "Minefox");
        resource.set("OriginalFilename", "Minefox.exe");
        resource.set("InternalName", "Minefox");
        resource.set("LegalCopyright", "Minefox contributors");
        resource.set_manifest(r#"<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0"><assemblyIdentity version="1.0.0.0" processorArchitecture="*" name="Minefox.Desktop" type="win32"/><dependency><dependentAssembly><assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/></dependentAssembly></dependency></assembly>"#);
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
