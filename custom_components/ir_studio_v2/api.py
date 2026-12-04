"""Admin panel and shared-library send action."""

import json
from pathlib import Path
from uuid import uuid4

import voluptuous as vol
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, MAX_IMPORT_BYTES, NAME, VERSION
from .library import MAX_CATALOGS, MAX_COMMANDS, import_document, label
from .runtime import CHANGED
from .signals import Signal

STATIC = f"/{DOMAIN}_assets"
ID = vol.All(str, vol.Match(r"^[0-9a-f]{32}$"))


async def register(hass):
    for command in (state, subscribe, mutate, export_library):
        websocket_api.async_register_command(hass, command)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC, str(Path(__file__).parent / "panel"), False)]
    )

    async def send(call):
        await send_saved(get_studio(hass), call.data, call.context)

    async_register_admin_service(
        hass,
        DOMAIN,
        "send",
        send,
        vol.Schema({vol.Required("device"): ID, vol.Required("command"): ID}),
    )


@callback
def add_panel(hass):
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


def exported(data):
    return {
        "format": DOMAIN,
        "version": 1,
        "commands": data["commands"],
        "catalogs": data["catalogs"],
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
                    "timed_out": device.timed_out,
                    "excluded": device.key in data["excluded"],
                }
                for device in studio.blaster.values()
            ],
            "commands": [
                {"id": key, "name": value["name"], "group": value["group"]}
                for key, value in data["commands"].items()
            ],
            "catalogs": [
                {"id": key, "name": value["name"]}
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


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/export"})
@websocket_api.require_admin
@websocket_api.async_response
async def export_library(hass, connection, msg):
    connection.send_result(msg["id"], exported(get_studio(hass).library.data))


async def send_saved(studio, data, context):
    command = studio.library.data["commands"].get(data["command"])
    if command is None:
        raise HomeAssistantError("command_unavailable")
    await studio.send(data["device"], Signal.from_dict(command["signal"]), context)


def fit_library(data):
    if len(data["commands"]) > MAX_COMMANDS or len(data["catalogs"]) > MAX_CATALOGS:
        raise ValueError("library_limit")
    if len(json.dumps(exported(data), ensure_ascii=False).encode()) > MAX_IMPORT_BYTES:
        raise ValueError("library_limit")


async def save_learned(studio, data, _context):
    device = studio.get_device(data["device"])
    signal = device.learned
    if signal is None:
        raise ValueError("nothing_learned")
    key = uuid4().hex

    def edit(library):
        library["commands"][key] = {
            "name": label(data["name"]),
            "group": label(data["group"]),
            "signal": signal,
        }
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return key


async def update_command(studio, data, _context):
    def edit(library):
        command = library["commands"].get(data["command"])
        if command is None:
            raise ValueError("command_unavailable")
        command.update(name=label(data["name"]), group=label(data["group"]))
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()


async def delete_command(studio, data, _context):
    def edit(library):
        if any(
            data["command"] in item.get("actions", {}).values()
            for item in library["virtual"].values()
        ):
            raise ValueError("command_in_use")
        library["commands"].pop(data["command"], None)

    await studio.library.change(edit)
    studio.changed()


async def import_library(studio, data, _context):
    commands, catalogs = await studio.hass.async_add_executor_job(
        import_document, data["source"]
    )

    def edit(library):
        for collection, incoming in (("commands", commands), ("catalogs", catalogs)):
            for key, record in incoming.items():
                if key in library[collection] and library[collection][key] != record:
                    raise ValueError("import_conflict")
            library[collection].update(incoming)
        fit_library(library)

    await studio.library.change(edit)
    studio.changed()
    return {"commands": len(commands), "catalogs": len(catalogs)}


async def delete_catalog(studio, data, _context):
    def edit(library):
        if any(
            data["catalog"] == item.get("catalog")
            for item in library["virtual"].values()
        ):
            raise ValueError("catalog_in_use")
        library["catalogs"].pop(data["catalog"], None)

    await studio.library.change(edit)
    studio.changed()


async def create_virtual(studio, data, _context):
    name = label(data["name"])
    device = studio.get_device(data["device"])
    if not device.emitter:
        raise ValueError("emitter_unavailable")
    kind = data["kind"]
    key = uuid4().hex
    record = {"name": name, "device": device.key, "kind": kind}

    def edit(library):
        if len(library["virtual"]) >= 100:
            raise ValueError("device_limit")
        if kind == "climate":
            if data.get("catalog") not in studio.catalogs:
                raise ValueError("invalid_catalog")
            record["catalog"] = data["catalog"]
        else:
            actions = {
                action: data[action]
                for action in ("open", "close", "stop")
                if action in data
            }
            if not {"open", "close"} <= actions.keys() or any(
                command not in library["commands"] for command in actions.values()
            ):
                raise ValueError("command_unavailable")
            record["actions"] = actions
        library["virtual"][key] = record

    await studio.library.change(edit)
    studio.platforms[kind](key, record)
    studio.changed()
    return key


async def learn(studio, data, _context):
    await studio.learn(data["device"])


async def cancel_learning(studio, data, _context):
    device = studio.get_device(data["device"])
    await studio.stop_learning(device)


async def readd(studio, data, _context):
    await studio.readd(data["device"])


ACTIONS = {
    "learn": (learn, {vol.Required("device"): ID}),
    "cancel_learning": (cancel_learning, {vol.Required("device"): ID}),
    "readd": (readd, {vol.Required("device"): ID}),
    "send": (send_saved, {vol.Required("device"): ID, vol.Required("command"): ID}),
    "save": (
        save_learned,
        {
            vol.Required("device"): ID,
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
    "import": (
        import_library,
        {vol.Required("source"): vol.All(str, vol.Length(max=MAX_IMPORT_BYTES))},
    ),
    "delete_catalog": (delete_catalog, {vol.Required("catalog"): ID}),
    "create_virtual": (
        create_virtual,
        {
            vol.Required("name"): str,
            vol.Required("device"): ID,
            vol.Required("kind"): vol.In(("climate", "cover")),
            vol.Optional("catalog"): str,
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
