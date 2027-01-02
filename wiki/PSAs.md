PSAs are short announcements between the songs, such as "Tune to 88.1 FM" or "Please keep the driveway clear". Make them in xLights like any other sequence, with a recording as the audio, and upload them to FPP. Then play one with a tap when it is needed.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/psa.png" alt="The block with six PSAs, of which two are about to play" width="374">

## Choose your PSAs

1. Open the **PSAs** block on the dashboard card, and select **Choose PSAs**.
2. Under **Add a sequence or playlist**, pick one. The shortest sequences come first.
3. Give it a name that you recognize.

Only an administrator can change them. You can play a PSA without that.

### From Remote Falcon

If you added your [Remote Falcon API token](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins), the PSAs that you set up in Remote Falcon appear by themselves:

- Those with the word "PSA" in their name, category or sequence group: right away.
- All others: as soon as Remote Falcon has lined them up once during a show. Its API has no list of them, so Home Assistant sees them when they come up.

They get the display name from Remote Falcon. Rename or remove them as you like: one that you removed does not come back by itself.

## Where they come from

With more than one kind, the block sorts them:

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/psa-sources.png" alt="PSAs from Remote Falcon, one that was chosen on the card, and announcements of Announcement Assistant" width="374">

- **Remote Falcon:** PSAs that Remote Falcon knows, also when you chose the same sequence here.
- **Chosen here:** sequences and playlists that you picked from FPP.
- **Announcement Assistant:** recordings that play [over the music](#over-the-music).

## Play one

- **After this song** lets the song end first, then plays the PSA, and goes on with the next song. Until shortly before that, another tap takes it back. You can choose several, and they play one after the other.
- **Right now** pauses the song, plays the PSA, and goes on with the song where it was.

While nothing plays, a tap plays the PSA at once.

## Play by themselves

Under **Play by themselves**, you choose which ones play without a tap, and when. This is off at first, and only an administrator can change it.

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/psa-plan.png" alt="Two PSAs that take turns every four songs, and another one before the show ends" width="374">

**Take turns between the songs:** one PSA every so many songs, or every so many minutes. With several, each plays in its turn. Select which ones take part. With minutes, it plays after the song that reaches the time.

**Take turns over the music:** the same for your announcements of [Announcement Assistant](#over-the-music). Each one begins when people have heard the first 20 seconds of a song.

**At certain moments,** each with the PSA or announcement of your choice:

| When | What it does | For example |
| --- | --- | --- |
| Before the show ends | 5 to 60 minutes before the end. If you extend the show, it goes by the new end. An announcement over the music can also come at the end of the last song | "The last songs for tonight", or "Good night, and drive safely" |
| At a time | At that time | "Santa is here until 8" |
| When something happens | When a sensor goes on, or a number goes above your limit: a detection of a camera, a button, a sound level, or the wind of your weather service | "Please do not block the driveway", or "We stop early if the wind picks up" |

A PSA plays after the song that goes on at that moment. An announcement over the music plays at once. Only when the song is almost over, it waits for the next one.

### When something happens

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/psa-sensor.png" alt="An announcement that plays when a vehicle is in the driveway for 20 seconds, with a message and a picture of the camera" width="374">

- **How long does it have to last?** With 20 seconds, for example, a car that parks in the driveway counts, and one that only drives by does not.
- **Not more often than:** so that nobody hears the same thing all evening, at most every 15 minutes at first. If it still goes on after that time, it plays again. Each time that this PSA or announcement plays counts, also after a tap or because of another sensor. So you can use the same announcement for the person and the vehicle detection of a camera.
- **Right now** (only PSAs): it interrupts the song, which goes on afterwards.
- **Send a message right away:** a message to the phones that you chose under **Preshow check**, as soon as it happens, also when the announcement itself has to wait for a moment. It follows the same limits, so there is never more than one message for each announcement.
- **Camera for the picture:** if the sensor belongs to a camera, that camera is chosen already. The picture is taken when it happens, not when you look at your phone. Pictures need the Home Assistant app. Others, such as a chat, get the text.

### Good to know

- They only play during a show: a playlist with several items, whoever started it. Not when you try a single sequence, and not after the last song.
- The line below your PSAs tells which one comes next, and when. As soon as its song begins, it shows **Plays after this song**, and a tap takes it back. Then it is the turn of the next one, after as many songs as usual.
- Every PSA counts, also one that you tap, one in your playlist, or one from Remote Falcon. The next turn then begins anew, so it does not come right after another one. Announcements over the music count on their own.
- Between two announcements, the music plays as usual for at least 20 seconds. They also wait while a PSA plays.
- The end is that of FPP's schedule. A show that you start by hand has no end that anyone knows.

**Remote Falcon can do this as well.** Use one of the two. If Home Assistant sees that Remote Falcon lines up PSAs by itself, yours do not take turns that evening, and the card says so. Those at certain moments still play.

Home Assistant does this, not FPP. If it is off, or cannot reach the player, no PSA plays by itself, and the show goes on without them. After a restart of Home Assistant, it counts the songs from the beginning.

## With an automation

For everything else, an automation can play one with the action [Play PSA](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#play-psa).

PSAs are in the [logs](https://github.com/pdobrien/FalconPlayer-HA/wiki/Logs), but they do not count as songs in the [show history](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history).

## Over the music

The PSAs above play between two songs or pause one. To speak while the music goes on, use the FPP plugin [Announcement Assistant](https://github.com/focusedonsound/fpp-AnnouncementAssistant). It turns the music down, plays a recording, and turns the music up again. The lights go on as usual.

1. Install it on your player, under **Content Setup > Plugin Manager** in FPP. It changes how sound works on the controller, so do that when no show is near, and listen to a song afterwards.
2. Upload your recordings to FPP, and choose them on the page of the plugin. It has places for six. Their file names must not have spaces: the plugin (version 1.1.5) cannot play those from here.
3. Within a minute, they appear in the **PSAs** block, under **Announcement Assistant**. After installing the plugin, it can take five minutes.

Tap one to play it, and tap it again to stop it. Only one plays at a time, unless you gave another one priority in the plugin: that one stops the first.

- **With FPP 9**, an announcement cannot be stopped from here, because the music would stay quiet. It just ends. FPP 9 also does not tell whether a recording really plays.
- **People who listen on their phones with PulseMesh** do not hear these. Their phones play their own copy of the song. Use a PSA between the songs for them.
- Announcements that something else starts, such as a button on the controller, do not show here.

An automation can do the same with [Play announcement](https://github.com/pdobrien/FalconPlayer-HA/wiki/Actions-and-events#play-and-stop-announcement).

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

For announcements over the music, Home Assistant reads the settings of the plugin (`announcementassistant.json`) every minute, and sends its command `Announcement Assistant - Play`. That command always says that it worked, so Home Assistant looks at FPP's `Media Slot Status` to see whether the recording really plays, and when it ends. To stop one, it sends FPP's own `Stop Media Slot`.

Remote Falcon gives each PSA that it lines up 2000 votes, so that it wins. That is how Home Assistant recognizes them in the answer of `showDetails`.

Announcements that play by themselves are sent in the same way, when nothing else speaks and the recording fits into the rest of the song. One because of a sensor is left out if that takes longer than two minutes. Home Assistant remembers the recording and its name in the plugin, so you can put them in another order there, or give one of both a new name.

The picture for a message is taken with Home Assistant's own way to get a still of a camera. It stays in the memory of Home Assistant for up to 12 hours, at most 20 of them, and is never written to a disk or sent to anyone else. The message only has its address, which needs a login with access to that camera.

A PSA that waits is forgotten when the show ends, and when Home Assistant restarts.
