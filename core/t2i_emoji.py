"""Draw bundled Noto Color Emoji in pillowmd without changing its shared renderer."""

from copy import copy
from itertools import groupby
import json
from pathlib import Path
import re
from types import FunctionType

import emoji
from PIL import Image


BUILTIN_STYLE_DIR = (Path(__file__).resolve().parents[1] / "t2i_style").resolve()
_ASSETS = BUILTIN_STYLE_DIR / "emoji"
_SUPPORTED_PILLOWMD_VERSION = "0.7.3"
_LINK_TARGET = re.compile(r"(\]\([^\r\n)]*\)|[a-zA-Z][a-zA-Z0-9+.-]*://[^\s<>\])]+)")


def _emoji_spans(text: str):
    offset = 0
    for i, part in enumerate(_LINK_TARGET.split(text)):
        if i % 2 == 0:
            for token in emoji.analyze(part):
                start, end = token.value.start, token.value.end
                if part[end : end + 1] != "\ufe0e":
                    yield offset + start, offset + end
        offset += len(part)


def _replace_emoji(text: str, spans: list[tuple[int, int]], glyphs: dict[str, int]):
    occupied = set(text)
    available = (chr(cp) for cp in range(0xF0000, 0xFFFFE) if chr(cp) not in occupied)
    marker_for_glyph: dict[int, str] = {}
    parts = []
    end_of_previous = 0
    for start, end in spans:
        glyph = glyphs.get(text[start:end].replace("\ufe0f", ""))
        if glyph is None:
            continue

        marker = marker_for_glyph.get(glyph)
        if marker is None:
            marker = next(available, None)
            if marker is None:
                break
            marker_for_glyph[glyph] = marker
        parts.extend((text[end_of_previous:start], marker))
        end_of_previous = end
    parts.append(text[end_of_previous:])
    return "".join(parts), {marker: glyph for glyph, marker in marker_for_glyph.items()}


def _load_icons(index: dict, glyphs: set[int]) -> dict[int, Image.Image]:
    cell = index["cell"]
    columns = index["columns"]
    page_size = index["page_size"]
    if not all(type(value) is int and value > 0 for value in (cell, columns, page_size)):
        raise ValueError("Invalid Emoji atlas dimensions")
    if any(type(glyph) is not int or glyph < 0 for glyph in glyphs):
        raise ValueError("Invalid Emoji glyph index")
    icons = {}
    for page, indices in groupby(sorted(glyphs), key=lambda glyph: glyph // page_size):
        with Image.open(_ASSETS / f"atlas-{page:02}.webp") as atlas:
            for glyph in indices:
                row, col = divmod(glyph % page_size, columns)
                x, y = col * cell, row * cell
                if x + cell > atlas.width or y + cell > atlas.height:
                    raise ValueError("Emoji index points outside the atlas")
                icons[glyph] = atlas.crop((x, y, x + cell, y + cell)).convert("RGBA")
    return icons


class _EmojiFont:
    def __init__(self, font, markers: dict[str, int]):
        self._font = font
        self._markers = markers

    def __getattr__(self, name):
        return getattr(self._font, name)

    def GetSize(self, text: str):
        # pillowmd measures and draws the placeholders as single glyphs.
        if text in self._markers:
            return self.size, self.size
        return self._font.GetSize(text)


async def render_emoji_markdown(style, text: str, *, auto_page: bool):
    import pillowmd

    options = {"useImageUrl": True, "autoPage": auto_page}
    if getattr(pillowmd, "__version__", None) != _SUPPORTED_PILLOWMD_VERSION:
        return await style.AioRender(text=text, **options)

    from pillowmd import CustomMarkdownRenderer as renderer

    source = getattr(renderer, "MdToImage", None)
    native_entry = getattr(style.AioRender, "__func__", None)
    if (
        type(style) is not getattr(renderer, "MdStyle", None)
        or not isinstance(native_entry, FunctionType)
        or native_entry.__module__ != renderer.__name__
        or not isinstance(source, FunctionType)
        or "ImageDrawPro" not in source.__code__.co_names
    ):
        return await style.AioRender(text=text, **options)

    spans = list(_emoji_spans(text))
    if not spans:
        return await style.AioRender(text=text, **options)

    try:
        index = json.loads((_ASSETS / "index.json").read_text(encoding="utf-8"))
        glyphs = index["glyphs"]
        if not isinstance(glyphs, dict):
            raise ValueError("Invalid Emoji atlas index")
        prepared, markers = _replace_emoji(text, spans, glyphs)
        if markers:
            icons = _load_icons(index, set(markers.values()))
    except (OSError, KeyError, TypeError, ValueError):
        return await style.AioRender(text=text, **options)
    if not markers:
        return await style.AioRender(text=text, **options)

    sized_icons = {}
    fonts = {}

    class EmojiDraw(renderer.ImageDrawPro):
        def text(self, xy, text, fill=None, font=None, *args, **kwargs):
            glyph = markers.get(text)
            if glyph is None or font is None:
                original_font = font._font if isinstance(font, _EmojiFont) else font
                return super().text(xy, text, fill, original_font, *args, **kwargs)

            size = int(font.size)
            key = (glyph, size)
            if key not in sized_icons:
                sized_icons[key] = icons[glyph].resize((size, size), Image.Resampling.LANCZOS)
            x, y = round(xy[0]), round(xy[1])
            self._image.alpha_composite(sized_icons[key], (x, y + max(1, size // 10)))
            if self.under_line_mode and kwargs.get("use_under_line_mode", True):
                self.line((x, y + size + 2, x + size, y + size + 2), fill, size // 10 + 1)
            if self.delete_line_mode and kwargs.get("use_delete_line_mode", True):
                self.line((x, y + size // 2, x + size, y + size // 2), fill, size // 10 + 1)

    def get_mix_font(*args, **kwargs):
        font = style.GetMixFont(*args, **kwargs)
        if font not in fonts:
            fonts[font] = _EmojiFont(font, markers)
        return fonts[font]

    # Override the font and drawing class only for this message.
    local_style = copy(style)
    local_style.GetMixFont = get_mix_font
    render = FunctionType(
        source.__code__,
        {**source.__globals__, "ImageDrawPro": EmojiDraw},
        source.__name__,
        source.__defaults__,
        source.__closure__,
    )
    render.__kwdefaults__ = source.__kwdefaults__
    return await render(text=prepared, style=local_style, **options)
