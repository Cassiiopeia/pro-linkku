"""banner directions: one spec > three different banners to choose from, each also shown with the round photo on it"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from linkedin_ops import banner, banner_taste, banner_tiles

WHAT = {"A": "words on one calm colour, large, centre right", "B": "calm light ground, the photo carries the person",
        "C": "one or two rows of their own app screen under the words"}
LETTERS = "ABC"
SUGGESTED_BECAUSE = {"C": "because it shows what they made (their own screenshot)", "A": "because there is no screenshot and the words read largest",
                     "B": "because it is the one the words fit in"}
PHONE_SCALE_WIDTH = 375
DESKTOP_SHOWN_WIDTH = 1184
SHEET_WIDTH, SHEET_HEIGHT = 1224, 690
# 배너 좌표의 원 (중심 x, 중심 y, 지름)과 그 화면에서 보여 줄 높이: banner_rules.json의 사진 구역과 같은 자리
PHOTOS = {"desktop": ((208, 364, 320), 540), "narrow": ((439, 342, 676), 696), "phone": ((388, 346, 300), 520)}
# 본인 사진이 아닌 자리 표시 그림
SILHOUETTE = ('<svg viewBox="0 0 100 100" width="100%" height="100%"><rect width="100" height="100" fill="#c9d1dc"/>'
              '<circle cx="50" cy="40" r="19" fill="#8793a6"/><path d="M14 100C18 70 36 64 50 64S82 70 86 100Z" fill="#8793a6"/></svg>')


def _sheet(picture: Path, rules: dict) -> str:
    """The banner as a profile shows it: desktop window, narrow browser window, phone app"""
    crop = rules["phone_crop"]
    image = banner.image_data_uri(str(picture))

    def framed(view: str, label: str, left: int, width: int, shown: int) -> str:
        (x, y, size), height = PHOTOS[view]
        scale = shown / width
        photo = (f'<div style="position:absolute;left:{x - size // 2}px;top:{y - size // 2}px;width:{size}px;'
                 f'height:{size}px;border-radius:50%;border:8px solid #fff;box-sizing:border-box;overflow:hidden">{SILHOUETTE}</div>')
        return (f'<div style="display:inline-block;vertical-align:top;margin:0 16px 12px 0;font:13px sans-serif;color:#555">{label}'
                f'<div style="width:{shown}px;height:{int(height * scale)}px;overflow:hidden;background:#fff">'
                f'<div style="position:relative;width:{rules["width"]}px;height:{height}px;transform-origin:0 0;transform:scale({scale}) translateX({-left}px)">'
                f'<img src="{image}" width="{rules["width"]}" height="{rules["height"]}" style="display:block">{photo}</div></div></div>')

    return ('<!doctype html><meta charset="utf-8"><body style="margin:0;padding:20px;background:#f4f2ee">'
            + '<div>' + framed("desktop", "desktop", 0, rules["width"], DESKTOP_SHOWN_WIDTH) + '</div>'
            + framed("narrow", "narrow browser window", 0, rules["width"], PHONE_SCALE_WIDTH)
            + framed("phone", "phone app", crop["x"], crop["width"], PHONE_SCALE_WIDTH))


def _reason(result: dict, smallest: int | None) -> str:
    """Why one direction is not drawn, in words a person can act on"""
    failed = [check for check in result.get("checks", []) if not check["passed"]]
    if not failed:
        return result["summary"]
    if any(not check["name"].startswith("line_") for check in failed):
        return f"the words do not fit even at the smallest size ({smallest} px): use shorter words or fewer of them"
    return failed[0]["detail"]


def build(spec: dict, folder: str) -> dict:
    """Three looks to choose from; once the person's taste is known, it starts from that"""
    looks, is_from_taste = banner_taste.first_looks(spec, banner.load_rules())
    result = draw_looks(spec, looks, folder, None if is_from_taste else [look["layout"] for look in looks])
    if is_from_taste and result["ok"]:
        result.update(is_from_taste=True, summary=result["summary"] + "; started from what they liked before (`banner taste` shows it)")
    return result


def draw_looks(spec: dict, looks: list[dict], folder: str, names: list[str] | None = None) -> dict:
    """Nothing is saved to LinkedIn: the person picks one of the answered files first.
    A file already in the folder is written over only by a picture drawn now, after a dated copy of it is kept"""
    rules = banner.load_rules()
    out = Path(folder).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    options, left_out, shown = [], [], []
    for name, look in zip(names or LETTERS, looks):
        layout, direction = look["layout"], rules["directions"][look["layout"]]
        if direction["template"] == "proof" and not spec.get("proof_image"):
            left_out.append(f"{name}: needs proof_image (the user's own screenshot)")
            continue
        made = {**spec, "template": direction["template"], "ground_color": look["ground_color"]}
        if not direction.get("has_line"):
            made.pop("line", None)
        png = out / f"banner-{name}.png"
        work = Path(tempfile.mkdtemp(prefix="pro-linkku-banner-"))
        try:
            result = banner.build(made, str(work / "banner.png"), {**rules, **direction.get("rules", {})})
            if not result["ok"]:
                left_out.append(f"{name}: {_reason(result, direction.get('rules', {}).get('fit_min_font_size'))}")
                continue
            banner_tiles.put_over(work / "banner.png", png)
            page, preview = work / "sheet.html", out / f"banner-{name}-preview.png"
            page.write_text(_sheet(png, rules), encoding="utf-8")
            is_previewed = banner_tiles.draw(page, preview, SHEET_WIDTH, SHEET_HEIGHT, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        options.append({"name": name, "what": WHAT[layout], "layout": layout, "color": look["color"],
                        "png": str(png), "preview": str(preview) if is_previewed else None})
        shown.append({"name": name, "layout": layout, "color": look["color"]})
    if shown:
        banner_taste.remember_shown(spec, shown)
    by_layout = {option["layout"]: option["name"] for option in reversed(options)}
    layout = next((layout for layout in ("C", "A", "B") if layout in by_layout), None)
    suggested = by_layout.get(layout) if len(options) > 1 or names else None
    why = f"suggested: {suggested}, {SUGGESTED_BECAUSE[layout]}" if suggested else ""
    # 빠진 선택지는 조용히 넘기지 않음: 요약에 까닭까지
    not_drawn = "".join(f"; not drawn, tell the person: {reason}" for reason in left_out)
    return {"ok": bool(options), "code": "ok" if options else "no_direction_fits", "options": options, "left_out": left_out,
            "suggested": suggested, "why_suggested": why,
            "summary": f"{len(options)} banner directions drawn; nothing is saved to LinkedIn" + (f"; {why}" if why else "") + not_drawn,
            "next": "show each preview and let the person pick one; they want it different: `banner change`; after the pick: "
                    "`banner pick --name <name>`, then, after a yes, profile set with that banner-<name>.png"
                    if options else "shorten the text, then run it again"}
