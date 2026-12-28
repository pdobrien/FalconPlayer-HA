A storm, an evening away, or just a quiet night. Select **Skip next show** under [Show timing](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#show-timing) on the card. You first see everything that will not happen. Nothing changes until you confirm with **Skip this show**.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/skip.png" alt="The card with everything that does not happen when the next show is skipped" width="390">

## What it leaves out

Only that one show, with everything that belongs to it:

- **The show** itself.
- **The commands of FPP's schedule** before it on that day, during it, and up to two hours after it. Such as turning requests on and off, *All Lights Off*, and *Shutdown*.
- **The automations on your card** that run on that day before the show, during it, or within an hour after it. Such as those for the power of the controllers and the lights of your house. They count if they run at a fixed time, sunrise or sunset. With another kind of trigger, they still run. Those in the options under **After the show** are left out as well.

*Next scheduled start*, the calendar, the [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) and the [weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts) go by the show after it. You get no message that the controllers are not ready.

You can skip several shows, one after the other. While a show plays, the card has no **Skip next show** for the one after it. The action below does that too.

## Change your mind

The card shows what is skipped until that show would have ended. **Play after all** takes it back:

- Before anything was left out, everything happens as usual.
- Later, Home Assistant catches up. It runs the automations that were left out so far, sends the commands of the schedule that FPP missed once the player answers, and the show starts late. It still ends at its usual time.

## When something happened already

If you skip a show at the last minute, the controllers may have power already, and the lights of your house may be off. Then only what comes before the show is left out from now on. Everything after it still happens at its usual time, so the power goes off again. If visitors can choose songs in Remote Falcon by then, that is turned off right away.

When another show plays on the same evening, within six hours, it needs the power and the rest as well. Then only the show you skip is left out, and what the schedule does while it would play.

## In an automation or script

```yaml
action: fpp.skip_next_show
target:
  entity_id: media_player.fpp
data:
  automations:
    - automation.outlets_on
    - automation.outlets_off
```

The action does not know your card, so list the automations that belong to your shows. With `skip: false`, a skipped show plays after all.

## Limits

- Entries of FPP's schedule that repeat during the day are not left out.
- A playlist that you start by hand plays as always.
- The show has to be in FPP's schedule. FPP plans as many days ahead as its setting says.

## How it works

**Automations** are turned off from half a minute before their usual time until half a minute after it. So an automation that also runs at other times still does that. This is kept on disk, and a restart of Home Assistant in between does not leave one turned off.

**Controllers without power** often need nothing else: if an automation usually turns them on, it does not run, and they stay off.

**FPP's schedule** has to change if the player runs. FPP has no command to skip an entry, and *Extend Schedule* only works while a show plays. But each entry of the schedule has a start date. For the entries that belong to the show, the integration sets it to the day after, and has FPP load the schedule. On FPP's Scheduler page you see that date until the show is over. Then the integration puts the old one back.

This has an advantage: if Home Assistant is off by then, the show of the next evening still plays, because FPP does the rest itself. Only the changed start date would stay. A few details:

- A start date without a year, or a holiday, becomes a date without a year. On the last evening of an entry there is no day after, so the entry is turned off until it can be put back.
- Everything else you change in the schedule in the meantime is kept. The integration compares each entry and only puts back what it changed itself.
- Around the usual start, it looks once more whether FPP still leaves the show out. If someone saved the schedule on a page that was still open, it changes the dates again. If the show plays already, it stops it.
- If a show still plays, for example when you skip the one of tomorrow, FPP is only told once everything of this evening is over.
- FPP makes a backup of its settings each time its schedule is saved, as it does when you save it yourself.
- If the player comes up later, it is told as soon as it answers. When that is after the usual start, the show can begin for a few seconds before it is stopped.

The [Logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs) have a line for each show that is skipped or plays after all, and tell if FPP's schedule could not be changed.
