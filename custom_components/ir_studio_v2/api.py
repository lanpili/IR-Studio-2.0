"""Admin panel and shared-library send action."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

import voluptuous as vol
import yaml
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.service import async_register_admin_service

from .backup import BackupView
from .const import DOMAIN, MAX_IMPORT_BYTES, NAME, VERSION
from .formats import smartir_commands
from .groups import (
    available_name,
    get_group,
    group_commands,
    group_for_name,
    guard_delete,
    label,
    name_key,
    new_group,
    put_command,
    require_command,
    resolve_group,
)
from .imports import preview
from .library import BUNDLED_ID, MAX_CATALOGS, MAX_COMMANDS, import_document
from .matching import catalog_signals
from .runtime import CHANGED
from .signals import Signal
from .virtual import KINDS, REQUIRED_ACTIONS, action_commands, mapped_actions

STATIC = f"/{DOMAIN}_assets"
ID = vol.All(str, vol.Match(r"^[0-9a-f]{32}$"))
COMMAND_REFERENCE = vol.All(str, vol.Length(min=1, max=201))


async def register(hass):
    for command in (state, subscribe, mutate, export_library):
        websocket_api.async_register_command(hass, command)
    hass.http.register_view(BackupView(get_studio, virtual_record))
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC, str(Path(__file__).parent / "panel"), False)]
    )

    async def send_action(call):
        entity_id = call.data["entity_id"]
        registry = er.async_get(hass)
        entry = registry.async_get(entity_id)
        studio = get_studio(hass)
        if (
            entry is None
            or entry.platform != DOMAIN
            or entry.disabled
            or not hass.states.get(entity_id)
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="device_unavailable"
            )
        key = entry.unique_id
        record = studio.library.data["virtual"].get(key)
        if not record or call.data["action"] not in mapped_actions(
            studio.library.data, record
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_unavailable"
            )
        emitter = registry.async_get_entity_id(
            "infrared", DOMAIN, record["device"] + "_emitter"
        )
        if not emitter:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="emitter_unavailable"
            )
        if user_id := call.context.user_id:
            user = await hass.auth.async_get_user(user_id)
            if (
                not user
                or not user.is_active
                or not all(
                    user.permissions.check_entity(e, POLICY_CONTROL)
                    for e in (entity_id, emitter)
                )
            ):
                raise Unauthorized()
        if studio.library.data["virtual"].get(key) != record:
            raise HomeAssistantError("device_unavailable")
        await virtual_action(
            studio, {"id": key, "action": call.data["action"]}, call.context
        )

    hass.services.async_register(
        DOMAIN,
        "send_action",
        send_action,
        schema=vol.Schema(
            {
                vol.Required("entity_id"): cv.entity_id,
                vol.Required("action"): COMMAND_REFERENCE,
            }
        ),
    )

    async def send(call):
        await send_saved(get_studio(hass), call.data, call.context)

    async_register_admin_service(
        hass,
        DOMAIN,
        "send",
        send,
        vol.Schema(
            {vol.Required("device"): ID, vol.Required("command"): COMMAND_REFERENCE}
        ),
    )


@callback
def add_panel(hass):
    frontend.add_extra_js_url(hass, f"{STATIC}/remote.js?v={VERSION}")
    frontend.async_register_built_in_panel(
        hass,
        "custom",
        sidebar_title=NAME,
        sidebar_icon="mdi:remote",
        frontend_url_path=DOMAIN,
        require_admin=True,
        config={
            "_panel_custom": {
                "name": "ir-studio-v2-panel",
                "embed_iframe": False,
                "module_url": f"{STATIC}/panel.js?v={VERSION}",
            }
        },
    )


def get_studio(hass):
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise HomeAssistantError("studio_unavailable")


def exported(data, group=None):
    if group is not None:
        return {
            "format": DOMAIN,
            "version": 2,
            "groups": {group: get_group(data, group)},
            "commands": group_commands(data, group),
            "catalogs": {},
        }
    return {
        "format": DOMAIN,
        "version": 2,
        "groups": data["groups"],
        "commands": data["commands"],
        "catalogs": data["catalogs"],
        "catalog_sources": data.get("catalog_sources", {}),
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/state"})
@websocket_api.require_admin
@websocket_api.async_response
async def state(hass, connection, msg):
    studio = get_studio(hass)
    data = studio.library.data
    connection.send_result(
        msg["id"],
        {
            "connected": studio.connected,
            "networks": studio.networks,
            "devices": [
                {
                    "id": device.key,
                    "name": device.name,
                    "network": device.network,
                    "address": device.address,
                    "model": device.model,
                    "present": device.present,
                    "available": studio.available(device),
                    "send": bool(device.emitter),
                    "learn": device.can_learn,
                    "learning": device.cancel_timer is not None,
                    "learned": device.learned is not None,
                    "capture": device.capture,
                    "deadline": device.deadline,
                    "timed_out": device.timed_out,
                    "excluded": device.key in data["excluded"],
                    "last_send": studio.last_send.get(device.key),
                }
                for device in studio.blaster.values()
            ],
            "groups": [
                {"id": key, "name": name} for key, name in data["groups"].items()
            ],
            "commands": [
                {
                    "id": key,
                    "name": value["name"],
                    "group": data["groups"][value["group"]],
                    "group_id": value["group"],
                }
                for key, value in data["commands"].items()
            ],
            "catalogs": [
                {
                    "id": key,
                    "name": value["name"],
                    "source": data["catalog_sources"].get(key),
                    "swings": value.get("swings", []),
                }
                for key, value in studio.catalogs.items()
            ],
            "virtual": data["virtual"],
        },
    )


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@websocket_api.require_admin
@websocket_api.async_response
async def subscribe(hass, connection, msg):
    @callback
    def changed():
        connection.send_event(msg["id"], {})

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, CHANGED, changed
    )
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/export", vol.Optional("group"): ID}
)
@websocket_api.require_admin
@websocket_api.async_response
async def export_library(hass, connection, msg):
    try:
        result = exported(get_studio(hass).library.data, msg.get("group"))
    except ValueError as err:
        connection.send_error(msg["id"], "studio_error", str(err))
    else:
        connection.send_result(msg["id"], result)


async def send_saved(studio, data, context):
    collection = studio.library.data
    command = collection["commands"].get(data["command"])
    if command is None and isinstance(data["command"], str):
        target = name_key(data["command"])
        matches = [
            item
            for item in collection["commands"].values()
            if name_key(f"{collection['groups'][item['group']]}.{item['name']}")
            == target
        ]
        if len(matches) == 1:
            command = matches[0]
    if command is None:
        raise HomeAssistantError("command_unavailable")
    return await studio.send(
        data["device"], Signal.from_dict(command["signal"]), context
    )


def fit_library(data):
    if len(data["commands"]) > MAX_COMMANDS or len(data["catalogs"]) > MAX_CATALOGS:
        raise ValueError("library_limit")
    if (
        len(json.dumps(exported({**data, "catalogs": {}}), ensure_ascii=False).encode())
        > MAX_IMPORT_BYTES
    ):
        raise ValueError("library_limit")


def captured(studio, data):
    device = studio.blaster.get(data["device"])
    if device is None or device.learned is None:
        raise ValueError("nothing_learned")
    if "capture" in data and device.capture != data["capture"]:
        raise ValueError("nothing_learned")
    return device.learned


async def read_capture(studio, data, _context):
    return captured(studio, data)


async def test_learned(studio, data, context):
    return await studio.send(
        data["emitter"], Signal.from_dict(captured(studio, data)), context
    )


async def save_learned(studio, data, _context):
    signal = captured(studio, data)
    key = uuid4().hex

    def edit(library):
        group = resolve_group(library, data["group"])
        put_command(library, key, group, data["name"], signal)
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return key


async def relearn_command(studio, data, _context):
    signal = captured(studio, data)

    def edit(library):
        require_command(library, data["command"])["signal"] = signal
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()


async def update_command(studio, data, _context):
    def edit(library):
        command = require_command(library, data["command"])
        group = resolve_group(library, data["group"])
        put_command(library, data["command"], group, data["name"], command["signal"])
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()


async def copy_command(studio, data, _context):
    key = uuid4().hex

    def edit(library):
        command = require_command(library, data["command"])
        put_command(library, key, data["group"], data["name"], command["signal"])
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return key


async def edit_group(studio, data, _context):
    key = data.get("group") or uuid4().hex
    name = label(data["name"])

    def edit(library):
        if existing := group_for_name(library, name):
            if existing != key or ("group" not in data):
                raise ValueError("group_exists")
        if "group" in data:
            get_group(library, key)
            library["groups"][key] = name
        else:
            new_group(library, name, key=key)
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return key


async def copy_group(studio, data, _context):
    key = uuid4().hex

    def edit(library):
        get_group(library, data["group"])
        new_group(library, data["name"], key=key)
        for command in group_commands(library, data["group"]).values():
            put_command(library, uuid4().hex, key, command["name"], command["signal"])
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return key


async def delete_group(studio, data, _context):
    def edit(library):
        key = data["group"]
        get_group(library, key)
        commands = group_commands(library, key)
        guard_delete(library, commands.keys())
        if any(item.get("group") == key for item in library["virtual"].values()):
            raise ValueError("group_in_use")
        for command in commands:
            del library["commands"][command]
        del library["groups"][key]

    await studio.library.change(edit)
    studio.changed()


async def delete_command(studio, data, _context):
    def edit(library):
        guard_delete(library, {data["command"]})
        library["commands"].pop(data["command"], None)

    await studio.library.change(edit)
    studio.changed()


def inspect_file(source, filename):
    if len(source.encode()) > MAX_IMPORT_BYTES:
        raise ValueError("import_too_large")
    source = source.lstrip("\ufeff \r\n\t")
    try:
        if source.startswith("{"):
            doc = json.loads(source)
            if doc.get("format") == DOMAIN or "supportedController" in doc:
                parsed = parse_upload(source)
                if isinstance(parsed, dict):
                    return {
                        "format": "IR Studio / SmartIR",
                        "native": True,
                        "rows": [
                            {
                                "name": item["name"],
                                "frequency": item["signal"]["modulation"],
                            }
                            for item in parsed["commands"].values()
                        ],
                        "catalogs": [
                            item["name"] for item in parsed["catalogs"].values()
                        ],
                    }
                name, codes = parsed
                return dict(
                    format="SmartIR",
                    group=name,
                    brand=name,
                    model=str(doc.get("supportedModels", ""))[:100],
                    kind="remote",
                    rows=[dict(name=k, signal=v) for k, v in codes.items()],
                )
        return preview(source, filename)
    except (
        yaml.YAMLError,
        RecursionError,
        AttributeError,
        TypeError,
        KeyError,
        OverflowError,
    ) as err:
        raise ValueError(f"Invalid document: {str(err)[:160]}") from err


async def test_import(studio, data, context):
    return await studio.send(data["device"], Signal.from_dict(data["signal"]), context)


async def preview_file(studio, data, _context):
    result = await studio.hass.async_add_executor_job(
        inspect_file, data["source"], data["filename"]
    )
    return {**result, "revision": studio.library.revision}


async def commit_import(studio, data, _context):
    target = data.get("target")
    key = data.get("existing") or uuid4().hex

    def edit(library):
        if data["revision"] != studio.library.revision:
            raise ValueError("backup_preview_changed")
        old = library["virtual"].get(key)
        if data.get("existing") and not old:
            raise ValueError("device_unavailable")
        actions = dict((old or {}).get("actions", {}))
        buttons = set((old or {}).get("button_ids", {}))
        if target and not old and len(library["virtual"]) >= 100:
            raise ValueError("device_limit")
        seen = set()
        mapped = set()
        for row in data["rows"]:
            name = label(row["name"])
            group_name = label(row["group"])
            group = group_for_name(library, group_name) or new_group(
                library, group_name
            )
            identity = (group, name_key(name))
            if identity in seen:
                raise ValueError(f"{group_name}.{name}: command_exists")
            seen.add(identity)
            current = next(
                (
                    uid
                    for uid, item in group_commands(library, group).items()
                    if name_key(item["name"]) == identity[1]
                ),
                None,
            )
            if current and not row["overwrite"]:
                raise ValueError(f"{group_name}.{name}: command_exists")
            uid = current or uuid4().hex
            put_command(
                library, uid, group, name, Signal.from_dict(row["signal"]).as_dict()
            )
            if target or old:
                action = label(row["action"] or "button:" + name)
                if action in mapped or (
                    action in actions
                    and actions[action] != uid
                    and not row["overwrite"]
                ):
                    raise ValueError(f"{action}: mapping_conflict")
                mapped.add(action)
                actions[action] = uid
                if row.get("button"):
                    buttons.add(action)
        if target or old:
            library["virtual"][key] = virtual_record(
                studio,
                library,
                key,
                {**(old or target), "actions": actions, "buttons": list(buttons)},
                old,
            )
        fit_library(library)

    await studio.library.change(edit, verify=True)
    if target or data.get("existing"):
        record = studio.library.data["virtual"][key]
        if not data.get("existing") and record["kind"] != "button":
            studio.platforms[record["kind"]](key, record)
        studio.platforms["buttons"](key, record)
    studio.changed()
    return {
        "commands": len(data["rows"]),
        "id": key if target or data.get("existing") else None,
    }


async def import_library(studio, data, _context):
    document = await studio.hass.async_add_executor_job(parse_upload, data["source"])
    if isinstance(document, tuple):
        name, commands = document
        group = await store_remote_group(
            studio, data.get("name") or name, commands, data.get("group")
        )
        return {"commands": len(commands), "catalogs": 0, "group": group}

    def edit(library):
        mapping = {}
        target = data.get("group")
        if target is not None:
            get_group(library, target)
            if len(document["groups"]) != 1 or document["catalogs"]:
                raise ValueError("invalid_import")
        for key, name in document["groups"].items():
            existing = group_for_name(library, name)
            if target:
                mapping[key] = target
            elif key in library["groups"]:
                if library["groups"][key] != name:
                    raise ValueError("import_conflict")
                mapping[key] = key
            else:
                mapping[key] = existing or new_group(library, name, key=key)
        for key, item in document["commands"].items():
            wanted = {**item, "group": mapping[item["group"]]}
            if key in library["commands"] and library["commands"][key] != wanted:
                if target is None:
                    raise ValueError("import_conflict")
                key = uuid4().hex
            put_command(library, key, wanted["group"], wanted["name"], wanted["signal"])
        for key, item in document["catalogs"].items():
            if key in library["catalogs"] and library["catalogs"][key] != item:
                raise ValueError("import_conflict")
            library["catalogs"][key] = item
        for key, source in document.get("catalog_sources", {}).items():
            library["catalog_sources"][key] = source
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return {kind: len(document[kind]) for kind in ("commands", "catalogs")}


async def delete_catalog(studio, data, _context):
    def edit(library):
        if any(
            data["catalog"] == item.get("catalog")
            for item in library["virtual"].values()
        ):
            raise ValueError("catalog_in_use")
        library["catalogs"].pop(data["catalog"], None)
        library["catalog_sources"].pop(data["catalog"], None)

    await studio.library.change(edit)
    studio.changed()


def parse_upload(source):
    if len(source.encode()) > MAX_IMPORT_BYTES:
        raise ValueError("import_too_large")
    source = source.lstrip("\ufeff \t\r\n")
    try:
        raw = json.loads(source) if source.startswith("{") else {}
    except (ValueError, RecursionError) as err:
        raise ValueError("invalid_import") from err
    if not (
        "supportedController" in raw
        or str(raw.get("format", "")).startswith("ir_studio")
    ):
        result = inspect_file(
            source, "Flipper" if source.startswith("Filetype:") else "Remote"
        )
        commands = {}
        for row in result["rows"]:
            if "error" in row:
                raise ValueError(f"{row['name']}: {row['error']}")
            if row["name"] in commands:
                raise ValueError("command_exists")
            commands[row["name"]] = row["signal"]
        return result["group"], commands
    if (
        isinstance(raw, dict)
        and "supportedController" in raw
        and "minTemperature" not in raw
    ):
        return str(raw.get("manufacturer") or "SmartIR")[:100], smartir_commands(raw)
    return import_document(source)


async def store_remote_group(studio, name, commands, target=None):
    key = target or uuid4().hex

    def edit(library):
        if target is None:
            taken = {name_key(value) for value in library["groups"].values()}
            new_group(library, available_name(label(name), taken), key=key)
        for name_value, signal in commands.items():
            put_command(library, uuid4().hex, key, name_value, signal)
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return key


async def catalog_search(studio, data, _context):
    return await studio.profiles.search(
        data.get("query", ""), data.get("kind", ""), data.get("offset", 0)
    )


async def catalog_match(studio, data, _context):
    captures = [Signal.from_dict(signal).as_dict() for signal in data["captures"]]
    local = (
        {
            source: studio.catalogs[key]
            for key, source in studio.library.data["catalog_sources"].items()
            if key in studio.catalogs
        }
        if data["climate"]
        else {}
    )
    return await studio.profiles.match(
        captures,
        climate=data["climate"],
        local=local,
        detailed=data.get("detailed", False),
    )


def cached_profile(studio, key):
    return next(
        (
            studio.catalogs[catalog]
            for catalog, source in studio.library.data["catalog_sources"].items()
            if source == key and catalog in studio.catalogs
        ),
        None,
    )


async def catalog_preview(studio, data, context):
    key = data.get("profile")
    catalog = data.get("catalog")
    if catalog is not None:
        profile = studio.catalogs.get(catalog)
        if profile is None:
            raise ValueError("invalid_catalog")
    elif key is not None:
        profile = cached_profile(studio, key)
    else:
        raise ValueError("invalid_catalog")
    if profile is None:
        row, profile = await studio.profiles.download(key)
        climate = row["kind"] == "climate"
    else:
        climate = True
    commands = dict(catalog_signals(profile)) if climate else profile
    action = data.get("action", "off" if climate else next(iter(commands)))
    if action == "sample" and climate:
        action = next(key for key in commands if key != "off")
    if action not in commands:
        raise ValueError("command_unavailable")
    result = await studio.send(
        data["device"], Signal.from_dict(commands[action]), context
    )
    return {**result, "action": action}


async def catalog_install(studio, data, _context):
    key = data["profile"]
    catalog_id = uuid5(NAMESPACE_URL, f"{DOMAIN}/catalog/{key}").hex
    if not data.get("refresh") and catalog_id in studio.catalogs:
        return {"catalog": catalog_id}
    row, profile = await studio.profiles.download(
        key, refresh=data.get("refresh", False)
    )
    if row["kind"] != "climate":
        name = data.get("name") or f"{row['brand']} {row['models'][0]}"[:100]
        return {"group": await store_remote_group(studio, name, profile)}

    def edit(library):
        library["catalogs"][catalog_id] = profile
        library["catalog_sources"][catalog_id] = key
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return {"catalog": catalog_id}


def virtual_record(studio, library, key, data, old):
    name, device, kind = label(data["name"]), data["device"], data["kind"]
    if old is None or old["device"] != device:
        blaster = studio.blaster.get(device)
        if (
            blaster is None
            or not blaster.present
            or not blaster.emitter
            or device in library["excluded"]
        ):
            raise ValueError("emitter_unavailable")
    if old is not None and old["kind"] != kind:
        raise ValueError("device_type_immutable")
    record = {"name": name, "device": device, "kind": kind}
    if subtype := data.get("subtype"):
        if subtype not in {
            "cover": {"curtain", "blind"},
            "media_player": {"tv", "speaker", "receiver", "projector"},
        }.get(kind, set()):
            raise ValueError("invalid_device_type")
        record["subtype"] = subtype
    if group := data.get("group"):
        get_group(library, group)
        record["group"] = group
    if kind == "climate":
        if (
            data.get("catalog") != BUNDLED_ID
            and data.get("catalog") not in library["catalogs"]
        ):
            raise ValueError("invalid_catalog")
        record["catalog"] = data["catalog"]
    actions = dict(data.get("actions", {}))
    actions.update(
        {action: data[action] for action in ("open", "close", "stop") if action in data}
    )
    clean = {}
    aliases = set()
    for name_value, identifier in actions.items():
        valid = label(name_value)
        alias = name_key(valid)
        if alias in aliases:
            raise ValueError("command_exists")
        require_command(library, identifier)
        aliases.add(alias)
        clean[valid] = identifier
    if not REQUIRED_ACTIONS.get(kind, set()) <= clean.keys() and not (
        kind == "fan"
        and "power_toggle" in clean
        and not {"on", "off"}.intersection(clean)
    ):
        raise ValueError("command_unavailable")
    if not clean and kind in {"button", "media_player"}:
        raise ValueError("command_unavailable")
    if clean or kind != "climate":
        record["actions"] = clean
    if kind in {"remote", "custom"} and not action_commands(library, record):
        raise ValueError("command_unavailable")
    previous = (old or {}).get("button_ids", {})
    if kind == "thermal":
        if (
            not {
                "power_toggle",
                "cool",
                "fan_up",
                "fan_down",
                "temperature_up",
                "temperature_down",
            }
            <= clean.keys()
        ):
            raise ValueError("thermal_required")
        if data.get("buttons") or data.get("button_ids"):
            raise ValueError("thermal_single")
        if sensor := data.get("sensor"):
            if not isinstance(sensor, str) or not sensor.startswith("sensor."):
                raise ValueError("invalid_sensor")
            record["sensor"] = cv.entity_id(sensor)
        if data.get("homekit_modes") is True:
            record["homekit_modes"] = True
        if data.get("heat_step") is True:
            record["heat_step"] = True
    buttons = list(clean) if kind == "button" else data.get("buttons", list(previous))
    if set(previous).difference(buttons) and not data.get("confirm_remove"):
        raise ValueError("confirm_remove")
    if not set(buttons).issubset(clean):
        raise ValueError("command_unavailable")
    if buttons:
        remaining = {name: uid for name, uid in previous.items() if name not in buttons}
        button_ids = {}
        for action in buttons:
            if action in previous:
                button_ids[action] = previous[action]
                continue
            prior = [
                name for name in remaining if old["actions"][name] == clean[action]
            ]
            button_ids[action] = (
                remaining.pop(prior[0]) if len(prior) == 1 else uuid4().hex
            )
        record["button_ids"] = button_ids
    return record


async def save_virtual(studio, data, _context):
    key = data.get("id") or uuid4().hex
    changed_emitter = False

    def edit(library):
        nonlocal changed_emitter
        old = library["virtual"].get(key)
        if old is None and ("id" in data or len(library["virtual"]) >= 100):
            raise ValueError("device_unavailable" if "id" in data else "device_limit")
        library["virtual"][key] = virtual_record(studio, library, key, data, old)
        changed_emitter = old is not None and old["device"] != data["device"]

    await studio.library.change(edit)
    if changed_emitter:
        studio.cancel_route(key)
    record = studio.library.data["virtual"][key]
    if "id" not in data and record["kind"] != "button":
        studio.platforms[record["kind"]](key, record)
    if "id" in data:
        registry = dr.async_get(studio.hass)
        if entry := registry.async_get_device(identifiers={(DOMAIN, key)}):
            registry.async_update_device(entry.id, name=record["name"])
    studio.platforms["buttons"](key, record)
    studio.changed()
    return key


async def calibrate(studio, data, _context):
    entity = studio.thermal.get(data["id"])
    if not entity or not entity.available:
        raise ValueError("device_unavailable")
    await entity.calibrate(data)


async def virtual_action(studio, data, context):
    record = studio.library.data["virtual"].get(data["id"])
    if record is None:
        raise ValueError("device_unavailable")
    if record["kind"] == "thermal":
        entity = studio.thermal.get(data["id"])
        if not entity:
            raise ValueError("device_unavailable")
        return await entity.press(data["action"], context)
    power = studio.power_entities.get(data["id"])
    if power and data["action"] in ("on", "off") and power.mapping(data["action"]):
        return await power.press_power(data["action"], context)
    command = action_commands(studio.library.data, record).get(name_key(data["action"]))
    return await send_saved(
        studio, {"device": record["device"], "command": command}, context
    )


async def learn(studio, data, _context):
    return await studio.learn(data["device"])


async def cancel_learning(studio, data, _context):
    device = studio.get_device(data["device"])
    await studio.stop_learning(device, session=data.get("capture"))


async def readd(studio, data, _context):
    await studio.readd(data["device"])


CAPTURE = {vol.Required("device"): ID, vol.Optional("capture"): ID}

ACTIONS = {
    "capture": (read_capture, CAPTURE),
    "test_learned": (test_learned, {**CAPTURE, vol.Required("emitter"): ID}),
    "relearn": (relearn_command, {**CAPTURE, vol.Required("command"): ID}),
    "edit_group": (edit_group, {vol.Optional("group"): ID, vol.Required("name"): str}),
    "copy_group": (copy_group, {vol.Required("group"): ID, vol.Required("name"): str}),
    "delete_group": (delete_group, {vol.Required("group"): ID}),
    "copy_command": (
        copy_command,
        {
            vol.Required("group"): ID,
            vol.Required("command"): ID,
            vol.Required("name"): str,
        },
    ),
    "learn": (learn, {vol.Required("device"): ID}),
    "cancel_learning": (cancel_learning, CAPTURE),
    "readd": (readd, {vol.Required("device"): ID}),
    "send": (
        send_saved,
        {vol.Required("device"): ID, vol.Required("command"): COMMAND_REFERENCE},
    ),
    "save": (
        save_learned,
        {
            **CAPTURE,
            vol.Required("name"): str,
            vol.Required("group"): str,
        },
    ),
    "update": (
        update_command,
        {
            vol.Required("command"): ID,
            vol.Required("name"): str,
            vol.Required("group"): str,
        },
    ),
    "delete": (delete_command, {vol.Required("command"): ID}),
    "test_import": (
        test_import,
        {vol.Required("device"): ID, vol.Required("signal"): dict},
    ),
    "preview_file": (
        preview_file,
        {vol.Required("source"): str, vol.Required("filename"): str},
    ),
    "commit_import": (
        commit_import,
        {
            vol.Required("revision"): ID,
            vol.Required("rows"): vol.All(
                [
                    {
                        vol.Required("name"): str,
                        vol.Required("group"): str,
                        vol.Required("signal"): dict,
                        vol.Required("action"): str,
                        vol.Required("overwrite"): bool,
                        vol.Optional("button"): bool,
                    }
                ],
                vol.Length(min=1, max=1000),
            ),
            vol.Optional("existing"): ID,
            vol.Optional("target"): {
                vol.Required("name"): str,
                vol.Required("kind"): vol.In(KINDS),
                vol.Required("device"): ID,
                vol.Optional("catalog"): str,
                vol.Optional("sensor"): str,
                vol.Optional("heat_step"): bool,
                vol.Optional("homekit_modes"): bool,
            },
        },
    ),
    "import": (
        import_library,
        {
            vol.Required("source"): vol.All(str, vol.Length(max=MAX_IMPORT_BYTES)),
            vol.Optional("group"): ID,
            vol.Optional("name"): str,
        },
    ),
    "delete_catalog": (delete_catalog, {vol.Required("catalog"): ID}),
    "catalog_search": (
        catalog_search,
        {
            vol.Optional("query"): vol.All(str, vol.Length(max=200)),
            vol.Optional("kind"): str,
            vol.Optional("offset"): vol.All(int, vol.Range(min=0)),
        },
    ),
    "catalog_match": (
        catalog_match,
        {
            vol.Required("captures"): vol.All([dict], vol.Length(min=1, max=5)),
            vol.Required("climate"): bool,
            vol.Optional("detailed"): bool,
        },
    ),
    "catalog_preview": (
        catalog_preview,
        {
            vol.Optional("profile"): str,
            vol.Optional("catalog"): str,
            vol.Required("device"): ID,
            vol.Optional("action"): str,
        },
    ),
    "catalog_install": (
        catalog_install,
        {
            vol.Required("profile"): str,
            vol.Optional("name"): str,
            vol.Optional("refresh"): bool,
        },
    ),
    "calibrate": (
        calibrate,
        {
            vol.Required("id"): ID,
            vol.Required("mode"): vol.In(["off", "heat", "fan_only", "cool", "auto"]),
            vol.Optional("temperature"): vol.All(int, vol.Range(min=1, max=37)),
            vol.Optional("speed"): vol.In(["auto", *[str(i) for i in range(1, 11)]]),
            vol.Optional("swing"): vol.In(["on", "off"]),
            vol.Optional("night"): vol.In(["none", "sleep"]),
        },
    ),
    "virtual_action": (
        virtual_action,
        {vol.Required("id"): ID, vol.Required("action"): str},
    ),
    "create_virtual": (
        save_virtual,
        {
            vol.Optional("id"): ID,
            vol.Required("name"): str,
            vol.Required("device"): ID,
            vol.Required("kind"): vol.In(KINDS),
            vol.Optional("subtype"): str,
            vol.Optional("catalog"): str,
            vol.Optional("sensor"): str,
            vol.Optional("heat_step"): bool,
            vol.Optional("homekit_modes"): bool,
            vol.Optional("group"): ID,
            vol.Optional("actions"): {str: ID},
            vol.Optional("buttons"): [str],
            vol.Optional("confirm_remove"): bool,
            vol.Optional("open"): ID,
            vol.Optional("close"): ID,
            vol.Optional("stop"): ID,
        },
    ),
}


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/mutate",
        vol.Required("action"): vol.In(ACTIONS),
        vol.Required("data"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def mutate(hass, connection, msg):
    handler, schema = ACTIONS[msg["action"]]
    try:
        data = vol.Schema(schema)(msg["data"])
        result = await handler(
            get_studio(hass), data, Context(user_id=connection.user.id)
        )
    except (ValueError, HomeAssistantError, vol.Invalid) as err:
        connection.send_error(msg["id"], "studio_error", str(err))
    else:
        connection.send_result(msg["id"], result)
