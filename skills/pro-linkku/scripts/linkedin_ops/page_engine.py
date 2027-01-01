"""Runs on the open page: follows recipe steps.

Every locator must match exactly one visible element; nothing is guessed. The final button is pressed only in
`submit` mode, after the marked fields are read back and match the approved values.
"""
from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import time
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from linkedin_ops import schedule_time, security_check

EDITOR_OPEN_SETTLE_MILLISECONDS = 1500  # 숨은 댓글 칸을 연 뒤
CLICK_SETTLE_MILLISECONDS = 500  # 누른 뒤 화면이 바뀌는 시간
SCHEDULE_LINE_SECONDS = 10  # Confirm 뒤 예약 시각 줄이 뜨기까지
DIALOG_BLANK_PIXELS = 8  # 창 왼쪽 위 모서리: 누를 것이 없는 자리
SWITCH_FIND_WAIT_SECONDS = 2  # 켜고 끄는 단추를 찾는 상한
SWITCH_TOGGLE_SETTLE_MILLISECONDS = 400  # 단추를 바꾼 뒤
EDITOR_ANCESTOR_DEPTH = 8  # 편집기 둘레를 찾아 올라가는 단계 수
FIELD_ATTRIBUTE = "data-pl-field"
SEEN_ATTRIBUTE = "data-pl-seen"
UPLOAD_ATTRIBUTE = "data-pl-upload"
VIDEO_WAIT_SECONDS = 180  # 큰 파일의 미리보기까지
COUNT_ATTRIBUTE = "data-pl-count"  # fill 때 붙어 있던 그림 수
STAMP_ATTRIBUTE = "data-pl-draft"
MESSAGE_SELECTOR = "[role=alert], [role=status], [class*=error i]"
PREVIEW_SELECTOR = "img[src^='blob:'], img[src^='data:'], video, canvas"
EVIDENCE_CHARS = 80
# The messaging pop-up at the bottom is a dialog too and never belongs to an action
DIALOG_SELECTOR = ("[role=dialog]:not(.msg-overlay-container *):visible, "
                   "dialog[open]:not(.msg-overlay-container *):visible")
EDITOR_SELECTOR = "[role=textbox], textarea, [contenteditable=true]"
CANDIDATES_SCRIPT = """() => [...new Set([...document.querySelectorAll(
  'button,[role=button],[role=menuitem],[role=textbox],input,textarea,select,label')]
  .filter(n => n.offsetParent !== null || getComputedStyle(n).position === 'fixed')
  .map(n => (n.getAttribute('aria-label') || n.getAttribute('placeholder') || n.innerText || '').trim().slice(0, 60))
  .filter(Boolean))].slice(0, 60)"""


# A select's own label: the text of its label without the options inside it
SELECT_NAME_SCRIPT = """(e) => {
  const texts = [e.getAttribute('aria-label') || ''];
  for (const label of e.labels || []) {
    const copy = label.cloneNode(true);
    copy.querySelectorAll('select,option').forEach(n => n.remove());
    texts.push(copy.textContent);
  }
  return texts.map(t => (t || '').trim()).filter(Boolean);
}"""


class StepFailed(Exception):
    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code, self.details = code, details


def scope_of(page):
    """The topmost visible dialog, else the whole page"""
    shown = visible(page.locator(DIALOG_SELECTOR))  # the live feed keeps empty hidden dialogs after the open one (#42)
    return shown[-1] if shown else page


def names_pattern(name: str):
    """A label matches in full, ignoring a trailing required mark, ellipsis or full stop"""
    escaped = re.escape(name).replace("/", "\\/")  # a bare slash ends the pattern when Playwright writes it as /.../
    return re.compile(rf"^\s*{escaped}\s*(\*|…|\.\.\.|\.)?\s*$", re.IGNORECASE)


def visible(locator) -> list:
    return [locator.nth(i) for i in range(locator.count()) if locator.nth(i).is_visible()]


def normalize(text: str) -> str:
    """Rich editors add blank lines between paragraphs; compare without them"""
    return re.sub(r"\n\s*\n+", "\n", (text or "").replace("\xa0", " ")).strip()


def read_value(element) -> str:
    return element.evaluate("(e) => ['INPUT','TEXTAREA','SELECT'].includes(e.tagName) ? e.value : e.innerText")


def mark(element, name: str) -> None:
    element.evaluate("(e, [a, v]) => e.setAttribute(a, v)", [FIELD_ATTRIBUTE, name])


def page_messages(page) -> str:
    """What LinkedIn itself says on screen about a refused file"""
    return " / ".join(dict.fromkeys(" ".join(e.inner_text().split())[:200] for e in visible(page.locator(MESSAGE_SELECTOR)) if e.inner_text().strip()))


def upload(page, step: dict, plan: dict) -> None:
    """Put the file in and wait for the page to show a preview of it"""
    inputs = page.locator("input[type=file]")
    deadline = time.time() + STEP_WAIT_SECONDS
    while not inputs.count() and time.time() < deadline:
        page.wait_for_timeout(ELEMENT_POLL_MILLISECONDS)
    if not inputs.count():
        raise StepFailed("not_found", "no file input appeared", step=step["id"])
    previews = len(visible(page.locator(PREVIEW_SELECTOR)))
    chooser, files = inputs.nth(inputs.count() - 1), plan.get("images") or [plan["image"]]
    if len(files) > 1 and not chooser.evaluate("e => e.multiple"):
        raise StepFailed("one_picture_only", "the file box takes one picture only; nothing was published", step=step["id"])
    chooser.set_input_files(files)
    deadline = time.time() + (VIDEO_WAIT_SECONDS if plan.get("video") else STEP_WAIT_SECONDS)
    while len(visible(page.locator(PREVIEW_SELECTOR))) + (hidden_count(page) if len(files) > 1 else 0) < previews + len(files):
        if time.time() > deadline:
            said = page_messages(page)
            raise StepFailed("image_not_shown", f"the page shows no preview of the {'video' if plan.get('video') else 'image'}"
                             + (f"; LinkedIn says: {said}" if said else ""), step=step["id"])
        page.wait_for_timeout(ELEMENT_POLL_MILLISECONDS)
    if len(files) > 1:
        read_order(page, step, plan)
    page.evaluate("([a, v]) => document.body.setAttribute(a, v)", [UPLOAD_ATTRIBUTE, plan["image_hash"]])


def select_option(element, step: dict, wanted: str) -> None:
    options = element.evaluate("(e) => [...e.options].map(o => [o.value, o.text.trim()])")
    match = next((option[0] for column in (0, 1) for option in options if option[column] == wanted), None)
    if match is None:
        raise StepFailed("option_not_found", f"{step['param']}: {wanted} is not offered", step=step["id"],
                         offered=[text for value, text in options if value][:60],
                         next="ask the user for one of the offered values, or prepare again without this field")
    element.select_option(match)


def top_dialog(page):
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    return dialogs[-1].element_handle() if dialogs else None


def require_media_window(page, step: dict, state: dict) -> None:
    """Proof that Save belongs to the media window: a new dialog, or one showing the file just picked.
    Without it, Save could save the profile entry itself"""
    current = top_dialog(page)
    before = state.get("form_dialog")
    is_new = current is not None and (before is None or not current.evaluate("(a, b) => a === b", before))
    has_profile_boxes = current is not None and current.query_selector(
        f"[{FIELD_ATTRIBUTE}]:not([{FIELD_ATTRIBUTE}='media_title'])") is not None
    if current is None or has_profile_boxes or not (is_new or current.query_selector(PREVIEW_SELECTOR)):
        raise StepFailed("wrong_view", "the media window did not open; nothing was saved", step=step["id"])


def show_editor(page, step: dict) -> None:
    """Open the comment box when the page hides it; nothing is typed yet, so this press sends nothing"""
    page.wait_for_timeout(EDITOR_OPEN_SETTLE_MILLISECONDS)
    if visible(page.locator(EDITOR_SELECTOR)):
        return
    for name in step["names"]:
        buttons = visible(page.get_by_role("button", name=names_pattern(name)))
        if len(buttons) == 1:
            buttons[0].click()
            return


def schedule_line(page, plan: dict) -> bool:
    """Does the composer say it will publish at the approved time"""
    step = next(s for s in plan["steps"] if s["do"] == "schedule")
    wanted = f"{step['shown_before']} {schedule_time.shown_text(plan['values']['schedule'])}"
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    return bool(dialogs) and wanted in " ".join(dialogs[-1].inner_text().split())


# 그 시각의 화면(브라우저) UTC 오프셋 (분). 예약 창에는 시간대 글자가 없고 화면의 시간대를 씀
PAGE_OFFSET_SCRIPT = """text => -new Date(text.replace(' ', 'T')).getTimezoneOffset()"""


def check_time_zone(page, value: str) -> None:
    try:
        shown = page.evaluate(PAGE_OFFSET_SCRIPT, value)
    except Exception:
        shown = None
    if shown != schedule_time.offset_minutes(value):
        raise StepFailed("timezone_differs", "the LinkedIn window is not in this computer's time zone (or it could not be read); "
                         "nothing was sent", fields=["schedule"])


def set_schedule(page, step: dict, plan: dict) -> None:
    """Date and time into LinkedIn's schedule window, Confirm (sets the time only, sends nothing), then read it back"""
    value = plan["values"]["schedule"]
    check_time_zone(page, value)
    window = scope_of(page)
    for key, text in (("date_names", schedule_time.date_text(value)), ("time_names", schedule_time.time_text(value))):
        boxes = [box for name in step[key] for box in visible(window.get_by_label(names_pattern(name)))]
        if len(boxes) != 1:
            raise StepFailed("not_found", f"the {key.split('_')[0]} box of the schedule window was not found", step=step["id"],
                             candidates=page.evaluate(CANDIDATES_SCRIPT))
        boxes[0].fill(text)
        # 고르는 목록이 Confirm 을 가림 > 창의 빈 모서리를 눌러 닫기 (Escape 는 글 창까지 닫으려 해 임시저장을 물음)
        window.click(position={"x": DIALOG_BLANK_PIXELS, "y": DIALOG_BLANK_PIXELS})
        page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)
    confirm, _ = find_one(page, {"id": step["id"], "role": "button", "names": step["confirm_names"]})
    confirm.click()
    deadline = time.time() + SCHEDULE_LINE_SECONDS
    while not schedule_line(page, plan) and time.time() < deadline:  # 글 창이 다시 그려질 때까지
        page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)
    if not schedule_line(page, plan):
        said = page_messages(page)
        raise StepFailed("values_differ", "the composer does not show the approved time; nothing was sent"
                         + (f"; LinkedIn says: {said}" if said else ""), fields=["schedule"])
    # 글 창이 새로 그려져 본문 칸의 표시가 사라짐 > 다시 찾아 표시 (값 비교는 mismatches 가 함)
    editor = next(s for s in plan["steps"] if s["do"] == "fill_editor")
    box, _ = find_one(page, editor)
    mark(box, editor["param"])


def require_empty_attachments(page, step: dict) -> None:
    """A composer that already holds an attachment stops the fill: its remove button, a document line, or no media button"""
    def shown(names: list[str]) -> bool:
        return any(visible(scope_of(page).get_by_role("button", name=names_pattern(n))) for n in names)

    def leftover() -> bool:
        return holds_document(page) or shown(step["names"])

    # 첨부가 있으면 사진 단추가 사라짐: 빼기 단추 이름을 몰라도 남은 첨부(문서, 카드)를 알아챔
    attach_names = step.get("needs_buttons", [])
    deadline = time.time() + STEP_WAIT_SECONDS
    while attach_names and not shown(attach_names) and not leftover() and time.time() < deadline:  # 늦게 뜨는 단추
        page.wait_for_timeout(ELEMENT_POLL_MILLISECONDS)
    if leftover() or (attach_names and not shown(attach_names)):
        raise StepFailed("leftover_attachment", "the composer already holds an attachment (or its media button was not found); "
                         "remove it first", step=step["id"])


def run_step(page, step: dict, plan: dict, state: dict) -> None:
    values, action, param = plan["values"], step["do"], step.get("param")
    needed = step.get("if_param")
    if needed and not (plan.get(needed) if needed in ("image", "document") else needed in values):
        return
    if param and param not in values:
        return
    if step.get("in_media_window"):
        require_media_window(page, step, state)
    if step.get("opens_dialog"):
        state["form_dialog"] = top_dialog(page)
    if step.get("without_buttons"):
        require_empty_attachments(page, step)
        return
    if step.get("when_no_editor"):
        show_editor(page, step)
        return
    if action == "remove_card":
        remove_card(page, step, plan)
        return
    if action == "pick_setting":
        state.setdefault("current_setting", {})[param] = pick_setting(page, step, values)
        return
    if action == "document":
        attach_document(page, step, plan)
        return
    if action == "schedule":
        set_schedule(page, step, plan)
        return
    if action == "upload":
        upload(page, step, plan)
        return
    if action == "open_reply":
        state["editor"] = open_reply(page, step, values)
        return
    if action == "choose":
        if param in values:  # 고르지 않은 공개 범위는 건드리지 않음
            choose(page, step, values)
        return
    if action == "open_post_menu":
        open_post_menu(page, step, values)
        return
    if action == "open_comment_menu":
        open_comment_menu(page, step, values)
        return
    if action == "set_switch":
        state.setdefault("switches", {})[step["id"]] = set_switch_off(page, step)
        return
    if action == "fill_editor" and state.get("editor") is not None:
        element = state["editor"]
    elif step.get("must_show"):
        element = open_post_editor(page, step, values)
    else:
        element, state["matched"][step["id"]] = find_one(page, with_known(step, plan.get("known", {})))
    if action == "expect_value":  # the form must show the entry the user named (before anything is deleted)
        if normalize(read_value(element)) != normalize(values[param]):
            raise StepFailed("entry_mismatch", "the form shows another entry than the one named; nothing was pressed", step=step["id"])
        return
    if action == "click":
        element.click()
        page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)
        return
    if action == "select":
        select_option(element, step, values[param])
    else:
        if step.get("must_be_empty") and normalize(read_value(element)) not in ("", normalize(values[param])):
            raise StepFailed("leftover_text", "the box already holds unsent text; keep or clear it first",
                             step=step["id"])
        if action == "fill":  # 덮어쓰기 전 값 (되돌리기와 바뀜 확인용)
            state.setdefault("before", {})[param] = read_value(element)
        if action == "fill_editor":
            element.click()
        element.fill(values[param])
        if action == "fill" and param in plan.get("not_kept", []):
            # The box closes with its sub-dialog, so it can only be checked now
            if normalize(read_value(element)) != normalize(values[param]):
                raise StepFailed("values_differ", "the box does not hold the approved value", fields=[param])
    mark(element, param)


def set_switch_off(page, step: dict) -> str:
    """Share-with-network style switch: always ends unchecked; answers "off", or "absent" for an optional one"""
    try:
        switch, _ = find_one(page, step, wait=SWITCH_FIND_WAIT_SECONDS)
    except StepFailed:
        if step.get("optional"):
            return "absent"
        raise
    if switch.is_checked():
        switch.click()
        page.wait_for_timeout(SWITCH_TOGGLE_SETTLE_MILLISECONDS)
        if switch.is_checked():
            raise StepFailed("switch_not_off", "the share-with-network switch could not be turned off; nothing was pressed",
                             step=step["id"])
    return "off"


def check_protection(page) -> None:
    """Stop at once on LinkedIn's security check; never retried, never worked around"""
    address = urlsplit(page.url)
    if address.path.startswith(PROTECTION_PATHS) or security_check.has_robot_check(page):
        raise StepFailed("protection_check", "LinkedIn is checking this browser; nothing was sent and nothing is "
                         "retried. Look at the window yourself, wait some hours before trying again",
                         url_path=address.path)


KNOWN_LANGUAGES = ("en", "ko")


def check_language(page) -> None:
    """The words that guard a change (the network switch, delete and send buttons) exist in English and Korean only"""
    language = page.evaluate("() => document.documentElement.lang || ''").split("-")[0].lower()
    if language and language not in KNOWN_LANGUAGES:
        raise StepFailed("unsupported_language", f"LinkedIn is shown in {language!r}, not English or Korean; nothing was entered or pressed",
                         next="ask the user to set LinkedIn's display language to English or Korean, then the same command again")


def check_login(page) -> None:
    check_protection(page)
    path = urlsplit(page.url).path
    if any(path.startswith(prefix) for prefix in LOGIN_PATHS):
        raise StepFailed("not_logged_in", "LinkedIn is asking to sign in", url_path=path)


# 빈 읽기 결과일 때 로그인 화면 이동을 기다리는 시간 (밀리초)
SIGNED_OUT_REDIRECT_WAIT_MILLISECONDS = 6000
READ_CONTENT_KEYS = ("posts", "entries", "comments", "viewers", "anonymous", "total", "notifications", "stats", "has_photo")


def check_login_when_empty(page, result: dict) -> None:
    """로그아웃 프로필 화면(HTTP 999 뒤 스크립트가 늦게 /authwall 로 이동)이 빈 결과로 읽히지 않게 다시 판정 (#273)"""
    if not result.get("ok") or any(result.get(key) for key in READ_CONTENT_KEYS):
        return
    try:
        page.wait_for_url(lambda address: urlsplit(address).path.startswith(LOGIN_PATHS),
                          timeout=SIGNED_OUT_REDIRECT_WAIT_MILLISECONDS)
    except Exception:  # 이동 없음: 로그인된 창의 진짜 빈 결과
        return
    check_login(page)


def page_key(url: str) -> str:
    """Path to compare: LinkedIn replaces /in/me/ with the member's own name, /feed/ with its first tab"""
    path = re.sub(r"^/in/[^/]+", "/in/me", urlsplit(url).path).rstrip("/")
    return re.sub(r"^/feed/(foryou|following)$", "/feed", path)


def kept_fields(plan: dict) -> list[str]:
    return [name for name in plan["values"] if name not in plan.get("not_kept", [])]


def kept_audience(page, plan: dict) -> dict:
    """What the composer shows for the choices the user did not make; nothing is pressed"""
    found = {step["param"]: audience_of(page, step) for step in plan["steps"]
             if step["do"] == "choose" and step["param"] not in plan["values"]}
    unread = [name for name, value in found.items() if value is None]
    if unread:
        raise StepFailed("choice_not_set", f"who the post goes to could not be read ({', '.join(unread)}); "
                         "choose it and prepare again", step=unread[0])
    return found


def mismatches(page, plan: dict) -> list[str]:
    """Fields whose box is gone or holds something other than the approved value"""
    wrong = choice_mismatches(page, plan)
    shown = plan.get("kept_audience") or {}  # submit 에서만: fill 때 읽어 승인받은 값
    wrong += [step["param"] for step in plan["steps"]
              if step["do"] == "choose" and step["param"] in shown and audience_of(page, step) != shown[step["param"]]]
    chosen = {step["param"] for step in plan["steps"] if step["do"] == "choose"}
    if "schedule" in plan["values"] and not schedule_line(page, plan):
        wrong.append("schedule")
    for name in [field for field in kept_fields(plan) if field not in chosen and field != "schedule"]:
        marked = page.locator(f"[{FIELD_ATTRIBUTE}='{name}']")
        if not marked.count() or normalize(read_value(marked.first)) != normalize(plan["values"][name]):
            wrong.append(name)
    if plan.get("image") and page.evaluate("(a) => document.body.getAttribute(a)", UPLOAD_ATTRIBUTE) != plan["image_hash"]:
        wrong.append("image")
    if plan.get("document") and not document_shown(page, plan):
        wrong.append("document")
    for step in plan["steps"]:
        if step["do"] == "remove_card" and "link_preview" in plan["values"] and is_card_shown(page, step["names"], plan):
            wrong.append("link_preview")
        if step["do"] == "pick_setting" and checked_setting(page, step) != plan["values"][step["param"]]:
            wrong.append(step["param"])
    return wrong


def attached_count(page) -> int:
    """Pictures on the composer now, the ones behind a "+N" tile included"""
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    scope = dialogs[-1] if dialogs else page
    return len(visible(scope.locator(PREVIEW_SELECTOR))) + hidden_count(scope)


def final_button(page, plan: dict):
    final = plan["final"]
    if final.get("needs_dialog"):
        confirm_dialog(page)
    if not final.get("near_editor"):
        return find_one(page, final)
    level = page.locator(f"[{FIELD_ATTRIBUTE}='{plan['editor_param']}']").first
    for _ in range(EDITOR_ANCESTOR_DEPTH):
        level = level.locator("xpath=..")
        for name in final["names"]:
            found = visible(level.get_by_role("button", name=names_pattern(name)))
            if len(found) == 1:
                return found[0], name
    raise StepFailed("not_found", "no send button next to the text box", step="final",
                     candidates=page.evaluate(CANDIDATES_SCRIPT))


# 증거 캡처: 사진과 지정한 단어가 든 요소를 잠깐 가렸다가 되돌림
MASK_SCRIPT = """words => {
  const hide = el => { el.setAttribute('data-pl-mask', el.style.visibility); el.style.visibility = 'hidden'; };
  document.querySelectorAll('img,video').forEach(hide);
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), found = [];
  for (let node; (node = walker.nextNode());)
    if (words.some(word => node.nodeValue.toLowerCase().includes(word.toLowerCase()))) found.push(node.parentElement);
  found.forEach(hide);
}"""
UNMASK_SCRIPT = """() => document.querySelectorAll('[data-pl-mask]').forEach(el => {
  el.style.visibility = el.getAttribute('data-pl-mask'); el.removeAttribute('data-pl-mask'); })"""


# 캡처에 다른 사람이 들어가지 않게: 메시지 창과 옆 칸은 찍는 동안 가림
HIDE_OTHERS_SCRIPT = """() => { const style = document.createElement('style'); style.setAttribute('data-pl-hide', '1');
  style.textContent = '.msg-overlay-container, [class*=msg-overlay], #msg-overlay, aside { visibility: hidden !important }';
  document.head.appendChild(style); }"""
SHOW_OTHERS_SCRIPT = """() => document.querySelectorAll('style[data-pl-hide]').forEach(e => e.remove())"""


def capture_target(page, plan: dict):
    """What a picture may show: the open dialog, an own form or list page, the own top card, or the own box or comment
    just typed. Anything else (the feed, a post page with other people) gives no picture"""
    shown = visible(page.locator(DIALOG_SELECTOR))
    if shown:
        return shown[-1]
    path = urlsplit(page.url).path
    if "/edit/" in path or "/details/" in path:
        places = [page.locator("main"), page.locator("form")]
    elif re.match(r"^/in/[^/]+/?$", path):
        cards = visible(page.locator("main section"))
        return cards[0] if cards else None  # 아래 칸은 추천 인물 등 남이 나옴
    else:
        typed = page.locator(f"[{FIELD_ATTRIBUTE}]")
        places = [typed.locator("xpath=ancestor::form[1]")]
        success = plan.get("success") or {}
        # 글자가 아직 칸에 있으면 그 칸만 (같은 말을 한 남의 댓글이 잡히지 않게), 비었으면 새로 생긴 댓글
        if success.get("kind") == "new_text" and success.get("selectors") and not any(normalize(read_value(box)) for box in visible(typed)):
            words = normalize(plan["values"][success["param"]])[:EVIDENCE_CHARS]
            new = ", ".join(f"{selector}:not([{SEEN_ATTRIBUTE}])" for selector in success["selectors"])
            places.insert(0, page.locator(new).filter(has_text=words))
    for place in places:
        found = visible(place)
        if found:  # (답글은 바깥 칸에도 그 말이 있음: 마지막이 가장 안쪽)
            return found[-1]
    return None


def mark_seen(page, plan: dict) -> None:
    """Comments already on the page before the press are never the one just written"""
    for selector in (plan.get("success") or {}).get("selectors") or []:
        page.locator(selector).evaluate_all("(all, a) => all.forEach(e => e.setAttribute(a, '1'))", SEEN_ATTRIBUTE)


def screenshot(page, plan: dict) -> str | None:
    if not plan.get("screenshot"):
        return None
    target = capture_target(page, plan)
    if target is None:
        return None
    page.evaluate(HIDE_OTHERS_SCRIPT)
    try:
        if plan.get("mask_words") is not None:
            page.evaluate(MASK_SCRIPT, plan["mask_words"])
        target.screenshot(path=plan["screenshot"])
    finally:
        page.evaluate(UNMASK_SCRIPT)
        page.evaluate(SHOW_OTHERS_SCRIPT)
    return plan["screenshot"]


def fill(page, plan: dict) -> dict:
    # Keeps the system file dialog closed; files are set on the input directly
    page.on("filechooser", lambda chooser: None)
    page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
    check_login(page)
    check_language(page)
    if page_key(page.url) != page_key(plan["url"]) and not is_other_form_address(page.url, plan):
        raise StepFailed("wrong_page", "the site opened a different page", url_path=urlsplit(page.url).path)
    state = {"matched": {}}
    step_seconds = {}
    for step in plan["steps"]:
        started = time.time()
        run_step(page, step, plan, state)
        step_seconds[step["id"]] = round(time.time() - started, 1)
    check_login(page)
    button, state["matched"]["final"] = final_button(page, plan)
    wrong = mismatches(page, plan)
    if wrong:
        raise StepFailed("values_differ", "the page does not show the approved values", fields=wrong)
    audience = kept_audience(page, plan)
    card = link_card_state(page, plan)
    if plan["final"].get("needs_dialog"):
        confirm_dialog(page).evaluate("(e, [a, v]) => e.setAttribute(a, v)", [DIALOG_STAMP_ATTRIBUTE, plan["stamp"]])
    page.evaluate("([a, v]) => document.body.setAttribute(a, v)", [STAMP_ATTRIBUTE, plan["stamp"]])
    if plan.get("image"):
        page.evaluate("([a, v]) => document.body.setAttribute(a, v)", [COUNT_ATTRIBUTE, str(attached_count(page))])
    return {"ok": True, "step_seconds": step_seconds, "matched": state["matched"], "checked": kept_fields(plan), "switches": state.get("switches", {}), "before": state.get("before", {}),
            "is_button_enabled": button.is_enabled(), "url_path": urlsplit(page.url).path,
            **({"audience": audience} if audience else {}),
            **({"current_setting": state["current_setting"]} if state.get("current_setting") else {}),
            **({"link_card": card} if card else {}),
            **({"link_card_text": link_card_text(page, plan)} if card == "attached" else {}),
            **({"picture_order": plan["order_read"], "pictures": len(plan["images"])} if len(plan.get("images") or []) > 1 else {}),
            "screenshot": screenshot(page, plan)}


def read_back(page, plan: dict, confirmed: bool, known_ids: set[str] | None = None) -> dict:
    """확인된 결과의 되읽기 (그림, 게시글 본문). 실패해도 확인 결과는 유지 (#244)"""
    kind = plan["success"]["kind"]
    found: dict = {}
    try:
        if confirmed and (is_new_post(plan) or (kind in ("new_text", "listed") and plan.get("image"))):
            state = picture_state(page, plan)
            if plan.get("image"):
                found["picture"] = state
        if confirmed and is_new_post(plan) and known_ids is not None:
            plan.pop("post_url", None)  # 목록 첫 일치는 옛 글일 수 있음
            url = new_post_url(page, plan, known_ids)
            if url:
                plan["post_url"] = url
            else:
                found["is_post_url_pending"] = True
        if "post_page_read" in plan:
            found["post_page"] = plan["post_page_read"]
        elif "post_url" in plan:
            found["post_page"] = read_post(page, plan["post_url"])
    except Exception as error:
        found["read_back_failed"] = type(error).__name__
    return found


def submit(page, plan: dict) -> dict:
    """One press of the final button. `pressed` tells the caller whether anything may have been sent"""
    check_login(page)
    check_language(page)
    stamp = page.evaluate("(a) => document.body.getAttribute(a)", STAMP_ATTRIBUTE)
    if stamp != plan["stamp"] or page_key(page.url) != page_key(plan["filled_path"]):
        raise StepFailed("page_changed", "the window no longer holds this draft; nothing was pressed")
    wrong = mismatches(page, plan)
    if wrong:
        raise StepFailed("values_differ", "the page changed since fill; nothing was pressed", fields=wrong)
    if plan.get("image") and page.evaluate("(a) => document.body.getAttribute(a)", COUNT_ATTRIBUTE) != str(attached_count(page)):
        raise StepFailed("values_differ", "the number of attached pictures changed since fill; nothing was pressed", fields=["image"])
    if plan["final"].get("needs_dialog"):
        dialog = top_dialog(page)
        if dialog is None or dialog.get_attribute(DIALOG_STAMP_ATTRIBUTE) != plan["stamp"]:
            raise StepFailed("page_changed", "the confirmation window of this draft is gone; nothing was pressed")
    approved = plan.get("approved_card")
    if approved in ("attached", "not_seen") and link_card_state(page, plan, approved) != approved:
        raise StepFailed("page_changed", "the link card is not as it was in the preview; nothing was pressed")
    words = plan.get("approved_card_text")
    if approved == "attached" and words and link_card_text(page, plan) != words:
        raise StepFailed("page_changed", "the words on the link card changed since the preview; nothing was pressed")
    kind = plan["success"]["kind"]
    before = listed_count(page, plan) if kind in ("listed", "unlisted") else evidence_count(page, plan) if kind == "new_text" else 0
    known_ids = None
    if is_new_post(plan):
        try:
            known_ids = {row["activity"] for row in own_post_rows(page, plan)}
        except Exception:  # 목록을 못 읽으면 주소를 추측하지 않음
            known_ids = None
    button, _ = final_button(page, plan)
    if not button.is_enabled():
        raise StepFailed("button_disabled", "the send button is disabled; nothing was pressed")
    page.evaluate("(a) => document.body.removeAttribute(a)", STAMP_ATTRIBUTE)
    mark_seen(page, plan)
    if known_ids is not None:
        plan["answered_ids"] = watch_new_ids(page, known_ids)
    try:
        button.click()
        confirmed = wait_for_confirmation(page, plan, before)
        picture = read_back(page, plan, confirmed, known_ids)
        return {"ok": True, "pressed": True, "confirmed": confirmed, **picture, **({"list_state": plan["list_state"]} if plan.get("list_state") and not confirmed else {}), **({"post_url": plan["post_url"]} if "post_url" in plan else {}), "url_path": urlsplit(page.url).path,
                "screenshot": screenshot(page, plan)}
    except Exception as error:
        return {"ok": True, "pressed": True, "confirmed": False, "reason": type(error).__name__}


def read(page, plan: dict) -> dict:
    """The user's own entries or the comments of one post"""
    if plan["kind"] in ACCOUNT_READS:
        if plan["kind"] == "photo-current":  # every other account read opens its page itself (one load, not two)
            page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
        return ACCOUNT_READS[plan["kind"]](page, plan)
    page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
    check_login(page)
    page.wait_for_timeout(PAGE_CONTENT_SETTLE_MILLISECONDS)
    if plan["kind"] == "comments":
        return {"ok": True, "comments": [text[:300] for text in read_comments(page, plan["selectors"])[:30]]}
    scroll_to_end(page)
    rows = page.evaluate("""() => {
      const rows = {};
      const idOf = link => (link.getAttribute('href').match(/forms\\/(\\d+)/) || [])[1];
      for (const link of document.querySelectorAll('a[href*="/edit/forms/"]')) {
        const id = idOf(link);
        if (!id) continue;
        // The row is the largest box around the link that holds no other entry
        let item = link;
        while (item.parentElement && item.parentElement !== document.body
               && [...item.parentElement.querySelectorAll('a[href*="/edit/forms/"]')].every(a => !idOf(a) || idOf(a) === id)
               && item.parentElement.querySelectorAll('h1, h2').length === 0) {
          item = item.parentElement;
        }
        rows[id] = item.innerText.replace(/\\s*\\n\\s*/g, ' | ').trim().slice(0, 300);
      }
      return Object.entries(rows).map(([id, text]) => ({id, text}));
    }""")
    return {"ok": True, "entries": rows}


def run(page, plan: dict) -> dict:
    try:
        if plan["mode"] == "fill" and "expected_account" in plan:  # every write starts here (also the dry run)
            refusal = member_refusal(page, plan)
            if refusal:
                return refusal
        modes = {"fill": fill, "submit": submit, "read": read, "status": status, "view": globals().get("view_page"), "collect": globals().get("collect"),
                 "probe": globals().get("probe")}
        if plan["mode"] == "member":  # who is signed in; the caller compares and never prints it
            member = signed_in_member(page, plan["base"])
            check_protection(page)
            return {"ok": True, "member": member}
        result = modes[plan["mode"]](page, plan)
        if plan["mode"] == "read":
            check_login_when_empty(page, result)
        return result
    except StepFailed as failure:
        return {"ok": False, "code": failure.code, "error": str(failure), "pressed": False, **failure.details}
