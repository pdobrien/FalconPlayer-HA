It starts to rain, or nobody is left outside. Select **End early** under [Show timing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#show-timing) on the card, and choose a time or **Now**. You first see everything that moves, with its new time.

![The card with the times that move when the show ends half an hour early](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/endearly.png)

**Stop** is something else: it only stops the lights. What usually follows the show still waits for its usual time, so your controllers stay on and the lights of your house stay off until then.

## What moves

This is for one evening. Everything moves by as much as the end of the show:

- **The entries of FPP's schedule** up to two hours after the show, such as *All Lights Off* or *Shutdown*, and those shortly before its end, such as turning requests off. Your schedule stays as it is.
- **The automations on your card,** if they run at a fixed time within an hour after the usual end of the show. Such as those that turn on the lights of your house, or turn off the power of the controllers. These are the same as when you [extend the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Extend-the-show#which-automations-move), and so are those in the options, under **After the show**.

An example, for a show that ends at 21:15 instead of 21:59:

| What | Usually | This evening |
| --- | --- | --- |
| Turn requests off, in FPP's schedule | 21:55 | 21:11 |
| The show ends | 21:59 | 21:15 |
| Turn the lights of the house on, in Home Assistant | 22:01 | 21:17 |
| Shut down the controllers, in FPP's schedule | 22:15 | 21:31 |
| Turn the power off, in Home Assistant | 22:30 | 21:46 |

What usually comes a few minutes before the end can be too late for its new time, for example when you choose **Now**. Then it happens right away.

FPP ends the show the way you chose in its schedule: after the song, after the last song of the playlist, or at once. The card tells which. Leave enough time between the end of the show and turning off the power, as on any other evening.

**End as usual** takes it back, as long as the show plays. If requests were turned off already, they go on again.

## Limits

- It only works for a show that the schedule started, while it plays. For one that you started by hand, use **Stop**.
- When the schedule starts another playlist right after this one, the two cannot be moved apart. A playlist that starts later is left alone, and so is what follows that one.
- A show that [started early](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-a-show-early) can only end early after its usual start.
- FPP keeps this in memory. If the player restarts before the usual end of the show, FPP starts the show again, and runs what follows it at the usual times.

## In an automation or script

```yaml
# End the show when it starts to rain
triggers:
  - trigger: state
    entity_id: binary_sensor.rain
    to: "on"
conditions:
  - condition: state
    entity_id: media_player.fpp
    state: playing
actions:
  - action: fpp.end_show_early
    target:
      entity_id: media_player.fpp
```

Add `time: "21:15:00"` under `data` for a time of your own. The action does not know your card, so it only moves the automations that you chose in the options, under **After the show**.

## How it works

It is the same command as for extending, *Extend Schedule*, with a negative number of seconds. FPP takes at most three hours at once, so for more than that it is sent several times. FPP then ends the show at the new time and marks it as stopped by you, so that its schedule does not start it again.

The second number of the command says how far ahead to look for entries that have to move as well. An entry that would be in the past is left out by FPP. So the integration looks for those that belong before the end of the show, and sends them itself, with the same arguments and to the same controllers. An entry that repeats during the day is not one of them. Then it reads the schedule again to see whether everything moved, and tells you if something did not. When an entry would come within ten seconds from now, the end is a few seconds later, because FPP could miss it or run it twice.

Home Assistant runs your automations at their new time, with their conditions and the same trigger as always. Around the usual time, it turns the automation off for one minute, so that it does not run twice. This is kept on disk, so a restart in between does not leave it turned off. An automation that is off, or that someone turns off before its new time, does not run.

In the [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) there is a line when a show ends early.
