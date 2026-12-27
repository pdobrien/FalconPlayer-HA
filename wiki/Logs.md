![Everything that happened during a show, and only the problems](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/logs.png)

The **Logs** block of the card shows the current or last show, from half an hour before it started. **Show earlier** adds the rest of the last three days.

## What is in there

Home Assistant reads the logs of the player and its remotes every minute during a show, every five minutes the rest of the time, and every 15 seconds while you look at them. It keeps what matters, so you can still see it when the controllers are off. Most lines are left out, because they are of no use to you, and the others are put in plain words. The same problem within ten minutes is one line that tells how often it happened. **All logs in FPP** leads to the complete files.

FPP's logs also contain links to sign in to Tailscale, email addresses, network addresses and keys. These are taken out before anything is kept or shown.
