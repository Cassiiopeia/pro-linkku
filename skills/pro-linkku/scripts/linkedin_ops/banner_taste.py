"""banner change, pick, taste: what the person said about the banners > kept parts stay, the rest is drawn new; the taste is kept on this computer
The agent turns their words into `keep`, `feel` and `set`; this file only decides which looks follow from them."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from linkedin_ops import banner, store

PARTS = ("text", "line", "picture", "color", "layout")
SETTABLE = {"text": "text", "lines": "text", "line": "line", "ground": "picture", "proof_image": "picture", "proof_focus": "picture", "color": "color"}
PICTURE_KEYS = ("ground", "proof_image")
CHANGE_KEYS = {"said", "from", "keep", "feel", "set"}
LOOK_COUNT = 3
MAX_SAID = 20
MAX_SAID_LENGTH = 300
# 피할 색은 최근 것만: 고를 색이 늘 세 가지 이상 남게
MAX_AVOIDED = 5
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
EXAMPLE = '{"said":"their words","from":"A","keep":["text","layout"],"feel":["calm"],"set":{"text":"..."}}'


def _path() -> Path:
    return store.work_folder() / "banner-taste.json"


def read() -> dict:
    data = store.read_json(_path(), {})
    return data if isinstance(data, dict) else {}


def _look(layout: str, color: str, rules: dict) -> dict:
    """One look: a layout (A, B or C) on one ground; color is a name from the table or a #rrggbb the person asked for"""
    return {"layout": layout, "color": color, "ground_color": rules["colors"].get(color, {}).get("ground_color", color)}


def _layouts(spec: dict, keep: set, rules: dict) -> list[str]:
    """Layouts that can show every kept part"""
    names = list(rules["directions"])
    if not spec.get("proof_image"):
        names = [name for name in names if rules["directions"][name]["template"] != "proof"]
    elif "picture" in keep:
        names = [name for name in names if rules["directions"][name]["template"] == "proof"]
    if "line" in keep and spec.get("line"):
        names = [name for name in names if rules["directions"][name].get("has_line")]
    return names


def _next_color(used: list[str], avoided: list[str], feel: list[str], rules: dict) -> str:
    """Not one they disliked, then the feel they asked for, then another family than the ones already chosen"""
    colors = rules["colors"]
    families = [colors[name]["feel"][0] for name in used if name in colors]
    free = [name for name in colors if name not in used]
    return min(free, key=lambda name: (name in avoided, -len(set(feel) & set(colors[name]["feel"])), families.count(colors[name]["feel"][0])))


def first_looks(spec: dict, rules: dict) -> tuple[list[dict], bool]:
    """Looks of `banner directions`: the standard three, or, once a taste is known, the liked look first and no disliked colour"""
    saved = read()
    liked, avoided, feel = saved.get("liked", {}), saved.get("avoided_colors", []), saved.get("feel", [])
    if not (liked or avoided or feel):
        return [_look(name, direction["color"], rules) for name, direction in rules["directions"].items()], False
    layouts = sorted(rules["directions"], key=lambda name: name != liked.get("layout"))
    chosen = [liked["color"]] if liked.get("color") else []
    while len(chosen) < len(layouts):
        chosen.append(_next_color(chosen, avoided, feel, rules))
    return [_look(layout, color, rules) for layout, color in zip(layouts, chosen)], True


def remember_shown(spec: dict, shown: list[dict]) -> None:
    """The last banners the person saw, so that `change` and `pick` know what A, B and C were"""
    kept = {key: str(Path(value).expanduser().resolve()) if key in PICTURE_KEYS and value else value for key, value in spec.items()}
    store.write_json(_path(), {**read(), "last": {"spec": kept, "shown": shown}})


def _bad(summary: str, following: str) -> dict:
    return {"ok": False, "code": "bad_banner_change", "summary": summary, "next": following}


def _problem(change: dict, last: dict, rules: dict) -> str:
    unknown = sorted(set(change) - CHANGE_KEYS)
    if unknown:
        return f"unknown key {', '.join(unknown)}; it takes {', '.join(sorted(CHANGE_KEYS))}"
    if not str(change.get("said") or "").strip():
        return "said is empty: the person's own words"
    keep, values, feel = change.get("keep", []), change.get("set", {}), change.get("feel", [])
    if not isinstance(keep, list) or not isinstance(feel, list) or not isinstance(values, dict):
        return "keep and feel are lists, set is an object"
    feels = sorted({word for color in rules["colors"].values() for word in color["feel"]})
    if set(keep) - set(PARTS):
        return f"keep takes {', '.join(PARTS)}"
    if set(feel) - set(feels):
        return f"feel takes {', '.join(feels)}"
    if set(values) - set(SETTABLE):
        return f"set takes {', '.join(SETTABLE)}"
    both = sorted({SETTABLE[key] for key in values} & set(keep))
    if both:
        return f"{', '.join(both)} is in keep and in set: ask the person which"
    if "color" in values and not HEX_COLOR.fullmatch(str(values["color"])):
        return "set color is #rrggbb"
    if feel and ("color" in keep or "color" in values):
        return "feel chooses a new colour, but the colour is already decided"
    names = [shown["name"] for shown in last["shown"]]
    if change.get("from") and change["from"] not in names:
        return f"from must be one of {', '.join(names)}, the banners shown last"
    if {"color", "layout"} & set(keep) and not change.get("from") and len(names) > 1:
        return f"which one did they like? give from: one of {', '.join(names)}"
    return ""


def _changed_spec(spec: dict, keep: set, values: dict) -> dict:
    made = {**spec, **{key: value for key, value in values.items() if key != "color"}}
    if "text" in values and "lines" not in values:
        made.pop("lines", None)
    if "proof_image" in values and "proof_focus" not in values:
        made.pop("proof_focus", None)
    # 바탕 그림이 있으면 색이 보이지 않음: 그림을 좋아한다고 했을 때만 남김
    if made.get("ground") and "ground" not in values and "picture" not in keep:
        made.pop("ground")
    return {key: value for key, value in made.items() if value not in (None, "")}


def _new_looks(spec: dict, before: dict | None, change: dict, avoided: list[str], rules: dict) -> list[dict]:
    keep, asked = set(change.get("keep", [])), change.get("set", {}).get("color")
    layouts = [before["layout"]] if "layout" in keep else _layouts(spec, keep, rules)
    if before and "layout" not in keep:
        layouts.sort(key=lambda name: name == before["layout"])
    color = before["color"] if "color" in keep else asked
    if color or spec.get("ground"):
        return [_look(layout, color or _before_color(before, rules), rules) for layout in layouts]
    chosen: list[str] = []
    while len(chosen) < LOOK_COUNT:
        chosen.append(_next_color(chosen, avoided, change.get("feel", []), rules))
    return [_look(layouts[number % len(layouts)], name, rules) for number, name in enumerate(chosen)] if layouts else []


def _before_color(before: dict | None, rules: dict) -> str:
    return before["color"] if before else next(iter(rules["colors"]))


def change(request: dict, folder: str) -> dict:
    """Kept parts stay as they were; a complaint about the look gives three clearly different ones; one answer when look and layout are both kept"""
    from linkedin_ops import banner_directions
    rules, saved = banner.load_rules(), read()
    last = saved.get("last")
    if not last:
        return _bad("no banner was shown yet on this computer", "banner directions --input - --out banners")
    if not isinstance(request, dict):
        return _bad("the change is not a JSON object", EXAMPLE)
    problem = _problem(request, last, rules)
    if problem:
        return _bad(problem, f"banner change --input - --out {folder} with {EXAMPLE}")
    keep, values = set(request.get("keep", [])), request.get("set", {})
    before = next((shown for shown in last["shown"] if shown["name"] == request.get("from")), last["shown"][0] if len(last["shown"]) == 1 else None)
    avoided = list(saved.get("avoided_colors", []))
    if "color" not in keep:
        disliked = [before["color"]] if before else [shown["color"] for shown in last["shown"]]
        avoided = [*[name for name in avoided if name not in disliked], *disliked][-MAX_AVOIDED:]
    spec = _changed_spec(last["spec"], keep, values)
    looks = _new_looks(spec, before, request, avoided, rules)
    if not looks:
        return _bad("no layout shows every kept part: the short line is only in A, their screenshot only in C", "ask which of the two matters more")
    names = [before["name"]] if before and len(looks) == 1 else None
    drawn = banner_directions.draw_looks(spec, looks, folder, names)
    if not drawn["ok"]:
        return drawn
    liked = {key: value for key, value in saved.get("liked", {}).items() if key != "color" or value not in avoided}
    if before:
        liked.update({part: before[part] for part in ("color", "layout") if part in keep})
    if "color" in values:
        liked["color"] = values["color"]
    said = [*saved.get("said", []), {"date": dt.date.today().isoformat(), "words": str(request["said"]).strip()[:MAX_SAID_LENGTH]}][-MAX_SAID:]
    store.write_json(_path(), {**read(), "liked": liked, "avoided_colors": [name for name in avoided if name != liked.get("color")],
                               "feel": request.get("feel") or saved.get("feel", []), "said": said})
    changed = sorted({SETTABLE[key] for key in values} | ({"color"} if "color" not in keep else set()) | ({"layout"} if "layout" not in keep and len(looks) > 1 else set()))
    return {**drawn, "kept": [part for part in PARTS if part in keep], "changed": changed}


def pick(name: str | None) -> dict:
    """The person chose one: its colour and layout come first next time"""
    saved = read()
    shown = {look["name"]: look for look in saved.get("last", {}).get("shown", [])}
    if name not in shown:
        return _bad(f"give --name: one of {', '.join(shown)}" if shown else "no banner was shown yet on this computer",
                    f"banner pick --name {next(iter(shown))}" if shown else "banner directions --input - --out banners")
    liked = {part: shown[name][part] for part in ("color", "layout")}
    store.write_json(_path(), {**saved, "liked": liked, "avoided_colors": [color for color in saved.get("avoided_colors", []) if color != liked["color"]]})
    return {"ok": True, "code": "ok", "liked": liked, "summary": f"{name} is remembered: the next banners start from it; nothing is saved to LinkedIn",
            "next": f"after a yes: profile set with banner-{name}.png"}


def show(is_forgotten: bool) -> dict:
    """What is remembered, or all of it removed"""
    saved = read()
    if is_forgotten:
        _path().unlink(missing_ok=True)
        return {"ok": True, "code": "ok", "summary": "the banner taste is forgotten; the pictures already made are still in their folder", "next": None}
    taste = {key: saved.get(key) or empty for key, empty in (("liked", {}), ("avoided_colors", []), ("feel", []), ("said", []))}
    return {"ok": True, "code": "ok", **taste, "summary": "the taste the next banners start from" if any(taste.values()) else "no banner taste is remembered yet",
            "next": "banner directions --input - --out banners"}
