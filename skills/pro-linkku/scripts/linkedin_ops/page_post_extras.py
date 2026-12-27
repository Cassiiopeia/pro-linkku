"""Removing the link card from a new post, and who can comment on a published one. browser.py appends this file to page_engine.py.
Labels read on the real site (English, 2026-12-27); neither was saved there"""


def card_buttons(page, names: list[str], plan: dict) -> list:
    """The Dismiss inside the card's own area"""
    area = scope_of(page).locator(", ".join(plan["link_card"]["remove_area"]))
    return [button for name in names for button in visible(area.get_by_role("button", name=names_pattern(name)))]


def is_card_shown(page, names: list[str], plan: dict) -> bool:
    """Card contents or its button (an empty area left behind is not a card)"""
    return bool(visible(scope_of(page).locator(", ".join(plan["link_card"]["selectors"]))) or card_buttons(page, names, plan))


def remove_card(page, step: dict, plan: dict) -> None:
    """Wait for the card, press only the Dismiss inside its area, then check the card is gone"""
    deadline = time.time() + LINK_CARD_SECONDS
    while len(card_buttons(page, step["names"], plan)) != 1:
        if time.time() > deadline:
            raise StepFailed("not_found", "no link card (or its remove button) was found; nothing was sent", step=step["id"])
        page.wait_for_timeout(PROOF_POLL_MILLISECONDS)
    card_buttons(page, step["names"], plan)[0].click()
    page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)
    if is_card_shown(page, step["names"], plan):
        raise StepFailed("values_differ", "the link card is still there; nothing was sent", fields=["link_preview"])


def checked_setting(page, step: dict) -> str | None:
    """Which value of this choice the open window has checked, or None"""
    window = top_dialog(page)
    if window is None:  # 창이 닫힘: 값이 다른 것으로 다룸
        return None
    checked = window.evaluate(CHECKED_OPTION_SCRIPT)["checked"]
    return next((value for value, labels in step["options"].items() if checked in [label.lower() for label in labels]), None)


def pick_setting(page, step: dict, values: dict) -> str | None:
    """Choose the value; returns the one that was checked before"""
    wanted = values[step["param"]]
    current = checked_setting(page, step)
    if current == wanted:
        raise StepFailed("nothing_to_change", f"{step['param']} is already {wanted}; nothing was saved", step=step["id"])
    if not top_dialog(page).evaluate(PICK_OPTION_SCRIPT, step["options"][wanted]):
        raise StepFailed("option_not_found", f"{step['param']}: {wanted} is not offered", step=step["id"])
    page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)
    return current


def setting_saved(page, plan: dict) -> bool:
    """Load the page again, open the same window, read the checked value, close it without saving"""
    menu, open_window, pick = (next(s for s in plan["steps"] if s["do"] == do) for do in ("open_post_menu", "click", "pick_setting"))
    try:
        page.wait_for_timeout(OWN_POST_SETTLE_MILLISECONDS)  # 저장 요청이 끝날 시간
        page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
        check_login(page)
        open_post_menu(page, menu, plan["values"])
        button, _ = find_one(page, open_window)
        button.click()
        page.wait_for_timeout(MENU_SETTLE_MILLISECONDS)
        is_saved = checked_setting(page, pick) == plan["values"][pick["param"]]
        for close in buttons_named(scope_of(page), pick["close_names"])[:1]:
            close.click()
    except Exception:  # 다시 읽지 못함 > 확인 안 됨
        return False
    return is_saved
