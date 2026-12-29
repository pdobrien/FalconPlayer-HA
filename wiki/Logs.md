![Everything that happened during a show, and only the problems](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/logs.png)

The **Logs** block of the card shows the current or last show, from half an hour before it started. **Show earlier** adds the rest of the last three days. For what happened before, see [Show history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history).

## What is in there

Home Assistant reads the logs of the player and its remotes every minute during a show, every five minutes the rest of the time, and every 15 seconds while you look at them. It keeps what matters, so you can still see it when the controllers are off. Most lines are left out, because they are of no use to you, and the others are put in plain words. The same problem within ten minutes is one line that tells how often it happened. **All logs in FPP** leads to the complete files.

| File on the controller | What is taken from it |
| --- | --- |
| `fppd.log` | Commands, starts, stops and crashes of FPP, the connection to MQTT, and errors |
| `plugin-remote-falcon.log` | Requests, starts of the plugin, and errors |
| `pulsemesh-connector.log` | Connections, and errors |
| `plugin-fpp-tailscale.log` | Installs, stops, and errors |
| `/var/log/syslog` | What Linux says about power, Wi-Fi and Tailscale |

The songs and the problems on the card do not come from the logs, but from what Home Assistant sees itself. The small steps of [brightness by daylight](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#brightness-by-daylight) are left out, or there would be a line every half a minute.

It asks for the size of each file first, and only reads the end of those that grew. That keeps it light for the controller. At most 1500 lines are kept for each player.

The times come from the controller. If its clock is wrong, its lines are in the wrong place. Lines from the future or from more than three days ago are left out, because a controller without a clock starts with an old date.

FPP's logs also contain links to sign in to Tailscale, email addresses, network addresses and keys. These are taken out before anything is kept or shown.
