"""Internal supplementary issues 55–64 as runtime competency codes NB-55 … NB-64.

The Content taxonomy adds issues the QĐ 51 blueprint does not list (epidemiology and biostatistics,
tetanus, severe skin infections, patient safety, safe medicine use, antimicrobial resistance and
post-COVID-19). Reviewed passages labelled with them may be published, but they are not core issues:
they get no core_issue row, no học phần and no blueprint weight, so the 54-issue exam blueprint,
coverage counts and dashboards are unchanged. They hang under the level-1 node NB, like FND.
"""
from app.db import run_sql

revision = "0030_internal_issue_nodes"
down_revision = "0029_teaching_profiles"

ISSUES = [
    (55, "Đo lường sức khỏe và bệnh tật trong quần thể"),
    (56, "Thiết kế nghiên cứu dịch tễ học và sai số"),
    (57, "Thống kê y sinh cơ bản"),
    (58, "Suy luận nhân quả, sàng tuyển và dịch tễ học lâm sàng"),
    (59, "Uốn ván"),
    (60, "Nhiễm trùng da và mô mềm nặng"),
    (61, "An toàn người bệnh và phòng ngừa sự cố y khoa"),
    (62, "Sử dụng thuốc an toàn, hợp lý trong cơ sở y tế"),
    (63, "Kháng kháng sinh và sử dụng kháng sinh có trách nhiệm"),
    (64, "Hội chứng sau nhiễm COVID-19"),
]


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def upgrade():
    rows = ",\n      ".join(f"('NB-{i}', 'NB', 2, {_quote(name + ' (bổ sung nội bộ)')}, 0, null)" for i, name in ISSUES)
    run_sql(f"""
    insert into competency_node(code, parent_code, level, name, blueprint_weight, core_issue_id)
    values ('NB', null, 1, 'Nội dung bổ sung nội bộ (không thuộc QĐ 51)', 0, null)
    on conflict (code) do nothing;
    insert into competency_node(code, parent_code, level, name, blueprint_weight, core_issue_id)
    values
      {rows}
    on conflict (code) do nothing;
    """)


def downgrade():
    run_sql("""
    delete from competency_node where parent_code = 'NB';
    delete from competency_node where code = 'NB';
    """)
