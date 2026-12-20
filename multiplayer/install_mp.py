"""Install additive files only. Does not change single-player, Tuner or Codex settings."""
import argparse
import json
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1]
MOD = Path("multiplayer/Civ6FairMP")
MOD_FILES = ["Civ6FairMP." + ext for ext in ("modinfo", "xml", "lua")]
FILES = ["src/civ6_fair_mcp/mp_snapshot.py", "src/civ6_fair_mcp/multiplayer.py",
         "tests/test_multiplayer.py", "Check-MP.cmd", "MULTIPLAYER.md", "multiplayer/install_mp.py"]


def plan(root, mods, log):
    if not (root / "src/civ6_fair_mcp/policy.py").is_file() or not (root/"pyproject.toml").is_file():
        raise SystemExit("Target is not a civ6-fair-mcp checkout.")
    if 'version = "0.4.3"' not in (root/"pyproject.toml").read_text("utf-8"):
        raise SystemExit("This extension was tested with civ6-fair-mcp 0.4.3 only.")
    python = root / ".venv/Scripts/python.exe"
    if not python.is_file():
        raise SystemExit("Missing project Python. Install the original dependencies first.")
    sys.path.insert(0,str(root/"src"))
    import mcp.server.fastmcp
    from civ6_fair_mcp import policy
    for attr in ("public_map","public_player","public_options","_array","_project",
                 "_reject_constant","_unique_object"):
        if not hasattr(policy,attr):
            raise SystemExit("Unsupported policy module.")
    def quote(x):
        return json.dumps(str(x),ensure_ascii=False)
    config = f"""[mcp_servers.civ6_mp]
command = {quote(python)}
args = ["-B", "-X", "utf8", "-m", "civ6_fair_mcp.multiplayer", "--log", {quote(log)}]
cwd = {quote(root/"src")}
startup_timeout_sec = 20
tool_timeout_sec = 30
"""
    outputs={root/name:(SOURCE/name).read_bytes() for name in FILES}
    outputs[root/"examples/codex-mp.toml"] = config.encode("utf-8")
    for name in MOD_FILES:
        body=(SOURCE/MOD/name).read_bytes()
        outputs[root/MOD/name] = body
        outputs[mods/"Civ6FairMP"/name] = body
    for path,content in outputs.items():
        if path.exists() and (not path.is_file() or path.read_bytes()!=content):
            raise SystemExit(f"Existing file differs. Please back it up and move it first: {path}")
    return outputs


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--project",type=Path,required=True)
    cli.add_argument("--mods",type=Path,default=Path.home()/"Documents/My Games/Sid Meier's Civilization VI/Mods")
    cli.add_argument("--log",type=Path,default=Path.home()/"AppData/Local/Firaxis Games/Sid Meier's Civilization VI/Logs/Lua.log")
    cli.add_argument("--dry-run",action="store_true")
    args=cli.parse_args()
    root=args.project.resolve()
    mods=args.mods.resolve()
    outputs=plan(root,mods,args.log.resolve())
    for dest,content in outputs.items():
        if not dest.exists():
            if args.dry_run:
                print("Would add",dest)
                continue
            dest.parent.mkdir(exist_ok=True,parents=True)
            with dest.open("xb") as f:
                f.write(content)
    if args.dry_run:
        return
    print("Installed read-only multiplayer tools and UI mod.")
    print("Mod folder:",mods/"Civ6FairMP")
    print("Add this section to your Codex config and restart your MCP client:")
    print(outputs[root/"examples/codex-mp.toml"].decode())
    print("In Civ VI enable Civ6 Fair MP Advisor (UI), then enter a network game.")
    print("When the map appears, run",root/"Check-MP.cmd")


if __name__ == "__main__":
    main()
