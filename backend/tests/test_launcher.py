import os
import subprocess
from pathlib import Path


def test_launcher_ignores_inherited_compose_and_test_database_settings(tmp_path):
    launcher = Path(__file__).resolve().parents[2] / "nexus"
    local = tmp_path / "nexus"
    local.write_bytes(launcher.read_bytes())
    (tmp_path / ".env").write_text("# normal environment\n")
    explicit = tmp_path / "isolated.env"
    explicit.write_text("# synthetic environment\n")
    docker = tmp_path / "docker"
    docker.write_text("""#!/bin/bash
if [[ $1 == info || $2 == version ]]; then exit 0; fi
printf '%s\n' "$@" "${NEXUS_DB_PASSWORD:-unset}" "${COMPOSE_PROJECT_NAME:-unset}" "${NEXUS_PORT:-unset}"
""")
    docker.chmod(0o700)
    state = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "NEXUS_DB_PASSWORD": "synthetic wrong password",
        "COMPOSE_PROJECT_NAME": "wrong-project",
        "NEXUS_PORT": "18086",
    }

    def launch(*args):
        return subprocess.run(
            ["bash", str(local), *args], env=state, capture_output=True, text=True
        )

    normal = launch("recover")
    assert normal.returncode == 0
    assert normal.stdout.splitlines()[:5] == [
        "compose",
        "--env-file",
        ".env",
        "-p",
        "nexus",
    ]
    assert normal.stdout.splitlines()[-3:] == ["unset", "unset", "unset"]
    test = launch("--test", "nexus-test-isolated", str(explicit), "recover")
    assert test.returncode == 0
    assert test.stdout.splitlines()[:5] == [
        "compose",
        "--env-file",
        str(explicit),
        "-p",
        "nexus-test-isolated",
    ]
    assert test.stdout.splitlines()[-3:] == ["unset", "unset", "unset"]
    assert (
        launch(
            "--test", "nexus-test-isolated", str(tmp_path / ".env"), "recover"
        ).returncode
        == 2
    )
