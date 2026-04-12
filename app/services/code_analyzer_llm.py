"""
LLM-анализ кода: проверка качества, шаблонов проектирования
и произвольных критериев преподавателя.
Поддерживает любой язык программирования.
"""
import re
import json
import logging
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """Ты проверяешь код студента. Дай от 2 до 4 замечаний. Каждое замечание — ОДНО предложение. Evidence — номер строки или null.

JSON-формат (ТОЛЬКО JSON, никакого текста вокруг):
{"findings":[{"criterion":"название","severity":"error|warning|info","message":"одно предложение","evidence":"строка N или null"}],"overall_assessment":"одно предложение"}"""

USER_PROMPT_TEMPLATE = """
**Задание:**
{assignment_description}

**Критерии оценивания кода:**
{criteria_list}

**Язык программирования:** {language}

**Код студента:**
```{language_hint}
{code_text}
```
"""


EXTENSION_TO_LANGUAGE = {
    ".py": ("Python", "python"),
    ".java": ("Java", "java"),
    ".c": ("C", "c"),
    ".cpp": ("C++", "cpp"),
    ".h": ("C/C++ Header", "c"),
    ".hpp": ("C++ Header", "cpp"),
    ".js": ("JavaScript", "javascript"),
    ".ts": ("TypeScript", "typescript"),
    ".rb": ("Ruby", "ruby"),
    ".go": ("Go", "go"),
    ".rs": ("Rust", "rust"),
    ".cs": ("C#", "csharp"),
    ".kt": ("Kotlin", "kotlin"),
    ".swift": ("Swift", "swift"),
    ".r": ("R", "r"),
    ".m": ("Objective-C", "objectivec"),
}


def detect_language(files: list[Path]) -> tuple[str, str]:
    """Определяет язык программирования по расширениям файлов."""
    for f in files:
        ext = f.suffix.lower()
        if ext in EXTENSION_TO_LANGUAGE:
            return EXTENSION_TO_LANGUAGE[ext]
    return ("Unknown", "")


def read_code_files(files: list[Path], max_chars: int = 32000) -> str:
    """Читает и объединяет файлы кода с заголовками."""
    parts = []
    total = 0

    for f in files:
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        header = f"# === {f.name} ===\n"
        chunk = header + content

        if total + len(chunk) > max_chars:
            remaining = max_chars - total
            if remaining > 100:
                parts.append(chunk[:remaining] + "\n... (файл обрезан)")
            break

        parts.append(chunk)
        total += len(chunk)

    return "\n\n".join(parts)


def _make_not_configured_response(message: str) -> dict:
    return {
        "findings": [{"criterion": "Общее", "severity": "info",
                      "message": message, "evidence": None}],
        "overall_assessment": "LLM-анализ кода не выполнен.",
    }


def _make_error_response(error: str) -> dict:
    return {
        "findings": [{"criterion": "Общее", "severity": "info",
                      "message": f"Не удалось выполнить LLM-анализ кода: {error}",
                      "evidence": None}],
        "overall_assessment": "LLM-анализ кода не выполнен из-за ошибки.",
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

    # 4. Попытка восстановить обрезанный JSON
    if start != -1:
        fragment = content[start:]
        for suffix in ['"}]}', '"}],"overall_assessment":"—"}', '"],"overall_assessment":"—"}']:
            try:
                return json.loads(fragment + suffix)
            except json.JSONDecodeError:
                continue

    # 5. Убираем JSON-артефакты, показываем читаемый текст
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
        logger.info("GigaChat code response (first 500 chars): %s", content[:500])
        return _parse_llm_response(content)

    except Exception as e:
        logger.error("GigaChat code analysis error: %s", e)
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


def analyze_code_with_llm(
    code_files: list[Path],
    assignment_description: str,
    criteria_list: str,
) -> dict:
    """
    Анализирует код через LLM по критериям преподавателя.
    Поддерживает любой язык программирования.
    """
    language, language_hint = detect_language(code_files)
    code_text = read_code_files(code_files)

    if not code_text.strip():
        return _make_error_response("Код пуст или не удалось прочитать файлы")

    user_prompt = USER_PROMPT_TEMPLATE.format(
        assignment_description=assignment_description,
        criteria_list=criteria_list,
        language=language,
        language_hint=language_hint,
        code_text=code_text,
    )

    provider = settings.LLM_PROVIDER.lower()

    if provider == "gigachat":
        return _analyze_via_gigachat(user_prompt)
    elif provider in ("openai", "deepseek"):
        return _analyze_via_openai(user_prompt)
    else:
        return _make_not_configured_response(
            f"Неизвестный LLM_PROVIDER: '{provider}'. Используйте 'gigachat' или 'openai'.")
