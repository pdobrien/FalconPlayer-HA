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

## How it counts

This is FPP's own *Check Pixel Count* command. A pixel that lights up draws a little more current, and one behind a break does not:

1. FPP measures the current of the port in the dark.
2. It lights a window of 16 pixels at a time. First near the start, then twice as far each time, until a window draws no extra current.
3. It halves the distance between the last window that did and the first that did not, until it knows in which 16 pixels the string ends.
4. There it lights one pixel at a time to find the last one that draws current.

It repeats measurements that are not clear, up to ten times. That is why a noisy or slow sensor takes longer. A board has a few ports on each current sensor, so ports are done in groups.

The integration starts it with an allowed difference of 2 pixels, waits until it is done, and reads how many pixels were found on each port. It then goes through the props of that port in order to tell in which one that pixel is. The result is kept until the next count, or until the number of pixels on that port changes in FPP.

This also explains what it cannot see. It finds the *end* of what responds, so a dead pixel in the middle goes unnoticed. And a pixel that gets its power from somewhere else draws nothing from the port, even though it shines.
