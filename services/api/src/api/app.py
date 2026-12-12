"""FastAPI application: fixture-mode REST and SSE views of the Receipts pipeline."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from . import sse as sse_frames
from . import views
from .demo import DemoController, DemoSessionConflict
from .fixtures import FixtureWorld, load_world
from .metrics import Metrics
from .profiles import ProfileConflict, ProfileStore
from .replay import ALLOWED_SPEEDS, ReplayController

API_VERSION = "0.1.0"


def _demo_default() -> bool:
    return os.environ.get("RECEIPTS_DEMO_MODE", "1") not in ("0", "false", "False", "")


def create_app(
    fixture_dir: str | Path | None = None,
    *,
    demo_mode: bool | None = None,
    time_source: Callable[[], float] = time.monotonic,
    wall_clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> FastAPI:
    app = FastAPI(title="Receipts API", version=API_VERSION)
    # The fixture-mode API is a local read-only demo; the Vite dev server is a
    # different origin, so allow it. Cloud deployments terminate CORS in infra.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.metrics = Metrics()
    app.state.demo_mode = _demo_default() if demo_mode is None else demo_mode
    app.state.sleep = sleep
    _install_probe_routes(app)
    try:
        world = load_world(fixture_dir)
    except Exception as exc:  # noqa: BLE001 - liveness must survive bad fixture data
        # Liveness never depends on fixture data: the process keeps answering
        # /healthz and /metrics, /health reports the failure, and no data route
        # is exposed. The error is surfaced, not swallowed.
        app.state.world = None
        app.state.world_error = str(exc)
        return app
    app.state.world = world
    app.state.world_error = None
    app.state.replay = ReplayController(
        world.duration_ms, time_source=time_source, wall_clock=wall_clock
    )
    app.state.profiles = ProfileStore(world.profiles, events=world.events)
    app.state.demo = DemoController(world, app.state.replay)
    app.state.metrics.seed_from_world(world)
    _install_routes(app, world)
    return app


def _world(request: Request, match_id: str) -> FixtureWorld:
    world: FixtureWorld = request.app.state.world
    if match_id != world.match_id:
        raise HTTPException(status_code=404, detail=f"unknown match {match_id!r}")
    return world


def _demo_flag(request: Request, demo: bool | None) -> bool:
    return request.app.state.demo_mode if demo is None else demo


def _profiles(request: Request) -> list[dict]:
    return request.app.state.profiles.list()


def _install_probe_routes(app: FastAPI) -> None:
    """Liveness, health and metrics: registered before any fixture data loads."""

    @app.get("/healthz")
    def healthz() -> dict:
        """Liveness only: the process serves HTTP, with no fixture dependency."""
        return {"status": "ok"}

    @app.get("/health")
    def health() -> Response:
        world = app.state.world
        if world is None:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unavailable",
                    "mode": "fixture",
                    "version": API_VERSION,
                    "error": app.state.world_error,
                },
            )
        return JSONResponse(
            content={
                "status": "ok",
                "mode": "fixture",
                "version": API_VERSION,
                "match_id": world.match_id,
                "demo_mode": app.state.demo_mode,
                "fixture_dir": str(world.fixture_dir),
            }
        )

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(
            content=app.state.metrics.render(),
            headers={"Content-Type": "text/plain; version=0.0.4; charset=utf-8"},
        )


def _install_routes(app: FastAPI, world: FixtureWorld) -> None:
    match_prefix = f"/matches/{world.match_id}"

    @app.get("/matches")
    def matches() -> list[dict]:
        return [
            {
                "match_id": world.match_id,
                "status": world.match_state["status"],
                "teams": world.teams,
                "duration_ms": world.duration_ms,
            }
        ]

    @app.get(match_prefix + "/events")
    def events(request: Request, since_seq: int = 0) -> dict:
        _world(request, world.match_id)
        return {"match_id": world.match_id, "events": world.events[max(0, since_seq) :]}

    @app.get(match_prefix + "/claims")
    def claims(request: Request) -> dict:
        _world(request, world.match_id)
        return {"match_id": world.match_id, "claims": world.claims}

    @app.get(match_prefix + "/verdicts")
    def verdicts(request: Request) -> dict:
        _world(request, world.match_id)
        return {"match_id": world.match_id, "verdicts": world.verdicts}

    @app.get(match_prefix + "/claims/{claim_id}")
    def claim(request: Request, claim_id: str) -> dict:
        _world(request, world.match_id)
        detail = views.claim_detail(world, claim_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"unknown claim {claim_id!r}")
        return detail

    @app.get(match_prefix + "/overlays")
    def overlays(request: Request, profile_id: str | None = None, demo: bool | None = None) -> dict:
        _world(request, world.match_id)
        try:
            profile = views.profile_or_error(_profiles(request), profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown profile {exc.args[0]!r}") from exc
        try:
            items = views.overlay_view(
                _world(request, world.match_id),
                _profiles(request),
                profile_id,
                _demo_flag(request, demo),
            )
        except views.ProjectionError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {
            "match_id": world.match_id,
            "profile_id": profile["profile_id"],
            "demo_mode": _demo_flag(request, demo),
            "overlays": items,
        }

    @app.get(match_prefix + "/state")
    def state(request: Request) -> dict:
        _world(request, world.match_id)
        return views.state_view(world)

    @app.get(match_prefix + "/recap")
    def recap(
        request: Request,
        profile_id: str | None = None,
        kind: str | None = None,
        demo: bool | None = None,
    ) -> dict:
        _world(request, world.match_id)
        try:
            views.profile_or_error(_profiles(request), profile_id)
            return views.recap_view(
                _world(request, world.match_id),
                _profiles(request),
                profile_id,
                _demo_flag(request, demo),
                kind,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"no recap {exc.args[0]!r} for this match"
            ) from exc
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except views.ProjectionError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get(match_prefix + "/hud")
    def hud(request: Request, profile_id: str | None = None, demo: bool | None = None) -> dict:
        _world(request, world.match_id)
        try:
            views.profile_or_error(_profiles(request), profile_id)
            return views.hud_view(
                _world(request, world.match_id),
                _profiles(request),
                profile_id,
                _demo_flag(request, demo),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown profile {exc.args[0]!r}") from exc
        except views.ProjectionError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/profiles")
    def list_profiles(request: Request) -> dict:
        return {"profiles": _profiles(request)}

    @app.post("/profiles")
    def create_profile(request: Request, payload: dict = Body(...)) -> dict:
        try:
            profile = request.app.state.profiles.find_or_create(payload)
        except ProfileConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return profile

    @app.get("/replay")
    def replay_state(request: Request) -> dict:
        return request.app.state.replay.state()

    @app.post("/replay")
    def replay_control(request: Request, payload: dict = Body(...)) -> dict:
        action = payload.get("action")
        try:
            return request.app.state.replay.control(
                action, speed=payload.get("speed"), match_time_ms=payload.get("match_time_ms")
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/stream/events")
    def stream_events(
        request: Request,
        since_seq: int = 0,
        limit: int | None = Query(default=None, ge=1),
        tick_ms: int = Query(default=50, ge=1, le=5000),
    ) -> StreamingResponse:
        last_id = request.headers.get("last-event-id")
        if last_id and last_id.isdigit():
            since_seq = int(last_id)
        generator = sse_frames.event_stream(
            request.app.state.replay,
            world.events,
            since_seq=since_seq,
            limit=limit,
            tick_seconds=tick_ms / 1000.0,
            sleep=request.app.state.sleep,
        )
        return StreamingResponse(generator, media_type="text/event-stream", headers=_sse_headers())

    @app.get("/stream/overlays")
    def stream_overlays(
        request: Request,
        profile_id: str | None = None,
        since_ms: int = 0,
        limit: int | None = Query(default=None, ge=1),
        tick_ms: int = Query(default=50, ge=1, le=5000),
        demo: bool | None = None,
    ) -> StreamingResponse:
        try:
            items = views.overlay_view(
                world, _profiles(request), profile_id, _demo_flag(request, demo)
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown profile {exc.args[0]!r}") from exc
        except views.ProjectionError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        generator = sse_frames.overlay_stream(
            request.app.state.replay,
            items,
            since_ms=since_ms,
            limit=limit,
            tick_seconds=tick_ms / 1000.0,
            sleep=request.app.state.sleep,
        )
        return StreamingResponse(generator, media_type="text/event-stream", headers=_sse_headers())

    @app.get("/stream/state")
    def stream_state(
        request: Request,
        limit: int | None = Query(default=None, ge=1),
        tick_ms: int = Query(default=50, ge=1, le=5000),
    ) -> StreamingResponse:
        generator = sse_frames.state_stream(
            request.app.state.replay,
            limit=limit,
            tick_seconds=tick_ms / 1000.0,
            sleep=request.app.state.sleep,
        )
        return StreamingResponse(generator, media_type="text/event-stream", headers=_sse_headers())

    @app.get("/demo/claims")
    def demo_claims(request: Request, limit: int = Query(default=8, ge=1, le=50)) -> dict:
        return {"claims": request.app.state.demo.candidates(limit=limit)}

    @app.get("/demo/session")
    def demo_session(request: Request) -> dict:
        return {"session": request.app.state.demo.session()}

    @app.post("/demo/start")
    def demo_start(request: Request, payload: dict | None = Body(default=None)) -> dict:
        payload = payload or {}
        unknown = set(payload) - {"match_id", "minutes", "speed"}
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=f"unknown demo start fields: {', '.join(sorted(unknown))}",
            )
        try:
            return request.app.state.demo.start(
                match_id=payload.get("match_id"),
                minutes=payload.get("minutes"),
                speed=payload.get("speed"),
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"unknown match {exc.args[0]!r}"
            ) from exc
        except DemoSessionConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/demo/stop")
    def demo_stop(request: Request) -> dict:
        try:
            return request.app.state.demo.stop()
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/demo/operators")
    def demo_operators(request: Request) -> dict:
        return {"operators": request.app.state.demo.operators(), "speeds": list(ALLOWED_SPEEDS)}

    @app.post("/demo/inject")
    def demo_inject(request: Request, payload: dict | None = Body(default=None)) -> dict:
        payload = payload or {}
        try:
            injection = request.app.state.demo.inject(
                claim_id=payload.get("claim_id"), operator=payload.get("operator")
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown claim {exc.args[0]!r}") from exc
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        request.app.state.metrics.observe_injection(injection)
        return injection

    @app.get("/demo/injections")
    def demo_injections(request: Request) -> dict:
        return {"injections": request.app.state.demo.injections}


def _sse_headers() -> dict[str, str]:
    return {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}
