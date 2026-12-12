use sha2::{Digest, Sha256};

fn main() {
    let package = std::path::PathBuf::from(std::env::var_os("CARGO_MANIFEST_DIR").unwrap());
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows")
        && std::env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc")
    {
        let manifest = package.join("compat/windows.manifest");
        println!("cargo:rerun-if-changed={}", manifest.display());
        println!("cargo:rustc-link-arg=/MANIFEST:EMBED");
        println!("cargo:rustc-link-arg=/MANIFESTINPUT:{}", manifest.display());
    }
    // Frozen Unicode 15.0 semantics are part of existing ledger identities.
    println!("cargo:rerun-if-changed=compat/unicode-tables.bin");
    let table = std::fs::read(package.join("compat/unicode-tables.bin")).unwrap();
    assert_eq!(
        format!("{:x}", Sha256::digest(table)),
        "1748b704f7c681d479c600b9bec373d93a906c8c08e5704af9af8f297bc82b04",
        "graph Unicode table checksum mismatch"
    );
}
