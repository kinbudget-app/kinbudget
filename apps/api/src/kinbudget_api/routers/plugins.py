"""Plugins: list, add, test and remove the services Kinbudget uses."""

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from kinbudget_api.db import Db
from kinbudget_api.models import Adapter, Connection, Plugin, PluginKind
from kinbudget_api.routers.common import found
from kinbudget_api.schemas import PluginIn, PluginOut, PluginPatch, ProbeOut
from kinbudget_api.services import plugins, subscriptions

router = APIRouter(prefix="/api/plugins", tags=["plugins"])

# What a PATCH may change in the connection and the description of a plugin.
CONNECTION_FIELDS = ("namespace", "service", "scheme", "host", "port", "health_path")


def _probe_out(result: plugins.Probe) -> ProbeOut:
    return ProbeOut(
        reachable=result.reachable,
        ready=result.ready,
        job_types=result.job_types,
        error=result.error,
        http_status=result.http_status,
        found=result.found,
    )


def _builtin(custom_in_use: bool) -> PluginOut:
    endpoint = plugins.builtin_endpoint()
    return PluginOut(
        id=None,
        builtin=True,
        name="Gmail service",
        description="Reads the household mailbox.",
        kind=PluginKind.MAIL,
        connection=None,
        namespace=None,
        service=None,
        scheme=None,
        host=None,
        port=None,
        health_path="/health/ready",
        address=endpoint[0] if endpoint else None,
        has_key=bool(endpoint and endpoint[1]),
        adapter=None,
        enabled=endpoint is not None,
        in_use=endpoint is not None and not custom_in_use,
    )


def _out(item: Plugin) -> PluginOut:
    return PluginOut(
        id=item.id,
        builtin=False,
        name=item.name,
        description=item.description,
        kind=item.kind,
        connection=item.connection,
        namespace=item.namespace,
        service=item.service,
        scheme=item.scheme,
        host=item.host,
        port=item.port,
        health_path=item.health_path,
        address=plugins.base_url(item),
        has_key=bool(item.api_key),
        adapter=item.adapter,
        enabled=item.enabled,
        in_use=item.in_use and item.enabled,
    )


def _probe(
    target: plugins.Target, kind: PluginKind, adapter: Adapter | None, key: str | None, path: str
) -> plugins.Probe:
    """Test a plugin the way its kind is used: a subscriptions plugin by reading its list."""
    if kind == PluginKind.SUBSCRIPTIONS:
        return subscriptions.probe(target, adapter, key)
    return plugins.probe(target, key, path, kind)


def _allowed(target: plugins.Target) -> None:
    try:
        plugins.check_target(target)
    except plugins.PluginError as error:
        raise HTTPException(422, str(error)) from error


def _merged(item: Plugin, changes: dict[str, Any]) -> PluginIn:
    """The plugin as it would be after the change, checked by the same rules as a new one."""
    data: dict[str, Any] = {
        "name": item.name,
        "description": item.description,
        "kind": item.kind,
        "adapter": item.adapter,
        "connection": item.connection,
        **{field: getattr(item, field) for field in CONNECTION_FIELDS},
    }
    if "connection" in changes and changes["connection"] != item.connection:
        # Moving to the other way of reaching it: what only belonged to the old way is dropped.
        data["connection"] = changes["connection"]
        if changes["connection"] == Connection.ADDRESS:
            data["namespace"] = data["service"] = None
        else:
            data["host"] = None
    data.update(
        {
            k: v
            for k, v in changes.items()
            if k in {*CONNECTION_FIELDS, "name", "description", "adapter"}
        }
    )
    try:
        return PluginIn.model_validate(data)
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_context=False)) from error


@router.get("")
def list_plugins(session: Db) -> list[PluginOut]:
    items = list(session.scalars(select(Plugin).order_by(Plugin.name)))
    custom_in_use = any(item.in_use and item.enabled for item in items)
    return [_builtin(custom_in_use), *(_out(item) for item in items)]


@router.post("", status_code=201)
def create(body: PluginIn, session: Db) -> PluginOut:
    _allowed(body)
    if session.scalar(select(Plugin.id).where(Plugin.name == body.name)):
        raise HTTPException(409, "A plugin with this name already exists.")
    item = Plugin(**body.model_dump(), enabled=True, in_use=False)
    session.add(item)
    session.flush()
    return _out(item)


@router.post("/test")
def test_draft(body: PluginIn, session: Db, key_from: int | None = None) -> ProbeOut:
    """Try a plugin before it is saved. With key_from, an edit reuses that plugin's saved key."""
    key = body.api_key or None
    if key is None and key_from is not None:
        key = found(session, Plugin, key_from).api_key
    return _probe_out(_probe(body, body.kind, body.adapter, key, body.health_path or "/"))


@router.post("/builtin/test")
def test_builtin() -> ProbeOut:
    endpoint = plugins.builtin_endpoint()
    if endpoint is None:
        raise HTTPException(409, "The deployment has no Gmail service set up.")
    return _probe_out(plugins.probe_url(*endpoint, "/health/ready", PluginKind.MAIL))


@router.post("/{plugin_id}/test")
def test_saved(plugin_id: int, session: Db) -> ProbeOut:
    item = found(session, Plugin, plugin_id)
    return _probe_out(_probe(item, item.kind, item.adapter, item.api_key, item.health_path))


@router.patch("/{plugin_id}")
def update(plugin_id: int, body: PluginPatch, session: Db) -> PluginOut:
    item = found(session, Plugin, plugin_id)
    changes = body.model_dump(exclude_unset=True)
    for field in ("name", "connection", "port", "enabled", *CONNECTION_FIELDS):
        if (
            field in changes
            and changes[field] is None
            and field not in ("namespace", "service", "host")
        ):
            changes.pop(field)  # these cannot be cleared; the ones above are cleared by switching
    key = changes.get("api_key")
    if item.kind == PluginKind.OTHER and key:
        raise HTTPException(422, "This kind of plugin does not use an API key yet.")
    merged = _merged(item, changes)
    _allowed(merged)
    if merged.name != item.name and session.scalar(
        select(Plugin.id).where(Plugin.name == merged.name)
    ):
        raise HTTPException(409, "A plugin with this name already exists.")
    for field in ("name", "description", "connection", "adapter", *CONNECTION_FIELDS):
        setattr(item, field, getattr(merged, field))
    if "api_key" in changes:
        item.api_key = changes["api_key"] or None
    if changes.get("enabled") is not None:
        item.enabled = changes["enabled"]
    use = changes.get("in_use")
    if not item.enabled:
        item.in_use = False
    if use is True:
        if item.kind == PluginKind.OTHER:
            raise HTTPException(409, "This kind of plugin has no job in the app yet.")
        if not item.enabled:
            raise HTTPException(409, "Turn the plugin on before using it.")
        plugins.make_exclusive(session, item)
        item.in_use = True
    elif use is False:
        item.in_use = False
    try:
        session.flush()
    except IntegrityError as error:
        raise HTTPException(409, "Another plugin is already in use.") from error
    return _out(item)


@router.delete("/{plugin_id}", status_code=204)
def remove(plugin_id: int, session: Db) -> None:
    session.delete(found(session, Plugin, plugin_id))
