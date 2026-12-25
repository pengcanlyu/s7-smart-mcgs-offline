"""Codex entry point for Smart200MCP: offline projects and dedicated working copies."""
import hashlib
import os
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

BASE = Path(__file__).resolve().parent
WORK = BASE / "work"
os.environ.setdefault("SMART200_EXE", r"C:\Program Files (x86)\Siemens\STEP 7-MicroWIN SMART\MWSmart.exe")
from smart200_mcp import server as upstream

app = MCPServer(
    "smart200-offline", version="0.6.0",
    instructions="Offline Micro/WIN SMART V2 only. Use smart_copy_project first. "
    "Do not overwrite originals. Reopen and verify full STL operands, symbols and unchanged blocks.",
)


def local_file(name: str, suffix: str) -> Path:
    p = Path(name)
    if (not p.is_absolute() or p.drive.upper() != WORK.drive.upper()
            or p.suffix.lower() != suffix or any(c in name for c in '\r\n|')):
        raise ToolError(f"Expected a local absolute {suffix} file on {WORK.drive}")
    path = p.resolve(strict=True)
    if path.drive.upper() != WORK.drive.upper() or path.suffix.lower() != suffix or not path.is_file():
        raise ToolError("Unexpected file location")
    return path


def working_copy(name: str) -> Path:
    p = local_file(name, ".smart")
    if (p.parent.parent != WORK or not p.parent.name.startswith("job-")
            or p.name != "working.smart" or p.stat().st_nlink != 1):
        raise ToolError("Only copies are allowed. Use smart_copy_project first; do not edit the original.")
    return p


def checked_name(value: str) -> str:
    if not re.fullmatch(r"[\w.-]{1,128}", value) or value.startswith("."):
        raise ToolError("Invalid block, symbol or address")
    return value


@app.tool()
def smart_copy_project(path: str) -> dict:
    """Make a separate local V2 disk copy, without opening the project or saving any open editor."""
    source = local_file(path, ".smart")
    with source.open("rb") as f:
        if f.read(4) != b"SH3\0":
            raise ToolError("Not a Micro/WIN SMART V2 project")
    WORK.mkdir(exist_ok=True)
    if WORK.resolve() != WORK:
        raise ToolError("Unexpected working root")
    target = Path(mkdtemp(dir=WORK, prefix="job-")) / "working.smart"
    shutil.copyfile(source, target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if digest != hashlib.sha256(source.read_bytes()).hexdigest():
        raise ToolError("Source changed during copy")
    return {"project_path": str(target), "source": str(source), "sha256": digest}


# The registered server is a separate allowlist, not the upstream all-tools server.
app.add_tool(upstream.smart_doctor)


def register_reader(fn):
    def read(path: str) -> dict:
        return fn(str(local_file(path, ".smart")))
    app.add_tool(read, name=fn.__name__, description=fn.__doc__)


for fn in (upstream.smart_probe, upstream.smart_analyze, upstream.smart_symbols,
           upstream.smart_function_blocks):
    register_reader(fn)


@app.tool()
def smart_compare(path_a: str, path_b: str) -> dict:
    """Compare symbols and function block counts, not complete STL equivalence."""
    return upstream.smart_compare(str(local_file(path_a, ".smart")), str(local_file(path_b, ".smart")))


@app.tool()
def smart_awl_analyze(awl_path: str) -> dict:
    """Inspect an offline AWL block; this is not a compiler."""
    return upstream.smart_awl_analyze(str(local_file(awl_path, ".awl")))


@app.tool()
def smart_overview(project_path: str) -> dict:
    """Read the block overview of a working copy using Micro/WIN."""
    return upstream.smart_overview(str(working_copy(project_path)))


@app.tool()
def smart_xref(project_path: str) -> dict:
    """Collect cross-references from a working copy. Read/write attribution is heuristic."""
    return upstream.smart_xref(str(working_copy(project_path)))


@app.tool()
def smart_compile_and_export(project_path: str, block_names: list[str]) -> dict:
    """Compile a working copy in Micro/WIN and export the named blocks to a fresh subdirectory."""
    project = working_copy(project_path)
    if not block_names:
        raise ToolError("Specify at least one block")
    names = [checked_name(name) for name in block_names]
    out = Path(mkdtemp(dir=project.parent, prefix="export-"))
    blocks = {name: str(out / f"block-{i}.awl") for i, name in enumerate(names)}
    return {"paths": blocks, "result": upstream.smart_compile_and_export(str(project), blocks)}


@app.tool()
def smart_validate_project(project_path: str, block_names: list[str]) -> dict:
    """Check named blocks of a local copy for invalid networks using Micro/WIN."""
    if not block_names:
        raise ToolError("Specify at least one block")
    return upstream.smart_validate_project(str(working_copy(project_path)),
                                           [checked_name(n) for n in block_names])


@app.tool()
def smart_edit_copy(project_path: str, awl_files: list[str], symbols: dict[str, str] | None = None) -> dict:
    """Import complete, single-SBR AWL files and compile/save only the offline working copy.
    An upstream pass does not verify operands. Independently compare the reopened export before use.
    """
    project = working_copy(project_path)
    files = [local_file(path, ".awl") for path in awl_files]
    if not files or any(not path.is_relative_to(project.parent) for path in files):
        raise ToolError("Put AWL inputs in the working copy directory")
    for path in files:
        text = upstream.autoflow._read(str(path))
        names = re.findall(r"(?m)^(?:SUBROUTINE|PROGRAM|ORGANIZATION|INTERRUPT)_BLOCK[ \t]+([^:\r\n]+):", text)
        if len(names) != 1 or not re.match(r"\A\s*SUBROUTINE_BLOCK[ \t]+[\w.-]+:SBR\d+\b", text):
            raise ToolError("Use one exported, named STL subroutine per file. Never import MAIN, OB1 or an entire project.")
        if len(re.findall(r"(?im)^\s*(?:SUBROUTINE|PROGRAM|ORGANIZATION|INTERRUPT)_BLOCK\b",text)) != 1:
            raise ToolError("Unexpected extra block")
        if not re.search(r"(?im)^END_SUBROUTINE_BLOCK\s*\Z", text):
            raise ToolError("Expected a complete STL subroutine ending")
        checked_name(names[0])
    mapping = {checked_name(k): checked_name(v) for k, v in (symbols or {}).items()}
    return upstream.smart_deploy([str(f) for f in files], project_path=str(project),
                                 symbols=mapping or None, open_after=False, verbose=True)


if __name__ == "__main__":
    app.run()
