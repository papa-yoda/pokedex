# Pokédex Simulator

A local browser prototype for a button-driven handheld with a colour LCD. Pick a trainer nickname and a favorite Pokémon, then search the full Pokédex. The server calls the live [PokéAPI v2](https://pokeapi.co/) for species data and caches responses on disk, so previously viewed Pokémon keep working offline; unseen species need internet. The trainer profile is always local. The browser still needs to reach the local server.

## Run locally

From the repository, with [uv](https://docs.astral.sh/uv/) and Python 3.12:

```sh
uv sync --locked
uv run --locked uvicorn pokedex.app:create_app --factory --host 127.0.0.1 --port 8765
```

Open <http://127.0.0.1:8765/> in a browser on the same computer. There is no frontend build step. Keep this prototype on loopback: it has one shared profile and no authentication. Use browser device emulation for the phone layout rather than opening the listener to the LAN.

SQLite saves the profile to `.local/pokedex.sqlite3` (relative to the server's working directory). Set `POKEDEX_DB` to a different file to try a separate profile without replacing the existing one. The database is created on the first valid save; reload or restart with the same file to keep the trainer. Use a test nickname rather than a full name.

## Data and caching

The server proxies PokéAPI v2 and keeps a small SQLite response cache next to the profile database: the name index for 24 hours and species payloads for 7 days, serving stale entries if a refresh fails. Animated sprites are cached on disk under a local cache directory. Override the defaults with:

- `POKEDEX_POKEAPI_BASE_URL` — base URL for the PokéAPI v2 endpoints
- `POKEDEX_SPRITE_BASE_URL` — base URL for sprite downloads
- `POKEDEX_CACHE_DIR` — directory for the response and sprite caches

Offline behaviour: previously viewed Pokémon load from cache, species never fetched before need internet, and the trainer profile is always local.

## Sprites

The home and detail screens show animated Pokémon Showdown GIFs, and search results show small Showdown front sprites. Sprites are fetched on demand from the [PokeAPI sprites repository](https://github.com/PokeAPI/sprites) (Showdown GIF collection) and cached locally. Pokémon and all character names are © Nintendo/Creatures Inc./GAME FREAK. This prototype is local and non-commercial. On real hardware the animated GIFs may not play — plan to fall back to a frozen first frame if the target device can't animate them. Browsers asking for reduced motion (`prefers-reduced-motion: reduce`) already get a static first-frame fallback.

## Play

- Move with the arrow keys or the on-screen D-pad. **Enter** is **A** (select); **Esc** is **B** (back). Use **Tab** to focus controls and **Space** to activate the focused control. The LCD itself isn't clickable.
- Text entry uses a QWERTY picker with four rows: `QWERTYUIOP`, `ASDFGHJKL`, `ZXCVBNM`, then `␣ - ' Del Done`. The cursor starts on `A`. Arrows clamp at the ends of each row, and moving up or down between the ragged rows clamps the column onto shorter rows — you can always reach **Done** by walking Down.
- On **Your name**, type a nickname and choose **Done**: for example, Enter types `A`; from `A` press Down, Right, Right and Enter for `C`; then Up, Up and Enter for `E` to spell `ACE`. Press Down until **Done** is selected and Enter to save. On **Favorite Pokémon**, type any species name and pick a result; press Enter to save. **Home** then shows `HI, NAME` in the top bar, the favorite's large animated sprite, its name, a coloured type chip with a glyph icon, and HP/Attack/Speed mini bars, with `A Menu` in the footer. Reload to check the profile stays saved.
- From the hero, press Enter to open the **Menu**. **Search Pokémon** opens the picker; **Card catalog** only announces *Available in Phase 2* for now, and **B** (Esc) returns to the hero.
- Search matches every species in the PokéAPI name index, and results show small Showdown sprites. To find **Pikachu**, press Up from `A` to reach `Q`, then Right nine times to `P` (clamped at the row end), Enter to type it, then Down to **Done** and Enter. Enter on a result opens its detail; B returns to the results with the cursor where you left it. Leaving the query empty lists the first species in dex order.
- From a detail screen, use Left/Right to switch the **Overview**, **Stats**, and **Evolution** tabs. On **Evolution** the cursor starts on the species itself; walk it with the arrows, press **A** (Enter) to open that member's detail, and **B** (Esc) to go back with the cursor restored on the member you opened. Evolution rows show the same sprite-and-name look as search results, with no marker on the current species.
- A species with more than one variety (Mega, Gigantamax, regional and other forms in PokéAPI) gets a fourth **Forms** tab listing the variety names as PokéAPI provides them (for example `Raichu`, `Raichu Alola`) — no type labels. Rows match the search list; **A** opens that form's own Overview and Stats, and **B** returns with the cursor on that form. Species with a single variety have no Forms tab.

Cards, settings, parent setup, voice, scanning, and hardware are not part of this prototype. Any future parent setup is a separate responsive form, not part of the simulated LCD.

## Checks

```sh
uv run --locked playwright install chromium  # once; downloads the pinned test browser
./scripts/test -q --browser chromium         # full suite (66 tests)
./scripts/lint
```

Browser checks launch the pinned headless Chromium against a temporary SQLite database on an ephemeral loopback port. They exercise onboarding, reload, QWERTY picker clamping, search, detail tabs, evolution and Forms browsing, back, empty results, losing the server, Overview fit, tab announcements, and the reduced-motion fallback. To recreate the 28 review captures (14 states × desktop and mobile viewports) using the synthetic nickname `ACE`:

```sh
POKEDEX_CAPTURE_DIR=.local/monet/milestone-e ./scripts/test -q --browser chromium tests/test_simulator.py -k layout_and_touch
```
