from pathlib import Path
from ssl import create_default_context
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID

import httpx2

from app.config import Settings

MOUNT = "nexus"
ROOT = "credentials"
ROLE = "nexus-app"


class VaultError(Exception):
    def __init__(self, status: int = 0):
        self.status = status


class Vault:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client: httpx2.Client | None = None
        self.lock = Lock()
        self.token: str | None = None
        self.expires = 0.0
        self.renew_at = 0.0

    def close(self):
        if self.client is not None:
            self.client.close()

    @property
    def enabled(self):
        settings = self.settings
        if (
            not settings.vault_url
            or not settings.vault_ca
            or not settings.vault_identity
        ):
            return False
        origin = urlsplit(settings.origin)
        return (
            settings.vault_mode == "production"
            and origin.scheme == "https"
            or settings.vault_mode == "synthetic"
            and origin.hostname in {"127.0.0.1", "localhost", "::1"}
        )

    def send(self, method, path, *, token=None, payload=None, allowed=(200, 204)):
        if not self.enabled:
            raise VaultError()
        try:
            if self.client is None:
                with self.lock:
                    if self.client is None:
                        url = urlsplit(self.settings.vault_url)
                        if (
                            url.scheme != "https"
                            or not url.hostname
                            or url.username
                            or url.password
                            or url.query
                            or url.fragment
                            or url.path not in {"", "/"}
                        ):
                            raise VaultError()
                        context = create_default_context(
                            cafile=str(self.settings.vault_ca)
                        )
                        self.client = httpx2.Client(
                            base_url=self.settings.vault_url,
                            verify=context,
                            trust_env=False,
                            follow_redirects=False,
                            timeout=httpx2.Timeout(3, connect=1, pool=1),
                            limits=httpx2.Limits(
                                max_connections=8, max_keepalive_connections=4
                            ),
                        )
            response = self.client.request(
                method,
                "/v1/" + path,
                json=payload,
                headers={"X-Vault-Token": token} if token else {},
            )
            if response.status_code not in allowed:
                raise VaultError(response.status_code)
            return response.json() if response.content else {}
        except httpx2.HTTPError, OSError, ValueError:
            raise VaultError() from None

    def _identity(self):
        try:
            import json

            identity = json.loads(Path(self.settings.vault_identity).read_bytes())
            return {"role_id": identity["role_id"], "secret_id": identity["secret_id"]}
        except OSError, KeyError, ValueError, TypeError:
            raise VaultError() from None

    def _save_token(self, result):
        try:
            issued = result["auth"]
            token, ttl = issued["client_token"], issued["lease_duration"]
            if (
                not isinstance(token, str)
                or not token
                or not isinstance(ttl, int)
                or ttl <= 0
            ):
                raise VaultError()
            now = monotonic()
            self.token, self.expires = token, now + ttl
            self.renew_at = now + ttl * 0.65
            return token
        except KeyError, TypeError:
            raise VaultError() from None

    def service_token(self):
        # The client is initialized before entering the token lock.
        if self.client is None:
            self.send("GET", "sys/health")
        with self.lock:
            now = monotonic()
            if self.token and now < self.expires:
                if now < self.renew_at:
                    return self.token
                try:
                    result = self.send(
                        "POST", "auth/token/renew-self", token=self.token
                    )
                    return self._save_token(result)
                except VaultError:
                    self.token = None
            self.token = None
            return self._save_token(
                self.send("POST", "auth/approle/login", payload=self._identity())
            )

    def request(self, method, path, *, payload=None, allowed=(200, 204)):
        token = self.service_token()
        try:
            return self.send(
                method, path, token=token, payload=payload, allowed=allowed
            )
        except VaultError as error:
            if error.status == 403:
                with self.lock:
                    if self.token == token:
                        self.token = None
                if method == "GET":
                    return self.send(
                        method, path, token=self.service_token(), allowed=allowed
                    )
            raise

    def status(self):
        if not self.enabled:
            return "disabled"
        try:
            health = self.send("GET", "sys/health", allowed=(200, 429, 501, 503))
            if health.get("initialized") is False:
                return "uninitialized"
            if health.get("sealed") is True:
                return "sealed"
            if not self.settings.vault_identity.is_file():
                return "unconfigured"
            self.request(
                "GET", f"{MOUNT}/metadata/{ROOT}/{UUID(int=0)}", allowed=(200, 404)
            )
            return "available"
        except VaultError:
            return "unavailable"

    def version(self, id: UUID):
        record = self.request(
            "GET", f"{MOUNT}/metadata/{ROOT}/{id}", allowed=(200, 404)
        )
        if not record or "data" not in record:
            return 0
        version = record["data"].get("current_version")
        if not isinstance(version, int) or version < 1:
            raise VaultError()
        return version

    def read(self, id: UUID, version: int):
        response = self.request("GET", f"{MOUNT}/data/{ROOT}/{id}?version={version}")
        try:
            result = response["data"]
            if result["metadata"]["version"] != version or not isinstance(
                result["data"]["values"], dict
            ):
                raise VaultError()
            return result["data"]
        except KeyError, TypeError:
            raise VaultError() from None

    def put(self, id: UUID, expected: int, operation: UUID, values):
        self.request(
            "POST",
            f"{MOUNT}/data/{ROOT}/{id}",
            payload={
                "options": {"cas": expected},
                "data": {"operation": str(operation), "values": values},
            },
        )

    def references(self):
        response = self.request(
            "GET", f"{MOUNT}/metadata/{ROOT}?list=true", allowed=(200, 404)
        )
        return set(response.get("data", {}).get("keys", []))
