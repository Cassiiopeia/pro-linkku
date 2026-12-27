"""Draw the link preview pictures (site/img/share.en.png and share.ko.png) from the page texts.

A shared link shows this 1200x630 picture, so it uses the site's look: paper, the blue underline under the
middle word of the hero and the made-up before and after profile. Run it after changing the hero texts or
the before and after pictures.
Pretendard (SIL Open Font License 1.1) comes from https://github.com/orioncactus/pretendard/releases
Usage: python site/render_share.py <folder with Pretendard-Medium/Bold/ExtraBold.otf>
Needs Pillow.
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SITE = Path(__file__).resolve().parent
IMG = SITE / "img"
WIDTH, HEIGHT = 1200, 630
SCALE = 2  # 2배로 그린 뒤 줄여서 글자와 둥근 모서리를 부드럽게 함
PAPER, INK, BLUE, QUIET, LINE, PALE = "#fcfaf3", "#141522", "#2d47ed", "#4e505d", "#d7d6d0", "#e2e6ff"
# 전후 사진(1400x765)에서 잘라 쓸 부분: 프로필 위쪽(배너, 이름, 한 줄 소개)
BEFORE_BOX = (104, 28, 601, 272)
AFTER_BOX = (799, 28, 1296, 350)


def px(value: float) -> int:
    return round(value * SCALE)


class Painter:
    def __init__(self, language: str, fonts: Path) -> None:
        self.language = language
        self.fonts = fonts
        self.image = Image.new("RGB", (px(WIDTH), px(HEIGHT)), PAPER)
        self.draw = ImageDraw.Draw(self.image)

    def font(self, weight: int, size: float) -> ImageFont.FreeTypeFont:
        """Manrope for English as on the page, Pretendard for Korean."""
        if self.language == "en":
            font = ImageFont.truetype(str(IMG / "manrope-latin.woff2"), px(size))
            font.set_variation_by_axes([weight])
            return font
        name = {500: "Medium", 700: "Bold", 800: "ExtraBold"}[weight]
        return ImageFont.truetype(str(self.fonts / f"Pretendard-{name}.otf"), px(size))

    def text(self, xy, text, weight, size, fill=INK, spacing=0.0) -> float:
        font = self.font(weight, size)
        x, y = px(xy[0]), px(xy[1])
        tracking = spacing * px(size)
        for letter in text:
            self.draw.text((x, y), letter, font=font, fill=fill)
            x += font.getlength(letter) + tracking
        return (x - px(xy[0]) - tracking) / SCALE

    def width(self, text, weight, size, spacing=0.0) -> float:
        font = self.font(weight, size)
        return (sum(font.getlength(letter) for letter in text) + spacing * px(size) * (len(text) - 1)) / SCALE

    def card(self, picture: Image.Image, xy, width: float, label: str, label_fill: str, label_ink: str) -> None:
        """A cut of the profile picture on a white card with a shadow and a label above it."""
        height = width * picture.height / picture.width
        x, y = xy
        shade = Image.new("L", self.image.size, 0)
        ImageDraw.Draw(shade).rounded_rectangle([px(x), px(y + 16), px(x + width), px(y + height + 16)], px(18), fill=80)
        self.image.paste(Image.new("RGB", self.image.size, INK), mask=shade.filter(ImageFilter.GaussianBlur(px(20))))
        self.draw = ImageDraw.Draw(self.image)
        cut = picture.resize((px(width), px(height)), Image.LANCZOS)
        mask = Image.new("L", cut.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, cut.width - 1, cut.height - 1], px(18), fill=255)
        self.image.paste(cut, (px(x), px(y)), mask)
        self.draw.rounded_rectangle([px(x), px(y), px(x + width), px(y + height)], px(18), outline=LINE, width=px(1.5))
        label_width = self.width(label, 700, 17)
        self.draw.rounded_rectangle(
            [px(x + 18), px(y - 17), px(x + 18 + label_width + 30), px(y + 17)], px(17), fill=label_fill
        )
        self.text((x + 33, y - 11), label, 700, 17, fill=label_ink)

    def underline(self, left: float, right: float, top: float) -> None:
        """The hand-drawn blue line under the middle word, as in the page (M4 17 Q128 -3 248 10)."""
        points = []
        for step in range(41):
            t = step / 40
            bx = (1 - t) ** 2 * 4 + 2 * (1 - t) * t * 128 + t**2 * 248
            by = (1 - t) ** 2 * 17 + 2 * (1 - t) * t * -3 + t**2 * 10
            points.append((px(left + (right - left) * bx / 253), px(top + by * 0.55)))
        self.draw.line(points, fill=BLUE, width=px(6), joint="curve")
        for point in (points[0], points[-1]):
            radius = px(3)
            self.draw.ellipse([point[0] - radius, point[1] - radius, point[0] + radius, point[1] + radius], fill=BLUE)

    def save(self, path: Path) -> None:
        self.image.resize((WIDTH, HEIGHT), Image.LANCZOS).save(path, optimize=True)


def paint(language: str, fonts: Path) -> Painter:
    texts = json.loads((SITE / f"texts.{language}.json").read_text(encoding="utf-8"))
    painter = Painter(language, fonts)

    # 왼쪽: 이름, 한 줄 소개, 큰 제목, 설명
    painter.text((64, 78), texts["brand"], 800, 36, spacing=-0.06)
    painter.draw.ellipse([px(68), px(158), px(80), px(170)], fill=BLUE, outline=PALE, width=px(4))
    painter.text((92, 152), texts["early"], 700, 19, fill=BLUE)

    size = 78 if language == "ko" else 72
    spacing = -0.058
    top = 200
    painter.text((64, top), texts["hero_1"], 800, size, spacing=spacing)
    top += size * 1.16
    left = 64
    middle_width = painter.width(texts["hero_2"], 800, size, spacing=spacing)
    painter.text((left, top), texts["hero_2"], 800, size, fill=BLUE, spacing=spacing)
    painter.underline(left - 4, left + middle_width + 6, top + size * 1.1)
    gap = painter.width(" ", 800, size)
    painter.text((left + middle_width + gap, top), texts["hero_3"], 800, size, spacing=spacing)

    lead_size = 22
    words, lines, current = texts["hero_lead"].split(" "), [], ""
    for word in words:
        attempt = f"{current} {word}".strip()
        if painter.width(attempt, 500, lead_size) > 520 and current:
            lines.append(current)
            current = word
        else:
            current = attempt
    lines.append(current)
    top += size * 1.16 + 34
    for line in lines[:3]:
        painter.text((64, top), line, 500, lead_size, fill=QUIET)
        top += lead_size * 1.6

    # 오른쪽: 꾸미기 전 프로필 위에 링꾸 후 프로필
    source = Image.open(IMG / f"linkku-before-after.{language}.jpg").convert("RGB")
    before = source.crop(BEFORE_BOX)
    after = source.crop(AFTER_BOX)
    painter.card(before, (680, 100), 330, texts["before"], "#ffffff", QUIET)
    painter.card(after, (760, 262), 400, texts["after"], BLUE, "#ffffff")
    return painter


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    fonts = Path(sys.argv[1])
    for language in ("en", "ko"):
        paint(language, fonts).save(IMG / f"share.{language}.png")
        print(f"wrote site/img/share.{language}.png")


if __name__ == "__main__":
    main()
