"""Interactive operator setup. Management tokens are never persisted."""

import getpass
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

from app.config import load_settings
from app.credentials.vault import MOUNT, ROLE, ROOT, Vault, VaultError

POLICY = f'''
path "{MOUNT}/data/{ROOT}/*" {{ capabilities = ["create", "update", "read"] }}
path "{MOUNT}/metadata/{ROOT}/*" {{ capabilities = ["read"] }}
path "{MOUNT}/metadata/{ROOT}" {{ capabilities = ["list"] }}
path "auth/token/renew-self" {{ capabilities = ["update"] }}
'''


def configure(vault, token):
    def call(method, path, payload=None):
        return vault.send(method, path, token=token, payload=payload)

    for _ in range(5):
        if "nexus/" in call("GET", "sys/audit"):
            break
        sleep(1)
    else:
        raise VaultError()
    if f"{MOUNT}/" not in call("GET", "sys/mounts"):
        call("POST", f"sys/mounts/{MOUNT}", {"type": "kv", "options": {"version": "2"}})
    call(
        "POST",
        f"{MOUNT}/config",
        {"cas_required": True, "max_versions": 20, "delete_version_after": "0s"},
    )
    if "approle/" not in call("GET", "sys/auth"):
        call("POST", "sys/auth/approle", {"type": "approle"})
    call("PUT", f"sys/policies/acl/{ROLE}", {"policy": POLICY})
    role = f"auth/approle/role/{ROLE}"
    call(
        "POST",
        role,
        {
            "bind_secret_id": True,
            "secret_id_ttl": "720h",
            "token_policies": [ROLE],
            "token_no_default_policy": True,
            "token_type": "service",
            "token_ttl": "5m",
            "token_max_ttl": "30m",
            "token_explicit_max_ttl": "30m",
        },
    )
    role_id = call("GET", f"{role}/role-id")["data"]["role_id"]
    path = Path(vault.settings.vault_identity)
    previous = json.loads(path.read_bytes()) if path.is_file() else {}
    issued = call("POST", f"{role}/secret-id", {})["data"]
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        name = file.name
        try:
            json.dump(
                {
                    "role_id": role_id,
                    "secret_id": issued["secret_id"],
                    "accessor": issued["secret_id_accessor"],
                },
                file,
            )
            file.flush()
            os.fsync(file.fileno())
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
    if previous.get("accessor"):
        vault.send(
            "POST",
            f"{role}/secret-id-accessor/destroy",
            token=token,
            payload={"secret_id_accessor": previous["accessor"]},
            allowed=(200, 204, 404),
        )


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit("Run vault configuration in an interactive terminal.")
    vault = Vault(load_settings())
    try:
        configure(vault, getpass.getpass("OpenBao operator token: "))
    except VaultError, OSError, ValueError, KeyError:
        sys.exit(
            "Vault configuration did not complete. Check the vault, operator permissions, and local storage."
        )
    finally:
        vault.close()
    print("Vault AppRole, versioned storage and audit logging are configured.")


if __name__ == "__main__":
    main()
