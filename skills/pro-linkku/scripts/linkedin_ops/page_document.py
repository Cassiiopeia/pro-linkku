"""A document post: the file and its title into LinkedIn's document window. browser.py appends this file to page_engine.py.
Labels and the composer line "<title> • N pages" read on the real site (English, 2026-12-27)"""

DOCUMENT_ATTRIBUTE = "data-pl-document"  # fill 때 올린 파일의 해시
DOCUMENT_WAIT_SECONDS = 180  # 파일 올리기와 쪽 변환까지
DOCUMENT_SETTLE_MILLISECONDS = 1000


# 글 칸 밖의 한 줄 전체가 "<제목> • N page(s)" 인 것만 문서 (본문·이름에 든 제목, 처리 중 표시는 아님)
DOCUMENT_LINE_SCRIPT = """(root, title) => {
  const squeeze = text => (text || '').replace(/\\s+/g, ' ').trim();
  const head = squeeze(title) + ' • ';
  return [...root.querySelectorAll('*')].some(element => {
    if (element.closest('[contenteditable=true], [role=textbox]') || !element.getClientRects().length) return false;
    const line = squeeze(element.innerText);
    return line.startsWith(head) && /^\\d+ pages?$/.test(line.slice(head.length));
  });
}"""


# 쓰기 전 글 창에 남은 문서: "… • N page(s)" 줄
LEFTOVER_DOCUMENT_SCRIPT = """root => [...root.querySelectorAll('*')].some(element =>
  !element.closest('[contenteditable=true], [role=textbox]') && element.getClientRects().length
  && /\\S • \\d+ pages?$/.test((element.innerText || '').replace(/\\s+/g, ' ').trim()))"""


def holds_document(page) -> bool:
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    return bool(dialogs) and dialogs[-1].evaluate(LEFTOVER_DOCUMENT_SCRIPT)


def document_shown(page, plan: dict) -> bool:
    """The composer holds the file uploaded by this fill, under its approved title"""
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    return (page.evaluate("(a) => document.body.getAttribute(a)", DOCUMENT_ATTRIBUTE) == plan["document_hash"]
            and bool(dialogs) and dialogs[-1].evaluate(DOCUMENT_LINE_SCRIPT, plan["values"]["document_title"]))


def attach_document(page, step: dict, plan: dict) -> None:
    """Expand content types > Document > Choose file > title > Done, then wait until the composer shows the title"""
    for key, role in (("more_names", "button"), ("add_names", "link")):
        control, _ = find_one(page, {"id": step["id"], "role": role, "names": step[key]})
        control.click()
        page.mouse.move(0, 0)  # 새로 뜬 단추 위에 남으면 풍선말이 맨 위 창이 되어 다음 것을 못 찾음
        page.wait_for_timeout(DOCUMENT_SETTLE_MILLISECONDS)
    chooser_button, _ = find_one(page, {"id": step["id"], "role": "button", "names": step["choose_names"]})
    with page.expect_file_chooser() as chooser:  # 파일 칸은 단추를 눌러야 생김
        chooser_button.click()
    chooser.value.set_files(plan["document"])
    deadline = time.time() + DOCUMENT_WAIT_SECONDS
    boxes = []
    while not boxes:  # 제목 칸은 올라간 뒤에 뜸
        window = scope_of(page)
        boxes = [box for name in step["title_names"] for box in visible(window.get_by_label(names_pattern(name)))]
        if not boxes and time.time() > deadline:
            said = page_messages(page)
            raise StepFailed("not_found", "the title box of the document window did not appear"
                             + (f"; LinkedIn says: {said}" if said else ""), step=step["id"],
                             candidates=page.evaluate(CANDIDATES_SCRIPT))
        page.wait_for_timeout(ELEMENT_POLL_MILLISECONDS)
    boxes[0].fill(plan["values"]["document_title"])
    done, _ = find_one(page, {"id": step["id"], "role": "button", "names": step["done_names"]})
    done.click()
    page.evaluate("([a, v]) => document.body.setAttribute(a, v)", [DOCUMENT_ATTRIBUTE, plan["document_hash"]])
    while not document_shown(page, plan):
        if time.time() > deadline:
            raise StepFailed("values_differ", "the composer does not show the document; nothing was sent", fields=["document"])
        page.wait_for_timeout(ELEMENT_POLL_MILLISECONDS)
