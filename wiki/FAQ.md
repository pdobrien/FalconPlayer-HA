## Getting started

**What is Home Assistant?** Free, open source software that runs your smart home on a small computer in your house. It connects lights, plugs, sensors and much more, and shows them on dashboards on your phone and computer. See [home-assistant.io](https://www.home-assistant.io/).

**How do I get Home Assistant?** There are three ways, all described on its [installation page](https://www.home-assistant.io/installation/):

- **Buy it ready to use.** [Home Assistant Green](https://www.home-assistant.io/green/) is a small box with everything installed. Plug it into your router and follow the steps on the screen. This is the easiest way if you only want to try it with your show.
- **Give it a device of its own,** such as a Raspberry Pi or a mini PC.
- **Add it to a computer that already runs all the time,** in a virtual machine or a container.

Then [install the integration](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation).

**Can I run Home Assistant on the same Raspberry Pi as FPP?** Technically yes, but not recommended. Both come as a complete system for the whole device, and your show should not have to share its computer. Use another device on the same network.  Home Assistant has many more features for full smart home management and is best run on its own hardware or a dedicated VM.

**I am new to Home Assistant. Is this too much for me?** Your controllers appear by themselves, the dashboard card finds your player, and nearly everything is set on the card. You do not have to write anything. Start with the [dashboard card](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card), and look at the rest when you need it.

**What does it cost?** Nothing. The integration is open source, and Home Assistant is free too. Remote Falcon, PulseMesh and other services have their own terms.

## Does it work with my show?

**Which controllers work?** Everything that runs FPP 9.5 or later: a Raspberry Pi, a BeagleBone or a PocketBeagle, also inside controllers from Kulp and others. Falcon, Genius, Baldrick and WLED boards that get their data from FPP can be watched too, but that is [experimental](https://github.com/pdobrien/FalconPlayer-HA/wiki/Other-controllers).

**Do I need xLights? I use Light-O-Rama or Vixen.** No. The integration talks to FPP, and FPP plays any sequence in its own format (`.fseq`), whatever program made it. Vixen can export that format, and so can the sequencer of Light-O-Rama S6, though some people have trouble playing those files. Playing your show, the schedule, the check before the show, messages, Remote Falcon and PSAs all work without xLights. Only where you choose a single prop, such as testing one or setting up [effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects), FPP has to know your models. xLights uploads them. Without it, you can add them in FPP by hand. We have not tested this with sequences from Light-O-Rama or Vixen yet, so [tell us](https://github.com/pdobrien/FalconPlayer-HA/issues) how it goes.

**I run my show from xLights, not from FPP. Can I use it?** Not without FPP. The integration talks to FPP. You can keep making your sequences in xLights and let a player with FPP run the show.  As xLights has all but stopped development of xSchedule, consider moving to FPP on a [low-cost board](https://www.falconchristmas.com/wiki/Falcon_FPP) to remove the dependency on your personal computer and unlock additional capabilities.

**Can it control my snow machine or my moving heads?** Yes, if your show already controls them, over DMX or with a relay. You can keep them off for a while, or run a machine for some minutes, and it stops by itself. With cameras that detect people or cars, a machine can also wait until someone is there. If your xLights model is called something like *Snow machine* or *Moving head*, the card [finds it](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects#found-in-your-models) and asks you about it. You can also pick any other model yourself. This is experimental. See [Effects](https://github.com/pdobrien/FalconPlayer-HA/wiki/Effects).

**Do I have to install something on my controllers?** No. FPP already has everything that is needed. Some features use FPP plugins if you have them, such as Remote Falcon, PulseMesh, Announcement Assistant, or `fpp-brightness` to dim the lights.

**Do I need MQTT?** No. Without it, changes show up within about 10 seconds. With it, they appear almost instantly. See [MQTT](https://github.com/pdobrien/FalconPlayer-HA/wiki/Installation#instant-updates-with-mqtt-optional).

**Do I need Remote Falcon, PulseMesh, or Announcement Assistant?** No. If you have them, you see them on the card. If not, the card leaves them out.

**There is another FPP integration. What is the difference?** They are separate projects by different people, and neither is an official part of FPP or Home Assistant. This one is called **Falcon Player (FPP) Show Control**. It does not need the other one, and does not use anything from it.

## Your show and your data

**Is it too much for a Raspberry Pi, a Home Assistant Green or a small virtual machine?** It should not be. It asks each controller 20 to 30 small questions a minute, which takes little of the processor and memory. The card does its work in your browser. What adds up is the history: with three controllers and currents for a dozen ports, our sensors save some thousand values an hour during a show. If you run Home Assistant from an SD card, or want a smaller database, disable the sensors that you never look at, above all the current of single ports, or raise the [update interval](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#power-updates-mqtt-and-lights). The cards only show a current while its sensor is enabled. To keep that, leave the sensors out of the history instead, in the settings of Home Assistant's [recorder](https://www.home-assistant.io/integrations/recorder/). Then only the graphs are missing.

**Does my show depend on Home Assistant now?** No. FPP plays the show from its own storage, independent of Home Assistant. When Home Assistant restarts or stops, the show goes on. What Home Assistant does itself, such as switching your outlets or dimming by daylight, waits until it is back.

**Does it tell me when a controller drops out during the show?** Yes. You get a message on your phone when a controller cannot be reached for more than a minute, and another one when it is back. Short interruptions are ignored, and so is turning everything off after the show. Choose who gets the messages under **Preshow check** on the card. The controller has to be in Home Assistant, and Home Assistant needs the internet to reach your phone. The same goes for tripped fuses and more: see [Messages on your phone](https://github.com/pdobrien/FalconPlayer-HA/wiki/Messages-on-your-phone).

**Does it change my sequences or my setup in FPP?** It never touches your sequences or your string setup. A few things change settings in FPP, but only when you ask for it, such as skipping a show. [What it changes](https://github.com/pdobrien/FalconPlayer-HA/wiki/How-it-works#what-it-changes-on-your-controllers) lists all of them.

**Does it send anything to the internet?** Not by itself. It talks to your controllers on your own network. Only with a Remote Falcon API token, it asks Remote Falcon about your show. A problem report only leaves your network when you put it on GitHub yourself. To know about newer versions, it asks your controllers, and FPP looks that up on the internet itself.

**Can I use it away from home?** Yes, wherever you can open Home Assistant. See its page about [remote access](https://www.home-assistant.io/docs/configuration/remote/).

## Updates

**How do I get a new version?** Home Assistant tells you. Update under **Settings > Marketplace**, or in HACS before Home Assistant 2026.11, and restart Home Assistant. Then reload the page without the cache: Ctrl+F5, or Cmd+Shift+R on a Mac. What is new is in the [releases](https://github.com/pdobrien/FalconPlayer-HA/releases).

**Can I go back to an older version?** Yes. Choose the older version in the same place, and restart. Your settings stay.

**Does it tell me about a new version of FPP?** Yes, and about newer versions of its plugins: on the card, in Home Assistant under **Settings**, and in the message of the check before the show. You install them in FPP. See [Newer versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#newer-versions).

**When should I update?** Not in the hour before a show. Home Assistant has to restart, and you want time to look at the card afterwards.

## Help and ideas

**Something does not work. What do I do?** Look at [Troubleshooting](https://github.com/pdobrien/FalconPlayer-HA/wiki/Troubleshooting) first. If the answer is not there, report it.

**How do I report a bug?** From the dashboard card:

1. Open the **Help** block and tell what went wrong: what you did, what happened, and when.
2. Select **Make the report**, and download the file.
3. Select **Open GitHub**. Your text and your versions are already filled in. You need a GitHub account, which is free.
4. Add the file under **Report file**, and submit.

Only administrators of Home Assistant can make a report. If the card itself does not work, download the diagnostics of your player under **Settings > Devices & services > Falcon Player (FPP) Show Control**, and [report it on GitHub](https://github.com/pdobrien/FalconPlayer-HA/issues/new?template=bug_report.yml).

**What is in the report file?** The versions of everything, the state of your controllers, the logs of the last three days, and errors that Home Assistant logged about the integration. Addresses, passwords, tokens and your location are taken out. The names of your controllers, songs, playlists and props are not, because they are often what the problem is about. Everyone can read what is on GitHub, so look at the file first: **Look at what is in it** shows it on the card.

**Why does the card not send it for me?** GitHub only takes files from people who are signed in there. To send them for you, the integration would need a key to your GitHub account, or your data would have to go through a server of ours. Neither is worth it for one tap less, and this way you see what you send.

**How do I ask for a new feature?** [Suggest it on GitHub](https://github.com/pdobrien/FalconPlayer-HA/issues/new?template=feature_request.yml), or select **Suggest a feature** in the **Help** block. Tell what you want to do with your show, more than how it should be built. If you want to talk about an idea first, open a [discussion](https://github.com/pdobrien/FalconPlayer-HA/discussions).

**I just have a question.** Ask it in the [discussions](https://github.com/pdobrien/FalconPlayer-HA/discussions). Others may have the same one.

**How can I help?** Try it with hardware that nobody has tried yet, above all Falcon, Genius, Baldrick and WLED boards, and [tell how it went](https://github.com/pdobrien/FalconPlayer-HA/discussions), also when everything works. The list is under [Tested versions](https://github.com/pdobrien/FalconPlayer-HA/wiki/Tested-versions).
