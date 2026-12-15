"""Exercise a trusted publisher build in isolation, using only files matching this checkout."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

SOURCE = Path(__file__).resolve().parents[1] / ".agents/skills/skill-publisher"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def main(folder, version):
    raw = (folder / "skill-publisher.zip").read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    manifest = json.loads((folder / "MANIFEST.json").read_bytes())
    check(manifest["sha256"] == sha and manifest["version"] == version, "Unexpected archive or version.")
    with tempfile.TemporaryDirectory(prefix="clean project ") as tmp:
        project = Path(tmp)
        installed = project / ".agents/skills/skill-publisher"
        expected = {f.relative_to(SOURCE).as_posix(): f for f in SOURCE.rglob("*") if f.is_file()}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            check(sorted(archive.namelist()) == sorted("skill-publisher/" + f for f in expected),
                  "Archive inventory differs from this publisher checkout.")
            for path, trusted in expected.items():
                data = archive.read("skill-publisher/" + path)
                check(data == trusted.read_bytes(), "Unexpected bytes in " + path)
                dest = installed / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
        cli = installed / "scripts/publish.py"

        def run(*args, code=0):
            proc = subprocess.run([sys.executable, "-IB", cli, *args], cwd=project,
                                  capture_output=True, timeout=30)
            check(proc.returncode == code, "Unexpected exit from installed publisher.")
            return proc.stdout

        check(run("--version").decode().strip() == "Skill Publisher " + version, "Wrong CLI version.")
        repo = project / "demo"
        repo.mkdir()
        (repo / "SKILL.md").write_bytes(b"---\nname: demo\ndescription: Add numbers.\n---\nReturn their sum.\n")
        license_file = repo / "LICENSE"
        license_file.write_bytes(b"Example license\n")
        success = json.loads(run("audit", repo, "--json"))
        check(set(success["files"]) == {"SKILL.md", "LICENSE"}, "Wrong payload.")
        license_file.unlink()
        failure = json.loads(run("audit", repo, "--json", code=1))
        check(any("LICENSE" in msg for msg in failure["blockers"]), "Missing license went undetected.")
    print(f"PASS {version} · ZIP SHA-256 {sha} · installed CLI, valid payload and missing license")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
