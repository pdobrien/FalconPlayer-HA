Bad weather is coming later, or guests are here before it is dark. Select **Start early** under [Show timing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#show-timing) on the card, and choose a time, or **Now**. You first see everything that comes before the show, with its new time.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/early.png" alt="The card with the times that move when the show starts 90 minutes early" width="390">

## What moves

This is for today only, and the show still ends at its usual time. What normally happens between now and the usual start moves by the same amount. With a start at 16:00 instead of 17:30, each of these happens 90 minutes earlier:

| Usual time | What | Where | New time |
| --- | --- | --- | --- |
| 17:15 | Turn the power of the controllers on | An automation on your card | 15:45 |
| 17:24 | Clear old requests | FPP's schedule | 15:54 |
| 17:25 | Let visitors choose songs | FPP's schedule | 15:55 |
| 17:29 | Turn the lights of the house off | An automation on your card | 15:59 |
| 17:30 | The show starts | FPP's schedule | 16:00 |

- **Automations** move if they are in the **Automations** block of the card and run at a fixed time. All others are left alone. It is the same as when you [extend a show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Extend-the-show#which-automations-move). At its usual time, such an automation is disabled for a minute, so it does not run twice.
- **Commands of FPP's schedule** run early too, and FPP leaves them out at their usual time.
- **The rest follows:** *Next scheduled start*, the calendar, the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) and the [brightness by daylight](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#brightness-by-daylight) go by the new time. So an automation that uses that sensor or the calendar as its trigger runs early by itself, also when it is not on the card.

What would have to happen in the past happens right away, in the same order as always.

## When the controllers are off

This also works while your controllers have no power. The integration remembers what the schedule does, and an automation on your card turns them on. Everything after that waits until the player answers, which takes a few minutes. The card tells you when the show can begin.

If nothing on the card turns them on, turn them on yourself. Remotes that take longer to start than the player join the running show.

If the player does not answer within half an hour after the new time, the integration gives up, writes that in the [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs), and sends a message to your phone if you chose to hear about problems. The show then starts at its usual time.

## Change your mind

Until the show starts, the button says **Change start**. Choose another time, or **Start as usual**. What already happened is not undone: controllers that are on stay on. After **Start as usual**, everything runs again at its usual time.

If you stop the show after it started early, it does not start again at its usual time. Start the playlist yourself if you want it back.

## Limits

- Only the next show, and only on the day that it starts. After the last show of the day, the button is gone until midnight.
- Not while something plays. Stop that first.
- At most 11 hours early.
- A show that started early can be extended, but only from about two minutes after its usual start. FPP can only move its schedule for one reason at a time.
- Entries of the schedule that repeat all day, and *Shutdown*, stay where they are.
- If something still follows the last show, such as turning the power off, you have to wait for that first.

## How it works

FPP has no command to move the start of a show. *Extend Schedule* only works while a playlist runs. So Home Assistant does the part before the show:

1. It triggers your automations, with the same trigger as at their usual time, and their conditions count.
2. It sends the commands of the schedule to FPP with the same arguments, also those that go to other controllers with MultiSync. Each one waits for the one before.
3. At the new time, it sends *Start Next Scheduled Item*. For FPP, this is the show of the schedule, with its usual end. When the usual start comes, FPP sees that it plays already.

FPP would now run the commands again at their usual time, during the show. *All Lights Off* would blank the lights for a moment, and clearing the requests would annoy visitors. There is no command to skip them either, but there is a way: *Extend Schedule* moves the end of the show, and also everything that the schedule does up to a certain time, by the same number of seconds. That number can be negative, and FPP does not run what is in the past. So right after the start, the integration sends it twice:

- First to move only the end of the show, to be later.
- Then to move the end back to where it was, together with everything up to the usual start. Those commands are now in the past.

In this order, the show never ends too early, not even if the connection breaks in between. The integration compares the end with the usual one after each step, and corrects it. Half a minute after the usual start, it has FPP load its schedule again, so that nothing of this is left.

If the new time is only a few minutes away from the usual one, some commands of the schedule come before the new start anyway. FPP runs those itself at their usual time, and Home Assistant runs the others right after them, so that the order stays the same.

The plan is kept on disk. If Home Assistant restarts, it goes on where it was, and an automation does not stay disabled.
