<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/plugins.png" alt="Remote Falcon with waiting requests, PulseMesh and Tailscale on the card" width="390">

If your player has the plugin of [Remote Falcon](https://remotefalcon.com) or [PulseMesh](https://pulsemesh.io), or a controller has that of [Tailscale](https://github.com/ChonLee/fpp-tailscale), there is nothing to set up. The integration finds it within five minutes and watches:

- **Remote Falcon:** whether the plugin's listener runs, reaches Remote Falcon and can ask for requests, and whether FPP accepted the last song. This needs a version of the plugin with a status page.
- **PulseMesh:** whether the Connector runs and is connected, and whether MultiSync, which it needs, is on. With version 2 of the Connector, you also see why PulseMesh refuses a connection, whether phones can stay in step, and which songs they cannot play yet. How many people are listening is only on [pulsemesh.io](https://pulsemesh.io/dashboard), because PulseMesh has no way for other programs to ask.
- **Tailscale:** whether each controller is connected, needs someone to sign in or waits for approval, and whether a route can cut it off from your network. It is checked every minute, and every five minutes during a show. The card links to the name of each controller in Tailscale, which also works away from home. Problems show on the card, but do not count for the check before the show or its messages, because the show runs without it. The link to sign in and the name of your account are never read into Home Assistant.
- **Announcement Assistant:** how many announcements are set up, how often they played today, whoever started them, which one was the last, and how far the music goes down. A recording that is not in FPP any more is a problem. Play them in the block [PSAs](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs#over-the-music).

The pictures of these plugins on the card come from your own controller.

A problem is reported when it is still there at the next check, 10 seconds later during a show and 30 seconds later the rest of the time.

## Viewer page, managed PSAs and testing

Open **Remote Falcon** under **Plugins** on the card:

- **Test connection** has the plugin ask Remote Falcon, and tells how long that took. With an API token, it tries that as well.
- **Viewer page and PSAs** lets you choose which of your viewer pages visitors see, for example another one for the last evening. The names come from Remote Falcon.
- **Managed PSAs** there turns on or off whether Remote Falcon plays your PSAs by itself after so many songs, also when nobody asks for a song. It only does something if PSAs are turned on in Remote Falcon's own settings. If you let [PSAs take turns](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs) on the card, turn this off, or people hear both.

Remote Falcon does not tell which page is shown or whether managed PSAs are on, so the card cannot show it either. Both are commands of the plugin, so you can also put them into FPP's schedule.

## Add an API token

The plugin asks Remote Falcon for a song a few seconds before the current one ends, so that is when you hear about it. To see requests and votes as visitors make them, add an API token. That also:

- makes **Up next** show the request that plays next, and adds the **Viewer control** switch
- tells how many requests can wait, how many songs are on offer, and which take a break because they just played
- uses the titles and artists that you entered in Remote Falcon, on the card, in messages and in the logs. You can [choose others](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#song-names)
- shows the artwork of songs that have an image in Remote Falcon
- warns when the viewer page shows another song than the one that plays, for a minute or longer

To set it up:

1. In the [Remote Falcon control panel](https://remotefalcon.com/control-panel), open **Account Settings**, then **Account**, and request API access.
2. Copy the access token. The secret key is only shown right after you select **Refresh Secret**, and other things that use the old secret stop working then.
3. On the dashboard card, open **Remote Falcon** under **Plugins**, select **API token**, and enter both. They are tried before they are saved, and not shown again. Or use **Remote Falcon** in the options of your player's integration entry.

This is the only part of the integration that uses the internet. It reads your show from Remote Falcon every 10 seconds during a show and every minute the rest of the time. What identifies visitors is not kept. Artwork comes from wherever the image is.

## Names and artwork of songs

There are three places that a name can come from, and you choose [which one goes first](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#song-names):

| From | Title | Artist | Artwork | Needs |
| --- | --- | --- | --- | --- |
| Remote Falcon | As you entered it | As you entered it | Yes | An API token |
| The media file | Its tags | Its tags | | |
| The file name | The name without *.mp3* | | | |

A song is matched with Remote Falcon by the name of its sequence, or else that of its media file. The title and the artist always come from the same place. Artwork is that of Remote Falcon, whatever you choose.

**PulseMesh** cannot be a source. Its Connector only tells the file names of the songs, and the PulseMesh app itself reads the [tags in the file](https://pulsemesh.io/docs/topics/song_metadata). So for the right names there, correct the tags. Then they are also right here.

## Messages

Choose who hears about Remote Falcon, and about what. On the dashboard card, open **Plugins**, **Remote Falcon**, and then **Messages**:

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/falcon-messages.png" alt="Who gets messages about Remote Falcon, and when" width="374">

- **Viewer requests a song:** right when a visitor asks, if you added an API token. Without one, and for the winner of a vote, when the song is about to play.
- **Requested song is played:** when FPP starts a song that a visitor chose. Songs that you or Remote Falcon added yourselves do not count, and neither do PSAs.
- **Problems:** what goes wrong during a show and lasts a minute, and when it is solved:
  - The plugin cannot reach Remote Falcon, or its listener stopped.
  - FPP did not accept a song.
  - The viewer page shows the wrong song, or says that nothing is playing. This needs an API token.
  - Home Assistant cannot reach Remote Falcon, or your API token is not accepted any more. The show goes on, but you no longer hear about new requests.

**Least time between messages about songs** keeps your phone quiet on a busy evening. Requests and played songs count apart, so one does not hold back the other. Without an API token, you get only one message for each song, because asking and playing are seconds apart then.

Until you choose something here, the messages go to the phones that you chose under [Preshow check](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#preshow-check), as before version 0.35. **Send a test message** shows whether they arrive. The preshow check itself also tells about problems with Remote Falcon, together with everything else, to those that you chose there.

Only an administrator can change this. The same settings are in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#messages-about-remote-falcon) of the player.

## Most requested songs

The most requested songs count from when you install this, with or without a token. Only songs that played count. After 60 days without requests, a new season starts. You can also [start one yourself](https://github.com/pdobrien/FalconPlayer-HA/wiki/Show-history#reset-season).

## How it works

| | Where it asks | How often |
| --- | --- | --- |
| Remote Falcon's plugin | Its status page on the player, which tells when the listener last reported | Every 10 seconds during a show, otherwise every 30 |
| Remote Falcon itself, with a token | `showDetails` of its External API | Every 10 seconds during a show, otherwise every minute |
| PulseMesh Connector | Its status page on the player, on port 8089 | Every 10 seconds during a show, otherwise every 30 |
| Tailscale's plugin | Its status page on each controller | Every 5 minutes during a show, otherwise every minute |
| Announcement Assistant | Its settings, and its log for what it played | Settings every minute. The log every 5 minutes, and after an announcement that started here |

- **The listener** reports every 10 seconds. When it has been silent for 90 seconds, that is a problem.
- **The token** goes to Remote Falcon inside a signed ticket (a JWT), over HTTPS. **The secret** is only used to sign that ticket, and never leaves Home Assistant.
- **Viewer control and clearing requests** do not use the API. They are commands of the plugin on your player, the same as in FPP's schedule.
- **What a visitor's request says about the visitor,** such as an address or a location, is dropped as soon as the answer is read.
