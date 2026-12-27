![The check before the show, and Remote Falcon with waiting requests](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/ready.png)

## What it checks

Before each scheduled show, the integration checks:

- Every controller can be reached and runs FPP: the player and the remotes that Home Assistant knows.
- The schedule is on, and the playlist exists.
- The player and every remote have the sequences of the playlist, and of the one for Remote Falcon.
- No fuse has tripped, and no light test is still running.
- Remote Falcon and PulseMesh work, if you use them.

FPP's own warnings, weak Wi-Fi, a weak power supply, a needed restart and ports or props that you turned off are mentioned, but do not count as a problem. Shows that follow each other count as one.

## When

It starts 30 minutes before the show. Change that in the options of your player's integration entry, under **Show check and messages**, for example to 15 if that is when your controllers get power. 0 turns it off. Controllers get three minutes to start before they count as a problem. After that, the check goes on every minute until the show starts, so you also hear when something is solved or breaks. A new problem has to last three minutes, because controllers that restart go through several. The last look, a minute and a half before the show, tells anything that is different.

The controllers can be off the rest of the time. Home Assistant remembers the schedule, so it also notices when the player does not turn on. After changing the schedule in FPP, leave the player on for a minute.

## The result

**Show check** is *Ready*, *Not ready* or *Checking*, with the details in its attributes. Each result worth a message is also the event `fpp_show_check`. It can also send [messages to your phone](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone).

The attributes of **Show check**:

| Attribute | What it is |
| --- | --- |
| `problems`, `notes` | What is wrong, and what else is worth knowing |
| `checked`, `start` | When it checked, and when the show starts that it checked for |
| `next_show`, `next_start` | The next show of the schedule, also while the player is off |
| `next_check` | When it checks by itself |

The event is described under [events](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#events).
