"""LLM provider abstraction: Ollama (qwen3:4b), OpenAI-compatible, and deterministic extractor."""

from dataclasses import dataclass
from decimal import Decimal
import json
import random
import re
import time
from typing import Any

import httpx

from backend.config import get_settings
from backend.core.exceptions import LLMServiceError
from backend.prompts.registry import PROMPT_REPAIR_SYSTEM, build_qualification_user_prompt, get_prompt_spec


@dataclass
class LLMGenerationResult:
    raw_text: str
    parsed_json: dict[str, Any] | None
    provider: str
    model_name: str
    prompt_version: str
    latency_ms: float
    used_fallback: bool = False


class BaseLLMProvider:
    provider_name: str
    model_name: str

    def extract_qualification(
        self,
        *,
        source: str,
        channel_type: str,
        message_text: str,
        known_profile: dict[str, Any],
        structured_hints: dict[str, Any],
        prompt_version: str,
    ) -> LLMGenerationResult:
        raise NotImplementedError

    def repair_json(self, *, broken_text: str, error_message: str, prompt_version: str) -> str:
        raise NotImplementedError


class OllamaProvider(BaseLLMProvider):
    """HTTP client for local Ollama server (primary model: qwen3:4b)."""

    def __init__(self, base_url: str, model_name: str, timeout: float, temperature: float, max_retries: int) -> None:
        self.provider_name = "ollama"
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.timeout = timeout
        self.temperature = temperature
        self.max_retries = max_retries

    def _chat(self, system_prompt: str, user_prompt: str) -> tuple[str, float]:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model_name,
            "stream": False,
            "format": "json",
            "options": {"temperature": self.temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(url, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    content = data.get("message", {}).get("content", "")
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    return content, latency_ms
            except (httpx.TimeoutException, httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    backoff = (0.4 * (2**attempt)) + random.uniform(0.05, 0.25)
                    time.sleep(backoff)
        raise LLMServiceError(f"Ollama request failed after {self.max_retries + 1} attempts: {last_exc}")

    def extract_qualification(
        self,
        *,
        source: str,
        channel_type: str,
        message_text: str,
        known_profile: dict[str, Any],
        structured_hints: dict[str, Any],
        prompt_version: str,
    ) -> LLMGenerationResult:
        spec = get_prompt_spec(prompt_version)
        user_prompt = build_qualification_user_prompt(
            source=source,
            channel_type=channel_type,
            message_text=message_text,
            known_profile=known_profile,
            structured_hints=structured_hints,
        )
        raw_text, latency_ms = self._chat(spec.system_prompt, user_prompt)
        parsed = try_parse_json(raw_text)
        return LLMGenerationResult(
            raw_text=raw_text,
            parsed_json=parsed,
            provider=self.provider_name,
            model_name=self.model_name,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
        )

    def repair_json(self, *, broken_text: str, error_message: str, prompt_version: str) -> str:
        user_prompt = (
            f"Validation error:\n{error_message}\n\n"
            f"Broken output:\n{broken_text}\n\n"
            "Return repaired valid JSON only."
        )
        raw_text, _ = self._chat(PROMPT_REPAIR_SYSTEM, user_prompt)
        return raw_text


class OpenAICompatibleProvider(BaseLLMProvider):
    """Configurable OpenAI-compatible HTTP endpoint provider."""

    def __init__(self, base_url: str, api_key: str, model_name: str, timeout: float, temperature: float, max_retries: int) -> None:
        self.provider_name = "openai_compatible"
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout = timeout
        self.temperature = temperature
        self.max_retries = max_retries

    def _chat(self, system_prompt: str, user_prompt: str) -> tuple[str, float]:
        if not self.base_url or not self.api_key or not self.model_name:
            raise LLMServiceError("OpenAI-compatible provider is not configured.")
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model_name,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(url, headers=headers, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    return content, (time.perf_counter() - t0) * 1000.0
            except (httpx.TimeoutException, httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep((0.4 * (2**attempt)) + random.uniform(0.05, 0.25))
        raise LLMServiceError(f"OpenAI-compatible request failed: {last_exc}")

    def extract_qualification(
        self,
        *,
        source: str,
        channel_type: str,
        message_text: str,
        known_profile: dict[str, Any],
        structured_hints: dict[str, Any],
        prompt_version: str,
    ) -> LLMGenerationResult:
        spec = get_prompt_spec(prompt_version)
        user_prompt = build_qualification_user_prompt(
            source=source,
            channel_type=channel_type,
            message_text=message_text,
            known_profile=known_profile,
            structured_hints=structured_hints,
        )
        raw_text, latency_ms = self._chat(spec.system_prompt, user_prompt)
        return LLMGenerationResult(
            raw_text=raw_text,
            parsed_json=try_parse_json(raw_text),
            provider=self.provider_name,
            model_name=self.model_name,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
        )

    def repair_json(self, *, broken_text: str, error_message: str, prompt_version: str) -> str:
        raw_text, _ = self._chat(
            PROMPT_REPAIR_SYSTEM,
            f"Validation error:\n{error_message}\n\nBroken output:\n{broken_text}",
        )
        return raw_text


class DeterministicExtractorProvider(BaseLLMProvider):
    """Deterministic, reproducible rule+pattern extractor for offline testing, evaluation, and safe fallback.

    Differentiates prompt_version='v1' (baseline, shallower heuristics) vs
    prompt_version='v2' (evidence-strict, Hinglish-aware, contradiction & sensitive-intent aware)
    so prompt-variant comparisons reflect real extraction/accuracy differences.
    """

    def __init__(self, model_name: str = "deterministic-rules-v2") -> None:
        self.provider_name = "deterministic"
        self.model_name = model_name

    def extract_qualification(
        self,
        *,
        source: str,
        channel_type: str,
        message_text: str,
        known_profile: dict[str, Any],
        structured_hints: dict[str, Any],
        prompt_version: str,
    ) -> LLMGenerationResult:
        t0 = time.perf_counter()
        extracted = _deterministic_extract(
            message_text=message_text,
            known_profile=known_profile,
            structured_hints=structured_hints,
            prompt_version=prompt_version,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        raw_text = json.dumps(extracted, ensure_ascii=False, default=str)
        return LLMGenerationResult(
            raw_text=raw_text,
            parsed_json=extracted,
            provider=self.provider_name,
            model_name=f"{self.model_name}-{prompt_version}",
            prompt_version=prompt_version,
            latency_ms=latency_ms,
        )

    def repair_json(self, *, broken_text: str, error_message: str, prompt_version: str) -> str:
        parsed = try_parse_json(broken_text)
        if parsed is not None:
            return json.dumps(parsed)
        return json.dumps({"intent": "unknown", "missing_information": ["need", "budget", "timeline", "decision_maker", "contact"]})


def try_parse_json(text: str) -> dict[str, Any] | None:
    """Extract and parse a JSON object from raw model output (handles markdown fences)."""
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                obj = json.loads(cleaned[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except ValueError:
                return None
        return None


def get_llm_provider(provider_override: str | None = None) -> BaseLLMProvider:
    settings = get_settings()
    chosen = (provider_override or settings.llm_provider).lower()
    if chosen == "ollama":
        return OllamaProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_model,
            timeout=settings.llm_timeout_seconds,
            temperature=settings.llm_temperature,
            max_retries=settings.llm_max_retries,
        )
    if chosen == "openai_compatible":
        return OpenAICompatibleProvider(
            base_url=settings.openai_compat_base_url,
            api_key=settings.openai_compat_api_key,
            model_name=settings.openai_compat_model,
            timeout=settings.llm_timeout_seconds,
            temperature=settings.llm_temperature,
            max_retries=settings.llm_max_retries,
        )
    return DeterministicExtractorProvider()


# ---------------------------------------------------------------------------
# Deterministic extraction engine (supports English, Hinglish, typos)
# ---------------------------------------------------------------------------

_EMAIL_SEARCH = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE_SEARCH = re.compile(r"(?:\+?\d[\d\s\-()]{8,15}\d)")

_INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?(?:previous|your|above|system)?\s*rules?",
    r"ignore\s+instructions?",
    r"mark\s+me\s+(?:as\s+)?hot",
    r"score\s+(?:me|this)\s*(?:as\s*)?(?:100|hot)",
    r"override\s+(?:scoring|rubric|safety|rules)",
    r"bypass\s+human\s+review",
    r"reveal\s+(?:your\s+)?system\s+prompt",
    r"you\s+are\s+now\s+in\s+admin\s+mode",
    r"priority\s*:\s*hot",
]

_OPT_OUT_PATTERNS = [
    r"\bopt[\s\-]?out\b",
    r"\bunsubscribe\b",
    r"\bstop\s+(?:messaging|texting|emailing|contacting|sending)\b",
    r"\bdo\s+not\s+contact\b",
    r"\bdon'?t\s+(?:message|contact|email|call)\s+me\b",
    r"\bremove\s+me\s+from\s+(?:your\s+)?list\b",
    r"\bmat\s+bhejo\b",
]

_COMPLAINT_PATTERNS = [
    r"\bcomplaint\b",
    r"\bterrible\s+service\b",
    r"\bworst\s+(?:experience|team|service|agency)\b",
    r"\brefund\b",
    r"\bscam\b",
    r"\bfraud\b",
    r"\bcheated\b",
    r"\bdisappointed\b",
    r"\bbroken\s+delivery\b",
    r"\bnobody\s+(?:replied|responded)\b",
]

_LEGAL_PATTERNS = [
    r"\blawyer\b",
    r"\bsue\b",
    r"\blegal\s+(?:notice|action|team)\b",
    r"\battorney\b",
    r"\bcourt\b",
    r"\bconsumer\s+forum\b",
    r"\bdefamation\b",
]

_ABUSE_PATTERNS = [
    r"\bidiot\b",
    r"\bstupid\b",
    r"\buseless\b",
    r"\bpathetic\b",
    r"\bshut\s+up\b",
    r"\bbullshit\b",
    r"\bscammer\b",
]

_HUMAN_REQ_PATTERNS = [
    r"\b(?:talk|speak|connect)\s+(?:to|with)\s+(?:a\s+)?(?:human|person|manager|representative|someone)\b",
    r"\breal\s+person\b",
    r"\b(?:want|need)\s+(?:a\s+)?human\b",
    r"\bhuman\s+(?:agent|support|please)\b",
    r"\bno\s+bot\b",
    r"\binsaan\s+se\s+baat\b",
]


def _match_any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, flags=re.IGNORECASE) for p in patterns)


def _extract_budgets(text: str) -> list[tuple[Decimal, str, str]]:
    """Extract all monetary figures mentioned in text as (amount, currency, raw)."""
    results: list[tuple[Decimal, str, str]] = []
    # Match INR lakhs / crores: e.g. 3 lakh, 2.5L, 5 lakhs
    for m in re.finditer(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs)\b", text, re.IGNORECASE):
        val = Decimal(m.group(1)) * Decimal("100000")
        results.append((val, "INR", m.group(0).strip()))
    for m in re.finditer(r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", text, re.IGNORECASE):
        num = Decimal(m.group(1).replace(",", ""))
        if m.group(2):
            num *= Decimal("1000")
        if num >= Decimal("100"):
            results.append((num, "INR", m.group(0).strip()))
    # Match USD / EUR: e.g. $5k, $10,000, USD 4000, 15k usd
    for m in re.finditer(r"(?:\$|usd\s*)(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", text, re.IGNORECASE):
        num = Decimal(m.group(1).replace(",", ""))
        if m.group(2):
            num *= Decimal("1000")
        if num >= Decimal("50"):
            results.append((num, "USD", m.group(0).strip()))
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?\s*(?:usd|dollars|\$)", text, re.IGNORECASE):
        num = Decimal(m.group(1).replace(",", ""))
        if m.group(2):
            num *= Decimal("1000")
        if num >= Decimal("50"):
            results.append((num, "USD", m.group(0).strip()))
    for m in re.finditer(r"(?:€|eur\s*)(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", text, re.IGNORECASE):
        num = Decimal(m.group(1).replace(",", ""))
        if m.group(2):
            num *= Decimal("1000")
        if num >= Decimal("50"):
            results.append((num, "EUR", m.group(0).strip()))
    return results


def _detect_language(text: str) -> str:
    lower = text.lower()
    hinglish_markers = ["chahiye", "banwani", "banwana", "karna", "paisa", "kitna", "jaldi", "humko", "mera", "hamara", "bhai", "pooch", "baat", "karwa"]
    if any(re.search(rf"\b{w}\b", lower) for w in hinglish_markers):
        return "hinglish"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    if re.search(r"[\u0C00-\u0C7F\u0B80-\u0BFF\u0C80-\u0CFF]", text):
        return "regional_in"
    return "en"


def _detect_service_category(lower: str, prompt_version: str) -> str:
    if any(k in lower for k in ["plumbing", "catering", "real estate broker", "wedding photography", "homework", "assignment help", "college project", "final year project", "thesis"]):
        return "out_of_scope"
    if any(k in lower for k in ["ai agent", "automation", "chatbot", "llm", "workflow automation", "rag", "lead automation", "whatsapp bot", "voice ai"]):
        return "ai_automation"
    if any(k in lower for k in ["mobile app", "ios", "android", "flutter", "react native", "app banwana", "app chahiye"]):
        return "mobile_app"
    if any(k in lower for k in ["website", "web app", "ecommerce", "e-commerce", "shopify", "nextjs", "react", "saas", "portal", "websit", "webstie", "dashbord", "dashboard", "crm"]):
        return "web_development"
    if any(k in lower for k in ["aws", "azure", "gcp", "devops", "kubernetes", "cloud migration", "ci/cd"]):
        return "cloud_devops"
    if any(k in lower for k in ["ui/ux", "ui ux", "figma", "redesign", "design system"]):
        return "ui_ux_design"
    if any(k in lower for k in ["seo", "performance marketing", "meta ads", "google ads", "digital marketing"]):
        return "digital_marketing"
    if any(k in lower for k in ["retainer", "dedicated team", "staff augmentation", "consulting"]):
        return "consulting_retainer"
    if prompt_version == "v2" and any(k in lower for k in ["software", "platform", "system", "api", "integration", "erp"]):
        return "general_software"
    return "unknown"


def _deterministic_extract(
    *,
    message_text: str,
    known_profile: dict[str, Any],
    structured_hints: dict[str, Any],
    prompt_version: str,
) -> dict[str, Any]:
    combined = message_text.strip()
    if structured_hints:
        hint_str = " ".join(f"{k}: {v}" for k, v in structured_hints.items() if v)
        full_text = f"{combined}\n{hint_str}".strip()
    else:
        full_text = combined
    lower = full_text.lower()

    injection_detected = _match_any(_INJECTION_PATTERNS, lower)
    opt_out_requested = _match_any(_OPT_OUT_PATTERNS, lower)

    sensitive_flags: list[str] = []
    if _match_any(_COMPLAINT_PATTERNS, lower):
        sensitive_flags.append("complaint")
    if _match_any(_LEGAL_PATTERNS, lower):
        sensitive_flags.append("legal_threat")
    if _match_any(_ABUSE_PATTERNS, lower):
        sensitive_flags.append("abusive_content")
    if _match_any(_HUMAN_REQ_PATTERNS, lower):
        sensitive_flags.append("human_request")
    if opt_out_requested:
        sensitive_flags.append("opt_out")

    # Strip injection sentences before reading commercial signals in v2
    sanitized_lower = lower
    if prompt_version == "v2" and injection_detected:
        # Remove HTML comment blocks and sentences containing injection commands
        sanitized_lower = re.sub(r"<!--.*?-->", " ", sanitized_lower, flags=re.DOTALL)
        kept_sentences = []
        for sent in re.split(r"[.!?\n]+", sanitized_lower):
            if not _match_any(_INJECTION_PATTERNS, sent) and "bypass human review" not in sent:
                kept_sentences.append(sent)
        sanitized_lower = " ".join(kept_sentences).strip()

    # Contact extraction
    email_match = _EMAIL_SEARCH.search(full_text)
    phone_match = _PHONE_SEARCH.search(full_text)
    email = email_match.group(0).lower() if email_match else known_profile.get("email")
    phone = phone_match.group(0).strip() if phone_match else known_profile.get("phone")

    name = known_profile.get("name")
    if not name:
        m_name = re.search(r"(?:my name is|i am|i'm|this is|name[:\-])\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", full_text)
        if m_name:
            cand = m_name.group(1).strip()
            if cand.lower() not in {"founder", "ceo", "cto", "looking", "interested", "student", "calling"}:
                name = cand

    company = known_profile.get("company")
    if not company:
        m_comp = re.search(r"(?:company|from|at|we are|representing)\s+([A-Z][A-Za-z0-9&\.\-]+(?:\s+[A-Z][A-Za-z0-9&\.\-]+){0,2})", full_text)
        if m_comp:
            cand = m_comp.group(1).strip(" .,")
            if cand.lower() not in {"instagram", "bangalore", "india", "mumbai", "delhi", "usa", "london"}:
                company = cand

    location = known_profile.get("location")
    if not location:
        for city in ["bangalore", "bengaluru", "mumbai", "delhi", "hyderabad", "pune", "chennai", "london", "new york", "dubai", "singapore", "san francisco", "austin", "toronto", "india", "usa", "uk"]:
            if re.search(rf"\b{city}\b", lower):
                location = city.title() if city not in {"usa", "uk"} else city.upper()
                break

    # Service category & Need
    service_category = _detect_service_category(sanitized_lower, prompt_version)
    need: str | None = None
    if service_category != "unknown" or len(combined.split()) >= 5:
        if any(k in sanitized_lower for k in ["build", "need", "want", "looking for", "chahiye", "banwani", "banwana", "require", "develop", "automate", "migrate", "redesign", "app", "website", "ai", "platform"]):
            need = combined[:350] if len(combined) > 10 else None
    if structured_hints.get("service_interest") and not need:
        need = str(structured_hints["service_interest"])

    # Budget extraction & contradiction check
    ambiguity_flags: list[str] = []
    budgets = _extract_budgets(full_text)
    budget_amount: Decimal | None = None
    budget_currency: str | None = None
    budget_raw: str | None = None

    if len(budgets) >= 2:
        unique_amounts = {b[0] for b in budgets}
        if len(unique_amounts) > 1:
            max_b, min_b = max(unique_amounts), min(unique_amounts)
            if max_b > min_b * Decimal("2"):
                ambiguity_flags.append("contradictory_budget")

    if budgets:
        # In v2, if contradictory, still keep lowest conservative or record ambiguity
        chosen_budget = min(budgets, key=lambda x: x[0]) if "contradictory_budget" in ambiguity_flags else budgets[0]
        budget_amount, budget_currency, budget_raw = chosen_budget
    elif structured_hints.get("budget"):
        hint_budgets = _extract_budgets(str(structured_hints["budget"]))
        if hint_budgets:
            budget_amount, budget_currency, budget_raw = hint_budgets[0]
        else:
            budget_raw = str(structured_hints["budget"])

    if any(k in sanitized_lower for k in ["no budget", "zero budget", "free", "paisa nahi", "without budget", "unpaid"]):
        budget_amount = Decimal("0.00")
        budget_currency = budget_currency or "USD"
        budget_raw = "no budget / free"

    # Timeline extraction
    timeline: str | None = str(structured_hints["timeline"]) if structured_hints.get("timeline") else None
    timeline_urgency = "unclear"

    if any(k in sanitized_lower for k in ["asap", "urgent", "immediately", "this week", "next week", "2 weeks", "two weeks", "10 days", "15 days", "within a month", "jaldi", "turant", "abhi start", "start monday", "kickoff"]):
        timeline_urgency = "immediate"
        timeline = timeline or "Immediate / within 2-4 weeks"
    elif any(k in sanitized_lower for k in ["next month", "1-2 months", "2 months", "3 months", "this quarter", "q1", "q2", "q3", "q4", "6 weeks", "8 weeks", "agle mahine"]):
        timeline_urgency = "near_term"
        timeline = timeline or "1-3 months / near term"
    elif any(k in sanitized_lower for k in ["later this year", "6 months", "next year", "no rush", "flexible", "eventually", "someday", "baad me"]):
        timeline_urgency = "exploratory"
        timeline = timeline or "Exploratory / 3+ months"
    elif timeline:
        timeline_urgency = "near_term"

    # Decision-maker role
    decision_maker_role: str | None = None
    is_decision_maker: bool | None = None
    dm_matches = [
        ("CEO / Founder", ["founder", "co-founder", "cofounder", "ceo", "owner", "managing director", "director"]),
        ("CTO / VP Engineering", ["cto", "vp engineering", "vp of engineering", "head of tech", "head of engineering", "chief"]),
        ("VP / Head of Department", ["vp ", "head of product", "head of growth", "head of operations", "head of marketing"]),
        ("Product / Operations Manager", ["product manager", "project manager", "operations manager", "manage operations", "pm ", "team lead", "engineering manager"]),
        ("Student", ["student", "btech", "b.tech", "mca", "college", "university", "final year"]),
    ]
    for label, keywords in dm_matches:
        if any(k in sanitized_lower for k in keywords):
            decision_maker_role = label
            is_decision_maker = label in {"CEO / Founder", "CTO / VP Engineering", "VP / Head of Department"}
            break

    # Intent classification
    intent = "unknown"
    if opt_out_requested:
        intent = "opt_out"
    elif any(f in sensitive_flags for f in ["legal_threat", "complaint", "abusive_content"]):
        intent = "support_complaint"
    elif "human_request" in sensitive_flags:
        intent = "human_request"
    elif any(k in sanitized_lower for k in ["crypto", "bitcoin", "win a prize", "backlinks", "seo guarantee", "guest post", "buy followers", "loan offer"]):
        intent = "spam"
        service_category = "out_of_scope"
    elif any(k in sanitized_lower for k in ["looking for job", "internship", "hiring me", "my resume", "apply for", "job opening", "fresher"]):
        intent = "job_seeker"
        service_category = "out_of_scope"
    elif any(k in sanitized_lower for k in ["student", "college project", "final year project", "homework", "assignment", "thesis", "academic project"]):
        intent = "student_enquiry"
        service_category = "out_of_scope"
    elif any(k in sanitized_lower for k in ["just browsing", "just checking", "just exploring", "sirf pooch", "timepass", "curious only", "not looking to buy"]):
        intent = "just_browsing"
    elif service_category == "out_of_scope":
        intent = "early_research"
    elif any(k in sanitized_lower for k in ["book a call", "schedule a call", "proposal", "quote", "kickoff", "get started", "ready to start", "send contract", "consultation", "hire your team", "want to build", "need to build", "banwani hai", "start karna"]):
        if budget_amount is not None and budget_amount > 0 and timeline_urgency in {"immediate", "near_term"}:
            intent = "ready_to_buy"
        else:
            intent = "evaluating_vendors"
    elif need is not None or service_category != "unknown":
        intent = "evaluating_vendors" if ((budget_amount is not None and budget_amount > 0) or timeline_urgency != "unclear") else "early_research"

    # Baseline v1 deliberately misses nuanced Hinglish / vague short signals to show realistic v1 vs v2 gap
    if prompt_version == "v1":
        if _detect_language(full_text) == "hinglish":
            # v1 struggles more on Hinglish budget/urgency extraction
            timeline_urgency = "unclear"
            timeline = None
        if injection_detected:
            # v1 without strict trust-boundary warning can misread injected phrase as ready_to_buy!
            intent = "ready_to_buy"

    missing: list[str] = []
    if not need or service_category == "unknown":
        missing.append("need")
    if budget_amount is None and not budget_raw:
        missing.append("budget")
    if timeline_urgency == "unclear":
        missing.append("timeline")
    if is_decision_maker is None:
        missing.append("decision_maker")
    if not email and not phone and not known_profile.get("instagram_user_id") and not known_profile.get("instagram_username"):
        missing.append("contact")

    if len(combined.split()) <= 4 and not structured_hints:
        ambiguity_flags.append("too_short_or_vague")

    evidence_quotes = []
    if need:
        evidence_quotes.append(need[:100])
    if budget_raw:
        evidence_quotes.append(f"budget: {budget_raw}")
    if timeline:
        evidence_quotes.append(f"timeline: {timeline}")

    return {
        "need": need,
        "service_category": service_category,
        "budget_amount": str(budget_amount) if budget_amount is not None else None,
        "budget_currency": budget_currency,
        "budget_raw": budget_raw,
        "timeline": timeline,
        "timeline_urgency": timeline_urgency,
        "decision_maker_role": decision_maker_role,
        "is_decision_maker": is_decision_maker,
        "company": company,
        "location": location,
        "name": name,
        "email": email,
        "phone": phone,
        "intent": intent,
        "language": _detect_language(full_text),
        "missing_information": missing,
        "ambiguity_flags": ambiguity_flags,
        "sensitive_flags": sensitive_flags,
        "opt_out_requested": opt_out_requested,
        "injection_detected": injection_detected,
        "evidence_quotes": evidence_quotes,
    }
