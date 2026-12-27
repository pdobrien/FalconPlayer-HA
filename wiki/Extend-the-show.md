People are still coming, and the show is about to end. Select **Extend** next to **Stop** on the card, and choose how much longer. You first see everything that moves, with its new time.

![The card with the times that move when the show runs 30 minutes longer](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/extend.png)

## What moves

This is for one evening, up to two hours. What moves with the end of the show:

- **The entries of FPP's schedule** up to two hours after the show, such as turning requests off, *All Lights Off* or *Shutdown*. FPP does this itself, and your schedule stays as it is.
- **The automations you choose** under **After the show** in the options of the player, such as those that turn off the power of the controllers or turn on the lights of your house. They need a trigger with a fixed time. On such an evening, the automation is disabled for a minute around its usual time, and runs later, if its conditions are met then. On every other evening this does nothing to it, so it also runs without this integration.

If the schedule already turned Remote Falcon requests off for the end of this show, they go on again, and off at the later time. This needs an API token (see [Remote Falcon](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins)).

**End as usual** takes it back.

## Which automations to choose

Think of what happens after a normal show, for example:

| Time | What | Where | What to do |
| --- | --- | --- | --- |
| 21:55 | Turn requests off | FPP's schedule | Nothing, FPP moves it |
| 22:00 | The show ends | FPP's schedule | Nothing |
| 22:02 | Turn the lights of the house on | Home Assistant | Choose this automation |
| 22:10 | Shut down the controllers | FPP's schedule | Nothing |
| 22:30 | Turn the power of the controllers off | Home Assistant | Choose this automation |

If you forget the last one, the controllers lose their power in the middle of the longer show. The card reminds you when you have not chosen any. It cannot know that one is missing, so read the list before you confirm.

An automation with another kind of trigger, such as sunset or a state, cannot be chosen, because Home Assistant does not know when it would run.

If Home Assistant restarts in the meantime, it still runs the automation at the later time, or up to two hours after that.

## Limits

- Extend a show while it plays. Once FPP finishes the last song, it is too late.
- You can extend again, or go back with **End as usual**, but only until the first entry of FPP's schedule would have run without this. After that, FPP would forget those entries, and your controllers would stay on. So when in doubt, choose more time at once.
- Nothing can move past midnight, for the same reason.
- FPP keeps this in memory. When FPP restarts or you save its schedule in the meantime, look at your controllers before you turn off their power.
- It only works for a show that the schedule started. One that you started by hand has no end to move.
- When the schedule starts another playlist before the new end, there is no room to extend.

## In an automation or script

`fpp.extend_show` does the same in an automation or script:

```yaml
action: fpp.extend_show
target:
  entity_id: media_player.fpp
data:
  minutes: 30
```

## How it works

FPP has a command for this, *Extend Schedule*, with two numbers: how many seconds to add, and how far ahead to look for other entries that have to move as well. The integration reads the schedule, works out how far that has to be, and sends the command once. It then reads the schedule again to see whether everything moved, and tells you if something did not.

FPP does not change the schedule file. It keeps the shift in memory, for entries up to a certain time. Two of the limits above follow from that:

- Each time you extend, FPP works out all times again from the usual ones, and it leaves out what is already past. An entry that moved from 21:55 to 22:25 would be gone if you extend again at 22:00.
- When fppd restarts, or you save the schedule, everything is back at its usual time.

For your automations, Home Assistant turns the automation off from 30 seconds before its usual time to 30 seconds after it, and triggers it later with its conditions. An automation that is off when you extend, or that someone turns off before its time, is left alone and does not run. This is kept on disk, so a restart in between does not leave it turned off.

To watch it happen, look in the [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs): there is a line when a show is extended.
