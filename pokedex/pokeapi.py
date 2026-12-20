"""Live PokéAPI v2 client with a small local cache.

The server calls PokéAPI at runtime; previously viewed Pokémon keep working
offline because responses are cached in SQLite (``http_cache`` table) and
sprites on disk under ``cache_dir/sprites``. Base URLs come from the
constructor or the ``POKEDEX_POKEAPI_BASE_URL`` / ``POKEDEX_SPRITE_BASE_URL``
environment overrides (tests point both at a fake upstream).
"""

import io
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
from PIL import Image

DEFAULT_BASE_URL = "https://pokeapi.co/api/v2"
DEFAULT_SPRITE_BASE_URL = (
    "https://raw.githubusercontent.com/PokeAPI/sprites/master"
    "/sprites/pokemon/other/showdown"
)
INDEX_TTL = 24 * 3600
SPECIES_TTL = 7 * 24 * 3600
STARTERS = frozenset({1, 4, 7, 25})

STAT_NAMES = {
    "hp": "HP",
    "attack": "Attack",
    "defense": "Defense",
    "special-attack": "Sp. Atk",
    "special-defense": "Sp. Def",
    "speed": "Speed",
}

# Main-series (Generation VI+) inbound effectiveness: defending type ->
# {attacking type: damage multiplier}. Omitted matchups are neutral (x1).
DEFENSE = {
    "normal": {"fighting": 2, "ghost": 0},
    "fire": {
        "water": 2,
        "ground": 2,
        "rock": 2,
        "fire": 0.5,
        "grass": 0.5,
        "ice": 0.5,
        "bug": 0.5,
        "steel": 0.5,
        "fairy": 0.5,
    },
    "water": {
        "electric": 2,
        "grass": 2,
        "fire": 0.5,
        "water": 0.5,
        "ice": 0.5,
        "steel": 0.5,
    },
    "electric": {"ground": 2, "electric": 0.5, "flying": 0.5, "steel": 0.5},
    "grass": {
        "fire": 2,
        "ice": 2,
        "poison": 2,
        "flying": 2,
        "bug": 2,
        "water": 0.5,
        "electric": 0.5,
        "grass": 0.5,
        "ground": 0.5,
    },
    "ice": {"fire": 2, "fighting": 2, "rock": 2, "steel": 2, "ice": 0.5},
    "fighting": {
        "flying": 2,
        "psychic": 2,
        "fairy": 2,
        "bug": 0.5,
        "rock": 0.5,
        "dark": 0.5,
    },
    "poison": {
        "ground": 2,
        "psychic": 2,
        "fighting": 0.5,
        "poison": 0.5,
        "bug": 0.5,
        "grass": 0.5,
        "fairy": 0.5,
    },
    "ground": {
        "water": 2,
        "grass": 2,
        "ice": 2,
        "poison": 0.5,
        "rock": 0.5,
        "electric": 0,
    },
    "flying": {
        "electric": 2,
        "ice": 2,
        "rock": 2,
        "fighting": 0.5,
        "bug": 0.5,
        "grass": 0.5,
        "ground": 0,
    },
    "psychic": {
        "bug": 2,
        "ghost": 2,
        "dark": 2,
        "fighting": 0.5,
        "psychic": 0.5,
    },
    "bug": {
        "fire": 2,
        "flying": 2,
        "rock": 2,
        "fighting": 0.5,
        "ground": 0.5,
        "grass": 0.5,
    },
    "rock": {
        "water": 2,
        "grass": 2,
        "fighting": 2,
        "ground": 2,
        "steel": 2,
        "normal": 0.5,
        "fire": 0.5,
        "poison": 0.5,
        "flying": 0.5,
    },
    "ghost": {
        "ghost": 2,
        "dark": 2,
        "poison": 0.5,
        "bug": 0.5,
        "normal": 0,
        "fighting": 0,
    },
    "dragon": {
        "ice": 2,
        "dragon": 2,
        "fairy": 2,
        "fire": 0.5,
        "water": 0.5,
        "electric": 0.5,
        "grass": 0.5,
    },
    "dark": {
        "fighting": 2,
        "bug": 2,
        "fairy": 2,
        "ghost": 0.5,
        "dark": 0.5,
        "psychic": 0,
    },
    "steel": {
        "fire": 2,
        "fighting": 2,
        "ground": 2,
        "normal": 0.5,
        "grass": 0.5,
        "ice": 0.5,
        "flying": 0.5,
        "psychic": 0.5,
        "bug": 0.5,
        "rock": 0.5,
        "dragon": 0.5,
        "steel": 0.5,
        "fairy": 0.5,
        "poison": 0,
    },
    "fairy": {
        "poison": 2,
        "steel": 2,
        "fighting": 0.5,
        "bug": 0.5,
        "dark": 0.5,
        "dragon": 0,
    },
}


class PokeAPIUnavailable(Exception):
    """The upstream could not be reached and no cached copy exists."""


class PokeAPINotFound(Exception):
    """The upstream answered 404."""


def _url_id(url: str) -> int:
    return int(url.rstrip("/").rsplit("/", 1)[1])


def _humanise(slug: str) -> str:
    # One rule for every slug, default or form: dash-separated tokens, each
    # capitalised. 'charizard-mega-y' -> 'Charizard Mega Y'.
    return " ".join(part.capitalize() for part in slug.split("-"))


def _weaknesses(types: list[str]) -> list[dict]:
    multiplied: dict[str, float] = {}
    for defending in types:
        for attacking, factor in DEFENSE[defending].items():
            multiplied[attacking] = multiplied.get(attacking, 1) * factor
    return [
        {"type": attacking.capitalize(), "multiplier": int(factor)}
        for attacking, factor in sorted(multiplied.items())
        if factor > 1
    ]


def _chain_order(link: dict) -> list[dict]:
    members = [
        {
            "id": _url_id(link["species"]["url"]),
            "name": link["species"]["name"].capitalize(),
        }
    ]
    for next_link in link["evolves_to"]:
        members.extend(_chain_order(next_link))
    return members


class PokeAPIClient:
    def __init__(
        self,
        base_url: str | None = None,
        sprite_base_url: str | None = None,
        cache_dir: Path | str | None = None,
        db_path: Path | str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 8.0,
    ):
        self.base_url = (
            base_url or os.environ.get("POKEDEX_POKEAPI_BASE_URL") or DEFAULT_BASE_URL
        ).rstrip("/")
        self.sprite_base_url = (
            sprite_base_url
            or os.environ.get("POKEDEX_SPRITE_BASE_URL")
            or DEFAULT_SPRITE_BASE_URL
        ).rstrip("/")
        self.cache_dir = Path(
            cache_dir or os.environ.get("POKEDEX_CACHE_DIR") or ".local/cache"
        )
        self.db_path = (
            Path(db_path)
            if db_path is not None
            else self.cache_dir / "http_cache.sqlite3"
        )
        self._http = httpx.Client(
            transport=transport,
            timeout=timeout,
            trust_env=False,
            headers={"User-Agent": "pokedex-homelab/1.0"},
        )

    # -- HTTP -------------------------------------------------------------

    def _get(self, url: str) -> httpx.Response:
        try:
            response = self._http.get(url)
        except httpx.HTTPError as error:
            raise PokeAPIUnavailable(f"Cannot reach PokéAPI: {error}") from error
        if response.status_code == 404:
            raise PokeAPINotFound(url)
        if response.status_code != 200:
            raise PokeAPIUnavailable(f"PokéAPI answered {response.status_code}")
        return response

    # -- SQLite http_cache --------------------------------------------------

    def _read_cache(self, key: str) -> tuple[str, float] | None:
        if not self.db_path.exists():
            return None
        with closing(sqlite3.connect(self.db_path)) as db:
            try:
                return db.execute(
                    "SELECT body, fetched_at FROM http_cache WHERE key = ?", (key,)
                ).fetchone()
            except sqlite3.OperationalError:
                return None

    def _write_cache(self, key: str, body: str) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS http_cache("
                "key TEXT PRIMARY KEY, body TEXT, fetched_at REAL)"
            )
            db.execute(
                "INSERT OR REPLACE INTO http_cache(key, body, fetched_at)"
                " VALUES (?, ?, ?)",
                (key, body, time.time()),
            )
            db.commit()

    def _cached(self, key: str, ttl: float, fetch) -> str:
        row = self._read_cache(key)
        if row is not None and time.time() - row[1] <= ttl:
            return row[0]
        try:
            body = fetch()
        except PokeAPIUnavailable:
            if row is not None:
                return row[0]  # Stale cache beats an outage.
            raise
        self._write_cache(key, body)
        return body

    # -- Public API ---------------------------------------------------------

    def index(self) -> list[tuple[int, str]]:
        body = self._cached(
            "index:pokemon-species",
            INDEX_TTL,
            lambda: json.dumps(
                self._get(f"{self.base_url}/pokemon-species?limit=2000").json()
            ),
        )
        return [
            (_url_id(entry["url"]), entry["name"].capitalize())
            for entry in json.loads(body)["results"]
        ]

    def _fetch_species(self, pokemon_id: int) -> dict:
        # The id may name an alternate form (e.g. 10100 Raichu Alola); its
        # species, evolution chain and forms come from the species pointer.
        pokemon = self._get(f"{self.base_url}/pokemon/{pokemon_id}").json()
        species_id = _url_id(pokemon["species"]["url"])
        species = self._get(f"{self.base_url}/pokemon-species/{species_id}").json()
        # Rewrite the evolution-chain URL host to the configured base so a
        # fake upstream (tests) or mirror serves the chain too.
        chain_id = _url_id(species["evolution_chain"]["url"])
        chain = self._get(f"{self.base_url}/evolution-chain/{chain_id}").json()
        types = [slot["type"]["name"] for slot in pokemon["types"]]
        stats = {s["stat"]["name"]: s["base_stat"] for s in pokemon["stats"]}
        return {
            "id": pokemon_id,
            "name": _humanise(pokemon["name"]),
            "types": [t.capitalize() for t in types],
            # PokéAPI units: height decimetres, weight hectograms.
            "height_m": round(pokemon["height"] / 10, 1),
            "weight_kg": round(pokemon["weight"] / 10, 1),
            "stats": {STAT_NAMES[key]: stats[key] for key in STAT_NAMES},
            "weak_to": _weaknesses(types),
            "evolution": _chain_order(chain["chain"]),
            "forms": [
                {
                    "id": _url_id(variety["pokemon"]["url"]),
                    "name": _humanise(variety["pokemon"]["name"]),
                }
                for variety in species["varieties"]
            ],
            "sprite_url": f"/api/v1/sprite/{pokemon_id}.gif",
            "starter": pokemon_id in STARTERS,
        }

    def species(self, pokemon_id: int) -> dict:
        body = self._cached(
            f"pokemon:{pokemon_id}",
            SPECIES_TTL,
            lambda: json.dumps(self._fetch_species(pokemon_id)),
        )
        return json.loads(body)

    def sprite(self, species_id: int, still: bool = False) -> bytes:
        sprites = self.cache_dir / "sprites"
        png = sprites / f"{species_id}.png"
        if still and png.exists():
            return png.read_bytes()
        gif = sprites / f"{species_id}.gif"
        try:
            data = self._get(f"{self.sprite_base_url}/{species_id}.gif").content
            sprites.mkdir(parents=True, exist_ok=True)
            gif.write_bytes(data)
        except PokeAPIUnavailable:
            if not gif.exists():
                raise
            data = gif.read_bytes()  # Disk cache beats an outage.
        if not still:
            return data
        with Image.open(io.BytesIO(data)) as image:
            frame = image.convert("RGBA")
            buffer = io.BytesIO()
            frame.save(buffer, format="PNG")
        png.write_bytes(buffer.getvalue())
        return png.read_bytes()
