The integration can send them by itself. Open [Preshow check](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#preshow-check) on the dashboard card, and choose who gets them: phones with the Home Assistant app, or anything else that Home Assistant can send messages to. The same settings are in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#show-check-and-messages) of the player. Then switch each kind on or off:

- Everything is ready for the show, or something is wrong, from the check before it. **Check show now** sends one right away, which is a good way to try it. While the automatic check is busy, close to the show, only the card shows the result when you select it. The automatic check also mentions [updates for FPP and its plugins](https://github.com/pdobrien/FalconPlayer-HA/wiki/Dashboard-card#newer-versions), once for each version. They do not get a message of their own.
- Problems during the show, and when they are solved: tripped fuses, controllers that drop out or do not play along, FPP that stopped, and a lost connection to PulseMesh. Also an outlet that is off although the show needs it, and an automation that failed after you changed the times of the show. Only what lasts longer than a minute counts, and turning everything off after the show is no problem. What happens a second time during the same show is told once more, and from then on only when it lasts 10 minutes.

Messages about **Remote Falcon** are apart from this: a viewer requests a song, a requested song is played, and problems such as a lost connection. They can go to other phones. Open **Plugins**, **Remote Falcon**, **Messages** on the card. See [what they tell](https://github.com/pdobrien/FalconPlayer-HA/wiki/Remote-Falcon-and-other-plugins#messages).

**When something happens in front of your house,** such as a car in the driveway, you can get a message with a picture of the camera while an announcement plays. You choose that with the announcement, under **PSAs**, **Play by themselves**. See [When something happens](https://github.com/pdobrien/FalconPlayer-HA/wiki/PSAs#when-something-happens). It goes to the same phones as those about the show.

Messages about rain, snow and wind are apart from this too. See [Weather alerts](https://github.com/pdobrien/FalconPlayer-HA/wiki/Weather-alerts).

If you hear too much or too little:

- **Too many song requests:** raise the least time between messages, under **Plugins**, **Remote Falcon**, **Messages**.
- **A warning of FPP that is harmless:** these are only mentioned in the message about the check. Choose **Ignore** next to it on the card.
- **Everything twice:** you use both these messages and a blueprint. Turn off one of them.
- **Nothing:** choose a phone under **Send messages to**, and try **Check show now**.

## Blueprints

To change the wording, or to do something else than send a message, start from a blueprint. Turn off the same messages on the card then, or you get them twice:

- [Tell me whether the show is ready](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fpdobrien%2FFalconPlayer-HA%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffpp%2Fshow_check.yaml): the result of the check before the show, also when everything is fine, unless you turn that off.
- [Tell me about problems](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fpdobrien%2FFalconPlayer-HA%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffpp%2Fproblem_alert.yaml): what goes wrong during a show, and when it is solved, unless you turn that off. It uses the event `fpp_show_problem`, with the `problems`, whether they are `solved`, and the `device_id` and `name` of the player. If you imported it before version 0.11.0, import it again: the old one sends a message for each sensor.
- [Tell me about song requests](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fpdobrien%2FFalconPlayer-HA%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffpp%2Fsong_request.yaml): when a visitor asks, or when the song is about to play, with a least time between messages. If you imported it before version 0.11.0, import it again: the old one misses requests while the player cannot be reached.

## How it decides what is worth a message

During a show, all problems are compared every 15 seconds.

| What happens | What you get |
| --- | --- |
| A problem lasts less than a minute | Nothing |
| It lasts a minute | A message |
| It is gone for a minute | A message that it is solved |
| The same problem comes back | A message, which says that it keeps coming back |
| It comes back again | A message only when it lasts 10 minutes, and that it is solved only when it stays away for 10 minutes |

Problems that come at the same time are in one message, with at most eight lines. Those of Remote Falcon are in a message of their own. A controller that cannot be reached may still play. If another controller knows that, the message says so, and you get another one if it is gone for good. While the player cannot be reached, nothing is called solved, because then nobody knows. The show counts as over when FPP has been idle for a minute, and then everything is forgotten.

Messages go through the action `notify.send_message`, so anything with a notify entity can get them. Only for one with a picture, a phone gets it through the older action of its app (`notify.mobile_app_…`), because the newer one only takes text. If two of your phones have the same name in Home Assistant, they get the text without the picture.
