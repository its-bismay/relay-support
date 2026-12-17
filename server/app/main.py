"""FastAPI entry point for the local support agent."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.agent import router
from app.core.config import settings
from app.services.runtime import agent_runtime


def create_app(runtime_factory=agent_runtime) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with runtime_factory() as runner:
            app.state.agent_runner = runner
            yield

    app = FastAPI(title="Support Agent API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)

    @app.get("/health", tags=["Health"])
    def health() -> dict[str, str]:
        """Process liveness; does not call providers or check the database."""
        return {"status": "ok"}

    return app


app = create_app()
