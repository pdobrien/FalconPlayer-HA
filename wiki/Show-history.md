The **Show history** block of the card has every show since you installed version 0.22.0: when it started and ended, how many songs played, how many of them visitors asked for, and whether something went wrong. The logs only go back three days. This stays after the season.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/history.png" alt="The shows of the last days, one of them open with its problems and songs" width="374">

- Open a show to see what went wrong, from when to when, and how often each song played.
- **Most played this season** adds up all shows of the season. A new season starts when you choose [Reset season](#reset-season), or after 60 days without a show.
- **Show earlier** goes further back. Home Assistant keeps the last 400 shows.

When you update to version 0.22.0, the history begins with the shows that the logs still know.

## Reset season

Choose this before the first show with other props or songs, for example between Halloween and Christmas. Then

- the totals, **Most played this season** and the [most requested songs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins) start from zero, and
- what each port [usually draws](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card#a-port-that-draws-less-than-usual) is forgotten and learned again, on the player and all controllers that follow it.

The list of past shows stays, with the songs and problems of each. If a show is running, it is the first one of the new season. You cannot undo this. Only an administrator sees the button.

## What counts

- **A show** is everything from the first song until the player is idle for a minute. Two playlists that follow each other are one show. Less than two minutes is not a show, but somebody trying something.
- **A song** counts when it begins, also when someone skips it after a few seconds. Two sequences with the same title and artist count as one song.
- **[PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs)** do not count, and a song that one interrupts counts once.
- **A request** counts when Remote Falcon passes it on to FPP. So a song can have more requests than plays, if it was still waiting at the end.
- **A problem** is what the card shows during the show, for example that a controller cannot be reached, and each error in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs). The same problem is one line that tells how often it was there.

## How it works

Home Assistant looks at the player every time it asks for its status, and writes down what changes. It does not read any files of the player for this, and nothing about your visitors is kept, only how often they chose a song.

If the player loses its power during a show, the show ends with the last moment that it was seen, once it is gone for half an hour. A restart of Home Assistant during a show does not count as a new one.
