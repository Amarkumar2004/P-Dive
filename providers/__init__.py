"""Cloud connectors. Importing this package starts no network activity."""


def connect(saved, *, transport=None):
    """The client for a saved key: Gemini, or any other service."""
    from core import settings
    from core.services import service
    from providers.cloud import Cloud
    about, common = service(saved.service, saved.address), settings.load()
    if about.id == "gemini":
        from providers.gemini import Gemini
        return Gemini(common, saved.key, transport=transport)
    return Cloud(about, saved.key, saved.model, timeout=common.timeout_seconds, transport=transport)
