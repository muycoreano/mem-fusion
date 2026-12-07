"""Local embeddings via Ollama. Returns None on any failure; callers degrade to keyword search."""
import json
import logging
import urllib.error
import urllib.request

from . import config

log = logging.getLogger("mfl.embed")


def embed(texts: list[str], *, query: bool, timeout: float) -> list[list[float]] | None:
    if not texts:
        return []
    prefix = config.QUERY_PREFIX if query else config.DOC_PREFIX
    body = json.dumps({
        "model": config.EMBED_MODEL,
        "input": [prefix + t[: config.MAX_EMBED_CHARS] for t in texts],
        "keep_alive": config.KEEP_ALIVE,
    }).encode()
    req = urllib.request.Request(f"{config.OLLAMA_URL}/api/embed", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            vecs = json.load(r).get("embeddings") or []
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        log.warning("embed failed (%s texts, query=%s): %s", len(texts), query, e)
        return None
    if len(vecs) != len(texts) or any(len(v) != config.VECTOR_DIM for v in vecs):
        log.warning("embed returned unexpected shape")
        return None
    return vecs


def warm() -> bool:
    """Load the model into memory so the first prompt of a session is fast."""
    return embed(["warm"], query=True, timeout=10.0) is not None
