"""Native virtual televisions, projectors and audio players."""

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)

from .virtual import VirtualDevice, setup_virtual

PARALLEL_UPDATES = 0
FEATURES = {
    "on": MediaPlayerEntityFeature.TURN_ON,
    "off": MediaPlayerEntityFeature.TURN_OFF,
    "volume_up": MediaPlayerEntityFeature.VOLUME_STEP,
    "mute": MediaPlayerEntityFeature.VOLUME_MUTE,
    "play": MediaPlayerEntityFeature.PLAY,
    "pause": MediaPlayerEntityFeature.PAUSE,
    "play_pause": MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.PAUSE,
    "stop": MediaPlayerEntityFeature.STOP,
    "next": MediaPlayerEntityFeature.NEXT_TRACK,
    "previous": MediaPlayerEntityFeature.PREVIOUS_TRACK,
}


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "media_player", StudioPlayer, async_add_entities)


class StudioPlayer(VirtualDevice, MediaPlayerEntity):
    _attr_state = None
    _attr_is_volume_muted = None
    _attr_source = None

    @property
    def device_class(self):
        return MediaPlayerDeviceClass(self.record.get("subtype") or "tv")

    @property
    def supported_features(self):
        features = MediaPlayerEntityFeature(0)
        for action, feature in FEATURES.items():
            if self.mapping(action) and (
                action != "volume_up" or self.mapping("volume_down")
            ):
                features |= feature
        if self.mapping("mute_on") and self.mapping("mute_off"):
            features |= MediaPlayerEntityFeature.VOLUME_MUTE
        if self.source_list:
            features |= MediaPlayerEntityFeature.SELECT_SOURCE
        return features

    @property
    def source_list(self):
        return [
            action.removeprefix("source:")
            for action in self.record.get("actions", {})
            if action.startswith("source:")
        ]

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (
            state := await self.async_get_last_state()
        ) is not None and state.state in MediaPlayerState:
            self._attr_state = MediaPlayerState(state.state)
            self._attr_source = state.attributes.get("source")
            self._attr_is_volume_muted = state.attributes.get("is_volume_muted")

    async def act(self, action, state=None):
        async with self.lock:
            await self.send_action(action)
            if state is not None:
                self._attr_state = state
            self.async_write_ha_state()

    async def async_turn_on(self):
        await self.act("on", MediaPlayerState.ON)

    async def async_turn_off(self):
        await self.act("off", MediaPlayerState.OFF)

    async def async_volume_up(self):
        await self.act("volume_up")

    async def async_volume_down(self):
        await self.act("volume_down")

    async def async_mute_volume(self, mute):
        async with self.lock:
            if mute != self.is_volume_muted:
                await self.send_action(
                    ("mute_on" if mute else "mute_off")
                    if self.mapping("mute_on" if mute else "mute_off")
                    else "mute"
                )
                self._attr_is_volume_muted = mute
                self.async_write_ha_state()

    async def async_media_play(self):
        await self.act(
            "play" if self.mapping("play") else "play_pause", MediaPlayerState.PLAYING
        )

    async def async_media_pause(self):
        await self.act(
            "pause" if self.mapping("pause") else "play_pause", MediaPlayerState.PAUSED
        )

    async def async_media_stop(self):
        await self.act("stop", MediaPlayerState.IDLE)

    async def async_media_next_track(self):
        await self.act("next")

    async def async_media_previous_track(self):
        await self.act("previous")

    async def async_select_source(self, source):
        async with self.lock:
            await self.send_action(f"source:{source}")
            self._attr_source = source
            self.async_write_ha_state()
