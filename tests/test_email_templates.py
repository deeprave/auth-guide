"""Behaviour of provider email templates and local asset configuration."""

import pytest

from auth_guide.cli.config import resolve_configuration


def test_template_override_directory_is_optional_and_config_relative(tmp_path):
    config = tmp_path / "provider.toml"
    assert resolve_configuration(config).email_template_dir is None
    config.write_text('email_template_dir = "mail-assets"\n')
    assert resolve_configuration(config).email_template_dir == tmp_path / "mail-assets"
    config.write_text("email_template_dir = 7\n")
    with pytest.raises(ValueError):
        resolve_configuration(config)


@pytest.mark.anyio
async def test_assets_load_lazily_cache_and_reload_individual_overrides(tmp_path):
    from auth_guide.email_templates import TemplateAssets

    defaults = tmp_path / "defaults"
    overrides = tmp_path / "overrides"
    defaults.mkdir()
    overrides.mkdir()
    (defaults / "layout.html").write_text("default layout")
    (defaults / "message.txt").write_text("default body")
    (overrides / "layout.html").write_text("custom layout")
    assets = TemplateAssets(defaults, overrides)
    assert await assets.get("layout.html") == "custom layout"
    assert await assets.get("message.txt") == "default body"
    (overrides / "layout.html").write_text("revised layout")
    assert await assets.get("layout.html") == "custom layout"
    await assets.invalidate()
    assert await assets.get("layout.html") == "revised layout"


@pytest.mark.anyio
async def test_css_worker_inlines_styles_and_stops():
    from auth_guide.email_templates import EmailCSSInliner

    async with EmailCSSInliner() as worker:
        result = await worker.inline('<p class="content">Hello</p>', ".content { color: red; }")
        assert 'style="color: red;' in result or 'style="color:red;' in result
    with pytest.raises(RuntimeError):
        await worker.inline("<p>Later</p>", "")


@pytest.mark.anyio
async def test_renderer_builds_multipart_with_escaped_html_and_plain_url(tmp_path):
    from auth_guide.email_templates import EmailRenderer

    (tmp_path / "layout.mustache").write_text("<html><body>{{$body}}default{{/body}}</body></html>")
    (tmp_path / "verification.html.mustache").write_text(
        '{{<layout}}{{$body}}<p class="name">{{name}}</p><a href="{{url}}">Verify</a>{{/body}}{{/layout}}'
    )
    (tmp_path / "verification.txt.mustache").write_text("Hello {{{name}}} {{{url}}}")
    (tmp_path / "email.css").write_text(".name { color: red; }")
    async with EmailRenderer(tmp_path) as renderer:
        message = await renderer.render(
            "verification", "sender@example.com", "person@example.com", name="<Ada>", url="https://example.com/?a=1&b=2"
        )
    assert message.get_content_type() == "multipart/alternative"
    text = message.get_body(preferencelist=("plain",)).get_content()
    html = message.get_body(preferencelist=("html",)).get_content()
    assert "<Ada>" in text and "a=1&b=2" in text
    assert "&lt;Ada&gt;" in html and "a=1&amp;b=2" in html
    assert "color: red" in html or "color:red" in html


@pytest.mark.anyio
async def test_css_worker_retains_responsive_and_colour_scheme_media_rules():
    from auth_guide.email_templates import EmailCSSInliner

    css = "@media (prefers-color-scheme: dark) { .card { color: white; } }"
    async with EmailCSSInliner() as worker:
        result = await worker.inline('<p class="card">Hello</p>', css)
    assert "prefers-color-scheme" in result


@pytest.mark.anyio
async def test_css_worker_does_not_fetch_linked_stylesheets():
    from auth_guide.email_templates import EmailCSSInliner

    html = '<link rel="stylesheet" href="http://127.0.0.1:1/no.css"><p class="card">Text</p>'
    async with EmailCSSInliner() as worker:
        result = await worker.inline(html, ".card { color: blue; }")
    assert "color: blue" in result or "color:blue" in result


@pytest.mark.anyio
async def test_concurrent_asset_reads_share_cached_value(tmp_path):
    import asyncio

    from auth_guide.email_templates import TemplateAssets

    (tmp_path / "sample").write_text("one")
    assets = TemplateAssets(tmp_path)
    assert await asyncio.gather(*(assets.get("sample") for _ in range(10))) == ["one"] * 10
    (tmp_path / "sample").write_text("two")
    assert await assets.get("sample") == "one"
    await assets.invalidate()
    assert await assets.get("sample") == "two"


@pytest.mark.anyio
async def test_unreadable_override_does_not_silently_fall_back(tmp_path):
    from auth_guide.email_templates import TemplateAssets

    defaults = tmp_path / "defaults"
    overrides = tmp_path / "overrides"
    defaults.mkdir()
    overrides.mkdir()
    (defaults / "layout.mustache").write_text("fallback")
    (overrides / "layout.mustache").mkdir()
    assets = TemplateAssets(defaults, overrides)
    with pytest.raises(OSError):
        await assets.get("layout.mustache")


@pytest.mark.anyio
async def test_rendering_failure_does_not_expose_context(tmp_path):
    from auth_guide.email_templates import EmailRenderer, EmailTemplateError

    async with EmailRenderer(tmp_path) as renderer:
        with pytest.raises(EmailTemplateError) as caught:
            await renderer.render("verification", "sender@example.com", "person@example.com", url="secret-value")
    assert "secret-value" not in str(caught.value)
