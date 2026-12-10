"""Source-level guards that Direct Mode and the linter CANNOT enforce. Run over every contract in contracts/."""
import json
import re
from pathlib import Path

import pytest

CONTRACTS = sorted(Path("contracts").glob("*.py"))
V04_RUNNER = "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0"


def genvm_runner_header(code: str):
    """Python port of GenVM's loader (executor/src/runners/parse.rs::code_to_archive_from_text):
    EVERY consecutive leading line starting with '#' is taken; the first is the version if it starts with 'v';
    all others are concatenated WITHOUT separator and parsed as the runner JSON. A non-'#' line (blank) ends it."""
    start = next((c for c in ("//", "#", "--") if code.startswith(c)), None)
    if start is None:
        raise ValueError("absent_runner_comment")
    version, comment, first = "", "", True
    for line in code.splitlines():
        if not line.startswith(start):
            break
        line = line[len(start):]
        if first:
            first = False
            if line.strip().startswith("v"):
                version += line
            else:
                comment += line
        else:
            comment += line
    return version.strip(), comment


def test_there_is_at_least_one_contract():
    assert CONTRACTS


@pytest.mark.parametrize("path", CONTRACTS, ids=lambda p: p.name)
def test_runner_header_parses_to_exactly_the_pinned_runner(path):
    code = path.read_text(encoding="utf-8")
    version, text = genvm_runner_header(code)
    assert version == "v0.4.0"
    runner = json.loads(text)                                  # a comment glued under the header breaks THIS
    assert "Depends" in runner or "Seq" in runner
    assert ":latest" not in text and ":test" not in text
    assert code.split("\n")[2 if "Seq" not in runner else code.split("\n").index("")] == ""


@pytest.mark.parametrize("path", CONTRACTS, ids=lambda p: p.name)
def test_file_bytes_cannot_hide_the_header(path):
    raw = path.read_bytes()
    assert raw.startswith(b"# v0.4.0\n")                      # no BOM, no leading blank line
    assert b"\r" not in raw                                    # CRLF would leak into the concatenated runner text


@pytest.mark.parametrize("path", CONTRACTS, ids=lambda p: p.name)
def test_only_the_sandboxed_nondet_api_and_no_legacy_names(path):
    code = "\n".join(l for l in path.read_text().splitlines() if not l.strip().startswith("#"))
    assert not re.search(r"gl\.vm\.run_nondet\(", code), "v0.4: plain run_nondet is the UNSANDBOXED variant"
    assert "run_nondet_unsafe" not in code
    for legacy in ("allow_storage", "from genlayer import *", "gl.Contract", "response_format=\"json\""):
        assert legacy not in code, legacy


@pytest.mark.parametrize("path", CONTRACTS, ids=lambda p: p.name)
def test_one_contract_class_with_an_undecorated_constructor(path):
    code = path.read_text()
    assert len(re.findall(r"\(gl\.contract\.Contract\)", code)) == 1
    assert re.search(r"def __init__\(self[,)]", code)
    assert not re.search(r"@gl\.public[^\n]*\n\s*def __init__", code)
