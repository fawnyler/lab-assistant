import json
import re

from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="app/templates")


def _clean_llm_message(text: str) -> str:
    """Очищает сообщение LLM от JSON-артефактов, если парсинг не сработал."""
    if not text or not isinstance(text, str):
        return text or ""
    # Если текст не содержит JSON — вернуть как есть
    if '{' not in text:
        return text
    # Пробуем извлечь findings из сырого JSON в тексте
    try:
        start = text.index('{')
        # Пробуем разные способы закрыть обрезанный JSON
        for suffix in ['', '"}]}', '"}],"overall_assessment":""}']:
            try:
                data = json.loads(text[start:] + suffix)
                if isinstance(data, dict) and "findings" in data:
                    parts = []
                    for f in data["findings"]:
                        msg = f.get("message", "")
                        criterion = f.get("criterion", "")
                        if criterion and criterion != "Общее":
                            parts.append(f"{criterion}: {msg}")
                        else:
                            parts.append(msg)
                    return "\n".join(parts)
            except (json.JSONDecodeError, ValueError):
                continue
    except ValueError:
        pass
    # Убираем JSON-синтаксис, оставляем текст
    clean = re.sub(r'[{}\[\]"]', ' ', text)  # заменяем на пробел, не удаляем
    clean = re.sub(r'\b(findings|criterion|severity|message|evidence|overall_assessment)\s*:', ' ', clean)
    clean = re.sub(r'\berror\s*,', '', clean)
    clean = re.sub(r'\bwarning\s*,', '', clean)
    clean = re.sub(r'\binfo\s*,', '', clean)
    clean = re.sub(r'\bnull\b', '', clean)
    clean = re.sub(r'\s*,\s*', '. ', clean)
    clean = re.sub(r'\.\s*\.', '.', clean)  # убираем двойные точки
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean


templates.env.filters["clean_llm"] = _clean_llm_message

# Русскоязычные метки для отображения в шаблонах
templates.env.globals["type_label"] = {
    "code": "Код",
    "report": "Отчёт",
    "code_and_report": "Код + Отчёт",
}

templates.env.globals["cat_label"] = {
    "code_correctness": "Корректность кода",
    "code_quality": "Качество кода",
    "code_semantic": "Семантика кода",
    "report_structure": "Структура отчёта",
    "report_content": "Содержание отчёта",
}
