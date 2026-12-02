from collections.abc import Callable

LIMIT = 1900


def clip(text: str, limit: int = LIMIT) -> str:
    """`text` cut at a line end under `limit` characters, so every tool answer stays short."""
    if len(text) <= limit:
        return text
    return text[: limit - 40].rsplit("\n", 1)[0] + "\n... (cut: ask for less)"


def fit(lines: list[str], more: Callable[[int], str], limit: int = LIMIT - 200) -> str:
    """The lines that fit under `limit` characters, then `more(n)` for the n lines left out."""
    out: list[str] = []
    for index, line in enumerate(lines):
        if len("\n".join([*out, line])) > limit:
            out.append(more(len(lines) - index))
            break
        out.append(line[:400])
    return "\n".join(out)
