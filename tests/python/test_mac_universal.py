"""The public Mac preview must carry both architectures in the mounted image."""
from _paths import ROOT
import fastyaml

workflow = (ROOT / ".github/workflows/cbcc-clients.yml").read_text(encoding="utf-8")
job = fastyaml.safe_load(workflow)["jobs"]["build"]
mac = next(row for row in job["strategy"]["matrix"]["include"]
           if row["os"].startswith("macos") and row["target"] == "desktop")
assert "universal-apple-darwin/release/bundle/dmg/" in mac["artifact"], mac
steps = job["steps"]
commands = [step.get("run", "") for step in steps]
assert any("rustup target add" in cmd and "aarch64-apple-darwin" in cmd and
           "x86_64-apple-darwin" in cmd for cmd in commands)
builds = [cmd for cmd in commands if "--bundles dmg" in cmd]
assert builds and all("--target universal-apple-darwin" in cmd for cmd in builds)
verify = next(i for i, cmd in enumerate(commands) if "verify-macos.sh" in cmd)
assert verify < next(i for i, step in enumerate(steps) if "upload-artifact" in step.get("uses", ""))
script = (ROOT / "clients/verify-macos.sh").read_text(encoding="utf-8")
assert 'lipo "$binary" -verify_arch x86_64 arm64' in script and "codesign --verify" in script
assert "spctl --assess" in script and "stapler validate" in script
print("Mac universal build and signature checks present")
