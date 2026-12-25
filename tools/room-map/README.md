# RuView room map

This experimental companion compares current Wi-Fi channel patterns with labeled
scenes in one fixed room. A person icon represents a **match to a scene you
taught**. It marks the center of a zone. It cannot locate arbitrary people,
estimate a skeleton, identify anyone or count occupants in an unfamiliar scene.
Two icons require training the pair together. Walking, pets, moving objects or
changes to the room may confuse it. Use only with everyone’s knowledge.

## Run on a private Pi

Use Python 3.10+ on both hosts and a configured OpenSSH profile. Check the
expected host, user and service health before copying the files. Run from the
repository root. Substitute the private SSH profile for the placeholder.

```powershell
$profileName = '<ssh-profile>'
ssh $profileName 'hostname; whoami; curl -fsS http://127.0.0.1:3000/health'
ssh $profileName 'umask 077 && mkdir -p ~/.local/share/ruview-room-map'
scp tools/room-map/server.py tools/room-map/sensing.py tools/room-map/index.html tools/room-map/app.js tools/room-map/style.css "${profileName}:.local/share/ruview-room-map/"
python tools/room-map/launch.py $profileName
```

The launcher opens [the local map](http://127.0.0.1:13034/). Run it again after
a disconnect. The Pi process stops after 30 minutes without status requests or
eight hours total. Sampling pauses five seconds after the last request. All
tabs share a single experiment. Use a single browser for training and display.

The Pi reads the existing token from `~/esp32-n8r8-project/deploy/pi/.env`
and polls the loopback latest-update endpoint. It requires the server's raw
amplitude and per-node freshness fields. Withheld raw data disables matching.
Only reduced status, check results and scene labels reach the browser. Keep the
listener on loopback and use SSH. No cloud, database or additional packages.

## Learn and check

1. Fix the router and at least two receivers. Aim paths through different
   occupied areas. A receiver next to the router can be a poor spatial probe.
   Keep antenna orientation fixed. Use **Edit layout** to place the markers
   and name the zones. A question mark indicates a provisional receiver location.
   Radio paths illustrate the layout. They do not measure range or direction.
2. Start with one zone and empty. Use **Learn** for each scene. After pressing
   the button, take 12 seconds to leave or get into position. Stay there until
   the 12 usable windows finish, usually another 16 seconds. Keep the tab open.
3. Leave and re-enter for separate **Check** visits, changing the order. Each
   scene needs at least 10 of 12 matches and no wrong labels. References stay
   fixed. If a check fails, examine the individual link results, change one
   placement at a time and restart. Avoid repeating checks just to get a pass.
4. After every scene passes, test again at a different time. Record misses,
   false occupied results and undecided windows separately. For two-person
   testing select **Two zones + both together**, then teach and check empty,
   each zone alone and the pair. For the pair, one person stays in each zone.
5. Use **Start over** after moving an antenna, router or receiver, changing
   the channel or rearranging furniture. Changes in physical position with
   the same hardware IDs cannot be detected automatically.

**Preview people** is synthetic and never trains the classifier. Layout edits
are saved in browser storage. A private optional `layout.local.json` on the Pi
can seed a new browser. Use the structure of `fallback` in `app.js`, with
`[x,y,name]` entries in an 800 × 520 drawing and optional rectangular fixtures
`[x,y,width,height,name]`. Keep real layouts, IDs and recordings outside Git.

## What the experiment measures

The server samples recent hardware updates, drops repeated packets per link and
groups changed samples into shared 1.25-second windows. Each link needs at least
six changes. The server exposes up to 56 amplitude bins. The model skips the
first two, excludes nulls from gain estimation and preserves tone indices.
It concatenates per-tone mean and standard deviation of centered log amplitudes
across links. Each scene has a centroid and a distance limit based on its
training spread. Distances are weighted by pooled within-scene variance with a
small floor. A weak separation from the runner-up, excessive distance, missing
coverage or changed grid withholds the result. Display requires two consecutive
matches. These thresholds are experimental. Check-window scores describe a
trial, not a probability or independent performance estimate.

## Design references

- [Wi-Fi sensing at 1:46](https://www.youtube.com/watch?v=0OdR8rRMz3I&t=106s)
  led to [DensePose From WiFi](https://arxiv.org/abs/2301.00250). Its aligned
  transmit/receive antenna pairs and image-supervised training differ from the
  independent ESP32 links here.
- [Radio sensing at 1:02](https://www.youtube.com/watch?v=olaQ3-m271M&t=62s)
  and [the separate radar module at 10:34](https://www.youtube.com/watch?v=olaQ3-m271M&t=634s)
  motivated separating Wi-Fi scene evidence from measured positions.
- [Espressif esp-csi](https://github.com/espressif/esp-csi) describes the
  router-to-receiver setup. [wifi-csi-presence](https://github.com/lector-sys/wifi-csi-presence)
  illustrates the ambiguity of one link. We compare multiple paths and keep
  individual link scores for placement trials.
- [LD2450 zone card](https://github.com/fornellas/ld2450-zone-card) illustrates
  fixed floor plans and editable zones. For a future coordinate source,
  [ESPHome LD2450](https://esphome.io/components/sensor/ld2450/) exposes up to
  three targets. That requires separate radar hardware and alignment to the room.

Original implementation. No third-party code, signal captures or model weights
are bundled.
