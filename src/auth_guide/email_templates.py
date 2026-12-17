"""Provider-owned email template assets and rendering."""

import asyncio
from pathlib import Path

import aiofiles

DEFAULT_EMAIL_ASSETS = Path(__file__).parent / "email_assets"


class EmailTemplateError(Exception):
    """A secret-safe email template failure."""


class TemplateAssets:
    """Lazily cache local template assets with per-file overrides."""

    def __init__(self, defaults: Path = DEFAULT_EMAIL_ASSETS, overrides: Path | None = None) -> None:
        self._defaults = defaults
        self._overrides = overrides
        self._cache: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def get(self, name: str) -> str:
        return (await self.get_many((name,)))[name]

    async def get_many(self, names: tuple[str, ...]) -> dict[str, str]:
        """Obtain a consistent asset set while excluding invalidation."""
        async with self._lock:
            for name in names:
                if name in self._cache:
                    continue
                value = None
                if self._overrides is not None:
                    try:
                        async with aiofiles.open(self._overrides / name, encoding="utf-8") as source:
                            value = await source.read()
                    except FileNotFoundError:
                        pass
                if value is None:
                    async with aiofiles.open(self._defaults / name, encoding="utf-8") as source:
                        value = await source.read()
                self._cache[name] = value
            return {name: self._cache[name] for name in names}

    async def invalidate(self) -> None:
        async with self._lock:
            self._cache.clear()


class EmailCSSInliner:
    """Own a dedicated worker for synchronous CSS processing."""

    def __init__(self) -> None:
        import queue

        self._queue = queue.Queue()
        self._thread = None
        self._closed = False
        self._shutdown = None

    async def __aenter__(self):
        import threading

        if self._closed or self._thread is not None:
            raise RuntimeError("Email CSS worker is closed")
        self._thread = threading.Thread(target=self._run, name="auth-guide-email-css", daemon=True)
        self._thread.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def inline(self, html: str, css: str) -> str:
        if self._thread is None or self._closed or not self._thread.is_alive():
            raise RuntimeError("Email CSS worker is unavailable")
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._queue.put((html, css, loop, future))
        return await asyncio.shield(future)

    async def aclose(self) -> None:
        if self._shutdown is None:
            self._closed = True
            loop = asyncio.get_running_loop()
            self._shutdown = loop.create_future()
            if self._thread is not None and self._thread.is_alive():
                self._queue.put((None, None, loop, self._shutdown))
            else:
                self._shutdown.set_result(None)
        await asyncio.shield(self._shutdown)

    def _run(self) -> None:
        import css_inline

        while True:
            html, css, loop, future = self._queue.get()
            if html is None:
                loop.call_soon_threadsafe(self._settle, future, None, None)
                return
            try:
                result = css_inline.CSSInliner(extra_css=css, keep_at_rules=True, load_remote_stylesheets=False).inline(
                    html
                )
            except Exception as error:
                loop.call_soon_threadsafe(self._settle, future, None, error)
            else:
                loop.call_soon_threadsafe(self._settle, future, result, None)

    @staticmethod
    def _settle(future, result, error) -> None:
        if not future.done():
            if error is None:
                future.set_result(result)
            else:
                future.set_exception(error)


class EmailRenderer:
    """Render provider email using cached local templates and a CSS worker."""

    def __init__(self, defaults: Path = DEFAULT_EMAIL_ASSETS, overrides: Path | None = None) -> None:
        self.assets = TemplateAssets(defaults, overrides)
        self._css = EmailCSSInliner()

    async def __aenter__(self):
        await self._css.__aenter__()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._css.aclose()

    async def render(self, kind: str, sender: str, recipient: str, *, name: str = "", url: str = ""):
        try:
            return await self._render(kind, sender, recipient, name=name, url=url)
        except Exception:
            raise EmailTemplateError("Email rendering failed") from None

    async def _render(self, kind: str, sender: str, recipient: str, *, name: str = "", url: str = ""):
        from email.message import EmailMessage

        import chevron

        if kind not in {"verification", "recovery", "password-changed"}:
            raise ValueError("Unknown email template")
        context = {"name": name, "email": recipient, "url": url}
        html_name = f"{kind}.html.mustache"
        text_name = f"{kind}.txt.mustache"
        assets = await self.assets.get_many(("layout.mustache", html_name, text_name, "email.css"))
        layout = assets["layout.mustache"]
        html_source = assets[html_name]
        text_source = assets[text_name]
        css = assets["email.css"]
        html = await chevron.async_render(html_source, context, partials_dict={"layout": layout}, lambdas={})
        plain = await chevron.async_render(text_source, context, lambdas={})
        html = await self._css.inline(html, css)
        message = EmailMessage()
        message["From"] = sender
        message["To"] = recipient
        message["Subject"] = {
            "verification": "Verify your email address",
            "recovery": "Recover your password",
            "password-changed": "Your password was changed",
        }[kind]
        message.set_content(plain)
        message.add_alternative(html, subtype="html")
        return message
