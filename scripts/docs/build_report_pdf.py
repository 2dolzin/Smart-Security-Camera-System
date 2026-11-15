"""결과보고서 PDF 를 만든다.

docs/REPORT.md 뒤에 docs/AI_USAGE.md 를 부록으로 붙여 docs/REPORT.pdf 로 저장한다.
필요 패키지: markdown, playwright(chromium)

    python scripts/docs/build_report_pdf.py
"""
import re
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

DOCS = Path(__file__).resolve().parents[2] / "docs"

CSS = """
@page { size: A4; margin: 20mm 18mm; }
body { font-family: "Noto Sans CJK KR", "Noto Sans KR", sans-serif; font-size: 10.5pt; line-height: 1.65; color: #1c1c1c; }
h1 { font-size: 21pt; margin: 0 0 10pt; }
h2 { font-size: 15pt; margin: 22pt 0 8pt; padding-bottom: 4pt; border-bottom: 1px solid #999; break-after: avoid; }
h3 { font-size: 12pt; margin: 16pt 0 6pt; break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0 12pt; font-size: 9.5pt; break-inside: auto; }
tr { break-inside: avoid; }
th, td { border: 1px solid #b5b5b5; padding: 4pt 6pt; text-align: left; vertical-align: top; }
th { background: #eeeeee; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 9pt; background: #f2f2f2; padding: 0 2pt; }
pre { background: #f2f2f2; padding: 8pt; font-size: 8.5pt; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; }
img { max-width: 100%; }
td img { width: 100%; }
blockquote { margin: 8pt 0; padding: 2pt 10pt; border-left: 3px solid #999; color: #444; }
hr { border: 0; border-top: 1px solid #ccc; margin: 14pt 0; }
a { color: inherit; text-decoration: none; }
.appendix { break-before: page; }
"""


def to_html(md_text: str) -> str:
    return markdown.markdown(md_text, extensions=["tables", "fenced_code", "sane_lists"])


def main():
    report = (DOCS / "REPORT.md").read_text(encoding="utf-8")
    usage = (DOCS / "AI_USAGE.md").read_text(encoding="utf-8")
    # 부록으로 붙이므로 본문의 파일 링크 문구를 부록 안내로 바꾸고, 부록 제목을 한 단계 내린다.
    report = report.replace("[AI 활용보고서](AI_USAGE.md)에", "이 문서 끝의 「부록: AI 코딩 도구 활용보고서」에")
    usage = re.sub(r"^# AI 코딩 도구 활용보고서", "# 부록: AI 코딩 도구 활용보고서", usage, flags=re.M)
    html = (
        f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><base href='{DOCS.as_uri()}/'>"
        f"<style>{CSS}</style></head><body>{to_html(report)}"
        f"<div class='appendix'>{to_html(usage)}</div></body></html>"
    )
    tmp = DOCS / "_report_tmp.html"
    tmp.write_text(html, encoding="utf-8")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(tmp.as_uri(), wait_until="networkidle")
            page.pdf(path=str(DOCS / "REPORT.pdf"), format="A4", print_background=True,
                     display_header_footer=True, header_template="<span></span>",
                     footer_template="<div style='font-size:8pt;width:100%;text-align:center;color:#666'>"
                                     "<span class='pageNumber'></span> / <span class='totalPages'></span></div>")
            browser.close()
    finally:
        tmp.unlink(missing_ok=True)
    print("저장:", DOCS / "REPORT.pdf")


if __name__ == "__main__":
    main()
