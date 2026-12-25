"""Central registry for artifact publishers."""

from __future__ import annotations

from typing import Callable

from howlwriter.publishing.base import ArtifactPublisher


GOOGLE_DOCS_NAMES = ("google_docs", "google-docs", "gdocs", "google")


class UnsupportedDestinationError(ValueError):
    """Raised when an artifact publisher for a destination type is not registered."""


class PublisherRegistry:
    """Registry maintaining active and lazy-loaded publishers."""

    def __init__(self) -> None:
        self._publishers: dict[str, ArtifactPublisher] = {}
        self._factories: dict[str, Callable[[], ArtifactPublisher]] = {}

    def register(
        self,
        destination_type: str,
        publisher: ArtifactPublisher | Callable[[], ArtifactPublisher],
    ) -> None:
        key = destination_type.strip().lower()
        if callable(publisher) and not hasattr(publisher, "publish"):
            self._factories[key] = publisher
            self._publishers.pop(key, None)
        else:
            self._publishers[key] = publisher  # type: ignore[assignment]
            self._factories.pop(key, None)

    def get(self, destination_type: str) -> ArtifactPublisher:
        key = destination_type.strip().lower()
        if key in self._publishers:
            return self._publishers[key]

        if key in self._factories:
            publisher = self._factories[key]()
            self._publishers[key] = publisher
            return publisher

        # Built-in lazy resolution for plain_text / local export
        if key in ("plain_text", "plain-text", "txt", "local", "text", "file"):
            from howlwriter.publishing.plain_text import PlainTextPublisher

            pub = PlainTextPublisher()
            self._publishers[key] = pub
            return pub

        # Built-in lazy resolution for google_docs
        if key in GOOGLE_DOCS_NAMES:
            from howlwriter.publishing.google.publisher import GoogleDocsPublisher

            pub = GoogleDocsPublisher()
            self._publishers[key] = pub
            return pub

        builtin = ["google_docs", "plain_text", "local"]
        supported = sorted(set(list(self._publishers.keys()) + list(self._factories.keys()) + builtin))
        raise UnsupportedDestinationError(
            f"Unsupported publishing destination '{destination_type}'. "
            f"Supported destinations: {', '.join(supported)}"
        )

    def list_supported(self) -> list[str]:
        builtins = {"google_docs", "plain_text", "local"}
        keys = set(self._publishers.keys()) | set(self._factories.keys()) | builtins
        return sorted(keys)


_GLOBAL_REGISTRY = PublisherRegistry()


def get_publisher(destination_type: str) -> ArtifactPublisher:
    """Convenience getter from global registry."""
    return _GLOBAL_REGISTRY.get(destination_type)


def list_supported_destinations() -> list[str]:
    """Convenience destination lister from global registry."""
    return _GLOBAL_REGISTRY.list_supported()


def register_publisher(
    destination_type: str,
    publisher: ArtifactPublisher | Callable[[], ArtifactPublisher],
) -> None:
    """Convenience registration on global registry."""
    _GLOBAL_REGISTRY.register(destination_type, publisher)
