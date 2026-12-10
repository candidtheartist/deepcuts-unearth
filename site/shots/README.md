# Screenshots on the home page

`index.html` shows these files. To swap one, replace it with a file of the same name (JPEG, about 700 px wide, the whole screenshot including the status bar, from an iPhone 16 Pro Max or similar; the page rounds the corners to match).
Nothing else needs to change if the shape is similar.

- `resurface unheard shuffle discover foryou labels library bestof-list car`: real iPhone 16 Pro Max screenshots of the final 1.0 build (Dec 9), Plain page backgrounds, one set in Light and one in Dark, from Cosmo. Shrunk from 1320x2868 (2868x1320 for `car`, the Shuffle car layout on a phone on its side; the home indicator is painted out of the dark `car` and `pink-car`).
- `player`: the full player, a real screenshot from Dec 8 (Song info button, history line, colors from the album), with the location arrow painted out of the status bar. The player takes the song's colors in Light and Dark alike, so the same file is in both folders. Replace both with a newer one if there is one.
- `colors-ember colors-cobalt colors-violet`: Features › Your colors, the Shuffle page taking its colors from three different albums (Dec 9, light and dark).
- `pink-resurface pink-unheard pink-discover pink-library`: Features › Your colors, one song playing (A Traveling Light, from Rejoicer's album California Space Craft) with Song page backgrounds and every tab in its cover's pink (Dec 9, light and dark). The dark Discover one had the Dynamic Island showing; it was painted out.
- `pink-foryou pink-labels pink-bestof-list pink-player pink-shuffle pink-car`: the rest of that pink set (Dec 9, light and dark), shown only in the Cover look. `pink-player` is one retake (the player takes the song's colors in Light and Dark alike, so the same file is in both folders). The location arrow was painted out of the light For You and the dark Shuffle.
- `bestof`: crop of the Best of 2026 card from Discover (no longer on the page).
- iPhone Duo, under Everywhere, one set per tab (resurface, unheard, shuffle, discover, library), dark:
  - `duo-<tab>`: folded, outer screen.
  - `duo-open-<tab>`: opened out sideways (2048x1441 shrunk to 1200x844).
  - `duo-up-<tab>`: opened out upright (shrunk to 760x1080).
  The tab buttons under them swap all three at once. All three have light versions except `duo-up-shuffle`, which shows dark in both themes until a light one is added (put it in `shots/light/` and the LIGHT list).
- `ipad`: Discover › Unearth on an iPad mini upright (simulator, Dec 8, real Unearth covers, 900x1371), under Everywhere after the Duo. Dark only, so it shows in both themes; a light one goes in `shots/light/` and the LIGHT list.

## Light, dark and Cover

The site opens in Cover (Cosmo's choice, Dec 9) and has a button in the top bar that goes Cover → light → dark;
a choice made there is kept for the next visit. Files in this folder are the dark-mode screenshots. Light-mode ones go in `shots/light/` under the same name, and their names
must be added to the `LIGHT` list at the top of `site/theme.js`. A screenshot with no light version shows the
dark one in both modes.

Cover is the app with page backgrounds set to Song: the site turns the pink of the album in the `pink-` shots,
light or dark as the device is set, and each screen listed in `COVER` in `theme.js` shows its `pink-` version
instead (light from `shots/light/`, dark from here). Every `pink-` shot needs both versions. The pages' `src`
attributes name the light Cover file for each slot, so the site opens in Cover without JavaScript too: when you add
a screenshot, point its `src` at that file. Duo, iPad and the
Your colors shots stay as they are.
