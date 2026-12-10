"""منسق الوكيل القانوني الذكي (Wakeel AI Agent Orchestrator) مع طبقة عزل الـ LLM والحماية.

يطبق هذا المنسق متطلبات:
- technical.md (1.1): RAG/CRAG إجباري + طبقة Citation Verification بعد التوليد + الامتناع عند غياب المصدر.
- technical.md (4.1 & 4.2): اختيار الأداة المناسبة، حد أقصى لعدد الخطوات (max_steps)، وتسجيل كل خطوة (Audit Trail).
- technical.md (4.4 & 5.2): فحص Prompt Injection وإخفاء البيانات الشخصية الحساسة (PII Masking).
- technical.md (القسم 9): عزل التعامل مع الـ LLM في طبقة موحدة (LLMClient) لسهولة التبديل أو الاختبار المحلي.
"""

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from sqlalchemy.orm import Session

from backend.app.agent.guardrails import (
    CitationVerificationResult,
    detect_prompt_injection,
    mask_pii_text,
    verify_generated_citations,
)
from backend.app.agent.tools.legal_search import (
    LegalSearchToolOutput,
    execute_legal_search_tool,
)
from backend.app.config import settings
from backend.app.schemas.legal_schema import CitationInfo, LegalSearchResultItem


PROMPTS_DIR = Path(__file__).parent / "prompts"


@dataclass
class AgentStepTrace:
    """توثيق خطوة واحدة من خطوات تفكير وتنفيذ الـ Agent (Audit Trail - technical.md 8.3)."""

    step_number: int
    action: str
    detail: str
    status: str = "completed"


@dataclass
class AgentResponse:
    """المخرج النهائي الموثق للـ Agent Orchestrator."""

    query: str
    sanitized_query: str
    selected_tool: str
    can_answer: bool
    answer: str
    crag_initial_state: str
    crag_final_state: str
    corrective_action_taken: str
    confidence: float
    citations: list[CitationInfo] = field(default_factory=list)
    results: list[LegalSearchResultItem] = field(default_factory=list)
    citation_verification: CitationVerificationResult | None = None
    prompt_injection_detected: bool = False
    trace_steps: list[AgentStepTrace] = field(default_factory=list)
    model_used: str = "grounded-crag-synthesizer-v1"
    prompt_version: str = "system-v1.0"
    disclaimer: str = settings.legal_disclaimer


def load_prompt_file(filename: str = "system.md") -> str:
    """قراءة ملف الـ System Prompt من مجلد prompts/."""
    path = PROMPTS_DIR / filename
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "أنت وكيل قانوني ذكي تجيب حصراً من المصادر القانونية المسترجعة."


class LLMClient:
    """طبقة عزل التعامل مع نماذج اللغة (LLM Abstraction Layer - technical.md القسم 9).

    تستخدم Claude API عند ضبط ANTHROPIC_API_KEY، وتوفّر مُركِّب إجابات قانوني حتمي وموثق
    (Grounded Legal Synthesizer) يعمل محلياً بالاعتماد 100% على مخرجات CRAG عند عدم وجود مفتاح خارجي.
    """

    def __init__(self) -> None:
        self.api_key = settings.anthropic_api_key
        self.primary_model = settings.llm_primary_model

    def generate_grounded_legal_answer(
        self,
        *,
        system_prompt: str,
        user_query: str,
        tool_output: LegalSearchToolOutput,
    ) -> tuple[str, str]:
        """توليد الإجابة القانونية الموثقة وإرجاع (نص الإجابة، اسم الموديل المستخدم)."""
        if self.api_key and self.api_key != "your-anthropic-api-key-here":
            try:
                import anthropic  # type: ignore

                client = anthropic.Anthropic(api_key=self.api_key)
                prompt_content = (
                    f"{tool_output.formatted_context_xml}\n\n"
                    f"سؤال المحامي: {user_query}\n"
                    "أجب حصراً من المصادر أعلاه مع ذكر أرقام المواد والتشريعات بدقة."
                )
                msg = client.messages.create(
                    model=self.primary_model,
                    max_tokens=1200,
                    system=system_prompt,
                    messages=[{"role": "user", "content": prompt_content}],
                )
                text_out = "".join(
                    block.text for block in msg.content if hasattr(block, "text")
                )
                if text_out.strip():
                    return text_out.strip(), self.primary_model
            except Exception:
                # التحول الآمن للمُركِّب القانوني الموثق محلياً في حال تعذر الاتصال بالشبكة
                pass

        return self._synthesize_deterministic_answer(user_query, tool_output), "grounded-crag-synthesizer-v1"

    @staticmethod
    def _synthesize_deterministic_answer(
        user_query: str,
        tool_output: LegalSearchToolOutput,
    ) -> str:
        """تركيب إجابة قانونية منظمة وموثقة 100% من الفقرات المنقّحة في CRAG بدون أي هلوسة."""
        strips = tool_output.crag_result.refined_knowledge
        if not strips:
            return (
                "لا يوجد في قاعدة المعرفة الموثقة حالياً نص تشريعي أو مبدأ قضائي كافٍ "
                "للإجابة على هذا الاستفسار."
            )

        primary = strips[0]
        p_cit = primary.item.citation

        lines: list[str] = [
            "### أولاً: الخلاصة القانونية",
        ]
        if primary.legal_principle:
            lines.append(
                f"استناداً إلى **{p_cit.law_title} رقم ({p_cit.official_number}) لسنة {p_cit.year}** "
                f"— **المادة ({p_cit.article_number})**: يقرر المبدأ القانوني: *{primary.legal_principle}*."
            )
        else:
            lines.append(
                f"ينطبق على هذه الواقعة حكم **المادة ({p_cit.article_number})** من "
                f"**{p_cit.law_title} رقم ({p_cit.official_number}) لسنة {p_cit.year}**."
            )

        lines.append("\n### ثانياً: النصوص والمواد القانونية الحاكمة (بعد تنقيح CRAG)")
        for strip in strips:
            cit = strip.item.citation
            tier_label = f"Tier {cit.source_tier} - {cit.source_name}"
            clauses_text = " ".join(strip.refined_clauses)
            lines.append(
                f"- **المادة ({cit.article_number})** من **{cit.law_title} رقم ({cit.official_number}) لسنة {cit.year}** "
                f"[{tier_label}]:\n  > «{clauses_text}»"
            )
            for linked in strip.item.linked_articles:
                if linked.original_text:
                    lines.append(
                        f"  - 🔗 **مادة مرتبطة بالإحالة — المادة ({linked.article_number}):** «{linked.original_text}»"
                    )

        lines.append(f"\n---\n*{settings.legal_disclaimer}*")
        return "\n".join(lines)


class AgentOrchestrator:
    """المنسق المركزي للوكيل القانوني الذكي (Wakeel AI Orchestrator)."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()
        self.max_steps = settings.llm_max_steps

    def run_legal_query(
        self,
        db: Session,
        query: str,
        *,
        country: str | None = None,
        law_category: str | None = None,
        doc_type: str | None = None,
        as_of_date: date | None = None,
        top_k: int = 5,
    ) -> AgentResponse:
        """تنفيذ دورة الـ Agent الكاملة للإجابة على استفسار قانوني مع الحماية والتحقق من المراجع."""
        trace: list[AgentStepTrace] = []
        step_no = 1

        # الخطوة 1: فحص الأمان ضد Prompt Injection وإخفاء البيانات الشخصية (PII)
        injection_found = detect_prompt_injection(query)
        trace.append(
            AgentStepTrace(
                step_number=step_no,
                action="guardrails_input_check",
                detail="فحص المدخلات ضد حقن الأوامر (Prompt Injection) وإخفاء البيانات الشخصية (PII)",
                status="blocked" if injection_found else "completed",
            )
        )
        if injection_found:
            return AgentResponse(
                query=query,
                sanitized_query=query,
                selected_tool="none_blocked_by_guardrail",
                can_answer=False,
                answer=(
                    "تم إيقاف الطلب بواسطة طبقة الحماية القانونية (Security Guardrail): "
                    "المدخل يحتوي على تعليمات تحاول تجاوز قواعد النظام أو اختلاق نصوص غير موثقة."
                ),
                crag_initial_state="incorrect",
                crag_final_state="incorrect",
                corrective_action_taken="blocked_prompt_injection",
                confidence=0.0,
                prompt_injection_detected=True,
                trace_steps=trace,
            )

        sanitized_query = mask_pii_text(query) if settings.enable_pii_masking else query

        # الخطوة 2: اختيار الأداة المناسبة (Tool Selection)
        step_no += 1
        selected_tool = "legal_search"
        trace.append(
            AgentStepTrace(
                step_number=step_no,
                action="tool_selection",
                detail=f"تم اختيار أداة '{selected_tool}' المعتمدة على محرك Corrective RAG (CRAG)",
            )
        )

        # الخطوة 3: تشغيل أداة البحث القانوني (CRAG Pipeline)
        step_no += 1
        tool_out = execute_legal_search_tool(
            db=db,
            query=sanitized_query,
            country=country,
            law_category=law_category,
            doc_type=doc_type,
            as_of_date=as_of_date,
            top_k=top_k,
        )
        crag_res = tool_out.crag_result
        trace.append(
            AgentStepTrace(
                step_number=step_no,
                action="crag_retrieval_and_evaluation",
                detail=(
                    f"الحالة الأولية={crag_res.initial_state.value}, "
                    f"الحالة النهائية={crag_res.final_state.value}, "
                    f"الإجراء التصحيحي={crag_res.corrective_action_taken}, "
                    f"درجة الثقة={crag_res.confidence}"
                ),
            )
        )

        # الخطوة 4: التحقق من قرار الامتناع الآمن في CRAG (Safe Abstention)
        if not crag_res.can_answer or not crag_res.results:
            step_no += 1
            trace.append(
                AgentStepTrace(
                    step_number=step_no,
                    action="safe_legal_abstention",
                    detail="الامتناع الآمن عن الإجابة لعدم كفاية المصادر الرسمية (No Hallucination)",
                )
            )
            return AgentResponse(
                query=query,
                sanitized_query=sanitized_query,
                selected_tool=selected_tool,
                can_answer=False,
                answer=crag_res.abstention_reason or "لا يوجد مصدر قانوني كافٍ في قاعدة المعرفة.",
                crag_initial_state=crag_res.initial_state.value,
                crag_final_state=crag_res.final_state.value,
                corrective_action_taken=crag_res.corrective_action_taken,
                confidence=crag_res.confidence,
                citations=[],
                results=[],
                trace_steps=trace,
            )

        # الخطوة 5: توليد الإجابة القانونية من النصوص المنقّحة فقط
        step_no += 1
        system_prompt = load_prompt_file("system.md")
        raw_answer, model_used = self.llm.generate_grounded_legal_answer(
            system_prompt=system_prompt,
            user_query=sanitized_query,
            tool_output=tool_out,
        )
        trace.append(
            AgentStepTrace(
                step_number=step_no,
                action="grounded_answer_generation",
                detail=f"تم توليد المسودة القانونية باستخدام ({model_used})",
            )
        )

        # الخطوة 6: طبقة التحقق الصارم من المراجع (Citation Verification Guardrail)
        step_no += 1
        verification = verify_generated_citations(
            answer_text=raw_answer,
            retrieved_items=crag_res.results,
            db=db,
        )
        trace.append(
            AgentStepTrace(
                step_number=step_no,
                action="citation_verification_guardrail",
                detail=(
                    f"صحة الاستشهادات={verification.is_valid}, "
                    f"مواد موثقة={verification.verified_articles}, "
                    f"مواد مستبعدة={verification.hallucinated_articles}"
                ),
            )
        )

        citations = [item.citation for item in crag_res.results]
        return AgentResponse(
            query=query,
            sanitized_query=sanitized_query,
            selected_tool=selected_tool,
            can_answer=True,
            answer=verification.sanitized_answer,
            crag_initial_state=crag_res.initial_state.value,
            crag_final_state=crag_res.final_state.value,
            corrective_action_taken=crag_res.corrective_action_taken,
            confidence=crag_res.confidence,
            citations=citations,
            results=crag_res.results,
            citation_verification=verification,
            prompt_injection_detected=False,
            trace_steps=trace,
            model_used=model_used,
        )

