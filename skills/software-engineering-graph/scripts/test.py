"""Run native graph tests in disposable repositories outside the checkout."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


sys.dont_write_bytecode = True
from native import target_dir


def main():
    skill = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="graph-tests-") as scratch:
        root = Path(scratch).resolve()
        fixtures = root / "fixtures"
        fixtures.mkdir()
        (root / "parity").mkdir()
        env = dict(os.environ, GRAPH_RUST_RUN_ARTIFACT_ROOT=str(root),
                   GRAPH_TEST_PYTHON=sys.executable, CODEX_HOME=str(root / "offline"),
                   TEMP=str(fixtures), TMP=str(fixtures), TMPDIR=str(fixtures))
        env.setdefault("CARGO_TARGET_DIR", str(target_dir()))
        env.pop("GRAPH_RUST_TEST_EVIDENCE_ROOT", None)
        env.pop("GRAPH_RUST_HELPER_BINARY", None)
        return subprocess.run(["cargo", "test", "--locked", "--no-fail-fast", *sys.argv[1:]],
                              cwd=skill, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
