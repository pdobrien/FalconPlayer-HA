Each controller is one device. The examples in this wiki use a controller named *FPP*, so its entities start with `fpp`, such as `media_player.fpp`. Yours have the name of your controller.

## Playing

| Entity | What it is for |
| --- | --- |
| Media player | Play, pause, stop, skip, volume, pick a playlist, browse playlists and sequences |
| Status, Playlist, Sequence, Media file | What is playing. Status is one of FPP's own states, such as idle, playing, paused, stopping gracefully or testing |
| Mode | Player, remote or bridge |
| Next item | The next song of the running playlist, after shuffling. Unknown when FPP still has to shuffle, or when the show ends first |
| Out of step | On a remote: turns on when it does not play what its player plays, for 30 seconds or longer. See [below](https://github.com/pdobrien/FalconPlayer-HA/wiki/Entities#how-out-of-step-is-decided) |
| Playing | A simple on/off for automations |
| Stop after current item, Stop after loop | Buttons for a graceful end |
| Preset … | A button for each command preset |
| All Lights Off | Blanks all lights once |

Titles and artists come from Remote Falcon, from the tags of your media files, or from the file names, see [Song names](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#song-names).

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
| Brightness of all controllers | On a player: one level for the player and its remotes, unless you chose not to link them, see [Brightness](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness) |
| Volume of all controllers | The same for the volume, if you [chose to link it](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#volume) |
| Brightness by daylight | A switch, if you chose that in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#brightness-by-daylight). It is off while someone chose another brightness for the show, and the `paused` attribute is then `true`. The `goal` attribute has the brightness for the light outside |
| Effects, such as Snow machine | A select with "With the show" and "Off" for each device that you [set up](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects), with the attributes `running`, `runs_until`, and `waiting` while it is off because nobody is there. For snow and fog also a number, how much a run makes |
| Check pixels, Pixels | On boards that measure the current: counts the pixels that respond, and turns on when some do not. See [Check pixels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-pixels) |

## Health

| Entity | What it is for |
| --- | --- |
| Port fuses, Total current | On boards that measure this. Port fuses lists the ports that tripped |
| Warnings, Power supply, Restart needed, FPP update, FPP service, Scheduler | Problems and health |
| FPP software, and one for each plugin | Update entities, which tell about [newer versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#newer-versions). FPP has no version numbers for plugins, so these say *Newest* or *Older*. They cannot install anything, and stay as they are while the controller is off |
| Wi-Fi signal | On controllers with Wi-Fi, in dBm. The `quality` attribute has FPP's word for it: excellent, good, fair or weak. Short dips are left out: it is the second best of the last five readings, a minute apart. So a real change takes a few minutes to show |
| Storage used, CPU temperature, and what your cape measures | Diagnostics, with long-term statistics |
| Power and current of each port | Turning a port on also resets its fuse |
| Receiver … | One for each receiver with props on it, such as *Receiver 33-36*. On when the [outlet you chose for it](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power) is on, and unknown without one |
| Reset tripped fuses | A button, on boards that tell about their fuses. Turns on the ports that tripped, and no others |
| Remote Falcon, PulseMesh, Tailscale | Whether each one is connected and works. The `problems` attribute tells what is wrong. Only with the plugin installed |
| Announcement Assistant | On when it has announcements, and FPP has all the recordings. The attributes have the `announcements`, `played_today`, `last_announcement`, `last_played` and `problems`. Only with the plugin installed |

FPP turns the ports on when the lights start and off when they stop, so a port you switch off comes back with the next show. To keep a port or prop dark, turn it off on the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card).

## Controllers without FPP

Each [controller of another maker](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers) that you added to the show is a device of its own. It only has entities for what it tells:

| Entity | What it is for |
| --- | --- |
| Connectivity | Whether FPP reaches it |
| Temperature, Processor temperature, Voltage, Total current, Port … current | Its measurements, with long-term statistics |
| Temperature limit | On when it is so hot that it dims its lights |
| Test mode | On when it ignores the show for a test |
| Port fuses | On when a fuse has blown. The `blown_ports` attribute has which ones |
| Receiver … | Whether a receiver answers |
| Frame rate | How many frames a second it gets |
| Reset tripped fuses | A button that gives power to ports with a blown fuse again. Only on a Falcon V5 |
| On since | When it was turned on |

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

Current sensors change often during a show. If your database grows too fast, disable some or raise the update interval. Voltages are only told again after a change of 0.1 V, and temperatures after about 1 °F (0.5 °C), because they flicker all the time. See [what it needs](https://github.com/pdobrien/FalconPlayer-HA/wiki/FAQ#your-show-and-your-data).

## Controllers in remote mode

A controller in remote mode follows its player. Its media player only offers the volume, and it has no playlist, schedule or stop entities. Out of step needs both to be in Home Assistant, with an update interval of 30 seconds or less. Start playlists on the player.

### How out of step is decided

Every 10 seconds, the integration compares the file names of the sequences that the remote and its player report. Each controller is asked at its own moment, so around the change of a song they always differ for a while. Only a difference counts that lasts 30 seconds, or twice the update interval if that is longer.

This tells you that a remote plays the wrong sequence or none at all. It does not measure how many milliseconds a remote is behind.

## Useful attributes

For templates and automations:

| Entity | Attributes |
| --- | --- |
| Media player | `sequence`, `playlist_item`, `playlist_items` |
| Next item | `artist`, and `requested` when a visitor asked for it |
| Out of step | `expected`, `actual` |
| Port fuses | `tripped_ports` |
| Receiver … | `outlet`, `ports`, `props`, `protocol` |
| Pixels | `problems`, `counted` |
| Restart needed | `fppd_restart`, `reboot` |
| Show check | See [the result](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show#the-result) |
| Brightness by daylight | `source`, `paused`, `goal` |
| Remote Falcon | `problems`, `mode`, `playlist`, `version` |
| PulseMesh | `problems`, `files`, `songs`, `songs_not_ready`, `version` |
| Tailscale | `problems`, `status`, `ip`, `dns_name` |
| Songs waiting | `songs`, `votes` |
| Most requested song | `today`, `season`, `season_total`, `since` |
