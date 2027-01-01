"""Compare the published post, read from its own page, with the approved draft"""
from __future__ import annotations

import re

from linkedin_ops.post_links import LINK, commands_with_links

MAX_LINES_NAMED = 5
RATIO_TOLERANCE = 0.02


def _audience(draft: dict) -> dict:
    if "visibility" in draft["values"]:
        return {"value": draft["values"]["visibility"], "checked": "set and read back before the press"}
    return {"value": draft.get("audience", {}).get("visibility"), "checked": "not chosen; read before the press, not changed"}


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _is_text_there(wanted: str, shown: str) -> bool:
    """Every part between links, in order (LinkedIn rewrites the links themselves)"""
    shown, start = _squeeze(shown).replace("hashtag#", "#"), 0  # (글 화면은 해시태그 앞에 "hashtag" 를 읽어 줌)
    for part in filter(None, (_squeeze(part) for part in LINK.split(wanted))):
        found = shown.find(part, start)
        if found < 0:
            return False
        start = found + len(part)
    return True


def _text_result(wanted: str, shown: str) -> dict:
    """same or differs; the approved lines the page does not show; commands whose address was rewritten"""
    plain = _squeeze(shown)
    rewritten = [line for line in commands_with_links(wanted) if _squeeze(line) not in plain]
    answer = {"text": "same" if _is_text_there(wanted, shown) else "differs"}
    if answer["text"] == "differs":
        missing = [line.strip() for line in wanted.splitlines() if line.strip() and not _is_text_there(line, shown)]
        # 줄마다는 다 있으면 순서가 다른 것
        answer["lines_not_shown"] = missing[:MAX_LINES_NAMED] or ["every line is there, in another order"]
    if rewritten:
        answer["commands_changed"] = rewritten[:MAX_LINES_NAMED]
    return answer


def _order(files: list, sizes: list) -> str:
    """Shapes of the tiles the page shows against the files; same shapes everywhere say nothing about order"""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return "not_checked"
    ratios = []
    for name in files:
        with Image.open(name) as picture:
            width, height = ImageOps.exif_transpose(picture).size
        ratios.append(width / height)
    if not all(height for _, height in sizes):  # 아직 불러오지 못한 그림: 순서를 말할 수 없음
        return "not_checked"
    shown = [width / height for width, height in sizes]
    is_same = lambda a, b: abs(a - b) <= RATIO_TOLERANCE * b
    if not shown or len(shown) > len(ratios):
        return "not_checked"
    if not all(is_same(a, b) for a, b in zip(shown, ratios)):
        return "differs"
    is_telling = any(not is_same(a, shown[0]) for a in shown)
    return "first_tiles_match" if is_telling else "not_checked"


def compare(draft: dict, seen: dict) -> dict:
    if draft.get("video"):
        return {**_text_result(draft["values"].get("text", ""), seen["text"]),
                "video": "seen" if seen.get("videos") else "not_seen",
                "audience": _audience(draft)}
    files = draft.get("images") or ([draft["image"]] if draft.get("image") else [])
    return {**_text_result(draft["values"].get("text", ""), seen["text"]),
            "pictures": {"wanted": len(files), "shown": seen["pictures"]},
            "order": _order(files, seen["sizes"]) if files else "no_pictures",
            "audience": _audience(draft)}
