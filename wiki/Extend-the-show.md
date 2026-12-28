People are still coming, and the show is about to end. Select **Extend** under [Show timing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#show-timing) on the card, and choose how much longer. You first see everything that moves, with its new time.

![The card with the times that move when the show runs 30 minutes longer](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/extend.png)

## What moves

This is for one evening, up to two hours. What moves with the end of the show:

- **The entries of FPP's schedule** up to two hours after the show, such as turning requests off, *All Lights Off* or *Shutdown*. FPP does this itself, and your schedule stays as it is.
- **The automations on your card,** if they run at a fixed time within an hour after the usual end of the show. Such as those that turn off the power of the controllers or turn on the lights of your house. All other automations in Home Assistant are left alone. See [below](https://github.com/pdobrien/FalconPlayer-HA/wiki/Extend-the-show#which-automations-move).

On such an evening, the automation is disabled for a minute around its usual time, and runs later, if its conditions are met then. On every other evening this does nothing to it, so it also runs without this integration.

If the schedule already turned Remote Falcon requests off for the end of this show, they go on again, and off at the later time. This needs an API token (see [Remote Falcon](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins)).

**End as usual** takes it back. To let a show end sooner than usual, see [End a show early](https://github.com/pdobrien/FalconPlayer-HA/wiki/End-a-show-early).

## Which automations move

Think of what happens after a normal show, for example:

| Time | What | Where | What to do |
| --- | --- | --- | --- |
| 21:55 | Turn requests off | FPP's schedule | Nothing, FPP moves it |
| 22:00 | The show ends | FPP's schedule | Nothing |
| 22:02 | Turn the lights of the house on | Home Assistant | Have this automation on the card |
| 22:10 | Shut down the controllers | FPP's schedule | Nothing |
| 22:30 | Turn the power of the controllers off | Home Assistant | Have this automation on the card |

Add them in the settings of the card, under **Automations**. There you can also turn them on and off, and run them. If you have several cards, it is about the one where you select **Extend**.

If you forget the last one, the controllers lose their power in the middle of the longer show. The card tells you when no automation moves. It cannot know that one is missing, so read the list before you confirm.

**Others:** choose an automation in the options of the player, under **After the show**, when you do not want it on the card, or when it runs between one and two hours after the show. An automation on the card that has nothing to do with the end of the show moves too when it runs within that hour, so keep such an automation off the card.

An automation with another kind of trigger, such as sunset or a state, does not move, because Home Assistant does not know when it would run.

If Home Assistant restarts in the meantime, it still runs the automation at the later time, or up to two hours after that.

## Limits

- Extend a show while it plays. Once FPP finishes the last song, it is too late.
- You can extend again, or go back with **End as usual**, but only until the first entry of FPP's schedule would have run without this. After that, FPP would forget those entries, and your controllers would stay on. So when in doubt, choose more time at once.
- Nothing can move past midnight, for the same reason.
- FPP keeps this in memory. When FPP restarts or you save its schedule in the meantime, look at your controllers before you turn off their power.
- A show that [started early](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-a-show-early) can only be extended after its usual start.
- It only works for a show that the schedule started. One that you started by hand has no end to move.
- When the schedule starts another playlist before the new end, there is no room to extend.

## In an automation or script

`fpp.extend_show` does the same in an automation or script. It does not know your card, so it only moves the automations that you chose in the options, under **After the show**:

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

An automation can have several times, and do something else at each of them by looking at which trigger it was. It gets the same trigger as at its usual time, so that works. Its conditions are about the later time, so a condition such as *before 23:00* can keep it from running.

To watch it happen, look in the [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs): there is a line when a show is extended.
