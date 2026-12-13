"""Source entries supplied by the YHDP registry, with explicit local file selection."""
import unicodedata
from typing import Literal

from pydantic import BaseModel


def nfc_fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


class Source(BaseModel):
    doc_id: str
    title: str
    issuer: str | None = None
    year: int | None = None
    kind: Literal["primary", "secondary", "textbook"]
    format: Literal["docx", "scan"]
    citation: Literal["section", "page"]
    strip_patterns: list[str] = []
    needs_unwrap: bool = False
    skip_sections: list[str] = []
    # Legal and textbook structure recognised from the words, bold or not: "Phần thứ nhất",
    # "Chương II", "Mục 1", "Điều 3.", "Bài 4". Off by default, so earlier sources parse as before.
    heading_words: list[Literal["phan", "chuong", "muc", "dieu", "bai"]] = []
    # Put Word's automatic list numbers ("2.1.1.", "a)", bullets) into the paragraph text.
    word_numbering: bool = False
