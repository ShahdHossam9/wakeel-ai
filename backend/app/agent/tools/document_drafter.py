"""أداة صياغة المستندات القانونية والتصدير بدعم RTL (Document Drafter Tool - Feature 2).

تنفذ المتطلبات الوظيفية في requirements.md (Feature 2) وtechnical.md (7.1 & 7.2):
- استخدام قوالب قانونية معتمدة في data/templates/legal_templates.json.
- إدراج المواد القانونية حصراً من قاعدة المعرفة عبر محرك CRAG والتحقق منها بـ verify_generated_citations.
- دعم التعديل التفاعلي بالمحادثة (مثل: 'خلي الصياغة أقوى'، 'ضيف بند للتعويض أو الظروف الطارئة').
- تصدير المستند بصيغة متوافقة مع Word (.doc RTL) وPDF/HTML جاهز للطباعة بالعربية دون كسر اتجاه النص أو الجداول.
"""

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Literal
from sqlalchemy.orm import Session

from backend.app.agent.guardrails import (
    CitationVerificationResult,
    detect_prompt_injection,
    verify_generated_citations,
)
from backend.app.config import settings
from backend.app.rag.crag import run_corrective_rag
from backend.app.schemas.legal_schema import CitationInfo


TemplateType = Literal["contract", "legal_notice", "defense_memo"]
ExportFormat = Literal["markdown", "word_doc_rtl", "printable_html_rtl"]

TEMPLATES_PATH = Path("data/templates/legal_templates.json")


@dataclass
class DraftedDocumentResult:
    """مخرجات صياغة المسودة القانونية الموثقة مع ملف التصدير."""

    template_type: TemplateType
    title: str
    country: str
    draft_markdown: str
    exported_content: str
    export_format: ExportFormat
    export_mime_type: str
    export_filename: str
    citations: list[CitationInfo] = field(default_factory=list)
    citation_verification: CitationVerificationResult | None = None
    disclaimer: str = settings.legal_disclaimer


def load_legal_templates() -> dict:
    """تحميل مكتبة القوالب القانونية المعتمدة من data/templates/legal_templates.json."""
    if TEMPLATES_PATH.exists():
        return json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))
    return {}


def draft_legal_document(
    db: Session,
    *,
    template_type: TemplateType,
    country: str = "EG",
    first_party: str,
    second_party: str,
    subject_and_facts: str,
    requests_or_terms: str,
    modification_instruction: str | None = None,
    export_format: ExportFormat = "word_doc_rtl",
) -> DraftedDocumentResult:
    """توليد مسودة مستند قانوني (عقد / إنذار / مذكرة دفاع) مبنية على القالب وموثقة من قاعدة المعرفة."""
    combined_input = f"{first_party} {second_party} {subject_and_facts} {requests_or_terms} {modification_instruction or ''}"
    if detect_prompt_injection(combined_input):
        raise ValueError(
            "تم إيقاف الصياغة بواسطة طبقة الحماية (Guardrail): المدخلات تحتوي على محاولة حقن أوامر (Prompt Injection)."
        )

    templates = load_legal_templates()
    tpl = templates.get(template_type, {
        "title": "مسودة مستند قانوني",
        "default_crag_query": "العقد شريعة المتعاقدين تنفيذ العقد بحسن نية فسخ العقد والتعويض",
    })

    # استرجاع المواد القانونية الحاكمة من قاعدة المعرفة عبر CRAG
    crag_query = f"{tpl.get('default_crag_query', '')} {subject_and_facts} {modification_instruction or ''}"
    crag_res = run_corrective_rag(
        db=db,
        query=crag_query,
        country=country,
        top_k=4,
    )
    retrieved_items = crag_res.results
    citations = [item.citation for item in retrieved_items]

    draft_md = _render_template_markdown(
        template_type=template_type,
        title=tpl.get("title", "مسودة مستند قانوني"),
        country=country,
        first_party=first_party,
        second_party=second_party,
        subject_and_facts=subject_and_facts,
        requests_or_terms=requests_or_terms,
        modification_instruction=modification_instruction,
        retrieved_items=retrieved_items,
    )

    # التحقق الصارم من أن كل مادة مذكورة في المسودة موجودة فعلاً في قاعدة المعرفة
    verification = verify_generated_citations(
        answer_text=draft_md,
        retrieved_items=retrieved_items,
        db=db,
    )
    final_md = verification.sanitized_answer

    exported_content, mime_type, filename = export_rtl_document(
        title=tpl.get("title", "مسودة مستند قانوني"),
        markdown_body=final_md,
        export_format=export_format,
        template_type=template_type,
    )

    return DraftedDocumentResult(
        template_type=template_type,
        title=tpl.get("title", "مسودة مستند قانوني"),
        country=country,
        draft_markdown=final_md,
        exported_content=exported_content,
        export_format=export_format,
        export_mime_type=mime_type,
        export_filename=filename,
        citations=citations,
        citation_verification=verification,
    )


def _render_template_markdown(
    *,
    template_type: TemplateType,
    title: str,
    country: str,
    first_party: str,
    second_party: str,
    subject_and_facts: str,
    requests_or_terms: str,
    modification_instruction: str | None,
    retrieved_items: list,
) -> str:
    """بناء المسودة القانونية بالهيكل الرسمي مع دمج المواد المسترجعة من CRAG وأي تعديلات مطلوبة."""
    stronger_tone = bool(
        modification_instruction
        and any(w in modification_instruction for w in ["أقوى", "اقوى", "شديدة", "حاسمة", "صارمة"])
    )
    add_compensation = bool(
        modification_instruction
        and any(w in modification_instruction for w in ["تعويض", "شرط جزائي", "غرامة"])
    )

    legal_basis_lines: list[str] = []
    for item in retrieved_items:
        cit = item.citation
        legal_basis_lines.append(
            f"- **{cit.law_title} رقم ({cit.official_number}) لسنة {cit.year} — المادة ({cit.article_number})** "
            f"[{cit.source_name} - Tier {cit.source_tier}]: «{item.article_text}»"
        )
    legal_basis_block = (
        "\n".join(legal_basis_lines)
        if legal_basis_lines
        else "- تخضع هذه المسودة للقواعد القانونية العامة السارية."
    )

    tone_prefix = (
        "ننبه تنبيهاً قاطعاً وحاسماً لا يقبل التأويل، ومع حفظ كافة الحقوق القانونية والقضائية:"
        if stronger_tone
        else "بموجب هذا المستند ووفقاً للأصول القانونية المرعية:"
    )

    extra_compensation_clause = ""
    if add_compensation:
        extra_compensation_clause = (
            "\n### بند إضافي (بناءً على طلب التعديل): التعويض وجبر الضرر\n"
            "يلتزم الطرف المخل بتعويض الطرف المضرور عن كافة الأضرار المباشرة والخسائر اللاحقة وما فاته من كسب، "
            "مع مراعاة الضوابط القانونية المقررة للتعويض الاتفاقي والقضائي.\n"
        )

    if template_type == "contract":
        return (
            f"# {title}\n\n"
            f"> **{settings.legal_disclaimer}**\n\n"
            f"### الديباجة والأطراف المتعاقدة\n"
            f"- **الطرف الأول:** {first_party}\n"
            f"- **الطرف الثاني:** {second_party}\n\n"
            f"### البند التمهيدي\n"
            f"{tone_prefix}\n{subject_and_facts}\n\n"
            f"### البند الأول: موضوع العقد والالتزامات الجوهرية\n"
            f"{requests_or_terms}\n\n"
            f"### البند الثاني: السند والأحكام القانونية المنطبقة (من قاعدة المعرفة)\n"
            f"{legal_basis_block}\n"
            f"{extra_compensation_clause}\n"
            f"### البند الختامي: التوقيعات\n"
            f"- توقيع الطرف الأول: `[يُستكمل بمعرفة المحامي]`\n"
            f"- توقيع الطرف الثاني: `[يُستكمل بمعرفة المحامي]`"
        )

    if template_type == "legal_notice":
        return (
            f"# {title}\n\n"
            f"> **{settings.legal_disclaimer}**\n\n"
            f"### بيانات الأطراف\n"
            f"- **المنذر (الطالب):** {first_party}\n"
            f"- **المنذر إليه (المعلن إليه):** {second_party}\n\n"
            f"### الموضوع والوقائع\n"
            f"{tone_prefix}\n{subject_and_facts}\n\n"
            f"### السند القانوني الموثق\n"
            f"{legal_basis_block}\n\n"
            f"### التكليف الرسمي والطلبات\n"
            f"{requests_or_terms}\n"
            f"{extra_compensation_clause}"
        )

    # defense_memo
    return (
        f"# {title}\n\n"
        f"> **{settings.legal_disclaimer}**\n\n"
        f"### بيانات الخصومة\n"
        f"- **مقدمة من دفاع:** {first_party}\n"
        f"- **ضد:** {second_party}\n\n"
        f"### أولاً: وجيز الوقائع\n"
        f"{subject_and_facts}\n\n"
        f"### ثانياً: الدفوع والسند القانوني الموثق\n"
        f"{tone_prefix}\n{legal_basis_block}\n"
        f"{extra_compensation_clause}\n"
        f"### ثالثاً: الطلبات الختامية\n"
        f"يلتمس الدفاع من عدالة المحكمة الموقرة الحكم بـ:\n{requests_or_terms}"
    )


def export_rtl_document(
    *,
    title: str,
    markdown_body: str,
    export_format: ExportFormat,
    template_type: str,
) -> tuple[str, str, str]:
    """تصدير المسودة القانونية بصيغة تدعم اللغة العربية واتجاه RTL بالكامل لبرنامجي Word وPDF."""
    if export_format == "markdown":
        return markdown_body, "text/markdown; charset=utf-8", f"{template_type}_draft.md"

    # تحويل فقرات الـ Markdown إلى HTML قانوني منسق باتجاه RTL كامل ومتوافق مع Microsoft Word والطباعة لـ PDF
    html_paragraphs: list[str] = []
    for line in markdown_body.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# "):
            html_paragraphs.append(f"<h1>{stripped[2:]}</h1>")
        elif stripped.startswith("### "):
            html_paragraphs.append(f"<h2>{stripped[4:]}</h2>")
        elif stripped.startswith("> "):
            html_paragraphs.append(f'<div class="disclaimer">{stripped[2:]}</div>')
        elif stripped.startswith("- "):
            html_paragraphs.append(f"<p class='bullet'>• {stripped[2:]}</p>")
        else:
            html_paragraphs.append(f"<p>{stripped}</p>")

    body_html = "\n    ".join(html_paragraphs)
    rtl_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8" />
  <title>{title}</title>
  <style>
    @page {{ size: A4; margin: 2.5cm; }}
    body {{
      direction: rtl;
      text-align: right;
      font-family: 'Traditional Arabic', 'Amiri', 'Cairo', 'Segoe UI', Tahoma, sans-serif;
      font-size: 16pt;
      line-height: 1.8;
      color: #1a1a1a;
    }}
    h1 {{
      text-align: center;
      font-size: 22pt;
      border-bottom: 2px solid #1e3a8a;
      padding-bottom: 10px;
      margin-bottom: 20px;
    }}
    h2 {{
      font-size: 18pt;
      color: #1e3a8a;
      margin-top: 18px;
      margin-bottom: 8px;
    }}
    .disclaimer {{
      background-color: #fef3c7;
      border-right: 4px solid #d97706;
      padding: 10px 14px;
      font-size: 13pt;
      margin-bottom: 20px;
    }}
    .bullet {{
      margin-right: 18px;
    }}
  </style>
</head>
<body>
  {body_html}
</body>
</html>"""

    if export_format == "word_doc_rtl":
        return rtl_html, "application/msword; charset=utf-8", f"{template_type}_draft.doc"

    return rtl_html, "text/html; charset=utf-8", f"{template_type}_draft_printable.html"

