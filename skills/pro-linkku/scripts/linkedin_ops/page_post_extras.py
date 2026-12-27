"""Removing the link card from a new post, and who can comment on a published one. browser.py appends this file to page_engine.py.
Labels read on the real site (English, 2026-12-27); neither was saved there"""


def card_buttons(page, names: list[str]) -> list:
    """The card's own Dismiss; the composer's close button has the same name and data-dialog-dismiss"""
    return [button for button in buttons_named(scope_of(page), names) if button.get_attribute("data-dialog-dismiss") is None]


def remove_card(page, step: dict) -> None:
    deadline = time.time() + LINK_CARD_SECONDS
    while len(card_buttons(page, step["names"])) != 1:
        if time.time() > deadline:
            raise StepFailed("not_found", "no link card appeared to remove; nothing was sent", step=step["id"])
        page.wait_for_timeout(PROOF_POLL_MILLISECONDS)
    card_buttons(page, step["names"])[0].click()
    page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)
    if card_buttons(page, step["names"]):
        raise StepFailed("values_differ", "the link card is still there; nothing was sent", fields=["link_preview"])


def checked_setting(page, step: dict) -> str | None:
    """Which value of this choice the open window has checked, or None"""
    checked = top_dialog(page).evaluate(CHECKED_OPTION_SCRIPT)["checked"]
    return next((value for value, labels in step["options"].items() if checked in [label.lower() for label in labels]), None)


def pick_setting(page, step: dict, values: dict) -> None:
    wanted = values[step["param"]]
    if checked_setting(page, step) == wanted:
        raise StepFailed("nothing_to_change", f"{step['param']} is already {wanted}; nothing was saved", step=step["id"])
    if not top_dialog(page).evaluate(PICK_OPTION_SCRIPT, step["options"][wanted]):
        raise StepFailed("option_not_found", f"{step['param']}: {wanted} is not offered", step=step["id"])
    page.wait_for_timeout(CLICK_SETTLE_MILLISECONDS)


def setting_saved(page, plan: dict) -> bool:
    """Open the same window again, read the checked value, close it without saving"""
    menu, open_window, pick = (next(s for s in plan["steps"] if s["do"] == do) for do in ("open_post_menu", "click", "pick_setting"))
    open_post_menu(page, menu, plan["values"])
    button, _ = find_one(page, open_window)
    button.click()
    page.wait_for_timeout(MENU_SETTLE_MILLISECONDS)
    is_saved = checked_setting(page, pick) == plan["values"][pick["param"]]
    for close in buttons_named(scope_of(page), pick["close_names"])[:1]:
        close.click()
    return is_saved
