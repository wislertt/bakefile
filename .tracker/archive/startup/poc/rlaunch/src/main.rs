use std::{env, path::PathBuf, process::{exit, Command}};

fn main() {
    let cwd = env::current_dir().unwrap();
    let bf = cwd.ancestors().map(|d| d.join("bakefile.py")).find(|p| p.is_file()).expect("no bakefile");
    let text = std::fs::read_to_string(&bf).unwrap();
    if text.lines().any(|l| l == "# /// script") { panic!("inline not covered by poc"); }
    let root: PathBuf = bf.parent().unwrap().ancestors().find(|d| d.join("pyproject.toml").exists()).unwrap().into();
    let out = Command::new("uv").args(["python", "find", "-v"]).current_dir(&root).output().unwrap();
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(out.status.success() && stderr.contains("Found `"));
    let target = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if env::var("POC_DRY").is_ok() { exit(0); }
    let args: Vec<String> = env::args().skip(1).collect();
    let st = Command::new(target).args(["-P", "-m", "bake.cli.bake"]).args(&args).env("_BAKE_REINVOKED", "1").status().unwrap();
    exit(st.code().unwrap_or(1));
}
