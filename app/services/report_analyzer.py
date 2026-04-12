import re
import json
import logging
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)


def extract_text(file_path: Path) -> str:
    suffix = file_path.suffix.lower()

    if suffix == ".docx":
        from docx import Document as DocxDocument
        doc = DocxDocument(str(file_path))
        return "\n".join(p.text for p in doc.paragraphs)

    elif suffix == ".pdf":
        import pdfplumber
        with pdfplumber.open(str(file_path)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)

    elif suffix in (".txt", ".md"):
        return file_path.read_text(encoding="utf-8", errors="ignore")

    else:
        raise ValueError(f"Unsupported format: {suffix}")


def check_structure(text: str, required_sections: list) -> dict:
    lines = text.split("\n")

    sections_result = []
    warnings = []

    for section in required_sections:
        # Поддержка обоих форматов: строка или {"name": ..., "criteria": ...}
        if isinstance(section, dict):
            section_name = section.get("name", "")
        else:
            section_name = str(section)

        pattern = re.compile(re.escape(section_name.lower()))
        found = False
        position = None

        for i, line in enumerate(lines):
            if pattern.search(line.lower()):
                found = True
                position = i
                break

        sections_result.append({
            "name": section_name,
            "found": found,
            "position": position,
        })

        if not found:
            warnings.append(f"Раздел '{section_name}' не найден в отчёте")

    text_length = len(text.strip())
    if text_length < 500:
        warnings.append(f"Объём текста ({text_length} символов) ниже рекомендуемого минимума (500)")

    return {
        "required_sections": sections_result,
        "warnings": warnings,
        "text_length": text_length,
        "extraction_success": True,
    }


SYSTEM_PROMPT = """Ты проверяешь отчёт студента. Дай от 2 до 4 замечаний. Каждое замечание — ОДНО предложение. Evidence — максимум 5 слов или null.

JSON-формат (ТОЛЬКО JSON, никакого текста вокруг):
{"findings":[{"criterion":"название","severity":"error|warning|info","message":"одно предложение","evidence":"до 5 слов или null"}],"overall_assessment":"одно предложение"}"""

USER_PROMPT_TEMPLATE = """
**Задание:**
{assignment_description}

**Критерии оценивания отчёта:**
{criteria_list}

**Текст отчёта студента:**
{report_text}
"""


def _make_not_configured_response(message: str) -> dict:
    return {
        "findings": [{"criterion": "Общее", "severity": "info",
                      "message": message, "evidence": None}],
        "overall_assessment": "Семантический анализ не выполнен.",
    }


def _make_error_response(error: str) -> dict:
    return {
        "findings": [{"criterion": "Общее", "severity": "info",
                      "message": f"Не удалось выполнить семантический анализ: {error}",
                      "evidence": None}],
        "overall_assessment": "Семантический анализ не выполнен из-за ошибки.",
    }


def _parse_llm_response(content: str) -> dict:
    # 1. Прямой парсинг
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # 2. Извлечение из markdown-блока ```json ... ```
    match = re.search(r'```(?:json)?\s*\n(.*?)\n\s*```', content, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass

    # 3. Поиск самого внешнего JSON-объекта { ... }
    start = content.find('{')
    end = content.rfind('}')
    if start != -1 and end > start:
        try:
            return json.loads(content[start:end + 1])
        except json.JSONDecodeError:
            pass

    # 4. Попытка восстановить обрезанный JSON (truncated by max_tokens)
    if start != -1:
        fragment = content[start:]
        # Пробуем закрыть незакрытые скобки
        for suffix in ['"}]}', '"}],"overall_assessment":"—"}', '"],"overall_assessment":"—"}']:
            try:
                return json.loads(fragment + suffix)
            except json.JSONDecodeError:
                continue

    # 5. Если ничего не помогло — показываем текст без JSON-обёртки
    # Убираем JSON-артефакты, оставляем только читаемый текст
    clean = re.sub(r'[{}\[\]"]', '', content)
    clean = re.sub(r'\b(findings|criterion|severity|message|evidence|overall_assessment)\b\s*:', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()
    return {
        "findings": [{"criterion": "Общее", "severity": "info",
                      "message": clean[:800] if clean else "Анализ выполнен, но ответ модели не удалось структурировать.",
                      "evidence": None}],
        "overall_assessment": "",
    }


def _get_gigachat_token() -> str:
    import requests
    import uuid

    response = requests.post(
        "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
            "Authorization": f"Basic {settings.GIGACHAT_CREDENTIALS}",
        },
        data={"scope": settings.GIGACHAT_SCOPE},
        verify=False,
        timeout=15,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def _analyze_via_gigachat(user_prompt: str) -> dict:
    import requests

    if not settings.GIGACHAT_CREDENTIALS or settings.GIGACHAT_CREDENTIALS.startswith("ваш-"):
        return _make_not_configured_response(
            "Не указан GIGACHAT_CREDENTIALS в .env. Получите ключ на developers.sber.ru")

    try:
        token = _get_gigachat_token()

        response = requests.post(
            "https://gigachat.devices.sberbank.ru/api/v1/chat/completions",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {token}",
            },
            json={
                "model": settings.GIGACHAT_MODEL,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.3,
                "max_tokens": 3000,
            },
            verify=False,
            timeout=60,
        )
        response.raise_for_status()

        data = response.json()
        content = data["choices"][0]["message"]["content"]
        logger.info("GigaChat report response (first 500 chars): %s", content[:500])
        return _parse_llm_response(content)

    except Exception as e:
        logger.error("GigaChat report analysis error: %s", e)
        return _make_error_response(str(e))


def _analyze_via_openai(user_prompt: str) -> dict:
    try:
        import openai
    except ImportError:
        return _make_not_configured_response(
            "Модуль openai не установлен (pip install openai)")

    if not settings.OPENAI_API_KEY or settings.OPENAI_API_KEY in ("sk-...", ""):
        return _make_not_configured_response("Не указан OPENAI_API_KEY в .env")

    client_kwargs = {"api_key": settings.OPENAI_API_KEY}
    if settings.OPENAI_BASE_URL:
        client_kwargs["base_url"] = settings.OPENAI_BASE_URL
    client = openai.OpenAI(**client_kwargs)

    try:
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
            max_tokens=2000,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        return _parse_llm_response(content)

    except Exception as e:
        return _make_error_response(str(e))


def analyze_semantics(
    report_text: str,
    assignment_description: str,
    criteria_list: str,
) -> dict:
    truncated_text = report_text[:16000]

    user_prompt = USER_PROMPT_TEMPLATE.format(
        assignment_description=assignment_description,
        criteria_list=criteria_list,
        report_text=truncated_text,
    )

    provider = settings.LLM_PROVIDER.lower()

    if provider == "gigachat":
        return _analyze_via_gigachat(user_prompt)
    elif provider in ("openai", "deepseek"):
        return _analyze_via_openai(user_prompt)
    else:
        return _make_not_configured_response(
            f"Неизвестный LLM_PROVIDER: '{provider}'. Используйте 'gigachat' или 'openai'.")
