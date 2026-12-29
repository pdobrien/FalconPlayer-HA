Bad weather is coming, guests are here early, or people are still outside when the show is about to end. Open **Start and end** under [Show timing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#show-timing) on the card, and change one of the times or both. Below them is everything that happens around the show, with its usual time and the new one, and who does it: **HA** is an automation of Home Assistant, and **FPP** is FPP's own schedule. Nothing changes until you confirm.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/times.png" alt="The start and the end of the show, and below them everything that moves" width="390">

In a hurry? **Extend 15 mins** and **Extend 30 mins** at the top do that with one tap, and each tap adds more.

## Choose the times

Enter a time, or use the minutes below it. Both show the same: the minutes count from the usual time, so *-15* is a quarter of an hour earlier, and *30* is half an hour later. **-** and **+** go in steps of five minutes, and you can type any number.

This is about the show that plays, or else the next one, also when that is tomorrow. While a show plays, only its end can change. It works with your controllers off, too.

- **For one evening:** this is how it is at first. The next show is as usual again, and you do not have to put anything back. Until then, the top of the block shows what is different.
- **For good:** check **Make this change permanent**. See [below](#make-this-change-permanent).

**Back to usual** takes a change for one evening back. What already happened is not undone, so controllers that are on stay on.

## What moves

What belongs to the start of the show moves with its start, and what belongs to the end moves with its end. For a show from 17:30 to 22:00 that plays from 16:30 to 22:30 instead:

| Usual time | What | Where | New time |
| --- | --- | --- | --- |
| 17:15 | Turn the power of the controllers on | An automation on your card | 16:15 |
| 17:25 | Let visitors choose songs | FPP's schedule | 16:25 |
| 17:29 | Turn the lights of the house off | An automation on your card | 16:29 |
| **17:30** | **The show starts** | FPP's schedule | **16:30** |
| 21:55 | Turn requests off | FPP's schedule | 22:25 |
| **22:00** | **The show ends** | FPP's schedule | **22:30** |
| 22:02 | Turn the lights of the house on | An automation on your card | 22:32 |
| 22:10 | Shut down the controllers | FPP's schedule | 22:40 |
| 22:30 | Turn the power of the controllers off | An automation on your card | 23:00 |

- **With the start:** what happens in the three hours before the show, and in its first hour.
- **With the end:** what happens in the last hour of the show, and after it: up to two hours for FPP's schedule, and up to one hour for automations.
- **The rest stays.** If two shows are close to each other, what is between them goes with the nearer one.
- *Next scheduled start*, the calendar, the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) and the [brightness by daylight](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#brightness-by-daylight) go by the new times.

If requests in Remote Falcon were turned off already for the usual end, and you extend the show, they go on again, and off at the new time. This needs an API token (see [Remote Falcon](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins)).

### Which automations move

Those on your card, under **Automations** in its settings, if they run at a fixed time. If you forget the one that turns the power off, the controllers lose their power in the middle of a longer show. The card cannot know that one is missing, so read the list before you confirm.

- An automation that follows the sun, or that runs because of something else, stays as it is.
- An automation on the card that has nothing to do with the show moves too when it runs around that time. So keep such an automation off the card.
- **Others:** choose an automation in the options of the player, under **After the show**, when you do not want it on the card, or when it runs between one and two hours after the show.

## Make this change permanent

With this, all shows of that name at that time change from now on, not only the next one. The card changes the real thing:

- **Your automations** get the new times, as if you had edited them yourself. If the time is in a helper (*Date and/or time*), the helper gets the new time.
- **FPP's schedule** gets them in its own entries, for the show and for the commands around it. An entry at sunset, for example, gets another offset. If the player is off, it learns this as soon as it is on.

What is only for some days of the week is in the list as well, because the show of those days moves too.

Some automations cannot be changed this way: those that are not made in the editor of Home Assistant, and those that have their time in a blueprint. The card names them, so that you can change them yourself. Only an administrator can make a change permanent. To undo it, change the times back in the same way.

## When the controllers are off

The integration remembers what the schedule does. An automation on your card turns the controllers on at its new time. As soon as the player answers, it gets the new times. If the show should start in a few minutes, the card tells when it can really begin, because controllers take a while to start. The commands that come before the show then run right before it.

If nothing on the card turns the controllers on, turn them on yourself.

When a show starts *later* than usual, and the controllers get their power only after the usual start, FPP begins to play at first, because it cannot know better yet. The integration stops that after a few seconds, and the show starts at its new time.

## Limits

- A show can only start at another time of the same day. It can end up to 11 hours later, also after midnight.
- It cannot play at the same time as another show of the schedule.
- A permanent change cannot move something around the show to another day.
- A playlist that you started by hand has no end to move. A paused show has to go on first.
- A show that repeats in the schedule, such as every 30 minutes, cannot move.

## In an automation or script

[Extend show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#extend-show) and [End show early](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#end-show-early) do the same for one evening. They do not know your card, so they only move the automations that you chose in the options, under **After the show**.

## How it works

**The automations,** for one evening: Home Assistant runs the automation at its new time, with the same trigger as usual, and its conditions count. It turns the automation off from half a minute before its usual time until half a minute after it, so that it does not run twice. The automation itself is not changed. An automation that is off, or that someone turns off, does not run. If Home Assistant is off at the new time, it catches up for two hours. When an action in it ends with an error, or it is too late to catch up, you find that in the Logs and get a message, if you want [messages about problems](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone).

**FPP's schedule,** for one evening: each entry of the schedule has a first and a last day. The usual entry gets the day after as its first day, and there is a new one with the new times, only for that day. It takes the place of the usual one, which goes to the end of the list for as long as that, because the order tells FPP which show is more important. You can see this on FPP's Scheduler page. After the show, the integration puts everything back. If Home Assistant is off by then, the next evening is still as usual, because the entries take care of that themselves.

**A show that plays** does not follow its entry in the schedule. For its end, the integration sends *Extend Schedule* with the difference, also with a negative number. After that, both are the same, so FPP neither stops nor starts the show when it loads its schedule.

**For good,** the card uses the same way to save automations as the editor of Home Assistant. If one of them cannot be saved, it puts back the others and changes nothing in FPP.

What is planned is kept on disk, so nothing is lost when Home Assistant restarts, and no automation stays turned off. In the [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) is a line for each change.
