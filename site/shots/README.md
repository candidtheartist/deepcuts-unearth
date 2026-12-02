# Screenshots on the home page

`index.html` shows these files. To swap one, replace it with a file of the same name (JPEG, about 700 px wide, the whole screenshot including the status bar, from an iPhone 16 Pro Max or similar; the page rounds the corners to match).
Nothing else needs to change if the shape is similar.

- `resurface unheard shuffle discover foryou labels library player`: real iPhone screenshots.
- `car`: iPhone on its side (Shuffle car layout), wide.
- `bestof`: crop of the Best of 2026 card from Discover.
- `ipad`, `duo`: still demo-library placeholders; replace with real iPad and Duo screenshots.

## Light and dark

The site opens in light mode and has a light/dark button in the top bar. Files in this folder are the
dark-mode screenshots. Light-mode ones go in `shots/light/` under the same name, and their names must be
added to the `LIGHT` list at the top of `site/theme.js`. A screenshot with no light version shows the
dark one in both modes.
