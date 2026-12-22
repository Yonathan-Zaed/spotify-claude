"""Language of user-facing text: Spanish (default) or English, chosen per user.

Text is written inline as t("español", "English") so both versions stay next to each other.
The current language lives in a context variable, set per request / task / user with use_lang().
"""
import contextlib
import contextvars

LANGS = ("es", "en")
_LANG = contextvars.ContextVar("lang", default="es")


def norm(lang) -> str:
    return lang if lang in LANGS else "es"


def lang() -> str:
    return _LANG.get()


def t(es: str, en: str) -> str:
    return en if _LANG.get() == "en" else es


@contextlib.contextmanager
def use_lang(value):
    token = _LANG.set(norm(value))
    try:
        yield
    finally:
        _LANG.reset(token)


def claude_language() -> str:
    """How to tell Claude which language to write in."""
    return t("Rioplatense Spanish (Argentina, using 'vos')", "English")
