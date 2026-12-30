# Screenshots on the home page and Features

The pages show these files. To swap one, replace it with a file of the same name (JPEG, the whole screen including the status bar; the page rounds the corners to match). Nothing else needs to change if the shape is similar.

All of them show 1.0 as it comes, with its pages in the colors of the song that's playing. They're taken in the simulator from the final 1.0 build's code with sample music, given real album names and covers for the pictures only, so nobody's own library or friends are in them. The song playing is A Traveling Light, from Rejoicer's California Space Craft, unless it says otherwise: the site's own pink and green come from that cover.

- iPhone upright, 700 x 1521, light and dark: `resurface unheard shuffle discover foryou labels bestof-list library covers-stack friend`.
- iPhone on its side, 1400 x 644, light and dark: `car` (Shuffle), `covers-row` (Library).
- The player, one file each because its look follows the cover: `player` (upright), `player-side` (on its side), `duo-player`, `duo-open-player`, `duo-up-player`.
- `colors-player-1` to `-4` and `colors-page-1` to `-3`: Features › Your colors, seven different albums on Auto, one file each. Player 1 has a dark cover, 2 is `player` again (a bright one), 3 a faded photo and 4 a black-and-white one; the pages are Resurface, Shuffle and Library.
- iPhone Duo, under Everywhere, light and dark, for `resurface unheard shuffle discover library covers`:
  - `duo-<tab>`: folded, outer screen (560 x 815).
  - `duo-open-<tab>`: opened out sideways (1200 x 844).
  - `duo-up-<tab>`: opened out upright (760 x 1080).
  The tab buttons under them swap all three at once. The home page shows the three players too.
- iPad: 1.0 is for iPhone and iPhone Duo, so the site shows no iPad pictures. The ones it had are in `ipad-shots/` at the top of the repository, which isn't published.

## Light, dark and Cover

The site opens in Cover (Cosmo's choice, Dec 9) and has a button in the top bar that goes Cover → light → dark; a choice made there is kept for the next visit. Files in this folder are the dark ones. Light ones go in `shots/light/` under the same name, and their names must be in the `LIGHT` list at the top of `site/theme.js`. A screenshot that isn't in the list shows its one file in every look. Cover shows light or dark as the device is set.

The pages' `src` attributes name the light file for each slot, so the site works without JavaScript too: when you add a screenshot with a light version, point its `src` at that file.
