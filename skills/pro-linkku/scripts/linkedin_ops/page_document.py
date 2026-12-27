"""A document post: the file and its title into LinkedIn's document window. browser.py appends this file to page_engine.py.
Labels come from LinkedIn's help article a518909; not yet read on the real site"""

DOCUMENT_ATTRIBUTE = "data-pl-document"  # fill 때 올린 파일의 해시
DOCUMENT_WAIT_SECONDS = 180  # 파일 올리기와 쪽 변환까지
DOCUMENT_SETTLE_MILLISECONDS = 1000


def document_shown(page, plan: dict) -> bool:
    """The composer holds the file uploaded by this fill and names its approved title"""
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    return (page.evaluate("(a) => document.body.getAttribute(a)", DOCUMENT_ATTRIBUTE) == plan["document_hash"]
            and bool(dialogs) and plan["values"]["document_title"] in " ".join(dialogs[-1].inner_text().split()))


def attach_document(page, step: dict, plan: dict) -> None:
    """More > Add a document > file > title > Done, then wait until the composer shows the title"""
    for key in ("more_names", "add_names"):
        button, _ = find_one(page, {"id": step["id"], "role": "button", "names": step[key]})
        button.click()
        page.wait_for_timeout(DOCUMENT_SETTLE_MILLISECONDS)
    inputs = page.locator("input[type=file]")
    if not inputs.count():
        raise StepFailed("not_found", "no file input appeared in the document window", step=step["id"])
    inputs.nth(inputs.count() - 1).set_input_files(plan["document"])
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
