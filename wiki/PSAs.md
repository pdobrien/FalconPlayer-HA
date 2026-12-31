PSAs are short announcements between the songs, such as "Tune to 88.1 FM" or "Please keep the driveway clear". Make them in xLights like any other sequence, with a recording as the audio, and upload them to FPP. Then play one with a tap when it is needed.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/psa.png" alt="The block with three PSAs, of which two are about to play" width="374">

## Choose your PSAs

1. Open the **PSAs** block on the dashboard card, and select **Choose PSAs**.
2. Under **Add a sequence or playlist**, pick one. The shortest sequences come first.
3. Give it a name that you recognize.

Only an administrator can change them. You can play a PSA without that.

## Play one

- **After this song** lets the song end first, then plays the PSA, and goes on with the next song. Until shortly before that, another tap takes it back. You can choose several, and they play one after the other.
- **Right now** pauses the song, plays the PSA, and goes on with the song where it was.

While nothing plays, a tap plays the PSA at once.

An automation can do the same with the action [Play PSA](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#play-psa), for example ten minutes before the show ends.

PSAs are in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs), but they do not count as songs in the [show history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history).

## Together with Remote Falcon

PSAs and the songs of your visitors get along:

- If a visitor's song comes next, it starts, and the PSA interrupts it in its first second. Then the song plays. No request is lost.
- If more visitors wait, their songs may come before FPP goes on with the interrupted one.

Remote Falcon can also play PSAs by itself, every so many songs. You choose that in its control panel. If you add the same sequences here, they do not count as requests.

## Together with PulseMesh

For PulseMesh, a PSA is a song like any other. Its Connector follows what FPP plays, and the phones play the recording of the PSA.

- PulseMesh needs that recording first. Upload the PSA to FPP well before the show, and wait until "Files Pending Upload" is 0 on the PulseMesh page of FPP. The [check before the show](https://github.com/pdobrien/FalconPlayer-HA/wiki/Check-before-the-show) tells about songs that phones cannot play yet.
- Use **After this song** if you can. After **Right now**, phones have to join the interrupted song in the middle. That has not been tried with PulseMesh yet, so try it before you need it.

## How it works

FPP remembers only one thing to play after the current item: `Insert Playlist After Current`. Remote Falcon uses the same, usually three seconds before a song ends, and the last one wins. So Home Assistant keeps the PSA and gives it to FPP ten seconds before the end of the song. When the next item is not the PSA, something else took its place, and Home Assistant sends `Insert Playlist Immediate`. In the last six seconds of a song, it sends nothing if the Remote Falcon plugin is there, because a visitor's song may be waiting in FPP already.

A PSA that waits is forgotten when the show ends, and when Home Assistant restarts.
