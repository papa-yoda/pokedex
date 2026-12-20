# Data provenance

The simulator fetches live data from [PokéAPI](https://pokeapi.co/api/v2) at
runtime (`pokemon?limit=…`, `pokemon/{id}`, `pokemon-species/{id}`,
`evolution-chain/{id}`); nothing is bundled. Responses are cached locally in a
SQLite `http_cache` table under the cache directory (`.local/cache` by
default; `POKEDEX_CACHE_DIR` overrides it) so previously viewed Pokémon keep
working offline. Pokémon never seen while online need an internet connection.

- Units: PokéAPI reports height in decimetres and weight in hectograms;
  `pokedex/pokeapi.py` converts to metres (`height_m`) and kilograms
  (`weight_kg`).
- `stats`: the six main-series base stats, verbatim from PokéAPI.
- `weak_to`: inbound type effectiveness from the main-series games
  (Generation VI+ chart, not the TCG), multiplied across dual types, so a
  type both halves share shows `multiplier: 4`. Only weaknesses (> x1) are
  listed.
- `evolution`: base-species-first members of the PokéAPI evolution chain.

# Sprite artwork provenance

The hero and search-result sprites are animated Pokémon Showdown front GIFs
fetched at runtime from the PokeAPI/sprites repository
(`https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/showdown/{id}.gif`)
and cached on disk under the cache directory on first fetch; once cached they
are served from the local copy. Reduced-motion stills are first-frame PNGs
generated locally from those GIFs with Pillow (no separate asset set).
Base URLs can be redirected with `POKEDEX_POKEAPI_BASE_URL` /
`POKEDEX_SPRITE_BASE_URL` (tests point both at a fake upstream).

License: Pokémon artwork © Nintendo / Creatures Inc. / GAME FREAK inc. /
The Pokémon Company. The PokeAPI/sprites repository aggregates these assets
without a redistribution license, so cached sprites are for local, personal,
non-commercial use only and must be excluded from any redistribution or
public deployment.
