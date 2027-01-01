"""How a post with pictures looks in the feed: cut text and picture tiles, on the web and in a window as narrow as a phone"""
from __future__ import annotations

import html
import shutil
import tempfile
from pathlib import Path

from linkedin_ops import banner, paths

# 실제 피드에서 잰 값 (첫 그림이 세로, 4장 이상): 폭, 글자 크기, 보이는 글 줄 수
VIEWS = ({"name": "web", "width": 478, "font": 14, "lines": 3}, {"name": "narrow window (phone)", "width": 300, "font": 14, "lines": 1})
TILES = 4
GAP = 2
PAGE_WIDTH = 860
PAGE_HEIGHT = 640


def hidden_count(count: int) -> int:
    return max(count - TILES, 0)


def is_measured(files: list[str]) -> bool:
    """The tile layout was read on the real feed only for four or more pictures with a tall one first"""
    width, height = _size(files[0])
    return len(files) == 1 or (len(files) >= TILES and height > width)


def _size(file: str) -> tuple[int, int]:
    from PIL import Image, ImageOps
    with Image.open(file) as picture:
        return ImageOps.exif_transpose(picture).size


def _tiles_html(files: list[str], width: int) -> str:
    def tile(file: str, tile_width: float, height: float, more: int = 0) -> str:
        over = f"<b>+{more}</b>" if more else ""
        return (f'<div class="tile" style="width:{tile_width:.0f}px;height:{height:.0f}px">'
                f'<img src="{banner.image_data_uri(file)}">{over}</div>')
    if len(files) == 1:
        picture_width, picture_height = _size(files[0])
        return tile(files[0], width, width * min(max(picture_height / picture_width, 1 / 3), 5 / 4))
    if len(files) == 2:
        return f'<div class="row">{"".join(tile(file, (width - GAP) / 2, width / 2) for file in files)}</div>'
    side = files[1:TILES]
    small = (width - GAP * len(side)) / 3
    height = (width - GAP * (len(side) - 1)) / len(side)
    column = "".join(tile(file, small, height, hidden_count(len(files)) if file is side[-1] else 0) for file in side)
    return f'<div class="row">{tile(files[0], width - small - GAP, width)}<div class="column">{column}</div></div>'


def _html(text: str, files: list[str]) -> str:
    views = "".join(f"""<section style="width:{view['width']}px"><h1>{view['name']}</h1>
<p style="font-size:{view['font']}px;-webkit-line-clamp:{view['lines']}">{html.escape(text.strip())}</p>{_tiles_html(files, view['width'])}</section>"""
                    for view in VIEWS)
    return f"""<!doctype html><meta charset="utf-8"><style>
body{{margin:0;padding:20px;width:{PAGE_WIDTH - 40}px;background:#f4f2ee;display:flex;gap:28px;align-items:flex-start;font-family:"Segoe UI","Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif}}
section{{background:#fff;padding:0 0 12px;border-radius:8px}}
h1{{font-size:12px;font-weight:400;color:#666;margin:8px 0}}
p{{margin:0 0 8px;line-height:1.43;white-space:pre-wrap;display:-webkit-box;-webkit-box-orient:vertical;overflow:hidden}}
.row{{display:flex;gap:{GAP}px}} .column{{display:flex;flex-direction:column;gap:{GAP}px}}
.tile{{position:relative;overflow:hidden}} .tile img{{width:100%;height:100%;object-fit:cover;display:block}}
.tile b{{position:absolute;inset:0;background:rgba(0,0,0,.6);color:#fff;font-size:30px;font-weight:400;display:flex;align-items:center;justify-content:center}}
</style>{views}"""


def draw(draft: dict) -> dict:
    """{} for a post without pictures; else the picture to show with the preview. A failure never stops the draft"""
    files = draft.get("images") or ([draft["image"]] if draft.get("image") and not draft.get("video") else [])
    if draft["action"] != "post" or not files:
        return {}
    target = paths.work_dir("feed-preview", f"{draft['id']}.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="pro-linkku-feed-"))
    try:
        source = work / "feed.html"
        source.write_text(_html(draft["values"].get("text", ""), files), encoding="utf-8")
        banner.chrome_run([f"--window-size={PAGE_WIDTH},{PAGE_HEIGHT}", f"--virtual-time-budget={banner.MEASURE_BUDGET_MILLISECONDS}",
                           f"--screenshot={target}", source.as_uri()], work / "profile")
        if not target.is_file():
            return {"feed_picture_note": "the feed look could not be drawn; say so if they ask"}
        certain = "" if is_measured(files) else "; the tiles for this number or shape of pictures are a guess"
        return {"feed_picture": str(target),
                "feed_picture_note": f"attach it with the preview: about how the feed shows the post; the LinkedIn app may cut the text elsewhere{certain}"}
    except Exception as error:  # 그림은 덤: 초안은 이미 저장됨
        return {"feed_picture_note": f"the feed look could not be drawn ({type(error).__name__}); say so if they ask"}
    finally:
        shutil.rmtree(work, ignore_errors=True)
