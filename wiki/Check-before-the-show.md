<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/preshow.png" alt="The preshow check on the card, with its settings" width="390">

## What it checks

Before each scheduled show, the integration checks:

- Every controller can be reached and runs FPP: the player and the remotes that Home Assistant knows.
- The schedule is on, and the playlist exists.
- The player and every remote have the sequences of the playlist, and of the one for Remote Falcon.
- No fuse has tripped, and no light test is still running.
- Remote Falcon and PulseMesh work, if you use them.
- Receivers and [other things](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#other-things-on-an-outlet) that the show needs have power, if you chose their outlets.
- [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects), such as a snow machine, have power, if you chose their outlets and did not turn them off.
- [Controllers without FPP](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers) that you added to the show can be reached, are not in their test mode or too hot, and have no blown fuse.
- [WLED boards](https://github.com/pdobrien/FalconPlayer-HA/wiki/WLED) that you added to the show can be reached and do not ignore it.

FPP's own warnings, [songs with a variable bitrate](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting#songs-with-a-variable-bitrate), weak Wi-Fi, a weak power supply, a needed restart and ports or props that you turned off, and ports that [draw less than usual](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card#a-port-that-draws-less-than-usual) are mentioned, but do not count as a problem. The same goes for effects that you turned off, and for those that wait for someone while none of their sensors is available. Shows that follow each other count as one.

## When

It starts 30 minutes before the show. Change that under **Preshow check** on the dashboard card, for example to 15 if that is when your controllers get power. The same settings are in the options of your player's integration entry, under **Show check and messages**, where 0 turns the check off. Controllers get five minutes to start. If you chose their [outlets](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power), the check waits until the last one has been on for that long, and only then looks at anything. So outlets that go on at 5:15 mean a check at 5:20. If the show starts before that, it looks a minute and a half before the start. Without outlets, the five minutes begin with the check.

After that, the check goes on every minute until the show starts, so you also hear when something is solved or breaks. A new problem has to last three minutes, because controllers that restart go through several. The last look, a minute and a half before the show, tells anything that is different.

The controllers can be off the rest of the time. Home Assistant remembers the schedule, so it also notices when the player does not turn on. After changing the schedule in FPP, leave the player on for a minute.

## The result

On the [dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#preshow-check), **Preshow check** shows it, and **Check now** looks right away. What is wrong also appears at the top of the card, under the song.

**Show check** is *Ready*, *Not ready* or *Checking*, with the details in its attributes. Each result worth a message is also the event `fpp_show_check`. It can also send [messages to your phone](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone).

The attributes of **Show check**:

| Attribute | What it is |
| --- | --- |
| `problems`, `notes` | What is wrong, and what else is worth knowing |
| `checked`, `start` | When it checked, and when the show starts that it checked for |
| `next_show`, `next_start` | The next show of the schedule, also while the player is off |
| `times` | The show that runs and the next one, each with `start` and `end` as they are planned now, and `usual_start` and `usual_end`. See [Start and end of a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show) |
| `skipped` | The shows that you chose to [skip](https://github.com/pdobrien/FalconPlayer-HA/wiki/Skip-a-show) |
| `next_check` | When it checks by itself |
| `waits_until` | Until when it waits for the controllers to start |

The event is described under [events](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#events).

## How it works

Home Assistant keeps a copy of FPP's schedule, and sets a timer for the time of the check. So nothing depends on the player being on.

- **It asks, and does not go by what it already knows.** Each controller gets up to three tries, five seconds apart. Then everything about it is read again: warnings, fuses, files and plugins.
- **Files:** it reads the playlist, including the playlists inside it, and compares the names of the sequences with the files on every controller. It only looks at names. An old version of a sequence on a remote is not noticed, and neither is a missing music file.
- **Remotes** are all controllers in Home Assistant that are in remote mode, if MultiSync is on in the player. A controller that was never reached counts too, because it may be a remote.
- **How often it looks:** every 30 seconds until there is a first result, and then every minute.
- **Messages:** after the first one, a new problem has to last three minutes, and there are at least five minutes between two messages. The last look is an exception to both.
