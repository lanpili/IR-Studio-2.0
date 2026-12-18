"""Discover Zigbee2MQTT bridges and coordinate active IR operations."""

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256
from time import time
from uuid import uuid4

from homeassistant.components import infrared, mqtt
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN
from .library import BUNDLED_ID, Library, read_bundled_catalog
from .profiles import Profiles
from .signals import Signal, from_tuya, to_tuya

_LOGGER = logging.getLogger(__name__)

CHANGED = f"{DOMAIN}_changed"
INVENTORY = "/bridge/devices"
BRIDGE_STATE = "/bridge/state"
IEEE_ADDRESS = re.compile(r"0x[0-9a-fA-F]{16}")
LEARN_SECONDS = 15


def valid_topic(value):
    return (
        isinstance(value, str)
        and 0 < len(value) <= 240
        and all(part and not part.startswith("$") for part in value.split("/"))
        and not any(
            character in "+#"
            or ord(character) < 32
            or 0xD800 <= ord(character) <= 0xDFFF
            for character in value
        )
    )


def expose_properties(exposes):
    """Read exact expose names and their access flags."""
    pending = list(exposes) if isinstance(exposes, list) else []
    properties = {}
    while pending:
        expose = pending.pop()
        if not isinstance(expose, dict):
            continue
        key = expose.get("property")
        access = expose.get("access")
        if isinstance(key, str) and type(access) is int:
            properties[key] = access
        if isinstance(expose.get("features"), list):
            pending.extend(expose["features"])
    return properties


@dataclass(slots=True)
class Blaster:
    key: str
    network: str
    name: str
    address: str
    manufacturer: str | None
    model: str | None
    emitter: str | None
    receiver: bool
    can_learn: bool
    present: bool = True
    online: bool = True
    entities: dict = field(default_factory=dict)
    learn_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    cancel_timer: Callable[[], None] | None = None
    last_received_at: int | None = None
    learned: dict | None = None
    timed_out: bool = False
    capture: str | None = None
    deadline: float | None = None
    armed: bool = False

    @property
    def topic(self):
        return f"{self.network}/{self.name}"


class Studio:
    """Keep discovery and learning transient, with an independent HA Store."""

    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.library = Library(hass)
        self.profiles = Profiles(hass)
        self.bundled = None
        self.networks = {}
        self.blaster = {}
        self.by_topic = {}
        self.platforms = {}
        self.thermal = {}
        self.power_entities = {}
        self.routes = {}
        self.last_send = {}
        self.connected = False

    async def prepare(self):
        await self.library.load()
        self.bundled = await self.hass.async_add_executor_job(read_bundled_catalog)
        if not await mqtt.async_wait_for_mqtt_client(self.hass):
            raise HomeAssistantError("mqtt_unavailable")

    async def start(self):
        # MQTT cannot match this suffix with an arbitrary number of prefix levels.
        self.connected = mqtt.is_connected(self.hass)
        self.entry.async_on_unload(
            mqtt.async_subscribe_connection_status(self.hass, self.connection_changed)
        )
        self.entry.async_on_unload(
            await mqtt.async_subscribe(self.hass, "#", self.message, encoding=None)
        )

    @property
    def catalogs(self):
        return {BUNDLED_ID: self.bundled, **self.library.data["catalogs"]}

    @callback
    def connection_changed(self, connected):
        self.connected = connected
        self.changed()

    @callback
    def changed(self):
        async_dispatcher_send(self.hass, CHANGED)

    @callback
    def message(self, message):
        topic = message.topic
        if topic.endswith(INVENTORY):
            network = topic[: -len(INVENTORY)]
            if valid_topic(network):
                self.inventory(network, self.decode(message.payload, 8_000_000))
            return
        if topic.endswith(BRIDGE_STATE):
            network = topic[: -len(BRIDGE_STATE)]
            if valid_topic(network):
                online = self.online_status(message.payload)
                if online is not None and self.networks.get(network) != online:
                    self.networks[network] = online
                    self.changed()
            return
        if topic.endswith("/availability"):
            if (
                device := self.by_topic.get(topic.removesuffix("/availability"))
            ) is not None:
                online = self.online_status(message.payload)
                if online is not None and device.online != online:
                    device.online = online
                    self.changed()
        elif not message.retain:
            if (device := self.by_topic.get(topic)) is not None:
                self.receive(device, self.decode(message.payload, 100_000))
                return
            parent, _, attribute = topic.rpartition("/")
            if (
                attribute in ("learned_ir_code", "learned_ir_timings")
                and (device := self.by_topic.get(parent)) is not None
            ):
                if attribute == "learned_ir_timings":
                    signal = self.decode(message.payload, 100_000)
                elif message.payload and len(message.payload) <= 16_384:
                    signal = self.decode(message.payload, 16_384)
                    if not isinstance(signal, str):
                        signal = message.payload.decode("ascii", errors="replace")
                else:
                    return
                self.receive(device, {attribute: signal})

    @classmethod
    def online_status(cls, payload):
        state = cls.decode(payload, 512)
        if isinstance(state, dict):
            state = state.get("state")
        if state == "online" or payload == b"online":
            return True
        if state == "offline" or payload == b"offline":
            return False
        return None

    @staticmethod
    def decode(payload, limit):
        if payload is None or len(payload) > limit:
            return None
        try:
            return json.loads(payload)
        except (ValueError, RecursionError, TypeError):
            return None

    @callback
    def inventory(self, network, inventory):
        if not isinstance(inventory, list):
            return
        seen = set()
        self.networks.setdefault(network, True)
        for item in inventory:
            if (
                not isinstance(item, dict)
                or item.get("disabled")
                or item.get("supported") is False
            ):
                continue
            address = item.get("ieee_address")
            name = item.get("friendly_name")
            definition = item.get("definition")
            if (
                not isinstance(address, str)
                or not IEEE_ADDRESS.fullmatch(address)
                or not valid_topic(name)
                or name.split("/")[0] == "bridge"
                or not isinstance(definition, dict)
            ):
                continue
            props = expose_properties(definition.get("exposes"))
            emitter = next(
                (
                    key
                    for key in ("ir_emitter", "ir_code_to_send")
                    if props.get(key, 0) & 2
                ),
                None,
            )
            receiver = any(
                props.get(key, 0) & 1
                for key in ("learned_ir_code", "learned_ir_timings")
            )
            if not emitter and not receiver:
                continue
            address = address.lower()
            key = sha256(f"{network}\0{address}".encode()).hexdigest()[:32]
            seen.add(key)
            manufacturer, model = definition.get("vendor"), definition.get("model")
            device = self.blaster.get(key)
            if device is None:
                device = self.blaster[key] = Blaster(
                    key, network, name, address, None, None, emitter, receiver, False
                )
            elif name != device.name:
                device.online = True
            device.name = name
            device.present = True
            device.emitter = emitter
            device.receiver = receiver
            device.can_learn = receiver and bool(props.get("learn_ir_code", 0) & 2)
            device.manufacturer = (
                manufacturer if isinstance(manufacturer, str) else None
            )
            device.model = model if isinstance(model, str) else None
            self.register_blaster(device)
        for key, device in self.blaster.items():
            if device.network == network and key not in seen:
                device.present = False
        self.refresh_topics()
        self.changed()

    @callback
    def refresh_topics(self):
        self.by_topic = {
            device.topic: device
            for device in self.blaster.values()
            if device.present and device.key not in self.library.data["excluded"]
        }

    @callback
    def register_blaster(self, device):
        if device.key in self.library.data["excluded"]:
            return
        registry = dr.async_get(self.hass)
        identifiers = {(DOMAIN, device.key)}
        registry.async_get_or_create(
            config_entry_id=self.entry.entry_id,
            identifiers=identifiers,
            name=device.name,
            manufacturer=device.manufacturer,
            model=device.model,
            serial_number=device.address,
        )
        self.platforms["infrared"](device)

    @callback
    def available(self, device):
        return (
            self.connected
            and device.present
            and device.online
            and self.networks.get(device.network, True)
            and device.key not in self.library.data["excluded"]
        )

    def route(self, key):
        return self.routes.setdefault(key, asyncio.Event())

    def cancel_route(self, key):
        if (event := self.routes.pop(key, None)) is not None:
            event.set()

    @callback
    def sync_restored(self, previous):
        current = self.library.data
        for key in current["virtual"].keys() - previous["virtual"].keys():
            record = current["virtual"][key]
            if record["kind"] != "button":
                self.platforms[record["kind"]](key, record)
            self.platforms["buttons"](key, record)
        self.refresh_topics()
        self.changed()

    def get_device(self, key):
        device = self.blaster.get(key)
        if device is None or not self.available(device):
            raise HomeAssistantError("device_unavailable")
        return device

    async def publish(self, device, payload, *, topic=None):
        if not self.available(device):
            raise HomeAssistantError("device_unavailable")
        await mqtt.async_publish(
            self.hass, topic or f"{device.topic}/set", json.dumps(payload), retain=False
        )

    async def send(self, key, signal, context=None):
        device = self.get_device(key)
        if not device.emitter:
            raise HomeAssistantError("emitter_unavailable")
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "infrared", DOMAIN, f"{key}_emitter"
        )
        if not entity_id:
            raise HomeAssistantError("emitter_unavailable")
        await infrared.async_send_command(self.hass, entity_id, signal, context=context)
        return signal.delivery

    @staticmethod
    def send_target(device, status):
        return {
            "status": status,
            "device": device.key,
            "name": device.name,
            "network": device.network,
            "topic": f"{device.topic}/set",
            "timestamp": time(),
        }

    async def transmit(self, device, command):
        if not device.emitter:
            raise HomeAssistantError("emitter_unavailable")
        target = self.send_target(device, "mqtt_published")
        try:
            signal = Signal(
                command.get_raw_timings(), command.modulation, command.repeat_count
            )
            if device.emitter == "ir_emitter":
                payload = signal.as_dict()
            else:
                payload = to_tuya(signal)
            await self.publish(device, {device.emitter: payload}, topic=target["topic"])
        except (ValueError, HomeAssistantError) as err:
            self.last_send[device.key] = {
                **target,
                "status": "mqtt_send_failed",
                "error": str(err),
            }
            self.changed()
            if isinstance(err, HomeAssistantError):
                raise
            raise HomeAssistantError(str(err)) from err
        if isinstance(command, Signal):
            command.delivery = target
        self.last_send[device.key] = target
        self.changed()

    async def learn(self, key):
        device = self.get_device(key)
        if not device.can_learn:
            raise HomeAssistantError("learning_unavailable")
        async with device.learn_lock:
            if device.cancel_timer:
                raise HomeAssistantError("learning_active")
            device.timed_out = False
            device.learned = None
            device.capture = session = uuid4().hex
            device.armed = False
            device.deadline = time() + LEARN_SECONDS

            async def timeout(_now):
                await self.stop_learning(device, timed_out=True, session=session)

            device.cancel_timer = async_call_later(self.hass, LEARN_SECONDS, timeout)
            try:
                await self.publish(device, {"learn_ir_code": "ON"})
            except BaseException:
                if device.cancel_timer:
                    device.cancel_timer()
                    device.cancel_timer = None
                device.deadline = None
                raise
            device.armed = True
        self.changed()
        return session

    async def stop_learning(self, device, *, timed_out=False, session=None):
        async with device.learn_lock:
            if not device.cancel_timer or (
                session is not None and device.capture != session
            ):
                return
            device.cancel_timer()
            device.cancel_timer = None
            device.timed_out = timed_out
            device.deadline = None
            device.armed = False
            if self.available(device):
                try:
                    await self.publish(device, {"learn_ir_code": "OFF"})
                except HomeAssistantError:
                    _LOGGER.debug(
                        "Unable to stop learning on %s", device.address, exc_info=True
                    )
        self.changed()

    @callback
    def receive(self, device, payload):
        if (
            not isinstance(payload, dict)
            or not self.available(device)
            or not device.receiver
        ):
            return
        try:
            if isinstance(payload.get("learned_ir_timings"), dict):
                raw = payload["learned_ir_timings"]
                signal = Signal.from_dict(raw)
                timestamp = raw.get("timestamp")
                if type(timestamp) is int:
                    if timestamp == device.last_received_at:
                        return
                    device.last_received_at = timestamp
            elif (
                code := payload.get("learned_ir_code")
            ) and "learned_ir_timings" not in payload:
                signal = from_tuya(code)
            else:
                return
        except ValueError:
            return
        if (
            device.cancel_timer
            and device.armed
            and device.deadline
            and time() <= device.deadline
        ):
            device.cancel_timer()
            device.cancel_timer = None
            device.armed = False
            device.learned = signal.as_dict()
            device.deadline = None
            self.changed()
        if (receiver := device.entities.get("receiver")) is not None:
            receiver.receive(signal)

    async def remove_device(self, key):
        if key in self.library.data["virtual"]:
            await self.library.change(lambda data: data["virtual"].pop(key, None))
            self.cancel_route(key)
        elif key in self.blaster or key not in self.library.data["excluded"]:
            if (device := self.blaster.get(key)) is not None and device.cancel_timer:
                await self.stop_learning(device)
            await self.library.change(
                lambda data: (
                    data["excluded"].append(key)
                    if key not in data["excluded"]
                    else None
                )
            )
            if (device := self.blaster.get(key)) is not None:
                device.entities.clear()
                device.learned = None
                device.timed_out = False
            self.refresh_topics()
        self.changed()

    async def readd(self, key):
        if key not in self.blaster or not self.blaster[key].present:
            raise HomeAssistantError("device_unavailable")
        await self.library.change(
            lambda data: (
                data["excluded"].remove(key) if key in data["excluded"] else None
            )
        )
        self.register_blaster(self.blaster[key])
        self.refresh_topics()
        self.changed()

    async def stop(self):
        for device in self.blaster.values():
            if device.cancel_timer:
                await self.stop_learning(device)
