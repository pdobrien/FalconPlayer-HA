## A controller

**It is not discovered.** Discovery needs Home Assistant and the controller on the same network. Select **Add integration**, search for **Falcon Player**, and enter its address. FPP has to run on the controller itself.

**It becomes unavailable now and then.** On Wi-Fi, a missing answer now and then is normal. A controller becomes unavailable when it does not answer for about 30 seconds. If it happens often:

- Look at its *Wi-Fi signal*. -70 dBm or lower is weak. The signal does not show interference, so a good value does not rule out Wi-Fi.
- Use an IP address instead of a name that ends in *.local*. Select **Reconfigure** in the menu of the controller's entry.

**It is out of reach, but the show goes on.** Then its Wi-Fi or its cable is the problem, and not FPP. If its Wi-Fi signal was good before, look at the antenna, its connectors and the USB adapter.

**The lights go dark between two songs, and FPP warns that its main loop is stalled.** We have seen this on a player whose Wi-Fi was connected, but let nothing through, with MQTT turned on in FPP. Without any Wi-Fi, the songs followed each other as usual. So get the connection right, or unplug the adapter for the evening.

**It is off most of the day.** Turn your controllers off as you like. Home Assistant finds them again within a minute or two after they start. If a smart plug powers them, [choose it on the card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#controller-power). Then the card says *Off* in place of *Not reachable*.

## The cards

**The card is not in the list, or a new button is missing.** Reload the page without the cache: Ctrl+F5, or Cmd+Shift+R on a Mac. In the Home Assistant app, close it completely and open it again.

**The card stays one column wide.** A card cannot be wider than its section. Edit the section and make it wider.

**The ports card is empty.** A new controller has to be on once. LED panels, DMX and other outputs are not shown.

**There is no current.** Only boards that measure it can show it. Ports that go to a receiver often are not measured.

**The current of some ports no longer changes after stopping Check pixels.** FPP keeps its sensor on a few ports until a count finishes or FPP restarts. Run the check again, or restart FPP when no show is running. The lights are not affected.

## The show

**A playlist starts again after I stop it.** FPP's scheduler keeps running. If it is in a scheduled period, it can start a playlist again after you stop one. To keep it from doing that, turn the entry off in FPP's schedule.

**A remote is called out of step, but it plays.** It compares the sequence that both report. Look whether the remote has the same sequence file as the player.

**Out of step is unknown.** The player and the remote both have to be in Home Assistant, with an update interval of 30 seconds or less.

**A port that I turned off is on again.** FPP turns the ports on when the lights start. Turn it off on the [Ports card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Ports-card) instead, which keeps it dark.

**A prop that I turned off lights up when the controller starts.** It can take a minute until Home Assistant tells FPP again.

**The lights are darker than the brightness I chose.** It comes on top of the brightness and gamma of your strings in FPP. See [how it adds up](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#how-it-adds-up-with-the-brightness-in-fpp).

**The lights do not match the music.** Look whether the card lists the song under **Preshow check**, **Songs with a variable bitrate**. See [below](#songs-with-a-variable-bitrate).

**The show got too dark too early.** With a light sensor, something may have covered it for more than 7 minutes after sunset. See [clouds, shadows and headlights](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#what-about-clouds-shadows-and-headlights). Turn the switch of **Brightness by daylight** off and on again to go to the brightness for the light outside now, and look whether it hangs in a good place.

**The brightness does not follow the daylight.** Open **Brightness** on the card, which tells why under **Brightness by daylight**. When someone chose a brightness, it stays until the show is over. That someone can also be an automation, or a command in a playlist. Without a show, nothing changes. If the block is not there, the `fpp-brightness` plugin is missing on the player, or your card has its own list of blocks. Add it in the settings of the card.

**I cannot change the start or the end of a show.** The card tells why. See the [limits](https://github.com/pdobrien/FalconPlayer-HA/wiki/Start-and-end-of-a-show#limits).

**A moving head moves when the brightness changes.** The `fpp-brightness` plugin changes every channel. [Exclude its channels](https://github.com/pdobrien/FalconPlayer-HA/wiki/Brightness#what-you-need), or add it as an [effect](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#dimming), which can do that for you.

**My snow machine or moving head is not in the list of models.** Upload your models from xLights with FPP Connect, or [add the model in FPP by hand](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#without-xlights), and wait a minute. If FPP asks for a restart, it only has the new models after that. See [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#before-you-begin).

**A snow machine does not react, or not enough.** Look at [these points](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#it-does-not-react).

**A machine stays off, although my sequence turns it on.** The card says why under its name: it is **Off**, it waits [until someone is there](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#only-while-someone-is-there), or its outlet is off. If it waits although someone is there, look at its sensors in Home Assistant. A camera may only see people in a part of its picture.

**A machine runs although nobody is there.** It goes on for some minutes after the last visitor, 5 at first. A passing car also counts if you chose its sensor. Select the sensor under [Sensors](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#sensors) to see when it was on. And without any available sensor, the machine follows the show.

**A sensor on the card only says *On* and *Off*.** The card does not know what kind it is. See [how it knows](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#sensors).

## Songs with a variable bitrate

<img src="https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/bitrate.png" alt="The preshow check with two songs that have a variable bitrate" width="390">

An MP3 file has either a constant bitrate (CBR) or a variable one (VBR). With a variable one, a place in the song is only an estimate, and sometimes so is its length. Programs estimate differently, so what matched in xLights may not match on your controller. That is why people in this hobby use a constant bitrate.

The integration looks at the MP3 files of your next shows and lists those with a variable bitrate on the card, under **Preshow check**. The check mentions them too, but they do not count as a problem. If a song plays fine as it is, choose **Leave it**.

To convert a song:

1. Open it in a program such as [Audacity](https://www.audacityteam.org), best from the original, because each time that you save an MP3 file costs some quality.
2. Export it as MP3, with **Constant** as the bit rate mode and 192 kbps or more. With ffmpeg: `ffmpeg -i song.mp3 -b:a 192k new.mp3`
3. Give it the same name as before, and use the new file in xLights as well. Look at the end of the song there: the lights should still match.
4. Upload it to FPP. The song goes from the list within an hour, as long as nothing plays.

**How it knows.** The beginning of each file tells it. The integration reads that once, at most about 70 KB behind the cover picture, one file after the other and only while nothing plays. It looks at the songs in the playlists of your schedule and of Remote Falcon on the player. Before FPP 10, the controller can take some minutes to list the files the first time, as with its own file manager.

## Weather alerts

**I hear about rain that does not come.** A forecast without a chance counts as soon as it expects some rain. Only choose forecasts with a chance, or raise the chance. See [which forecasts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts#which-forecasts).

**I do not hear about gusts.** Few forecasts have them. The card tells what each one knows.

**The block is not there.** You need a weather integration with a forecast by the hour. If you have one, your card may have its own list of blocks. Add it in the settings of the card.

## Remote Falcon

**I hear about requests late.** Without an [API token](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#add-an-api-token), the integration only hears about a song a few seconds before it plays.

**I hear nothing about requests.** Open **Plugins**, **Remote Falcon**, **Messages** on the card, see who gets them, and send a test message. After one message, others wait for the least time between them, 10 minutes at first. See [Messages](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#messages).

**There is no Viewer control switch.** It needs the API token too.

**A song has the wrong title or artist.** Look in the [settings of the player](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#settings-of-a-controller) where the names come from first. With Remote Falcon, correct them in its control panel, under **Sequences**. Otherwise, correct the tags in the media file and upload it to FPP again.

**I do not know whether Remote Falcon works.** Open **Plugins**, **Remote Falcon** on the card, and select **Test connection**. It tries whether FPP reaches Remote Falcon, and whether your API token works.

**There is nothing about Remote Falcon at all.** It can take five minutes after you install the plugin. An old version of the plugin has no status page, so update it.

## Report a problem

Open the **Help** block of the dashboard card, tell what went wrong, and select **Make the report**. It gives you a file, and opens GitHub with the rest filled in. The [questions and answers](https://github.com/pdobrien/FalconPlayer-HA/wiki/FAQ#help-and-ideas) have all the steps, and what is in the file.

Without the card, download the diagnostics from the device page and attach them to an [issue](https://github.com/pdobrien/FalconPlayer-HA/issues/new?template=bug_report.yml). The controller's address, password and ID are removed, and so are its address and name in Tailscale, and Remote Falcon's token and secret. Playlist names and warnings are not, so look them over first.

For a problem that you can repeat, select **Enable debug logging** on the integration's page first, let it happen, and turn it off again. Home Assistant then gives you a file. It can contain addresses and names, so look it over before you attach it.
