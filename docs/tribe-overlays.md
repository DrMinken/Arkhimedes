# Personal OBS overlays

Arkhimedes can provide an OBS Browser Source for an individual tribe member. The page itself has a
transparent background; event cards and map frames are translucent so the game or stream remains
visible behind them.

## Enable and share a member link

1. Sign in to the Arkhimedes admin page and open **Admin → Tribe pages**.
2. Edit a tribe, enable **Personal overlays for this tribe**, and select the features the tribe may
   use. These are maximum permissions; a URL option can hide or restyle data, but cannot add features.
3. Check **Individual member links** only for members who should have access, then save.
4. Copy the member's OBS link using the copy icon. The token is created from the latest server roster;
   new members and links are disabled until an admin enables them.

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

The unrestricted `/overlay?server=INSTANCE` source is limited to the local network. For a tribe
member, use the personal link copied by an admin instead.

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
