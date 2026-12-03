//! Exercise URL-origin recursion in a child so a vulnerable dependency cannot abort the suite.
#[test]
fn nested_blob_origins_are_bounded() {
    const CHILD: &str = "PERSONAL_CODEX_SYNTHETIC_URL_CHILD";
    if std::env::var_os(CHILD).is_some() {
        let raw = "blob:".repeat(10_000) + "https://synthetic.invalid/";
        let origin = url::Url::parse(&raw).unwrap().origin();
        assert!(!origin.is_tuple());
        return;
    }
    let mut child = std::process::Command::new(std::env::current_exe().unwrap())
        .args(["--exact", "dependency_security::nested_blob_origins_are_bounded", "--nocapture"])
        .env(CHILD, "1").stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null()).spawn().unwrap();
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(5);
    loop {
        if let Some(status) = child.try_wait().unwrap() {
            assert!(status.success(), "nested URL origin must return without crashing its process");
            break;
        }
        if std::time::Instant::now() >= deadline {
            child.kill().unwrap(); child.wait().unwrap();
            panic!("nested URL origin exceeded its five-second limit");
        }
        std::thread::sleep(std::time::Duration::from_millis(10));
    }
}
