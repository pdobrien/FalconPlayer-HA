Turn on **Add a light for each model** in the [options](https://github.com/pdobrien/FalconPlayer-HA/wiki/Options#updates-mqtt-and-lights) to get an RGB light for every model, with FPP's and WLED's effects. Use it for a porch light color or for lighting outside the season. The light is drawn over the show until you turn it off.

FPP does not report the color of a model, so Home Assistant shows the last one it set. Models with a comma in their name are left out.

A show with many models gets as many lights. Everything that turns on all lights, such as a voice command, then also turns on these. That is why this is off at first.
