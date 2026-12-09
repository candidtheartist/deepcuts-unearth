# Screenshots on the home page

`index.html` shows these files. To swap one, replace it with a file of the same name (JPEG, about 700 px wide, the whole screenshot including the status bar, from an iPhone 16 Pro Max or similar; the page rounds the corners to match).
Nothing else needs to change if the shape is similar.

- `resurface unheard shuffle discover foryou labels library player`: real iPhone screenshots. The light `shuffle` is the Dec 7 one with the mirror Time Lens and Song colors (a timer in the Dynamic Island and the volume pill at the left edge painted out); the rest are from Dec 2.
- `car`: iPhone on its side (Shuffle car layout), wide.
- `bestof`: crop of the Best of 2026 card from Discover (no longer on the page).
- `bestof-list`: the Best of 2026 ranking (light and dark).
- iPhone Duo, under Everywhere, one set per tab (resurface, unheard, shuffle, discover, library), dark:
  - `duo-<tab>`: folded, outer screen.
  - `duo-open-<tab>`: opened out sideways (2048x1441 shrunk to 1200x844).
  - `duo-up-<tab>`: opened out upright (shrunk to 760x1080).
  The tab buttons under them swap all three at once. All three have light versions except `duo-up-shuffle`, which shows dark in both themes until a light one is added (put it in `shots/light/` and the LIGHT list).
- `ipad`: Discover › Unearth on an iPad mini upright (simulator, Dec 8, real Unearth covers, 900x1371), under Everywhere after the Duo. Dark only, so it shows in both themes; a light one goes in `shots/light/` and the LIGHT list.

## Light and dark

The site opens in light mode and has a light/dark button in the top bar. Files in this folder are the
dark-mode screenshots. Light-mode ones go in `shots/light/` under the same name, and their names must be
added to the `LIGHT` list at the top of `site/theme.js`. A screenshot with no light version shows the
dark one in both modes.
