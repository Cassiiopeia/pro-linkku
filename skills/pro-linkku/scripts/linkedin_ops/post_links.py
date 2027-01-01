"""Addresses in a post: LinkedIn turns them into its own short links, also inside a command"""
from __future__ import annotations

import re

# 도메인 끝말은 목록으로: llama.cpp, server.py 같은 파일 이름은 주소가 아님
BARE_ADDRESS = r"(?<![A-Za-z0-9@./-])(?:[A-Za-z0-9-]+\.)+(?:com|org|net|io|dev|ai|app|kr|me|gg|xyz|co)(?![A-Za-z0-9-])(?:/\S*)?"
LINK = re.compile(rf"https?://\S+|{BARE_ADDRESS}")
COMMAND_START = re.compile(r"^\s*(?:[$>#]\s*)?(?:sudo\s+)?(?:pi|omp|npm|npx|pnpm|yarn|bun|bunx|pip|pipx|uv|uvx|git|gh|curl|wget|brew|docker|ssh|scp|go|cargo|claude|codex|gemini)\s+\S")
GLUED_PREFIX = re.compile(r"(?:git|ssh|npm|github|docker|pip)\+?:$")


def commands_with_links(text: str) -> list[str]:
    """Lines a reader would copy as a command, with an address LinkedIn rewrites: the published line no longer works"""
    found = []
    for line in text.splitlines():
        links = list(LINK.finditer(line))
        # 글 속의 주소는 링크가 되어도 됨. 명령으로 시작하는 줄이나 "git:" 에 붙은 주소만
        is_sentence = re.search("[가-힣]", line) is not None
        if links and ((COMMAND_START.match(line) and not is_sentence) or any(GLUED_PREFIX.search(line[:link.start()]) for link in links)):
            found.append(line.strip())
    return found


COMMAND_NOTE = ("LinkedIn turns the address in this line into a short link, so the published command cannot be copied: {line} "
                "(say so before the yes; better: a form without a domain such as github:user/repo, a picture of the command, or the link to the page that has it)")
