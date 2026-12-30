import hashlib
import logging
from dataclasses import dataclass, field

from assistant.config import Settings
from assistant.fetching import Fetcher, FetchError
from assistant.models import Embedder
from assistant.parsing import parse, split
from assistant.schemas import Source
from assistant.store import Store

log = logging.getLogger(__name__)


@dataclass
class IngestReport:
    updated: dict[str, int] = field(default_factory=dict)
    unchanged: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


def ingest(
    sources: list[Source], store: Store, embedder: Embedder, fetcher: Fetcher, settings: Settings
) -> IngestReport:
    """Refresh the index. A source that fails keeps its previous version."""
    report = IngestReport()
    store.remove_other_models(settings.embedding_model)
    for source in sources:
        try:
            data, content_type = fetcher.fetch(str(source.url))
            chunks = split(parse(data, content_type, source.title), settings.chunk_size, settings.chunk_overlap)
        except (FetchError, ValueError) as exc:
            log.warning("Skipped %s: %s", source.id, exc)
            report.failed[source.id] = str(exc)
            continue

        fingerprint = _fingerprint(source, [c.model_dump_json() for c in chunks], settings.embedding_model)
        if store.fingerprint(source.id) == fingerprint:
            store.touch(source.id)
            report.unchanged.append(source.id)
            continue

        embeddings = embedder.embed_passages([f"{c.heading}\n{c.content}" for c in chunks])
        store.replace_document(source, fingerprint, settings.embedding_model, chunks, embeddings)
        report.updated[source.id] = len(chunks)
        log.info("Indexed %s (%d chunks)", source.id, len(chunks))

    store.remove_missing([s.id for s in sources])
    return report


def _fingerprint(source: Source, chunks: list[str], model: str) -> str:
    return hashlib.sha256("\n".join([source.model_dump_json(), model, *chunks]).encode()).hexdigest()
