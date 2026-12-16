# Maps and map images

Arkhimedes identifies a map by the save-folder name, commonly ending in `_WP`, for example
`TheIsland_WP`. The bundled [maps.json](../arkhimedes/maps.json) contains fallback titles and GPS
calibration for several maps. It does not contain game map images.

## Map pictures from the ARK wiki

For The Island, Scorched Earth, The Center, Aberration, Extinction, Ragnarok, Valguero, Astraeos,
Lost Colony and Dragontopia, the server downloads the map picture from the
[ARK wiki](https://ark.wiki.gg) the first time a page asks for it and keeps it in the maps directory
(default `~/.local/share/arkhimedes/maps/`). The wiki file name is the `wiki` key in
[maps.json](../arkhimedes/maps.json). A picture that is already in the maps directory is never replaced.

To fetch them ahead of time, for example on a server that is offline later:

```sh
python3 -m arkhimedes maps ~/.config/arkhimedes/server.json            # every map
python3 -m arkhimedes maps ~/.config/arkhimedes/server.json Ragnarok_WP # one map
```

The pictures belong to their creators and the ARK wiki editors; they are not part of this repository.
Only the Dragontopia calibration has been checked against in-game GPS so far. Genesis: Part 1 has
no edge-to-edge picture on the wiki, so add your own.

## Add a map picture

1. Obtain a PNG map image that you are permitted to use. Map images are not distributed with
   Arkhimedes.
2. Copy it into the maps directory (default `~/.local/share/arkhimedes/maps/`).
3. Add a map entry to `~/.config/arkhimedes/server.json`, with the exact save-folder key:

   ```json
   {
     "maps": {
       "MyMap_WP": {
         "title": "My Map",
         "image": "MyMap_WP.png",
         "gps": 8000
       }
     }
   }
   ```

4. Restart the web service:

   ```bash
   systemctl --user restart arkhimedes-server
   ```

The image should depict GPS 0–100 across both axes. If the image covers a different area or its GPS
grid is not square, use explicit calibration instead of `gps`.

## Calibration

When LivePositions is installed, it reports the map's own GPS settings; these take precedence over
the bundled fallback. An explicit calibration in `server.json` overrides the plugin calibration.
Without plugin-reported settings, a centered map can use a simple `gps` value. The conversion is
`GPS latitude = (world Y - lat0) / latdiv` and `GPS longitude = (world X - lon0) / londiv`.

For custom/offset maps, supply the origin and scale in world units per GPS degree:

```json
{
  "maps": {
    "MyMap_WP": {
      "title": "My Map",
      "image": "MyMap_WP.png",
      "lat0": -400000,
      "latdiv": 8000,
      "lon0": -400000,
      "londiv": 8000
    }
  }
}
```

The values above are illustrative, not verified calibration. Check known in-game coordinates before
relying on a custom map. Map markers and resource locations are only meaningful when the image and
calibration match.

## Multiple maps

Add one entry per save-folder name under `maps`. Several agents can send data to the same Arkhimedes
server; each agent's `instance` identifies a server, and its save-folder name identifies the map.
Keep image filenames unique if multiple map entries use different images.
