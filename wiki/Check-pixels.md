On a board that measures the current of its ports, FPP can find the last pixel of a port that responds. Select **Check pixels** below a controller on the ports card, or press its *Check pixels* button entity. When fewer pixels respond than are set up, you see where: *412 of 522 pixels respond. It breaks in Wreath, after pixel 316.*

![A port where not all pixels respond, and the prop where it breaks](https://raw.githubusercontent.com/pdobrien/FalconPlayer-HA/main/docs/pixels.png)

- It takes minutes, and lights come on. It does not start during a show or less than 10 minutes before one, and it stops for a show that starts anyway.
- Some differences are fine, for example when part of a prop gets its power from another supply, which the board cannot measure. Select **This is normal**, and you only hear about that port when it changes.
- A difference of one or two pixels does not count. One dark pixel with working ones behind it is not found.
- The binary sensor *Pixels* turns on when something is wrong, with the `problems` and when they were `counted`. The check before the show mentions them too.
- Ports that go to a receiver only count when the receiver reports its current to FPP.
- Before FPP 10.4, ports with more than 490 pixels are left out, because FPP stops counting there.

If your controllers have power during the day, this counts them each morning:

```yaml
triggers:
  - trigger: time
    at: "10:00:00"
actions:
  - action: button.press
    target:
      entity_id: button.fpp_check_pixels
```
