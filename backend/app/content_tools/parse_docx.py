"""Parse native .docx guidelines (QĐ 2760, QĐ 5904, QĐ 5642) into the common document model.

Handles: heading styles or bold numbered headings (any mix of I./A./B1./C.1./1./1.1.),
centred all-caps parts and PHỤ LỤC appendices, front matter, tables of contents and
editorial lists and reference lists (dropped), bold-prefix headings, grouped lists, GFM tables with merged
cells, single-cell boxes, formulas, cross-references to appendices, and figures
(both DrawingML and legacy VML images). Sources converted from PDF (needs_unwrap) first get
their hard-wrapped lines joined and their flattened tables collected (see unwrap.py).
"""

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.table import Table
from docx.text.paragraph import Paragraph

from .model import Block, Loc, ParsedDoc, make_anchor
from .numbering import LEGAL_RANK, LegalHeading, parse_legal, parse_numbering
from .sections import Heading, SectionStack
from .unwrap import should_join, table_runs
from .sources import Source, nfc_fold

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
VML_IMAGE = "{urn:schemas-microsoft-com:vml}imagedata"

FRONT_MATTER = "Quyết định ban hành"
MIN_FIGURE_BYTES = 2048  # smaller images are bullet glyphs / arrows
MAX_HEADING_CHARS = 200

DROP_SECTIONS = re.compile(
    r"^(MỤC LỤC|DANH SÁCH BAN BIÊN SOẠN|BAN BIÊN SOẠN|THAM GIA BIÊN SOẠN|TÀI LIỆU THAM KHẢO)")
BOILERPLATE = [
    re.compile(r"^\(Ban hành kèm theo Quyết định"),
    re.compile(r"^[A-Z][a-z]{2} \d{1,2}, \d{4} · @\S+$"),  # docs export byline
]
# Structured sources only: lists of tables/figures and abbreviations are not content either.
TOC_START = re.compile(r"^(MỤC LỤC|DANH MỤC (?:CÁC )?(?:BẢNG|HÌNH|SƠ ĐỒ|BIỂU ĐỒ))")
DROP_STRUCTURED = re.compile(r"^(?:DANH MỤC )?(?:CÁC |BẢNG )?(?:CHỮ|TỪ) VIẾT TẮT")
LIST_ITEM = re.compile(r"^(?:(?P<bullet>[-•–−*])|(?P<sub>\+)|(?P<label>[a-zđ]\)|\d+\)|\d+\.))\s+(?P<rest>.+)$")
APPENDIX_REF = re.compile(r"(?i)phụ lục\s+(\d+(?:\.\d+)*)")


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\xa0", " ").replace("\t", " ")
    text = text.replace("\uf0b7", "•")  # Symbol-font bullet
    return re.sub(r"\s+", " ", text).strip()


def is_caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) / len(letters) >= 0.9


@dataclass
class Para:
    text: str
    style: str
    all_bold: bool
    bold_prefix: str  # leading bold text (raw, unnormalised)
    raw: str  # concatenated run text, aligned with bold_prefix
    centered: bool
    image_rids: list[str]
    toc_like: bool = False  # a table-of-contents line: TOC style, or text ending in leader + page number

    @classmethod
    def read(cls, p: Paragraph, label: str | None = None) -> "Para":
        style_bold = bool(p.style is not None and p.style.font.bold)
        runs = list(p.runs)
        bold = [r.bold if r.bold is not None else style_bold for r in runs]
        texty = [b for r, b in zip(runs, bold) if r.text.strip()]
        prefix = []
        for r, b in zip(runs, bold):
            if not b and r.text.strip():
                break
            prefix.append(r.text)
        rids = [el.get(f"{R}embed") for el in p._p.iter(BLIP)]
        rids += [el.get(f"{R}id") for el in p._p.iter(VML_IMAGE)]
        align = p.alignment if p.alignment is not None else p.paragraph_format.alignment
        style = p.style.name if p.style is not None else ""
        raw = "".join(r.text for r in runs)
        text = clean(p.text)
        prefix_text = "".join(prefix)
        if label and text:
            # The number belongs to the heading: "2.1.1." + bold "Ca bệnh nghi ngờ" is a bold heading.
            text = f"{label} {text}"
            raw = f"{label} {raw}"
            if prefix_text.strip():
                prefix_text = f"{label} {prefix_text}"
        return cls(text=text, style=style,
                   all_bold=bool(texty) and all(texty), bold_prefix=prefix_text,
                   raw=raw, centered=align == WD_ALIGN_PARAGRAPH.CENTER,
                   image_rids=[r for r in rids if r],
                   toc_like=style.lower().startswith("toc") or bool(TOC_LINE.search(p.text)))

    @property
    def is_caps_title(self) -> bool:
        return self.centered and self.all_bold and is_caps(self.text)

    @property
    def is_plain_line(self) -> bool:
        """A body line that may be hard-wrapped or a flattened table cell."""
        if self.image_rids or not self.text:
            return False
        if self.style.startswith("Heading"):  # PDF conversion styled a wrapped tail "2, 3 (D1)."
            head = self.text[0]
            return (head.islower() or head.isdigit()) and parse_numbering(self.text) is None
        return self.style == "Normal" and not self.all_bold

    def joined(self, other: "Para") -> "Para":
        return Para(text=f"{self.text} {other.text}", style=self.style, all_bold=False,
                    bold_prefix=self.bold_prefix, raw=f"{self.raw} {other.raw}",
                    centered=self.centered, image_rids=[])


_ROMAN_VALUES = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                 (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


def _roman(n: int) -> str:
    out = ""
    for value, letters in _ROMAN_VALUES:
        while n >= value:
            out, n = out + letters, n - value
    return out


def _format_number(n: int, fmt: str) -> str:
    if fmt == "upperRoman":
        return _roman(n)
    if fmt == "lowerRoman":
        return _roman(n).lower()
    if fmt in ("upperLetter", "lowerLetter"):
        letter = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[(n - 1) % 26] * ((n - 1) // 26 + 1)
        return letter if fmt == "upperLetter" else letter.lower()
    if fmt == "decimalZero":
        return f"{n:02d}"
    return str(n)


class WordNumbering:
    """Word's automatic list numbers, which python-docx leaves out of paragraph text.

    Counts per abstract list in document order, as Word does: a level restarts after a shallower
    level of the same list, and a w:startOverride restarts it the first time its w:num is used.
    Bullets become "-" so they read as list items; formats Word draws as pictures are left out.
    """

    def __init__(self, doc):
        try:
            root = doc.part.numbering_part.element
        except (KeyError, NotImplementedError):
            root = None
        self.levels: dict[str, dict[int, dict]] = {}
        self.nums: dict[str, tuple[str, dict[int, int]]] = {}
        self.counters: dict[str, dict[int, int]] = {}
        self.started: set[str] = set()
        self.styles = doc.styles
        if root is None:
            return
        for absnum in root.iter(f"{W}abstractNum"):
            levels = {}
            for lvl in absnum.iter(f"{W}lvl"):
                get = lambda tag: (el.get(f"{W}val") if (el := lvl.find(f"{W}{tag}")) is not None else None)
                levels[int(lvl.get(f"{W}ilvl"))] = {"start": int(get("start") or 1), "fmt": get("numFmt") or "decimal",
                                                    "text": get("lvlText") or "", "legal": lvl.find(f"{W}isLgl") is not None}
            self.levels[absnum.get(f"{W}abstractNumId")] = levels
        for num in root.iter(f"{W}num"):
            absid = num.find(f"{W}abstractNumId")
            overrides = {int(o.get(f"{W}ilvl")): int(s.get(f"{W}val")) for o in num.iter(f"{W}lvlOverride")
                         if (s := o.find(f"{W}startOverride")) is not None}
            if absid is not None:
                self.nums[num.get(f"{W}numId")] = (absid.get(f"{W}val"), overrides)

    def _num_pr(self, p: Paragraph):
        ppr = p._p.pPr
        if ppr is not None and ppr.numPr is not None:
            npr = ppr.numPr
            return (npr.numId.val if npr.numId is not None else None,
                    npr.ilvl.val if npr.ilvl is not None else 0)
        style = p.style
        while style is not None:
            sppr = style.element.pPr
            if sppr is not None and sppr.numPr is not None and sppr.numPr.numId is not None:
                ilvl = sppr.numPr.ilvl
                return sppr.numPr.numId.val, ilvl.val if ilvl is not None else 0
            style = style.base_style
        return None, 0

    def label(self, p: Paragraph) -> str | None:
        num_id, ilvl = self._num_pr(p)
        if num_id is None or str(num_id) not in self.nums:
            return None
        absid, overrides = self.nums[str(num_id)]
        levels = self.levels.get(absid, {})
        if ilvl not in levels:
            return None
        counts = self.counters.setdefault(absid, {})
        if str(num_id) not in self.started:
            self.started.add(str(num_id))
            for level, start in overrides.items():
                counts[level] = start - 1
        counts[ilvl] = counts.get(ilvl, levels[ilvl]["start"] - 1) + 1
        for deeper in [k for k in counts if k > ilvl]:
            del counts[deeper]
        lvl = levels[ilvl]
        if lvl["fmt"] == "bullet":
            return "-"
        if lvl["fmt"] == "none" or not lvl["text"]:
            return None

        def number(match):
            level = int(match.group(1)) - 1
            n = counts.get(level, levels.get(level, {"start": 1})["start"])
            fmt = "decimal" if lvl["legal"] else levels.get(level, lvl)["fmt"]
            return _format_number(n, fmt)
        text = re.sub(r"%(\d)", number, lvl["text"]).strip()
        return text or None


TOC_LINE = re.compile(r"(?:\t|\.{4,}|…{2,}|_{4,})\s*\d{1,4}\s*$")


@dataclass
class FlatRun:
    """Consecutive one-cell-per-line paragraphs of a table flattened by PDF conversion."""
    lines: list[str]


def unwrap(items: list) -> list:
    """Join hard-wrapped Paras and collect flattened-table runs into FlatRuns. A styled heading
    also absorbs its wrapped tail ("5.3. … sang vùng" + "khác, đặc biệt …"), but only a tail
    starting lowercase, since body text after a heading starts with a capital."""
    items = [it for it in items if not (isinstance(it, Para) and not it.text and not it.image_rids)]
    plain = [it.text if isinstance(it, Para) and it.is_plain_line else None for it in items]
    runs = dict(table_runs(plain))
    out: list = []
    tail = None  # last physical line of out[-1] while it is a joinable Para
    tail_is_heading = False
    i = 0
    while i < len(items):
        if i in runs:
            out.append(FlatRun(lines=plain[i:runs[i]]))
            tail, i = None, runs[i]
            continue
        line = plain[i]
        if line is not None and tail is not None and should_join(tail, line) \
                and (not tail_is_heading or line[0].islower()):
            out[-1] = out[-1].joined(items[i])
            tail = line
        else:
            out.append(items[i])
            tail_is_heading = (line is None and isinstance(items[i], Para)
                               and items[i].style.startswith("Heading"))
            tail = items[i].text if tail_is_heading else line
        i += 1
    return out


@dataclass
class _Builder:
    source: Source
    figures_dir: Path
    blocks: list[Block] = field(default_factory=list)
    stack: SectionStack = field(default_factory=SectionStack)
    mode: str = "front"  # front | body | drop | toc
    drop_level: int | None = None  # heading-style level of a dropped section; deeper ones stay dropped
    caps_buf: list[str] = field(default_factory=list)
    pending_pl: str | None = None  # "8" while collecting a PHỤ LỤC title
    list_buf: list[str] = field(default_factory=list)
    anchor: str = make_anchor([FRONT_MATTER])
    used_anchors: set[str] = field(default_factory=set)
    figure_count: dict[str, int] = field(default_factory=dict)
    pending_legal: LegalHeading | None = None  # "Chương II" waiting for its title on the next line
    toc_seen: set[str] = field(default_factory=set)  # headings listed by the table of contents
    toc_lines: int = 0
    toc_last: Para | None = None

    @staticmethod
    def toc_key(text: str, legal: LegalHeading | None = None) -> str:
        text = TOC_LINE.sub("", text).strip()
        if legal is not None:
            return legal.head.casefold()
        if n := parse_numbering(text):
            return f"{n.family}:{n.token}"
        return " ".join(re.findall(r"\w+", text.casefold())[:6])

    def in_toc(self, para: Para, related_parts) -> bool:
        """Inside a table of contents (or a list of tables/figures): True if the line was consumed.

        Contents pages here may carry no page numbers and no formatting, so their lines read like
        headings. The contents end at a heading seen a second time, or at the first long paragraph,
        in which case the heading line just before it is the real one. A contents page that never
        ends is left after a while rather than swallowing the text.
        """
        self.toc_lines += 1
        text = TOC_LINE.sub("", para.text).strip()
        if not text:
            return not para.image_rids
        legal = parse_legal(text, self.source.heading_words) if self.source.heading_words else None
        looks_heading = bool(legal) or para.style.startswith("Heading") or para.is_caps_title or (
            para.all_bold and len(text) <= MAX_HEADING_CHARS)
        key = self.toc_key(text, legal)
        if self.toc_lines > max(60, 3 * len(self.toc_seen)) or (looks_heading and key in self.toc_seen):
            self.mode, self.toc_seen, self.toc_last = "body", set(), None
            return False
        if looks_heading or para.toc_like or len(text) < 120:
            self.toc_seen.add(key)
            if looks_heading and not para.toc_like:
                self.toc_last = para
            return True
        last, self.mode, self.toc_seen, self.toc_last = self.toc_last, "body", set(), None
        if last is not None:
            self.paragraph(last, related_parts)
        return False

    @property
    def structured(self) -> bool:
        """Sources configured with heading words or Word numbering (the 05/12/2026 additions)."""
        return bool(self.source.heading_words or self.source.word_numbering)

    def open_legal(self, legal: LegalHeading, title: str = "") -> None:
        text = f"{legal.head}. {title}" if legal.family == "dieu" and title else \
            f"{legal.head}: {title}" if title else legal.head
        self.open_heading(Heading(text=text, family=legal.family, depth=0))

    def flush_legal(self) -> None:
        if self.pending_legal is not None:
            legal, self.pending_legal = self.pending_legal, None
            self.open_legal(legal)

    def legal(self, para: Para) -> bool:
        """Open a Phần/Chương/Mục/Điều/Bài section; return True if the paragraph was consumed."""
        text = para.text
        if self.pending_legal is not None:
            # "Chương II" on one line, "HƯỚNG DẪN SỬ DỤNG THUỐC" on the next: one heading.
            if (len(text) <= MAX_HEADING_CHARS and (is_caps(text) or para.all_bold) and not para.image_rids
                    and parse_numbering(text) is None and parse_legal(text, self.source.heading_words) is None):
                legal, self.pending_legal = self.pending_legal, None
                self.open_legal(legal, text.rstrip(":").strip())
                return True
            self.flush_legal()
        if not self.source.heading_words or not (legal := parse_legal(text, self.source.heading_words)):
            return False
        self.flush_caps()
        if not legal.title:
            self.flush_list()
            self.pending_legal = legal
            return True
        if len(legal.title) <= MAX_HEADING_CHARS and (legal.family != "dieu" or (
                len(legal.title) <= 150 and not legal.title.endswith((".", ":", ";")))):
            self.open_legal(legal, legal.title.rstrip(":").strip())
            return True
        # "Điều 1. Nay ban hành …": the article number heads the section, the sentence is its text.
        self.open_legal(legal)
        self.emit_text(legal.title)
        return True

    # --- section handling -------------------------------------------------------------
    def path(self) -> list[str]:
        return [FRONT_MATTER] if self.mode == "front" else self.stack.path()

    def loc(self) -> Loc:
        return Loc(section_path=self.path(), anchor=self.anchor)

    def is_title(self, text: str) -> bool:
        t, h = nfc_fold(self.source.title), nfc_fold(text)
        return t in h or (h in t and len(h) >= 0.6 * len(t))

    def open_heading(self, heading: Heading, transparent: bool = False) -> None:
        self.flush_list()
        self.mode, self.drop_level = "body", None
        self.stack.push(heading, transparent=transparent)
        anchor = make_anchor(self.stack.path())
        if not transparent:
            base, n = anchor, 2
            while anchor in self.used_anchors:
                anchor, n = f"{base}~{n}", n + 1
            self.used_anchors.add(anchor)
        self.anchor = anchor
        if not transparent:
            self.blocks.append(Block(kind="heading", text=heading.text, loc=self.loc()))

    def flush_caps(self) -> None:
        if self.pending_pl is None and not self.caps_buf:
            return
        title = " ".join(self.caps_buf)
        pl, self.pending_pl, self.caps_buf = self.pending_pl, None, []
        if pl is not None:
            text = f"Phụ lục {pl}: {title}" if title else f"Phụ lục {pl}"
            self.open_heading(Heading(text=text, family="pl", depth=0))
        elif DROP_SECTIONS.match(title.upper()):  # before is_title: "BAN BIÊN SOẠN “<title>”"
            self.flush_list()
            self.mode, self.drop_level = "drop", None
        elif self.is_title(title):
            self.open_heading(Heading(text=title, family="part", depth=0), transparent=True)
        elif self.mode == "front":
            self.emit_text(f"**{title}**")
        elif self.structured and re.match(r"(?i)phụ lục\b", title):
            # A bare "PHỤ LỤC" after the last article starts the appendices, not a part of that article.
            self.open_heading(Heading(text=title, family="pl", depth=0))
        elif self.stack.entries and (self.stack.entries[0].family == "pl" or self.structured and any(
                h.family in LEGAL_RANK for h in self.stack.entries)):
            # A caps title inside an appendix or a chapter is a sub-section of it, not a new part.
            self.open_heading(Heading(text=title, family="caps", depth=1))
        else:
            self.open_heading(Heading(text=title, family="part", depth=0))

    # --- content ----------------------------------------------------------------------
    def emit(self, block: Block) -> None:
        if self.mode not in ("drop", "toc"):
            self.blocks.append(block)

    def emit_text(self, text: str) -> None:
        self.flush_list()
        refs = sorted({f"pl{n}" for n in APPENDIX_REF.findall(text)})
        self.emit(Block(kind="para", text=text, loc=self.loc(), refs=refs))

    def flush_list(self) -> None:
        if self.list_buf:
            text = "\n".join(self.list_buf)
            refs = sorted({f"pl{n}" for n in APPENDIX_REF.findall(text)})
            self.list_buf = []
            self.emit(Block(kind="list", text=text, loc=self.loc(), refs=refs))

    def add_list_item(self, line: str) -> None:
        if self.mode not in ("drop", "toc"):
            self.list_buf.append(line)

    # --- element handlers -------------------------------------------------------------
    def paragraph(self, para: Para, related_parts) -> None:
        if self.structured:
            upper = para.text.upper()
            if para.text and len(para.text) <= 60 and (
                    DROP_SECTIONS.match(upper) or TOC_START.match(upper) or DROP_STRUCTURED.match(upper)):
                # MỤC LỤC / TÀI LIỆU THAM KHẢO here are often neither centred nor bold.
                self.flush_legal()
                self.flush_caps()
                self.flush_list()
                self.mode, self.drop_level = ("toc" if TOC_START.match(upper) else "drop"), None
                self.toc_seen, self.toc_lines, self.toc_last = set(), 0, None
                return
            if self.mode == "toc" and self.in_toc(para, related_parts):
                return
            if para.toc_like and not para.image_rids:
                return
            # "1.1.Tình hình …" written without a space after the number.
            para.text = re.sub(r"^(\d+(?:\.\d+)+\.?)(?=[^\W\d_])", r"\1 ", para.text)
            if self.legal(para):
                for rid in para.image_rids:
                    self.figure(related_parts[rid])
                return
        text = para.text
        if para.is_caps_title and (n := parse_numbering(text)) and n.family == "pl":
            self.flush_caps()
            self.pending_pl = n.token.removeprefix("pl")
            return
        if para.is_caps_title and parse_numbering(text) is None and len(self.caps_buf) < 3:
            self.caps_buf.append(text)
            return
        self.flush_caps()

        if text and any(p.match(text) for p in BOILERPLATE):
            return
        if text and self.heading(para):
            pass
        elif text:
            self.body_text(para)
        for rid in para.image_rids:
            self.figure(related_parts[rid])

    def heading(self, para: Para) -> bool:
        """Open a section if the paragraph is a heading; return True if it was consumed."""
        text = para.text
        if self.structured and para.style.startswith("Heading") and not self.styled_heading(text):
            return False  # body text wearing a heading style
        if para.style.startswith("Heading"):
            level = int(re.sub(r"\D", "", para.style) or 1)
            if self.mode == "drop" and self.drop_level is not None and level > self.drop_level:
                return True  # e.g. each reference under TÀI LIỆU THAM KHẢO
            if DROP_SECTIONS.match(text.upper()):
                self.flush_list()
                self.mode, self.drop_level = "drop", level
            elif level == 1 and self.is_title(text):
                self.open_heading(Heading(text=text, family="part", depth=0), transparent=True)
            elif (n := parse_numbering(text)) and n.family != "pl":
                # PDF conversions style "BỆNH …" and its "1. ĐẠI CƯƠNG" alike; numbering decides.
                # Styled "Phụ lục" keeps its style level so the next "Phần" doesn't nest under it.
                self.open_heading(Heading(text=text, family=n.family, depth=n.depth,
                                          letter=n.letter, parts=n.parts))
            else:
                self.open_heading(Heading(text=text, family="style", depth=level))
            return True
        if self.mode == "drop" and self.drop_level is not None:
            return False
        if para.all_bold and len(text) <= MAX_HEADING_CHARS:
            candidate = text.rstrip(":").strip()
        elif para.bold_prefix.strip() and not para.all_bold:
            candidate = clean(para.bold_prefix).rstrip(":").strip()
        else:
            return False
        n = parse_numbering(candidate)
        if n is None or n.family == "pl":
            return False
        self.open_heading(Heading(text=candidate, family=n.family, depth=n.depth,
                                  letter=n.letter, parts=n.parts))
        if not para.all_bold:
            rest = clean(para.raw[len(para.bold_prefix):]).lstrip(":").strip()
            if rest:
                self.emit_text(rest)
        return True

    def styled_heading(self, text: str) -> bool:
        """Some sources style list items and sentences as Heading 1/2; a real heading is short and
        does not read like a sentence or a list item unless it carries a section number."""
        if parse_numbering(text) is not None or parse_legal(text, self.source.heading_words):
            return len(text) <= 150
        return len(text) <= 120 and not LIST_ITEM.match(text) and not text.endswith((".", ";", ",", ":"))

    def body_text(self, para: Para) -> None:
        text = para.text
        if para.style == "Code" and "\\" in text:
            self.flush_list()
            self.emit(Block(kind="formula", text=f"$${text}$$", loc=self.loc()))
            return
        if para.all_bold:  # bold labels ("* Những lưu ý…", "Lưu ý:") stay as bold paragraphs
            self.emit_text("**" + text.replace("*", "\\*") + "**")
            return
        if m := LIST_ITEM.match(text):
            rest = m.group("rest")
            if m.group("sub"):
                self.add_list_item(f"  - {rest}")
            elif m.group("label"):
                self.add_list_item(f"- {m.group('label')} {rest}")
            else:
                self.add_list_item(f"- {rest}")
            return
        if para.style.startswith("List"):
            self.add_list_item(f"- {text}")
            return
        self.emit_text(text)

    def flat_run(self, run: FlatRun) -> None:
        self.flush_caps()
        self.flush_list()
        self.emit(Block(kind="para", text="\n".join(run.lines), loc=self.loc(),
                        needs_review=["table_flattened"]))

    def figure(self, part) -> None:
        blob = part.blob
        if len(blob) < MIN_FIGURE_BYTES or self.mode != "body":
            return
        self.flush_list()
        n = self.figure_count[self.anchor] = self.figure_count.get(self.anchor, 0) + 1
        ext = Path(part.partname).suffix or ".png"
        name = f"{self.anchor.replace('/', '_')}-{n}{ext}"
        self.figures_dir.mkdir(parents=True, exist_ok=True)
        (self.figures_dir / name).write_bytes(blob)
        caption = self.path()[-1] if self.path() else self.source.title
        self.emit(Block(kind="figure", text=f"[Hình: {caption}]", loc=self.loc(),
                        figure_path=f"{self.figures_dir.name}/{name}", caption=caption))

    def table(self, table: Table) -> None:
        self.flush_legal()
        self.flush_caps()
        self.flush_list()
        if self.mode != "body":
            return
        rows = [[cell_text(c) for c in row.cells] for row in table.rows]
        rows = [r for r in rows if any(r)]
        if not rows:
            return
        caption = self.path()[-1] if self.path() else None
        if len(rows) == 1 and len(rows[0]) == 1 or all(len(set(r)) == 1 for r in rows):
            text = "\n\n".join(r[0] for r in rows).replace("<br>", "\n")
            self.emit(Block(kind="box", text=text.replace("\\|", "|"), loc=self.loc(), caption=caption))
            return
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
        lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        self.emit(Block(kind="table", text="\n".join(lines), loc=self.loc(), caption=caption))


def cell_text(cell) -> str:
    paras = [clean(p.text) for p in cell.paragraphs]
    return "<br>".join(p for p in paras if p).replace("|", "\\|")


def parse_docx(path: Path, source: Source, figures_dir: Path) -> ParsedDoc:
    doc = Document(str(path))
    related = doc.part.related_parts
    numbers = WordNumbering(doc) if source.word_numbering else None
    items = [Para.read(par := Paragraph(el, doc), numbers.label(par) if numbers else None)
             if el.tag == f"{W}p" else Table(el, doc)
             for el in doc.element.body.iterchildren() if el.tag in (f"{W}p", f"{W}tbl")]
    if source.needs_unwrap:
        items = unwrap(items)
    b = _Builder(source=source, figures_dir=figures_dir)
    for item in items:
        if isinstance(item, Para):
            b.paragraph(item, related)
        elif isinstance(item, FlatRun):
            b.flat_run(item)
        else:
            b.table(item)
    b.flush_legal()
    b.flush_caps()
    b.flush_list()
    return ParsedDoc(doc_id=source.doc_id, blocks=b.blocks)


def outline(doc: ParsedDoc) -> str:
    """Heading tree with per-section block counts, for eyeballing a parse."""
    lines = [f"# Outline: {doc.doc_id}", ""]
    counts: dict[str, dict[str, int]] = {}
    order: list[tuple[str, list[str]]] = []
    for blk in doc.blocks:
        a = blk.loc.anchor
        if a not in counts:
            counts[a] = {}
            order.append((a, blk.loc.section_path))
        if blk.kind != "heading":
            counts[a][blk.kind] = counts[a].get(blk.kind, 0) + 1
    for anchor, path in order:
        title = path[-1] if path else "(root)"
        stats = ", ".join(f"{k} {v}" for k, v in sorted(counts[anchor].items()))
        lines.append(f"{'  ' * (len(path) - 1)}- {title}  `{anchor}`" + (f"  ({stats})" if stats else ""))
    totals: dict[str, int] = {}
    for blk in doc.blocks:
        totals[blk.kind] = totals.get(blk.kind, 0) + 1
    lines += ["", "Totals: " + ", ".join(f"{k} {v}" for k, v in sorted(totals.items()))]
    return "\n".join(lines) + "\n"
