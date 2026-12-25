"""Plugins are services Kinbudget can use. Two ways to reach one:

  cluster  a Service in this cluster, by namespace, service name and port
  address  another computer, or Docker, on the home network, by host and port

Nothing is ever typed in as a URL. The address is built here from validated parts, and an address
must be on the home network, never on the internet, so a plugin cannot be used to make this app
call an outside host or a cloud metadata service.
"""

import ipaddress
import socket
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from kinbudget_api.config import get_settings
from kinbudget_api.models import Connection, Plugin, PluginKind

RESERVED_NAMESPACES = {"kube-system", "kube-public", "kube-node-lease"}


class PluginError(ValueError):
    """The change is not allowed."""


class Target(Protocol):
    """What it takes to reach a plugin. A saved Plugin and a form being filled in both have it."""

    @property
    def connection(self) -> Connection: ...
    @property
    def namespace(self) -> str | None: ...
    @property
    def service(self) -> str | None: ...
    @property
    def scheme(self) -> str: ...
    @property
    def host(self) -> str | None: ...
    @property
    def port(self) -> int: ...


@dataclass
class Probe:
    reachable: bool
    ready: bool = False
    job_types: list[str] = field(default_factory=list)
    error: str | None = None
    http_status: int | None = None
    found: int | None = None  # subscriptions plugins: how many subscriptions it lists


def base_url(target: Target) -> str:
    if target.connection == Connection.CLUSTER:
        return f"http://{target.service}.{target.namespace}.svc.cluster.local:{target.port}"
    host = target.host or ""
    return f"{target.scheme}://{'[' + host + ']' if ':' in host else host}:{target.port}"


def _resolve(host: str) -> list[str]:
    try:
        return [str(info[4][0]) for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except OSError as error:
        raise PluginError("This address cannot be found.") from error


def _on_home_network(text: str) -> bool:
    ip = ipaddress.ip_address(text.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    # Private, loopback and shared (Tailscale) ranges are fine. Public addresses are not, and
    # neither are link-local ones, where cloud metadata services live.
    return not (ip.is_global or ip.is_link_local or ip.is_unspecified or ip.is_multicast)


def check_host(host: str) -> None:
    """Every address the name points at must be on the home network."""
    try:
        ipaddress.ip_address(host)
        found = [host]
    except ValueError:
        found = _resolve(host)
    if not found or not all(_on_home_network(ip) for ip in found):
        raise PluginError("Only addresses on your own network can be added, not the internet.")


def check_target(target: Target) -> None:
    if target.connection == Connection.ADDRESS:
        check_host(target.host or "")
    elif target.namespace in RESERVED_NAMESPACES:
        raise PluginError("This namespace belongs to Kubernetes itself.")


def _client() -> httpx.Client:
    # No redirects: an answer must come from the service itself.
    return httpx.Client(timeout=3, follow_redirects=False)


def http_client() -> httpx.Client:
    """The client every call to a plugin goes through."""
    return _client()


def unreachable(error: httpx.HTTPError) -> Probe:
    if "CERTIFICATE" in str(error).upper():
        return Probe(
            reachable=False,
            error="Its certificate is not trusted. Use http, or its cluster name.",
        )
    return Probe(reachable=False, error="The service cannot be reached.")


def probe_url(url: str, key: str | None, health_path: str, kind: PluginKind) -> Probe:
    """Ask a service if it is up, and for a mail plugin which jobs it offers. Never raises."""
    headers = {"X-Api-Key": key} if key else {}
    try:
        with http_client() as client:
            first = client.get(url + health_path)
            if kind == PluginKind.OTHER:
                # Nothing is known of what it serves. Any answer shows it is there.
                return Probe(
                    reachable=True, ready=first.status_code < 400, http_status=first.status_code
                )
            answer = client.get(url + "/api/job-types", headers=headers)
    except httpx.HTTPError as error:
        return unreachable(error)
    ready = first.status_code == 200
    if answer.status_code in (401, 403, 503):
        return Probe(reachable=True, ready=ready, error="The service asks for an API key.")
    try:
        types = answer.json() if answer.status_code == 200 else None
    except ValueError:
        types = None
    if not isinstance(types, list) or not all(isinstance(item, str) for item in types):
        return Probe(reachable=True, ready=ready, error="This does not look like a plugin.")
    return Probe(reachable=True, ready=ready, job_types=sorted(types))


def probe(target: Target, key: str | None, health_path: str, kind: PluginKind) -> Probe:
    try:
        check_target(target)
    except PluginError as error:
        return Probe(reachable=False, error=str(error))
    return probe_url(base_url(target), key, health_path, kind)


def builtin_endpoint() -> tuple[str, str | None] | None:
    settings = get_settings()
    if not settings.gmail_service_url:
        return None
    return settings.gmail_service_url, settings.gmail_service_key


def in_use(session: Session, kind: PluginKind) -> Plugin | None:
    return session.scalar(
        select(Plugin).where(Plugin.kind == kind, Plugin.in_use.is_(True), Plugin.enabled.is_(True))
    )


def endpoint(session: Session, kind: PluginKind) -> tuple[str, str | None] | None:
    """Where to reach the plugin in use for a kind: the one chosen in the app, else the built-in.

    Raises PluginError if the chosen plugin's address is no longer allowed, for example a name
    that now points outside the home network.
    """
    plugin = in_use(session, kind)
    if plugin:
        check_target(plugin)
        return base_url(plugin), plugin.api_key
    return builtin_endpoint() if kind == PluginKind.MAIL else None


def make_exclusive(session: Session, plugin: Plugin) -> None:
    """Only one plugin of a kind is in use: switching one on switches the others off."""
    session.execute(
        update(Plugin)
        .where(Plugin.kind == plugin.kind, Plugin.id != plugin.id)
        .values(in_use=False)
    )
