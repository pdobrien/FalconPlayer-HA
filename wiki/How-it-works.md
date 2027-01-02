For people who want to know what happens under the hood. You do not need any of this to use the integration.

## The parts

- **On your controllers:** nothing extra. FPP already has an HTTP API and commands, and the integration uses those, plus the status pages of plugins.
- **In Home Assistant:** a Python integration that asks each controller for its state, and sends commands. It has no dependencies of its own.
- **In your browser:** two cards in one plain JavaScript file, which the integration serves itself. They get everything from Home Assistant, over its websocket, and not from your controllers. So the cards also work away from home, wherever Home Assistant does. Only **Open FPP** and **All logs in FPP** lead straight to a controller. The [sensors](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#sensors) that you choose for the card also come straight from Home Assistant, and when they were last on from its history.

Each controller is asked separately. Your lights never wait for Home Assistant: FPP plays the show from its own storage, and MultiSync keeps the remotes in step. When Home Assistant restarts or stops, the show goes on.

## What it asks, and how often

| What | How often | Where it comes from |
| --- | --- | --- |
| What plays, warnings, sensors | Every update interval, 10 seconds unless you change it | `fppd/status` |
| Current, fuses, brightness | The same on controllers that have either, otherwise once a minute. Every 2 seconds during a light test | `fppd/ports`, `plugin-apis/Brightness` |
| Versions, load, playlists, sequences, string setup, models, Wi-Fi, schedule | Every minute | `system/status`, `playlists`, `sequence`, `channel/output/…`, `overlays/models`, `network/wifi/strength`, `fppd/schedule` |
| The list of commands | Every 15 minutes, and after an update of FPP | `commands` |
| Which channels leave this controller, only if a model sounds like a [snow machine or the like](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#found-in-your-models) | Every 15 minutes | `channel/output/…` |
| The running playlist | Once per item | `fppd/playlist/config` |
| Titles and artists in the media files | Once for each file that has no name in Remote Falcon, one at a time | `media/…/meta` |
| Whether the songs of the next shows have a [variable bitrate](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting#songs-with-a-variable-bitrate) | The beginning of each MP3 file once, one at a time. Looks for new files every hour. Not while something plays, nor in the last minutes before a show | `files/Music`, `file/Music/…` |
| Groups of props from xLights, since FPP 10.6 | Every minute. Their channels only when you test one | `models?groups=true`, `models/…/channels` |
| Which plugins are installed | Every 5 minutes | `plugin` |
| Newer versions of FPP and its plugins | Every 6 hours, or every hour while something waits to be installed. Not while something plays, nor in the half hour before a show | `system/updateStatus`, `plugin/updateStatus`, and the release notes of what is new. Before FPP 10, once a day: `git/releases/os` and `plugin/…/updates` |
| Remote Falcon and PulseMesh | Every 10 seconds during a show, otherwise every 30 | Their own status pages on the player. That of PulseMesh is on port 8089 |
| Tailscale | Every 5 minutes during a show, otherwise every minute | The same |
| Another controller that is out of reach | Every 15 seconds, and every 5 minutes if nobody knows it | `fppd/multiSyncSystems`, `system/status?ip[]=…` on a controller that answers |
| Controllers without FPP | Every 30 seconds once you added one. Otherwise only which ones there are, every 5 minutes | `fppd/multiSyncSystems`, `system/status?type=…&ip[]=…`, and `/proxy/…/api` for the ports of a Falcon V5. For a Genius, `/proxy/…/api/` with `config` (every 5 minutes), `device` (every hour), `test_mode` and `last_current_readings` |
| Logs | Every minute during a show, otherwise every 5. Every 15 seconds while you look at them. Only files that grew | `file/Logs/…` |

This is about 20 small requests a minute for a controller without plugins, and about 30 when it measures current or has the brightness plugin. You can lower this with the [update interval](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#power-updates-mqtt-and-lights).

### What MQTT adds

With [MQTT](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#instant-updates-with-mqtt-optional), FPP announces changes itself. The integration does not go by the state in those messages, and only takes the title and artist of a song from them. Each one is a reason to ask right away, and messages that come together count as one. So HTTP remains the single source, and nothing breaks when the broker is down.

## When a controller does not answer

One lost request says little, above all on Wi-Fi. So the integration keeps the last known state, asks again within 10 seconds, and calls a controller unavailable after 30 seconds without an answer. The check before a show asks three times, five seconds apart, so it knows sooner.

If a controller is off when Home Assistant starts, Home Assistant itself tries again less and less often, in the end every ten minutes. So the integration looks every 10 seconds until the controller answers. When you chose its [outlet](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power), it waits for that to be on first.

A name that ends in *.local* is looked up with multicast DNS and is only valid for two minutes. Weak Wi-Fi often loses multicast, while everything else still gets through. So the integration remembers the last address and uses it until the name is back, after checking that the same controller still answers there.

**Out of reach, but still there.** While a controller does not answer, the integration asks the others about it every 15 seconds. FPP can ask one controller for the status of another, as its MultiSync page does (`system/status?ip[]=…`), and it knows all the addresses that a controller has announced, including those on a network of the show that Home Assistant cannot reach. From the answer, the integration only takes what plays and the warnings. Without an answer, it asks less and less often, in the end every five minutes. It asks nothing while the [outlet](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power) of the controller is off.

Controllers are recognized by the ID that FPP gives them, not by their address. That is why a controller can move to another address without becoming a new device.

## What happens to a frame

It helps to know in which order FPP builds each frame, because it explains what is drawn over what. In FPP 10:

1. **The sequence** gives the colors of the frame.
2. **Effects** that you started are added.
3. **Pixel overlays** go over that. First the models, such as those you control [as lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Models-as-lights). Then the ranges of channels that are held at one value: that is how props are [turned off](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card#turning-things-off), so they stay dark whatever the models do. Devices under [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#how-it-works) use both: a model for a run, and a held channel for off.
4. **A light test** goes over everything before it. That is why a test also lights a prop that you turned off.
5. **The `fpp-brightness` plugin** multiplies the channels by its [level](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness). That is why the level also changes tests and models.
6. **The outputs** use the brightness, gamma and color order of each string, and send the data to the pixels.

The integration only sets what steps 3, 4 and 5 do. It never touches your sequences or your string setup.

## What it changes on your controllers

Nothing, until you or an automation asks for it. Then it uses these:

| What you do | What the controller gets |
| --- | --- |
| Play, stop, volume, presets, plugin commands | The FPP command with that name |
| Test lights | `Test Start` and `Test Stop` |
| Check pixels | `Check Pixel Count` |
| Brightness | `Brightness`, for each controller by itself |
| Switch the power of a port, or reset fuses | `Set Port Status` |
| Turn off a port or prop | `overlays/range/…`, and `Set Port Status` for a whole port with an electronic fuse |
| Turn off an effect, or let it wait for someone | `overlays/range/…` for one channel |
| Run an effect | The model of the device: `overlays/model/…`, `Overlay Model Fill` and `Overlay Model State`, `Trigger Command Preset` and `Trigger Command Preset In Future` |
| Set up an effect | Two command presets for each device, in `commandPresets.json`. With a newer brightness plugin also `Brightness Exclude Add` and `Brightness Exclude Remove` |
| Models as lights | `Overlay Model Fill`, `Overlay Model Effect`, `Overlay Model Clear` and `Overlay Model State` |
| Test a group of props | `Test Start` on each controller that sends to it |
| Show another viewer page, or turn managed PSAs on or off | The command of the Remote Falcon plugin with that name |
| Let FPP pass on questions to a Falcon | Its address in the Proxy Settings, `proxies` |
| Skip a show | The start date of its entries in the schedule, `schedule` and `schedule/reload`, until the show is over. `Stop Now` if it plays already |
| Another end for a show that plays | `Extend Schedule` with the difference in seconds, and 0 for the rest of the schedule |
| Restart, reboot, shut down | FPP's own addresses for these |

It never writes playlists or sequences. The only settings it writes are the command presets of your [effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects) and the address of a [Falcon that does not show its ports](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers#the-ports-of-a-falcon-are-missing), and it leaves yours as they are. In the schedule, it only changes the start date of entries while you [skip a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show), and puts it back afterwards. The brightness plugin remembers its level, and FPP forgets the rest when it restarts.

A few things happen by themselves, but only after you turned something on: brightness by daylight sends levels during a show, and props that you turned off are held at 0 again every minute, because FPP forgets that when it restarts. The same goes for [effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects) that are off. Those that wait for someone are held at 0 and let go when your sensors change.

**When FPP restarts,** it can be back within three seconds, between two questions. So the integration also looks at how long FPP says that it has been running. When that starts anew, FPP is told at once what has to stay off.

## What Home Assistant remembers

Controllers are often off, so part of what you see comes from Home Assistant's own storage: files in `.storage` that start with `fpp.`

| File | What is in it |
| --- | --- |
| `fpp.checks` | The schedule, and the result of the last check |
| `fpp.wiring` | Ports and props, and what you turned off |
| `fpp.pixels` | The last count of pixels, and what you called normal |
| `fpp.levels`, `fpp.volumes`, `fpp.daylight` | The brightness and volume of each controller, and whether the daylight is followed |
| `fpp.effects` | What you chose for each effect: off, the amount, the end of a run. Also when someone was there last |
| `fpp.boards` | What is plugged in on controllers without FPP |
| `fpp.changes` | How the ports were when you last chose **Done** under [what changed](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card) |
| `fpp.bitrates` | Which songs have a variable bitrate, and those that you leave as they are |
| `fpp.weather` | Which weather you were told about |
| `fpp.skips` | Shows at other times, and shows that you skip, so that a restart does not lose them. Also the entries of FPP's schedule as they were |
| `fpp.logs` | The last three days of the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs), at most 1500 lines for each player |
| `fpp.history` | The last 400 shows, for the [history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history) |
| `fpp.currents` | What each port [usually draws](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card#a-port-that-draws-less-than-usual) with each song |
| `fpp.favorites` | How often each song was requested |

They are part of a backup of Home Assistant. Do not edit them while it runs.

## Privacy

- Everything stays in your network, except the calls to Remote Falcon if you add an [API token](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token), and pictures of songs from wherever those are.
- Nothing about your use is collected.
- The status pages and logs of plugins can hold keys, sign-in links and email addresses. Only the fields that are needed are picked from a status page, and logs are cleaned before anything is kept.
- Passwords and tokens are stored in the configuration of Home Assistant, like those of any integration, and are left out of the diagnostics.

## Read the source

All of it is in [custom_components/fpp](https://github.com/pdobrien/FalconPlayer-HA/tree/main/custom_components/fpp):

| File | Subject |
| --- | --- |
| `api.py` | Every request to FPP |
| `coordinator.py`, `push.py`, `names.py` | Asking regularly, MQTT, and *.local* names |
| `check.py`, `watch.py`, `power.py`, `shutdown.py`, `waiting.py`, `alerts.py` | The check before a show, problems during it, the outlets of the controllers, and messages |
| `visitors.py` | Messages about requested songs, from asking to playing |
| `boards.py` | Controllers without FPP, such as Falcon and Genius |
| `effects.py` | Snow machines, moving heads and relays, and waiting for someone |
| `psa.py`, `autoplay.py`, `voice.py`, `snapshots.py` | PSAs, those that play by themselves, announcements over the music, and pictures for messages |
| `wled.py` | WLED boards in the show, from the entities of Home Assistant's own integration |
| `times.py`, `skip.py`, `moves.py`, `schedule.py` | Changing the times of a show and skipping one, and what has to change for that |
| `levels.py`, `daylight.py` | Brightness and volume |
| `outlook.py` | Weather alerts |
| `wiring.py`, `pixels.py`, `usual.py`, `testing.py` | Ports and props, counting pixels, ports that draw less than usual, and light tests |
| `plugins.py`, `journal.py`, `logs.py`, `history.py` | Plugins, the logs, and the history |
| `settings.py`, `report.py` | Settings on the card, and the file for a problem report |
| `www/fpp-card.js` | Both cards |

The tests run against a simulated controller, and on the oldest supported version of Home Assistant as well as the newest.
