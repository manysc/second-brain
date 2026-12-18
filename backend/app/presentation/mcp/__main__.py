"""Entry point and composition root: `python -m app.presentation.mcp`. stdout carries only MCP JSON-RPC;
everything else goes to stderr."""
import logging
import sys
import threading
from dataclasses import replace

from dotenv import load_dotenv

from app.presentation.mcp import context
from app.presentation.mcp.config import (
    BACKEND_DIR,
    ConfigError,
    load_config,
    load_http_config,
)
from app.presentation.mcp.errors import RedactingFilter


def _configure_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


def _warm_embeddings_in_background() -> None:
    """Loads the embedding model off the request path so the first search is not a 10s stall."""

    def warm() -> None:
        try:
            context.use_cases().embedder.embed_text("warm-up")
        except Exception as exc:  # warm-up is best effort
            logging.getLogger("brain_mcp").warning("embedding warm-up failed: %s", type(exc).__name__)

    threading.Thread(target=warm, name="embedding-warmup", daemon=True).start()


def main() -> int:
    http = "--http" in sys.argv[1:]
    _configure_logging()
    # absolute path: works from any working directory; never overrides variables already in the environment
    load_dotenv(BACKEND_DIR / ".env")
    try:
        config = load_config()
        http_config = load_http_config() if http else None
    except ConfigError as exc:
        print(f"brain-assistant MCP: {exc}", file=sys.stderr)
        return 2
    if http:
        # one shared token identifies nobody, so network callers only read
        config = replace(config, allow_writes=False)

    from app.container import get_container
    from app.presentation.mcp.server import create_server

    context.configure(get_container())

    logging.getLogger("brain_mcp").info("starting env=%s writes=%s", config.env, config.allow_writes)
    _warm_embeddings_in_background()
    server = create_server(config, http_config)
    if http_config:
        server.run("streamable-http", host=http_config.host, port=http_config.port)
    else:
        server.run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
