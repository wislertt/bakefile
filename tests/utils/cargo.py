import io
import tarfile
from collections.abc import Sequence
from pathlib import Path

CRATE_FILES = {
    "Cargo.lock": "",
    "Cargo.toml.orig": "",
    ".cargo_vcs_info.json": "{}",
    "src/lib.rs": "",
}


# what `cargo package` leaves in target/package/
def write_packed_crate(extra: Sequence[str] = ()) -> None:
    files = {
        **CRATE_FILES,
        **dict.fromkeys(extra, ""),
        "Cargo.toml": Path("Cargo.toml").read_text(),
    }
    crate = Path("target/package/demo-crate-1.2.3.crate")
    crate.parent.mkdir(parents=True)
    with tarfile.open(crate, "w:gz") as archive:
        for name, text in files.items():
            member = tarfile.TarInfo(f"{crate.stem}/{name}")
            member.size = len(text.encode())
            archive.addfile(member, io.BytesIO(text.encode()))
