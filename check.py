"""Local PLC copy, static summary, optional OEM export. No work on the input file."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tomllib

def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path.home()/".local/share/s7-offline")
    cli.add_argument("--project", type=Path)
    cli.add_argument("--export", nargs="+", metavar="BLOCK",
                     help="Launch Micro/WIN on the copy. E.g. MAIN or one named STL subroutine.")
    args = cli.parse_args()
    root = args.root.resolve()
    module = root/"plc/offline.py"
    cfg = tomllib.loads((root/"smart200-mcp.toml").read_text(encoding="utf8"))["mcp_servers"]["smart200-mcp"]
    if module.resolve() != Path(cfg["args"][-1]).resolve():
        cli.error("Installation and configuration disagree")
    os.environ["SMART200_EXE"] = cfg["env"]["SMART200_EXE"]
    tools = runpy.run_path(str(module))
    d = tools["upstream"].smart_doctor()
    print(json.dumps({"doctor": d}, ensure_ascii=False, default=str))
    if not d.get("ok"):
        return 1
    if not args.project:
        if args.export:
            cli.error("--export requires --project")
        return 0
    original = args.project.resolve(strict=True)
    fingerprint = file_hash(original)
    job = tools["smart_copy_project"](str(original))
    p = job["project_path"]
    if file_hash(Path(p)) != fingerprint or job["sha256"] != fingerprint:
        raise RuntimeError("Source changed while copying")
    print(json.dumps(job, ensure_ascii=False), flush=True)
    try:
        info = tools["upstream"].smart_analyze(p)
        keys = ("project_name", "internal_version", "container_version", "limitations")
        print(json.dumps({k: info[k] for k in keys if k in info}, ensure_ascii=False, default=str))
        if args.export:
            result = tools["smart_compile_and_export"](p, args.export)
            print(json.dumps({"compiled": result["result"].get("compiled"), "paths": result["paths"]},
                             ensure_ascii=False, default=str))
            if not result["result"].get("compiled") or not all(
                    Path(f).is_file() and Path(f).stat().st_size > 0 for f in result["paths"].values()):
                raise RuntimeError("Compile/export failed; stop here")
    finally:
        if file_hash(original) != fingerprint:
            raise RuntimeError("Source changed during check")
    return 0

if __name__ == "__main__":
    sys.exit(main())
