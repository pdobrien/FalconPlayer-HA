"""The Falcon Player (FPP) integration."""

from __future__ import annotations

import asyncio

from homeassistant.config_entries import (
    SOURCE_INTEGRATION_DISCOVERY,
    ConfigEntryState,
)
from homeassistant.const import CONF_NAME, CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import (
    config_validation as cv,
    discovery_flow,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import slugify

from .api import FppAuthError, FppClient, FppError
from .autoplay import DATA_AUTOPLAYS, Autoplays
from .bitrate import DATA_BITRATES, Bitrates
from .boards import FppBoards
from .card import async_load_card, async_register_card, async_unload_card
from .changes import DATA_CHANGES, SetupChanges
from .check import DATA_CHECKS, async_setup_checks
from .const import (
    CONF_REMOTE_FALCON_SECRET,
    CONF_REMOTE_FALCON_TOKEN,
    DOMAIN,
    LOGGER,
    MODE_COMMANDS,
    PLATFORMS,
)
from .coordinator import (
    FppConfigEntry,
    FppHardwareCoordinator,
    FppRuntimeData,
    FppStatusCoordinator,
    FppSystemCoordinator,
)
from .daylight import DATA_DAYLIGHT, DaylightStore
from .effects import DATA_EFFECTS, async_setup_effects
from .entity import base_id, is_port_used, is_remote
from .favorites import DATA_FAVORITES, FavoritesStore
from .history import DATA_HISTORIES
from .journal import DATA_JOURNALS, async_setup_journals
from .levels import BRIGHTNESS, DATA_LEVELS, DATA_VOLUMES, VOLUME, LevelStore
from .names import async_get_local_name
from .outlook import DATA_OUTLOOKS, async_setup_outlooks
from .pixels import DATA_PIXELS, PixelCounts
from .plugins import FppPluginCoordinator, RemoteFalconCoordinator, wants_tags
from .power import DATA_POWER_UPS, PowerUps
from .psa import DATA_ANNOUNCERS, Announcers, async_add_from_remote_falcon
from .push import FppPush
from .relay import DATA_RELAY, Relay
from .report import DATA_REPORTS, Reports, ReportView
from .services import async_setup_services
from .settings import async_setup_settings
from .setups import DATA_SETUPS, SetupStore
from .shutdown import DATA_SHUTDOWNS, Shutdowns
from .skip import DATA_SKIPS, async_setup_skips
from .snapshots import async_setup_snapshots
from .songs import FppFiles, FppSongs
from .testing import FppTester
from .usual import DATA_USUAL, UsualCurrents
from .versions import DATA_VERSIONS, async_setup_versions
from .visitors import Visitors
from .voice import DATA_VOICES, Voices
from .waiting import async_wait_for
from .watch import async_watch_show
from .websocket import async_setup_websocket
from .wiring import DATA_WIRING, WiringStore

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what does not depend on a controller."""
    async_setup_services(hass)
    async_setup_websocket(hass)
    async_setup_settings(hass)
    await async_register_card(hass)
    hass.data[DATA_REPORTS] = Reports()
    hass.http.register_view(ReportView())
    async_setup_snapshots(hass)
    await async_setup_checks(hass)
    await async_setup_journals(hass)
    favorites = hass.data[DATA_FAVORITES] = FavoritesStore(hass)
    await favorites.async_load()
    changes = hass.data[DATA_CHANGES] = SetupChanges(hass)
    await changes.async_load()
    bitrates = hass.data[DATA_BITRATES] = Bitrates(hass)
    await bitrates.async_load()
    hass.data[DATA_CHECKS].notes_about.append(bitrates.async_notes)
    wiring = hass.data[DATA_WIRING] = WiringStore(hass)
    await wiring.async_load()
    setups = hass.data[DATA_SETUPS] = SetupStore(hass)
    await setups.async_load()
    usual = hass.data[DATA_USUAL] = UsualCurrents(hass)
    await usual.async_load()
    hass.data[DATA_CHECKS].notes_about.append(usual.async_notes)
    hass.data[DATA_SHUTDOWNS] = Shutdowns(hass)
    hass.data[DATA_ANNOUNCERS] = Announcers(hass)
    hass.data[DATA_AUTOPLAYS] = Autoplays(hass)
    hass.data[DATA_VOICES] = Voices(hass)
    hass.data[DATA_POWER_UPS] = PowerUps(hass)
    hass.data[DATA_RELAY] = Relay(hass)
    pixels = hass.data[DATA_PIXELS] = PixelCounts(hass)
    await pixels.async_load()
    levels = hass.data[DATA_LEVELS] = LevelStore(hass, BRIGHTNESS)
    await levels.async_load()
    volumes = hass.data[DATA_VOLUMES] = LevelStore(hass, VOLUME)
    await volumes.async_load()
    daylight = hass.data[DATA_DAYLIGHT] = DaylightStore(hass)
    await daylight.async_load()
    levels.on_by_hand.append(daylight.async_by_hand)
    await async_setup_skips(hass)
    await async_setup_effects(hass)
    checks, effects = hass.data[DATA_CHECKS], hass.data[DATA_EFFECTS]
    checks.notes_about.append(effects.async_notes)
    checks.problems_about.append(effects.async_problems)
    await async_setup_outlooks(hass)
    await async_setup_versions(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FppConfigEntry) -> bool:
    """Set up one controller."""
    # First of all: a dashboard needs its cards while the controllers are off, too.
    await async_load_card(hass)
    checks = hass.data[DATA_CHECKS]
    # Options may have changed, also when the controller is off.
    checks.async_reschedule(entry)
    hass.data[DATA_OUTLOOKS].async_reschedule(entry)
    session = async_get_clientsession(hass)
    url = entry.data[CONF_URL]
    login = entry.data.get(CONF_USERNAME), entry.data.get(CONF_PASSWORD)
    name = await async_get_local_name(hass, session, url, entry.unique_id, *login)
    client = FppClient(session, url, *login, name)
    status = FppStatusCoordinator(hass, entry, client)
    system = FppSystemCoordinator(hass, entry, client)
    try:
        await status.async_config_entry_first_refresh()
        await system.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        async_wait_for(hass, entry, client)
        raise

    hardware = FppHardwareCoordinator(hass, entry, client)
    await hardware.async_refresh()  # not every controller has any of it

    push = FppPush(hass, entry, status, system)
    tester = FppTester(hass, status, system)
    entry.async_on_unload(tester.async_cancel_timer)
    plugins = FppPluginCoordinator(hass, entry, client, status)
    await plugins.async_refresh()  # not every controller has any
    boards = FppBoards(hass, entry, client, system)
    await boards.async_refresh()  # most shows have none
    show = None
    if token := entry.options.get(CONF_REMOTE_FALCON_TOKEN):
        show = RemoteFalconCoordinator(
            hass,
            entry,
            session,
            token,
            entry.options[CONF_REMOTE_FALCON_SECRET],
            status,
        )
        # Not reaching Remote Falcon is no reason to do without the controller.
        await show.async_refresh()

    one_at_a_time = asyncio.Lock()
    songs = FppSongs(hass, entry, client, one_at_a_time, status.async_update_listeners)
    lengths = FppFiles[float | None](
        hass, entry, one_at_a_time, client.get_sequence_length, None
    )
    entry.runtime_data = FppRuntimeData(
        client,
        status,
        system,
        hardware,
        push,
        tester,
        songs,
        lengths,
        plugins,
        boards,
        show,
    )

    @callback
    def update_checks() -> None:
        checks.async_update(entry)
        hass.data[DATA_SKIPS].async_seen(entry)

    update_checks()
    entry.async_on_unload(system.async_add_listener(update_checks))
    entry.async_on_unload(status.async_add_listener(update_checks))

    @callback
    def count_requests() -> None:
        hass.data[DATA_FAVORITES].async_count(entry, plugins.data.remote_falcon)

    count_requests()
    entry.async_on_unload(plugins.async_add_listener(count_requests))
    entry.async_on_unload(hass.data[DATA_WIRING].async_follow(entry))
    entry.async_on_unload(hass.data[DATA_USUAL].async_follow(entry))
    entry.async_on_unload(hass.data[DATA_EFFECTS].async_follow(entry))
    entry.async_on_unload(hass.data[DATA_VERSIONS].async_follow(entry))
    entry.async_on_unload(hass.data[DATA_LEVELS].async_follow(entry))
    entry.async_on_unload(hass.data[DATA_VOLUMES].async_follow(entry))
    if not is_remote(entry):
        hass.data[DATA_DAYLIGHT].async_follow(entry)
    entry.async_on_unload(
        status.async_add_listener(
            lambda: hardware.async_set_testing(status.data.testing)
        )
    )
    if show:
        # A request changes what comes next.
        entry.async_on_unload(show.async_add_listener(status.async_update_listeners))
    if entry.minor_version < 2:
        _async_enable_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def look_up_songs() -> None:
        """Get the tags of what plays, then of the rest of the playlist."""
        if is_remote(entry):
            return
        data = status.data
        queue = data.queue
        following = data.next_item
        songs.async_request(
            [
                song
                for song in (
                    data.song,
                    following and wants_tags(entry, following) and following.song,
                )
                if song
            ],
            # Each one is some work for FPP, so only what will be used
            [
                item.song
                for item in (queue.items if queue else ())
                if item.song and wants_tags(entry, item)
            ],
        )

    @callback
    def look_up_lengths() -> None:
        """Get the lengths of the sequences, for choosing one to start."""
        if not is_remote(entry):
            lengths.async_request([], system.data.sequences)

    if not is_remote(entry):
        entry.async_on_unload(async_watch_show(hass, entry))
        entry.async_on_unload(hass.data[DATA_BITRATES].async_follow(entry))
        entry.async_on_unload(Visitors(hass, entry).async_follow())
        entry.async_on_unload(hass.data[DATA_JOURNALS].async_follow(entry))
        entry.async_on_unload(hass.data[DATA_ANNOUNCERS].get(entry).async_follow(entry))
        entry.async_on_unload(hass.data[DATA_AUTOPLAYS].get(entry).async_follow(entry))
        entry.async_on_unload(hass.data[DATA_VOICES].get(entry).async_follow(entry))

    @callback
    def look_for_psas() -> None:
        """Take over what someone set up in Remote Falcon."""
        if show and show.data and show.last_update_success:
            async_add_from_remote_falcon(hass, entry, show.data.psas)

    if show and not is_remote(entry):
        look_for_psas()
        entry.async_on_unload(show.async_add_listener(look_for_psas))

    look_up_songs()
    look_up_lengths()
    entry.async_on_unload(system.async_add_listener(look_up_lengths))
    entry.async_on_unload(status.async_add_listener(look_up_songs))

    @callback
    def reload_on_new_role() -> None:
        """Set up again when the controller becomes a player or a remote."""
        if status.data.mode and is_remote(entry) is not remote:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    remote = is_remote(entry)
    entry.async_on_unload(status.async_add_listener(reload_on_new_role))

    entry.async_on_unload(push.async_stop)
    # Try now, and again with each status update: the MQTT integration or
    # FPP's own MQTT settings may only be ready later.
    entry.async_on_unload(status.async_add_listener(push.async_start))
    push.async_start()

    entry.async_create_background_task(
        hass, _async_offer_peers(hass, client), f"fpp peers {entry.title}"
    )
    return True


async def async_remove_entry(hass: HomeAssistant, entry: FppConfigEntry) -> None:
    """Forget a controller."""
    if checks := hass.data.get(DATA_CHECKS):
        checks.async_forget(entry)
    if favorites := hass.data.get(DATA_FAVORITES):
        favorites.async_forget(entry)
    if journals := hass.data.get(DATA_JOURNALS):
        journals.async_forget(entry)
    if histories := hass.data.get(DATA_HISTORIES):
        histories.async_forget(entry)
    if wiring := hass.data.get(DATA_WIRING):
        wiring.async_forget(entry)
    if changes := hass.data.get(DATA_CHANGES):
        changes.async_forget(entry)
    if bitrates := hass.data.get(DATA_BITRATES):
        bitrates.async_forget(entry)
    if setups := hass.data.get(DATA_SETUPS):
        setups.async_forget(entry)
    if effects := hass.data.get(DATA_EFFECTS):
        effects.async_forget(entry)
    if versions := hass.data.get(DATA_VERSIONS):
        versions.async_forget(entry)
    if usual := hass.data.get(DATA_USUAL):
        usual.async_forget(entry)
    if announcers := hass.data.get(DATA_ANNOUNCERS):
        announcers.async_forget(entry)
    if autoplays := hass.data.get(DATA_AUTOPLAYS):
        autoplays.async_forget(entry)
    if voices := hass.data.get(DATA_VOICES):
        voices.async_forget(entry)
    if pixels := hass.data.get(DATA_PIXELS):
        pixels.async_forget(entry)
    for key in (DATA_LEVELS, DATA_VOLUMES):
        if levels := hass.data.get(key):
            levels.async_forget(entry)
    if daylight := hass.data.get(DATA_DAYLIGHT):
        daylight.async_forget(entry)
    if outlooks := hass.data.get(DATA_OUTLOOKS):
        outlooks.async_forget(entry)
    if skips := hass.data.get(DATA_SKIPS):
        await skips.async_forget(entry)
    _async_unload_card(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: FppConfigEntry) -> bool:
    """Unload a controller."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    ir.async_delete_issue(hass, DOMAIN, f"old_fpp_{entry.entry_id}")
    _async_unload_card(hass, entry)
    return True


@callback
def _async_unload_card(hass: HomeAssistant, entry: FppConfigEntry) -> None:
    """Do without the cards once no controller is left, whether it is on or off."""
    if not any(
        other.entry_id != entry.entry_id
        and other.state is not ConfigEntryState.NOT_LOADED
        for other in hass.config_entries.async_entries(DOMAIN)
    ):
        async_unload_card(hass)


@callback
def _async_enable_entities(hass: HomeAssistant, entry: FppConfigEntry) -> None:
    """Enable what versions before 0.3.0 left disabled.

    Home Assistant only looks at the default when it first sees an entity.
    Anything a person disabled stays that way.
    """
    registry = er.async_get(hass)
    prefix = f"{base_id(entry)}_"
    ports = {
        f"port_{slugify(name)}_{kind}": name
        for name in entry.runtime_data.hardware.data.ports
        for kind in ("power", "current")
    }
    off = {"shutdown", *(f"command_{name}" for name in MODE_COMMANDS)}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id.removeprefix(prefix)
        if (
            entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION
            and key not in off
            and (key not in ports or is_port_used(entry, ports[key]))
        ):
            registry.async_update_entity(entity.entity_id, disabled_by=None)
    hass.config_entries.async_update_entry(entry, minor_version=2)


async def _async_offer_peers(hass: HomeAssistant, client: FppClient) -> None:
    """Offer the other FPP systems this one knows, for networks without mDNS."""
    try:
        peers = await client.get_peers()
    except FppError as err:
        LOGGER.debug("Could not list MultiSync systems: %s", err)
        return
    session = async_get_clientsession(hass)
    for peer in peers:
        if hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, peer.uuid):
            continue
        for url in peer.urls:
            try:
                if (await FppClient(session, url).get_info()).uuid != peer.uuid:
                    continue
            except FppAuthError:
                pass  # It is there, and the flow asks for the password.
            except FppError:
                continue
            discovery_flow.async_create_flow(
                hass,
                DOMAIN,
                context={"source": SOURCE_INTEGRATION_DISCOVERY},
                data={CONF_URL: url, CONF_NAME: peer.host_name},
            )
            break
