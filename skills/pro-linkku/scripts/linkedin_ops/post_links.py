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

MARKDOWN_MARK = re.compile(r"^\s*(?:```|#{1,4}\s|>\s)|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\(https?://", re.MULTILINE)
MARKDOWN_NOTE = "LinkedIn has no markdown: readers see the marks themselves ({found}); take them out"
# "llama.cpp의": 로그인하지 않은 사람의 화면에서는 주소로 읽혀 "llama.xn--cpp-yh0o" 가 됨
NAME_BEFORE_KOREAN = re.compile(r"(?<![A-Za-z0-9_.@/-])[A-Za-z][A-Za-z0-9_-]*\.[A-Za-z]{2,}[가-힣]+")
NAME_NOTE = ("a reader who is not signed in may see {found} as broken letters (xn--...): write it so that a space follows the name, "
             "with a word that reads well there")


def notes(text: str) -> list[tuple[str, str]]:
    """What LinkedIn will show differently from what is written > [(rule, note)]"""
    found = [("command_with_link", COMMAND_NOTE.format(line=line)) for line in commands_with_links(text)]
    if mark := MARKDOWN_MARK.search(text):
        found.append(("markdown", MARKDOWN_NOTE.format(found=mark.group(0).strip())))
    if names := list(dict.fromkeys(NAME_BEFORE_KOREAN.findall(text))):
        found.append(("name_breaks_signed_out", NAME_NOTE.format(found=", ".join(names[:3]))))
    return found
