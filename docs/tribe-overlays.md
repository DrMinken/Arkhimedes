# OBS overlays

Arkhimedes can put live ARK information on top of a stream or recording as an OBS **Browser Source**.
The overlay page has a transparent background, so only the cards, map and progress boxes are drawn
over the game; event cards and map frames are translucent so the game stays visible behind them.

<p align="center"><img src="images/overlay-personal.webp" alt="A personal OBS overlay over a game scene: breeding progress at the top, a mini map with GPS in the top-right corner, event cards and the taming tracker in the bottom-right" width="900"></p>

*Demo data over a drawn background. In OBS the game capture is behind the overlay.*

There are two kinds of overlay:

| | Server overlay | Personal member overlay |
|---|---|---|
| Address | `/overlay?server=INSTANCE` | `/overlay?member=TOKEN` (copied from the admin page) |
| Who can open it | Only browsers on the local network (the server's allow list) | Anyone who has the link, also from the internet when the page is [public](public.md) |
| Shows | Events from the whole server, optional server label and daily tally, optional mini map that follows one player | Only that member's own events, map position and stats, plus the tribe's breeding and wild-tame progress when the admin allows them |
| Set up by | Nobody: copy it from **Kiosk setup → Copy server overlay link** on the LAN | An admin enables it per tribe and per member |

## Add the overlay to OBS

1. Copy the overlay link: the server overlay from **Kiosk setup**, or the personal link an admin
   gave you (see below).
2. In OBS, select your scene, click **+** under **Sources**, choose **Browser**, give it a name such
   as *Arkhimedes* and click **OK**.
3. Fill in the Browser Source properties:

   | Setting | Value |
   |---|---|
   | URL | the copied overlay link, plus any [display options](#url-display-options) |
   | Width × Height | `1920` × `1080` (the size of your canvas; the overlay scales to the source) |
   | Custom CSS | leave OBS's default (transparent background); don't add a background color |
   | Control audio via OBS | tick it if you use `sound=true`, so the card sound shows up in the audio mixer |
   | Shutdown source when not visible | leave it off, otherwise the overlay reloads and misses events while hidden |
   | Refresh browser when scene becomes active | optional |

4. Drag the Browser Source **above** your game or window capture in the source list, so it is drawn
   on top.

The overlay asks Arkhimedes for news every 5 seconds. Only events that happen after the source has
loaded pop up as cards, so opening or refreshing the source never replays old events. To check it
works, open the same link in a normal browser tab: you see the cards and map on a plain background.

For a separate map-only source (for example a round map in a corner of a webcam scene), add a second
Browser Source with `mapc=circle` and a small size such as 420 × 470:

<p align="center"><img src="images/overlay-map-circle.webp" alt="A map-only circular overlay centred on the player with name label and GPS coordinates" width="300"></p>

```text
/overlay?member=TOKEN&mapc=circle&radius=6&label=name&coords=true&coordscolor=FFB000
```

The map shows your server's map picture when one is installed (see [maps.md](maps.md)); otherwise it
draws a grid with the player marker.

## Server overlay (local network)

Pick the server in the page header, open **Kiosk setup** and click **Copy server overlay link**. It looks like
`http://<arkhimedes-ip>:8791/overlay?server=INSTANCE`. Without `server=` it uses the kiosk server
(or the first server). It only works from computers on the local network; a browser outside gets a
message asking for a personal link instead.

Useful options for the server overlay are `info=true` (server and map label), `tally=true` (today's
tames, births, deaths and players online), `events=all` and `mapc=mini-circle` together with
`player=NAME` to follow one player on the mini map (otherwise the first online player). Breeding and
taming boxes are only available on personal links.

## Enable and share a member link

1. Sign in to the Arkhimedes admin page and open **Admin → Tribe pages**.
2. Edit a tribe, enable **Personal overlays for this tribe**, and select the features the tribe may
   use. These are maximum permissions; a URL option can hide or restyle data, but cannot add features.
3. Check **Individual member links** only for members who should have access, then save.
4. Copy the member's OBS link using the copy icon. The token is created from the latest server roster;
   new members and links are disabled until an admin enables them.
5. Send the link to the member privately. The copied link starts with the address you opened the admin
   page with; if the member streams from outside your network, replace it with your public address
   (see [public.md](public.md)), for example `https://ark.example.com/overlay?member=TOKEN`.

<p align="center"><img src="images/overlay-admin.webp" alt="The OBS overlay access section of a tribe in the admin page: allowed features and individual member links with copy and renew buttons" width="420"></p>

A member who plays on several servers of the cluster gets the first one by default; add
`&server=INSTANCE` to pick another.

Each member link returns that member's own profile, allowed events, and allowed map position. If the
admin enables **Breeding progress**, the link can also show the tribe's tracked babies and gestations;
those records are filtered to that member's tribe. The map uses the latest live position when
available, otherwise the most recent saved position. Admins can disable a tribe or a single member
link, or renew an individual link to invalidate its previous URL. Treat these URLs like passwords:
anyone who has a link can open that member's overlay.
When a member goes offline, their overlay hides the map and clears their notifications so stale
player information does not remain on screen.

The optional **Wild tame tracker** is also tribe-wide and filtered to the member's tribe. It reports
wild dinos after a player hit increases torpor, with current torpor, affinity progress, level, and an
ETA estimated from observed affinity increases. Taming effectiveness is not shown until its
calculation is validated against live-game results.

## URL display options

The overlay is designed for a 1920×1080 OBS browser source. A personal link with no options already
shows a mini circular map in the top-right corner and the "Taming" and "Breeding" boxes in the
bottom-right (only for features the admin has allowed). Those boxes appear only while something is
being tamed or bred and disappear again afterwards. The server/map label stays hidden unless
`info=true`. Any option below overrides these defaults, for example `taming=false` or `mapc=none`.

Add options after the copied link with `&` (or use `?` if the URL has no query string). For example:

```text
/overlay?member=TOKEN&mapc=mini-circle&radius=8&coords=true&coordscolor=FFB000&breeding=true&taming=true
```

| Option | Example | Effect |
|---|---|---|
| `mapc` | `mapc=circle` | Show only a circular, player-centered map. `square` makes it square. |
| `mapc` | `mapc=mini-circle` | Show a small circular map in the top-right corner alongside event cards. `mini-square` makes it square. Personal links default to `mini-circle`; use `mapc=none` to hide it. |
| `mapside` | `mapside=left` | Put the mini map in the top-left corner instead of the top-right. |
| `radius` | `radius=8` | GPS grid units from the centered player to the map edge; default is 8, accepted range is 1–20. |
| `coords` | `coords=true` | Show the player's GPS coordinates below the map. |
| `coordscolor` | `coordscolor=FFB000` | Set the GPS text color when `coords=true`. Use a 3- or 6-digit hex code without `#` (or encode the `#` as `%23`). Omit this option to keep the default color. |
| `label` | `label=name` | Show the player's name by the map marker. Default `label=arrow` hides the name and uses an arrow instead. |
| `breeding` | `breeding=true` | Show the tribe's tracked baby and gestation progress when the admin has allowed the feature. |
| `taming` | `taming=true` | Show tribe-filtered wild-dino tame cards when the admin has allowed the feature and LivePositions tracking is enabled. |
| `tameside` | `tameside=center` | Place tame cards at the left, center, or right of the overlay. Personal links default to right. |
| `tamelayout` | `tamelayout=horizontal` | Stack tame cards horizontally; the default is vertical. |
| `tameposition` | `tameposition=top` | Place tame cards at the top or bottom. Personal links default to bottom. |
| `events` | `events=tame,birth,death` | Show only selected allowed event types. `all` selects all event types enabled by the admin. |
| `side` | `side=left` | Put event cards on the left; default is right. |
| `scale` | `scale=1.2` | Resize overlay content; accepted range is 0.65–1.8. |
| `duration` | `duration=20` | Keep each card visible for seconds; accepted range is 6–120. |
| `sound` | `sound=true` | Play a short tone for new cards. OBS must allow audio for the browser source. |
| `info` | `info=true` | Show the server/map label when that data is available to the link. |
| `tally` | `tally=true` | Show a small stats strip, limited to data available to that link. |
| `server` | `server=INSTANCE` | Pick the server, for a member on several servers or for the server overlay. |
| `player` | `player=Aria` | Server overlay only: which player the mini map follows. |

`mapc=circle` and `mapc=square` are map-only modes. A value such as `mapc=mini-circle` keeps the
event cards and adds a small map in the opposite corner. The radius is centered on the member's
position and updates as fresh positions arrive. The marker is an arrow by default; `label=name`
shows the member's name if they prefer it. The server map name is omitted from the overlay.

Breeding progress also requires `BreedingTracking` to be enabled in the LivePositions plugin config
(it is off by default) and the game server to be restarted after that setting changes. The plugin
tracks tribe-wide progress; it does not identify a particular player as the owner of each baby.
Babies use a little walking dinosaur on the progress bar; gestation uses a sleepy Zzz marker.
Because tracking is event-based, babies or pregnancies already active when the plugin loads may not
appear until a new birth or gestation change.

Wild tame progress requires `TamingTracking` to be enabled in the LivePositions plugin config (off
by default) and the game server to be restarted. The tracker estimates ETA only after observing
multiple affinity increases. The progress mascot is a small custom running dinosaur with alternating
feet; cards slide in from their configured side and adapt their size to the browser viewport.

Without LivePositions, map movement is limited to positions read from server saves.

## Troubleshooting

| You see | What to do |
|---|---|
| Nothing at all | Normal while nothing happens: cards only appear for new events, and a personal overlay stays empty while the member is offline. Open the link in a browser tab to check it loads. |
| "The unrestricted OBS overlay is available on the local network" | The server overlay was opened from outside the allow list. Use a personal member link instead. |
| "local network only" | The page is not public. Make it public with HTTPS ([public.md](public.md)) for streamers outside your network. |
| "this member overlay link is not valid" | The link was renewed or mistyped. Ask the admin to copy it again. |
| "this member overlay is disabled by the tribe admin" | The tribe or the member link is switched off under **Admin → Tribe pages**. |
| "the tribe admin has not allowed any overlay features" | Tick at least one feature and the matching *What they can see* section for that tribe. |
| "Waiting for player position" on the map | No position yet: it appears after the next save, or within seconds with LivePositions. |
| A grey grid instead of a map | Add a map picture, see [maps.md](maps.md). |
| No breeding or taming box | Enable the feature for the tribe and `BreedingTracking`/`TamingTracking` in the LivePositions config, then restart ARK. The boxes only show while something is being bred or tamed. |
| Black or coloured background in OBS | Remove any background color from the Browser Source's Custom CSS. |
