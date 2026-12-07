"""Heading numbering schemes used in Vietnamese MOH guidelines.

Families: `pl` (PHỤ LỤC N), `roman` (I., IV.), `letter` (A., B1., C.1., C.2.5.1.),
`num` (1., 2.3, 3.1.2.). Depth is the nesting level within a family.
"""

import re
from dataclasses import dataclass

_PL = re.compile(r"^(?:PHỤ LỤC|Phụ lục)\s+(\d+(?:\.\d+)*)(?=[\s:.]|$)")
_ROMAN = re.compile(r"^([IVX]+)\.?(?=\s|$)")
_VALID_ROMAN = re.compile(r"^(X{0,3})(IX|IV|V?I{0,3})$")
# Letter + digits ("B1", "C.1", "C1.1", "C.2.4"), or a bare letter that must end in a dot ("A.").
_LETTER = re.compile(r"^(?:([A-Z])\.?(\d+(?:\.\d+)*)\.?|([A-Z])\.)(?=\s|$)")
_NUM = re.compile(r"^(\d+(?:\.\d+)*)\.?(?=\s|$)")


@dataclass(frozen=True)
class Numbering:
    family: str  # pl | roman | letter | num
    token: str  # anchor token, e.g. "IV", "C.1", "2.3", "pl8"
    depth: int
    letter: str | None = None
    parts: tuple[int, ...] = ()


# Structural words of laws, circulars and textbooks, outermost first. A heading of one of these
# closes every open heading of the same or a deeper rank (see sections.SectionStack).
LEGAL_RANK = {"phan": 0, "chuong": 1, "bai": 1, "muc": 2, "dieu": 3}
_SEP = r"\s*[:.\-–]?\s*"
_LEGAL = {
    "phan": re.compile(r"^(?P<head>(?:PHẦN|Phần)\s+(?:THỨ\s+[^\s:.]+|thứ\s+[^\s:.]+|[IVX]+|\d+))" + _SEP + r"(?P<title>.*)$"),
    "chuong": re.compile(r"^(?P<head>(?:CHƯƠNG|Chương)\s+(?:[IVXL]+|\d+))\b" + _SEP + r"(?P<title>.*)$"),
    "bai": re.compile(r"^(?P<head>(?:BÀI|Bài)\s+\d+)\b" + _SEP + r"(?P<title>.*)$"),
    "muc": re.compile(r"^(?P<head>(?:MỤC|Mục)\s+(?:\d+|[IVX]+))\b" + _SEP + r"(?P<title>.*)$"),
    # "Điều 5." but not a sentence that mentions "Điều 5 của Luật …".
    "dieu": re.compile(r"^(?P<head>Điều\s+\d+[a-z]?)\s*[.:]\s*(?P<title>.*)$"),
}


@dataclass(frozen=True)
class LegalHeading:
    family: str  # phan | chuong | bai | muc | dieu
    head: str    # "Chương II", "Điều 3"
    title: str   # text after the number on the same line, possibly empty


def parse_legal(text: str, families) -> LegalHeading | None:
    text = text.strip()
    for family in families:
        if m := _LEGAL[family].match(text):
            return LegalHeading(family, m.group("head"), m.group("title").strip())
    return None


def parse_numbering(text: str) -> Numbering | None:
    text = text.strip()
    if m := _PL.match(text):
        return Numbering("pl", f"pl{m.group(1)}", 0)
    if (m := _ROMAN.match(text)) and _VALID_ROMAN.match(m.group(1)):
        return Numbering("roman", m.group(1), 1)
    if m := _LETTER.match(text):
        if m.group(3):
            return Numbering("letter", m.group(3), 1, letter=m.group(3))
        parts = tuple(int(x) for x in m.group(2).split("."))
        token = text[: m.end()].rstrip(".")
        return Numbering("letter", token, 1 + len(parts), letter=m.group(1), parts=parts)
    if m := _NUM.match(text):
        parts = tuple(int(x) for x in m.group(1).split("."))
        return Numbering("num", m.group(1), len(parts), parts=parts)
    return None
