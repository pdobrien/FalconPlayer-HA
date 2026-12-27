Each controller is one device. The examples in this wiki use a controller named *FPP*, so its entities start with `fpp`, such as `media_player.fpp`. Yours have the name of your controller.

## Playing

| Entity | What it is for |
| --- | --- |
| Media player | Play, pause, stop, skip, volume, pick a playlist, browse playlists and sequences |
| Status, Playlist, Sequence, Media file | What is playing |
| Next item | The next song of the running playlist, after shuffling. Unknown when FPP still has to shuffle, or when the show ends first |
| Out of step | On a remote: turns on when it does not play what its player plays, for 30 seconds or longer |
| Playing | A simple on/off for automations |
| Stop after current item, Stop after loop | Buttons for a graceful end |
| Preset … | A button for each command preset |
| All Lights Off | Blanks all lights once |

Titles and artists come from the tags of your media files. A file without tags shows its name.

## Schedule

| Entity | What it is for |
| --- | --- |
| Next scheduled playlist, Next scheduled start | What FPP's scheduler does next |
| Scheduled end | When the schedule ends the running show |
| Show check, Check show now | Whether everything is ready for the next show, see [Check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) |
| Shows | A calendar with the shows of the next weeks, which can also trigger automations |

## Testing and brightness

| Entity | What it is for |
| --- | --- |
| Test lights, Test which lights, Test pattern, Test brightness | See [Testing lights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Testing-lights) |
| Brightness | The level of the `fpp-brightness` plugin, if it is installed |
| Brightness of all controllers | On a player: one level for the player and its remotes, see [Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness) |
| Brightness by daylight | A switch, if you chose that in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#brightness-by-daylight). It is off while someone chose another brightness for the show, and the `paused` attribute is then `true`. The `goal` attribute has the brightness for the light outside |
| Check pixels, Pixels | On boards that measure the current: counts the pixels that respond, and turns on when some do not. See [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels) |

## Health

| Entity | What it is for |
| --- | --- |
| Port fuses, Total current | On boards that measure this. Port fuses lists the ports that tripped |
| Warnings, Power supply, Restart needed, FPP update, FPP service, Scheduler | Problems and health |
| Wi-Fi signal | On controllers with Wi-Fi, in dBm. The `quality` attribute has FPP's word for it: excellent, good, fair or weak. Short dips are left out, so a real change takes a few minutes to show |
| Storage used, CPU temperature, and what your cape measures | Diagnostics, with long-term statistics |
| Power and current of each port | Turning a port on also resets its fuse |
| Remote Falcon, PulseMesh, Tailscale | Whether each one is connected and works. The `problems` attribute tells what is wrong. Only with the plugin installed |

Turning a port on also resets its fuse. FPP turns the ports on when the lights start and off when they stop, so a port you switch off comes back with the next show. To keep a port or prop dark, turn it off on the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card).

## Requests

| Entity | What it is for |
| --- | --- |
| Song request | An event for each song that visitors choose, see [events](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#events) |
| Requested songs today | How many of those songs went to FPP |
| Most requested song | The one that played most often this season because visitors chose it. The attributes have the top ten of today and of the season |
| Songs waiting, Viewer control | The requests or votes, and a switch to turn requests off. Needs a Remote Falcon API token |

See [Remote Falcon and other plugins](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins).

## Maintenance

| Entity | What it is for |
| --- | --- |
| Restart FPP service | Restarts the player. This stops a running show |
| Reboot, Start next scheduled item, CPU usage, Memory usage, MQTT | MQTT shows whether FPP reaches its broker, and is unknown when FPP does not use one |
| A button for each other FPP command without arguments | Includes those of plugins such as Remote Falcon. Under *Configuration* on the device page |

## Not enabled at first

Everything is enabled, except for a few that you can enable yourself:

- **Shut down**, because only someone at the controller can turn it on again
- **Switch To Player Mode** and **Switch To Remote Mode**, because they take a show apart
- Power and current of ports that have no pixels set up in FPP

Current sensors change often during a show. If your database grows too fast, disable some or raise the update interval.

## Controllers in remote mode

A controller in remote mode follows its player. Its media player only offers the volume, and it has no playlist, schedule or stop entities. Out of step needs both to be in Home Assistant, with an update interval of 30 seconds or less. Start playlists on the player.
