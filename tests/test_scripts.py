"""The cluster scripts, where they can be checked without a cluster."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_stopping_a_background_forward_frees_the_output(tmp_path: Path) -> None:
    kubectl = tmp_path / "kubectl"
    kubectl.write_text("#!/bin/sh\nexec sleep 20\n")
    kubectl.chmod(0o755)
    script = """
        source scripts/k8s/env.sh
        KUBECTL=$1
        forward_in_background service/x 1:2
        trap 'kill "$FORWARD_PID"' EXIT
        sleep 1
    """
    # Captured output is a pipe, like the demo window's `| tee`: it closes only once nothing
    # holds it, so a kubectl left running shows up as a timeout here.
    subprocess.run(  # noqa: S603 - our own script and a stand-in
        ["bash", "-c", script, "bash", str(kubectl)],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
        timeout=10,
    )


def test_no_script_backgrounds_a_forward_through_the_k_function() -> None:
    wrong = re.compile(r"^\s*k port-forward\b.*&\s*$", re.MULTILINE)
    found = [p.name for p in (ROOT / "scripts").rglob("*.sh") if wrong.search(p.read_text())]
    assert found == []
