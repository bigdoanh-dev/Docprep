"""Legal/textbook structure and Word numbering (sources added 05/12/2026), on synthetic Word files."""
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH

from app.content_tools.chunk import chunk_doc
from app.content_tools.numbering import parse_legal
from app.content_tools.parse_docx import parse_docx
from app.content_tools.rechunk import approx_tokens
from app.content_tools.sections import Heading, SectionStack
from app.content_tools.sources import Source

LONG = ("Cơ sở khám bệnh, chữa bệnh có trách nhiệm tổ chức thực hiện việc giám sát, phát hiện sớm và báo cáo "
        "trường hợp bệnh theo đúng quy định hiện hành của Bộ Y tế.")


def source(**kw):
    return Source(doc_id="thu", title="Thông tư thử", kind="primary", format="docx", citation="section", **kw)


def bold(doc, text, center=False):
    p = doc.add_paragraph()
    p.add_run(text).bold = True
    if center:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


def chunks(tmp_path, doc, src):
    path = tmp_path / "thu.docx"
    doc.save(path)
    parsed = parse_docx(path, src, tmp_path / "figures")
    return parsed, chunk_doc(parsed, src, approx_tokens)


def test_legal_words_parse_only_at_line_start():
    assert parse_legal("Chương II QUY ĐỊNH CHUNG", ["chuong"]).head == "Chương II"
    assert parse_legal("Điều 5. Báo cáo", ["dieu"]).title == "Báo cáo"
    assert parse_legal("Điều 5 của Luật này quy định", ["dieu"]) is None
    assert parse_legal("Phần thứ nhất: SỰ CẦN THIẾT", ["phan"]).head == "Phần thứ nhất"
    assert parse_legal("Phần lớn ca bệnh nhẹ", ["phan"]) is None
    assert parse_legal("MỤC LỤC", ["muc"]) is None
    assert parse_legal("Chương I", []) is None


def test_article_closes_the_previous_article_and_chapter_closes_everything():
    stack = SectionStack()
    for text, family in [("Chương I", "chuong"), ("Mục 1", "muc"), ("Điều 1", "dieu")]:
        stack.push(Heading(text=text, family=family, depth=0))
    stack.push(Heading.from_text("1. Đối tượng"))
    stack.push(Heading(text="Điều 2", family="dieu", depth=0))
    assert stack.path() == ["Chương I", "Mục 1", "Điều 2"]
    stack.push(Heading(text="Chương II", family="chuong", depth=0))
    assert stack.path() == ["Chương II"]


def test_circular_structure_without_bold_and_with_a_plain_contents_page(tmp_path):
    doc = Document()
    bold(doc, "THÔNG TƯ", center=True)
    doc.add_paragraph("Căn cứ Luật Phòng, chống bệnh truyền nhiễm ngày 21 tháng 11 năm 2007;")
    doc.add_paragraph("MỤC LỤC")
    doc.add_paragraph("Chương I QUY ĐỊNH CHUNG")  # contents line: no page number, no formatting
    doc.add_paragraph("Chương II TỔ CHỨC THỰC HIỆN")
    doc.add_paragraph("Chương I")
    bold(doc, "QUY ĐỊNH CHUNG", center=True)
    doc.add_paragraph("Điều 1. Phạm vi điều chỉnh")
    doc.add_paragraph(LONG)
    doc.add_paragraph("Điều 2. Một số từ ngữ trong Thông tư này được hiểu như sau:")
    doc.add_paragraph("Ổ dịch là nơi đang có người mắc bệnh truyền nhiễm.")
    doc.add_paragraph("Mục 1")
    bold(doc, "BỆNH TẢ")
    doc.add_paragraph("Điều 3. Xử lý ca bệnh")
    doc.add_paragraph(LONG)
    doc.add_paragraph("Chương II TỔ CHỨC THỰC HIỆN")
    doc.add_paragraph("Điều 4. Hiệu lực thi hành")
    doc.add_paragraph("Thông tư này có hiệu lực kể từ ngày ký ban hành.")
    parsed, rows = chunks(tmp_path, doc, source(heading_words=["chuong", "muc", "dieu"]))
    paths = [r.loc.section_path for r in rows]
    assert paths == [
        ["Chương I: QUY ĐỊNH CHUNG", "Điều 1. Phạm vi điều chỉnh"],
        ["Chương I: QUY ĐỊNH CHUNG", "Điều 2"],
        ["Chương I: QUY ĐỊNH CHUNG", "Mục 1: BỆNH TẢ", "Điều 3. Xử lý ca bệnh"],
        ["Chương II: TỔ CHỨC THỰC HIỆN", "Điều 4. Hiệu lực thi hành"],
    ]
    assert rows[1].text.startswith("Một số từ ngữ trong Thông tư này được hiểu như sau:")
    assert "Ổ dịch là nơi" in rows[1].text
    assert not any("Căn cứ" in r.text for r in rows)
    assert not any("~" in b.loc.anchor for b in parsed.blocks)  # the contents page opened no section


def test_same_file_without_the_new_settings_parses_as_before(tmp_path):
    doc = Document()
    doc.add_paragraph("Chương I")
    doc.add_paragraph("Điều 1. Phạm vi điều chỉnh")
    doc.add_paragraph(LONG)
    _, rows = chunks(tmp_path, doc, source())
    assert rows == []  # no heading recognised: all front matter, as for the earlier sources


def test_word_numbering_turns_auto_numbered_bold_lines_into_headings(tmp_path):
    doc = Document()
    bold(doc, "I. HƯỚNG DẪN GIÁM SÁT")
    heading = doc.add_paragraph(style="List Number")
    heading.add_run("Ca bệnh nghi ngờ").bold = True
    doc.add_paragraph("Người có sốt và yếu tố dịch tễ liên quan đến động vật gặm nhấm.")
    doc.add_paragraph("Lấy mẫu máu", style="List Bullet")
    _, rows = chunks(tmp_path, doc, source(word_numbering=True))
    assert rows[0].loc.section_path == ["I. HƯỚNG DẪN GIÁM SÁT", "1. Ca bệnh nghi ngờ"]
    assert "- Lấy mẫu máu" in rows[0].text


def test_body_text_styled_as_heading_stays_content(tmp_path):
    doc = Document()
    bold(doc, "2.2. Định nghĩa ổ dịch")
    doc.add_heading("Ổ dịch là khu vực ghi nhận ít nhất một trường hợp bệnh xác định, cụ thể như sau:", level=2)
    doc.add_heading("- Ghi nhận ≥ 01 ca bệnh xác định có yếu tố dịch tễ rõ ràng;", level=2)
    doc.add_heading("2.3. Giám sát", level=2)
    doc.add_paragraph(LONG)
    _, rows = chunks(tmp_path, doc, source(word_numbering=True))
    assert [r.loc.section_path for r in rows] == [["2.2. Định nghĩa ổ dịch"], ["2.3. Giám sát"]]
    assert "Ổ dịch là khu vực" in rows[0].text and "Ghi nhận ≥ 01 ca bệnh" in rows[0].text
