import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr, field_validator

from .pokeapi import STARTERS, PokeAPIClient, PokeAPINotFound, PokeAPIUnavailable
from .storage import load_profile, save_profile


class TrainerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nickname: StrictStr
    favorite_id: StrictInt

    @field_validator("nickname")
    @classmethod
    def validate_nickname(cls, value: str) -> str:
        name = value.strip()
        if not 1 <= len(name) <= 16 or not all(
            c.isalpha() or c.isdecimal() or c in " -'" for c in name
        ):
            raise ValueError(
                "Use 1–16 letters, digits, spaces, apostrophes, or hyphens"
            )
        return name


def create_app(
    db_path: Path | None = None,
    cache_dir: Path | None = None,
    pokeapi: PokeAPIClient | None = None,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    static = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static), name="static")
    client = pokeapi or PokeAPIClient(cache_dir=cache_dir)
    db = (
        db_path
        if db_path is not None
        else Path(os.environ.get("POKEDEX_DB", ".local/pokedex.sqlite3"))
    )

    def unavailable(error: PokeAPIUnavailable) -> HTTPException:
        return HTTPException(status_code=503, detail="offline")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static / "index.html")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/pokemon")
    def search(q: str = "") -> dict:
        try:
            dex = client.index()
        except PokeAPIUnavailable as error:
            raise unavailable(error) from error
        prefix = q.strip().casefold()
        matches = [
            {"id": species_id, "name": name}
            for species_id, name in dex
            if name.casefold().startswith(prefix)
        ]
        return {"items": matches[:20]}

    @app.get("/api/v1/pokemon/{species_id}")
    def detail(species_id: int) -> dict:
        try:
            return client.species(species_id)
        except PokeAPINotFound as error:
            raise HTTPException(status_code=404, detail="Pokémon not found") from error
        except PokeAPIUnavailable as error:
            raise unavailable(error) from error

    @app.get("/api/v1/sprite/{species_id}.gif")
    def sprite_gif(species_id: int) -> Response:
        try:
            data = client.sprite(species_id)
        except PokeAPINotFound as error:
            raise HTTPException(status_code=404, detail="Sprite not found") from error
        except PokeAPIUnavailable as error:
            raise unavailable(error) from error
        return Response(content=data, media_type="image/gif")

    @app.get("/api/v1/sprite/{species_id}.png")
    def sprite_png(species_id: int) -> Response:
        try:
            data = client.sprite(species_id, still=True)
        except PokeAPINotFound as error:
            raise HTTPException(status_code=404, detail="Sprite not found") from error
        except PokeAPIUnavailable as error:
            raise unavailable(error) from error
        return Response(content=data, media_type="image/png")

    @app.get("/api/v1/profile")
    def profile() -> dict:
        return {"profile": load_profile(db)}

    @app.put("/api/v1/profile")
    def update_profile(payload: TrainerProfile) -> dict:
        if payload.favorite_id not in STARTERS:
            raise HTTPException(status_code=422, detail="Choose a starter Pokémon")
        save_profile(db, payload.nickname, payload.favorite_id)
        return {"profile": payload.model_dump()}

    return app
