from __future__ import annotations
from vesya_models import response_options

import json
import os
import re
from typing import Any, Dict, List

import requests
from openai import OpenAI

from .parser import compact


BRAVE_SEARCH_API_KEY = (os.getenv("BRAVE_SEARCH_API_KEY") or "").strip()
MODEL = os.getenv("V_ANALYTICS_MODEL", "gpt-5.4-mini")


def _search_web(query: str, count: int = 8) -> List[Dict[str, str]]:
    if not BRAVE_SEARCH_API_KEY:
        return []

    r = requests.get(
        "https://api.search.brave.com/res/v1/web/search",
        headers={
            "Accept": "application/json",
            "X-Subscription-Token": BRAVE_SEARCH_API_KEY,
        },
        params={
            "q": query,
            "count": count,
            "search_lang": "ru",
            "country": "RU",
        },
        timeout=20,
    )
    print(f"[general_object][search] query={query!r} status={r.status_code}", flush=True)
    if r.status_code != 200:
        print(f"[general_object][search_error_body] {r.text[:500]}", flush=True)

    r.raise_for_status()

    rows = []
    for x in (r.json().get("web") or {}).get("results") or []:
        rows.append({
            "title": compact(x.get("title") or ""),
            "url": compact(x.get("url") or ""),
            "description": compact(x.get("description") or ""),
        })

    return rows


def _extract_labeled_value(text: str, labels: List[str]) -> str:
    for label in labels:
        m = re.search(
            rf"{label}\s*:\s*([^\n\r]+)",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            value = compact(m.group(1))
            value = re.split(
                r"\s+(Бренд|Модель|Надписи|Материал|Состояние|Назначение|Видимые дефекты)\s*:",
                value,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
            return compact(value)
    return ""


def _safe_search_base(object_name: str) -> str:
    text = compact(object_name)
    brand = _extract_labeled_value(text, ["бренд", "brand"])
    model = _extract_labeled_value(text, ["модель", "model"])
    labels = _extract_labeled_value(text, ["надписи", "markings", "labels"])

    parts = []

    if brand:
        parts.append(brand)

    if model:
        parts.append(model)

    if not model and labels:
        cleaned_labels = re.sub(r"[“”\"']", " ", labels)
        cleaned_labels = re.sub(r"[,;/|]+", " ", cleaned_labels)
        parts.append(cleaned_labels)

    if parts:
        base = compact(" ".join(parts))
    else:
        base = text

    base = re.sub(r"[^\w\sА-Яа-яЁё\-\./]", " ", base)
    base = compact(base)

    base = re.sub(
        r"\b(надпись|надписи|колпак|колпаке|кожух|кожухе|label|labels|markings)\b",
        " ",
        base,
        flags=re.IGNORECASE,
    )
    base = compact(base)

    words = base.split()
    return " ".join(words[:10])


def _tokens(text: str) -> List[str]:
    text = re.sub(r"[^\w\sА-Яа-яЁё\-]", " ", text.lower())
    return [x for x in text.split() if len(x) >= 3]


def _is_relevant_result(item: Dict[str, str], object_name: str) -> bool:
    base_tokens = set(_tokens(_safe_search_base(object_name)))
    haystack = " ".join([
        item.get("title") or "",
        item.get("description") or "",
        item.get("url") or "",
    ])
    result_tokens = set(_tokens(haystack))

    if not base_tokens:
        return True

    overlap = base_tokens & result_tokens

    if len(overlap) >= 2:
        return True

    if len(base_tokens) <= 2 and overlap:
        return True

    return False

def _fetch_page_text(url: str) -> str:
    try:
        r = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "text/html,application/xhtml+xml",
            },
            timeout=12,
        )
        if r.status_code != 200:
            return ""

        text = re.sub(r"<script[\s\S]*?</script>", " ", r.text, flags=re.IGNORECASE)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text)

        return compact(text[:6000])
    except Exception as e:
        print(f"[general_object][fetch_page_error] url={url!r} error={type(e).__name__}: {e}", flush=True)
        return ""

def _build_search_bases(object_name: str) -> List[str]:
    base = _safe_search_base(object_name)

    bases = [base]

    if re.search(r"\btoroline\b", base, flags=re.IGNORECASE):
        bases.append(re.sub(r"\btoroline\b", "Proline", base, flags=re.IGNORECASE))

    if re.search(r"\bproline\b", base, flags=re.IGNORECASE):
        bases.append(re.sub(r"\bproline\b", "Toroline", base, flags=re.IGNORECASE))

    if "Marlin" in base and "Force" in base:
        bases.append("Marlin Force лодочный мотор")

    out = []
    seen = set()
    for x in bases:
        x = compact(x)
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)

    return out


def _build_identity_queries(object_name: str) -> List[str]:
    queries = []

    for base in _build_search_bases(object_name):
        queries.extend([
            f"{base} официальный сайт",
            f"{base} характеристики",
            f"{base} технические характеристики",
            f"{base} specs",
            f"{base} модель серия модификация",
            f"{base} инструкция manual",
            f"{base} каталог",
        ])

    return queries


def _build_review_queries(object_name: str, followup: str = "") -> List[str]:
    queries = []

    for base in _build_search_bases(object_name):
        qbase = compact(f"{base} {followup}")
        queries.extend([
            f"{qbase} отзывы владельцев",
            f"{qbase} обзор",
            f"{qbase} форум",
            f"{qbase} проблемы",
            f"{qbase} ресурс",
            f"{qbase} сравнение",
        ])

    return queries


def _build_price_queries(object_name: str) -> List[str]:
    queries = []

    for base in _build_search_bases(object_name):
        queries.extend([
            f"{base} цена",
            f"{base} купить",
            f"{base} Avito",
            f"{base} Ozon",
            f"{base} Wildberries",
        ])

    return queries

def _detect_report_mode(followup: str) -> str:
    t = (followup or "").strip().lower()

    if re.search(r"\b(переведи|перевод|что тут написано|что написано)\b", t):
        return "translate"

    if re.search(r"\b(кратко|коротко|в двух словах|итог)\b", t):
        return "summary"

    if re.search(r"\b(опасно|вредно|можно пить|норм состав|стоит брать)\b", t):
        return "opinion"

    if re.search(r"\b(что значит|объясни)\b", t):
        return "explain"

    if re.search(r"\b(отличия|сравни|сравнение|против|vs|versus|лучше|хуже)\b", t):
        return "comparison"

    if re.search(r"\b(расход|топлив|бензин|масло)\b", t):
        return "consumption"

    if re.search(r"\b(отзывы|владельц|форум|мнения)\b", t):
        return "reviews"

    if re.search(r"\b(цена|стоит|рынок|дорого|дешево|выгодно)\b", t):
        return "price"

    if re.search(r"\b(проблем|боляч|ломается|ресурс|надежн|надёжн)\b", t):
        return "risks"

    return "primary"

def _resolve_identity(
    client: OpenAI,
    object_name: str,
    source_lines: List[str],
) -> Dict[str, Any]:

    resp = client.responses.create(
        **response_options(MODEL),
        input=[
            {
                "role": "system",
                "content": (
                    "Ты модуль извлечения идентичности физического объекта.\n"
                    "Верни только JSON без markdown.\n"
                    "Не пиши финальный отчет.\n"
                    "Твоя задача: по входному описанию и web-источникам определить объект, модель, серию, характеристики и доказательства.\n"
                    "Если точных данных нет — пиши null или пустой список.\n"
                    "Не обобщай по категории товара.\n"
                    "Не переноси характеристики других моделей.\n"
                    "Если OCR/vision прочитал модель, но web-источники находят близкую подтвержденную модель/серию с похожим написанием, предпочитай web-подтвержденный вариант.\n"
                    "Если OCR-модель не встречается в источниках, не делай её финальной моделью; перенеси её в uncertain_facts.\n"
                    "Если web-источники подтверждают конкретную линейку/серию, укажи её в series/model даже при ошибке OCR.\n"
                    "Формат JSON:\n"
                    "{\n"
                    '  "object_type": null,\n'
                    '  "brand": null,\n'
                    '  "model": null,\n'
                    '  "series": null,\n'
                    '  "modification": null,\n'
                    '  "category": null,\n'
                    '  "specs": [],\n'
                    '  "confirmed_facts": [],\n'
                    '  "uncertain_facts": [],\n'
                    '  "missing_data": [],\n'
                    '  "possible_models": [],\n'
                    '  "price_signals": [],\n'
                    '  "confidence": "low",\n'
                    '  "evidence": []\n'
                    "}"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"INPUT_OBJECT:\n{object_name}\n\n"
                    "WEB_SOURCES:\n"
                    + "\n\n".join(source_lines[:20])
                ),
            },
        ],
    )

    raw = (getattr(resp, "output_text", "") or "").strip()

    try:
        return json.loads(raw)
    except Exception:
        print(f"[general_object][identity_json_error] raw={raw[:1000]!r}", flush=True)
        return {
            "object_type": None,
            "brand": None,
            "model": None,
            "series": None,
            "modification": None,
            "category": None,
            "specs": [],
            "confirmed_facts": [],
            "uncertain_facts": [],
            "missing_data": [],
            "possible_models": [],
            "price_signals": [],
            "confidence": "low",
            "evidence": [],
        }

def _build_comparison_report(
    task_id: str,
    followup: str,
    resolved_identity: Dict[str, Any],
) -> str:
    client = OpenAI()

    resp = client.responses.create(
        **response_options(MODEL),
        input=[
            {
                "role": "system",
                "content": (
                    "Ты аналитик техники и физических объектов.\n"
                    "Сделай короткое практическое сравнение.\n"
                    "Не повторяй полный первичный отчет.\n"
                    "Не повторяй длинную идентификацию объекта.\n"
                    "Не лей воду.\n"
                    "Формат строго:\n\n"
                    "⚖️ Сравнение\n"
                    "- объект 1: ...\n"
                    "- объект 2: ...\n\n"
                    "📊 Отличия\n"
                    "- тяга:\n"
                    "- расход:\n"
                    "- вес:\n"
                    "- шум:\n"
                    "- надежность:\n"
                    "- ликвидность:\n"
                    "- обслуживание:\n"
                    "- цена владения:\n\n"
                    "✅ Где лучше первый\n"
                    "- ...\n\n"
                    "✅ Где лучше второй\n"
                    "- ...\n\n"
                    "🧠 Короткий вердикт\n"
                    "- ...\n"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"task_id: {task_id}\n"
                    f"followup_question: {followup}\n\n"
                    f"primary_object:\n{json.dumps(resolved_identity, ensure_ascii=False)}\n"
                ),
            },
        ],
    )

    return compact(getattr(resp, "output_text", "") or "")


def build_general_object_report(
    task_id: str,
    current_object: Dict[str, Any],
    followup: str = "",
) -> str:
    urls = current_object.get("urls") or []

    object_name = compact(
        (" ".join(urls) if urls else "")
        + " "
        + (
            current_object.get("display_name")
            or current_object.get("object_text")
            or current_object.get("raw_text")
            or ""
        )
    )

    if not object_name:
        return (
            "🔎 Анализ объекта\n\n"
            f"ID: {task_id}\n\n"
            "Не вижу объект анализа. Пришли фото, ссылку, скрин, название или текст объекта."
        )

    if not BRAVE_SEARCH_API_KEY:
        return (
            "🔎 Анализ объекта\n\n"
            f"ID: {task_id}\n\n"
            "Поиск не подключён: нет BRAVE_SEARCH_API_KEY.\n"
            "Для профиля анализа объекта нужен web-search, иначе Веся будет гадать."
        )

    print(f"[general_object][object_name] {object_name!r}", flush=True)
    print(f"[general_object][search_base] {_safe_search_base(object_name)!r}", flush=True)

    identity_queries = _build_identity_queries(object_name)
    review_queries = _build_review_queries(object_name, followup)
    price_queries = _build_price_queries(object_name)

    queries = (
        identity_queries
        + review_queries
        + price_queries
    )

    print(f"[general_object][queries] {json.dumps(queries, ensure_ascii=False)}", flush=True)

    all_results: List[Dict[str, str]] = []

    for q in queries:
        try:
            for item in _search_web(q):
                item["search_query"] = q
                all_results.append(item)
        except Exception as e:
            all_results.append({
                "title": "SEARCH_ERROR",
                "url": "",
                "description": f"{type(e).__name__}: {e}",
                "search_query": q,
            })

    seen = set()
    unique_results = []

    for item in all_results:
        key = item.get("url") or (item.get("title") or "") + (item.get("description") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        unique_results.append(item)

    relevant_results = [
        item for item in unique_results
        if _is_relevant_result(item, object_name)
    ]

    if relevant_results:
        unique_results = relevant_results[:35]
    else:
        unique_results = unique_results[:35]

    print(f"[general_object][results_count] all={len(all_results)} unique={len(unique_results)}", flush=True)
    for idx, item in enumerate(unique_results[:10], start=1):
        print(
            "[general_object][result] "
            f"{idx}. title={item.get('title')!r} url={item.get('url')!r} query={item.get('search_query')!r}",
            flush=True,
        )

    if not (os.getenv("OPENAI_API_KEY") or "").strip():
        lines = [
            f"🔎 {object_name} — анализ объекта",
            "",
            f"ID: {task_id}",
            "",
            "Поиск выполнен, но LLM-слой не подключён: нет OPENAI_API_KEY.",
            "",
            "Найденные источники:",
        ]

        for item in unique_results[:8]:
            lines.append(f"- {item.get('title') or 'Без названия'}")

        return "\n".join(lines)

    source_lines = []

    review_count = 0
    market_count = 0
    spec_count = 0

    for idx, item in enumerate(unique_results[:30], start=1):
        page_text = ""
        url = item.get("url") or ""

        if idx <= 8:
            page_text = _fetch_page_text(url)

        if page_text:
            print(
                f"[general_object][page_text] idx={idx} url={url!r} chars={len(page_text)}",
                flush=True,
            )

        source_lines.append(
            "- "
            + compact(item.get("title") or "")
            + "\n  "
            + compact(item.get("description") or "")
            + "\n  "
            + compact(item.get("url") or "")
            + ("\n  PAGE_TEXT: " + page_text[:2500] if page_text else "")
        )

        txt = (
            (item.get("title") or "")
            + " "
            + (item.get("description") or "")
            + " "
            + (item.get("url") or "")
        ).lower()

        if any(x in txt for x in ["отзыв", "review", "форум"]):
            review_count += 1

        if any(x in txt for x in [
            "характерист",
            "spec",
            "manual",
            "catalog",
            "official",
            "официаль",
        ]):
            spec_count += 1

        if any(x in txt for x in [
            "avito",
            "ozon",
            "wildberries",
            "wb",
            "цена",
            "купить",
        ]):
            market_count += 1

    print(
        f"[general_object][density] review={review_count} market={market_count} spec={spec_count}",
        flush=True,
    )

    client = OpenAI()

    report_mode = _detect_report_mode(followup)

    resolved_identity = _resolve_identity(  
        client=client,
        object_name=object_name,
        source_lines=source_lines,
    )

    print(
        "[general_object][resolved_identity] "
        + json.dumps(resolved_identity, ensure_ascii=False)[:2000],
        flush=True,
    )

    if report_mode in {"translate", "summary", "opinion", "explain"}:
        resp = client.responses.create(
            **response_options(MODEL),
            input=[
                {
                    "role": "system",
                    "content": (
                        "Ты продолжаешь диалог по УЖЕ ПРОАНАЛИЗИРОВАННОМУ объекту.\n"
                        "НЕ генерируй полный отчет заново.\n"
                        "Отвечай только на follow-up вопрос пользователя.\n"
                        "Используй current_object и resolved_identity как контекст.\n\n"
                        "Если режим translate — дай только перевод.\n"
                        "Если summary — дай краткий итог.\n"
                        "Если opinion — дай практическое мнение Веси.\n"
                        "Если explain — объясни только то, о чем спросили.\n\n"
                        "Без разделов полного отчета. Без повторов. Коротко."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"report_mode: {report_mode}\n"
                        f"followup: {followup}\n\n"
                        f"current_object:\n{json.dumps(current_object, ensure_ascii=False)}\n\n"
                        f"resolved_identity:\n{json.dumps(resolved_identity, ensure_ascii=False)}"
                    ),
                },
            ],
        )

        short_text = compact(getattr(resp, "output_text", "") or "")

        if short_text:
            return short_text

    if report_mode == "comparison":
        return _build_comparison_report(
            task_id=task_id,
            followup=followup,
            resolved_identity=resolved_identity,
        )    

    resp = client.responses.create(
        **response_options(MODEL),
        input=[
            {
                "role": "system",
                "content": (
                    "Ты аналитик физических объектов: товаров, техники, одежды, моторов, инструментов, снастей, электроники.\n"
                    "КРИТИЧНО:\n"
                    "- не смешивай разные линейки и поколения товара\n"
                    "- не переноси проблемы старых моделей на новые серии без прямых подтверждений\n"
                    "- если отзывов мало — прямо говори об этом\n"
                    "- если модель новая — не выдумывай массовые проблемы\n"
                    "- не делай generic выводы про 'все китайские моторы'\n"
                    "- отделяй подтвержденные проблемы от предположений\n"
                    "- оценивай уверенность выводов\n"
                    "- если данных мало — так и пиши\n"
                        "- используй resolved_identity как основной источник для модели, серии, характеристик и цены\n"
                    "- если report_mode != primary, не повторяй полный первичный отчет; отвечай только на уточняющий вопрос\n"
                    "- ОБЯЗАТЕЛЬНО убирай повторы: каждый раздел должен добавлять новую информацию, а не повторять уже сказанное\n"
                    "- название объекта, бренд, модель, серия и модификация называются подробно только один раз в блоке 'Что это'\n"
                    "- после первого упоминания используй короткие замены: 'мотор', 'эта модель', 'экземпляр', 'объект'\n"
                    "- запрещено повторять полное название модели в каждом разделе\n"
                    "- запрещено повторять одну и ту же характеристику в разных разделах, если она уже была названа\n"
                    "- блок 'Характеристики' должен быть компактным: только факты, без повторного доказательства идентичности\n"
                    "- блок 'Где применяется' не должен повторять модель, мощность, бренд и базовые характеристики\n"
                    "- блок 'Вердикт' не должен пересказывать отчет; только итоговая оценка и практический вывод\n"
                    "- если факт уже был назван выше — не повторяй его, а используй вывод из него\n"
                    "- если report_mode == comparison, дай структурированное сравнение в таблице/пунктах: тяга, расход, вес, надежность, обслуживание, цена, ликвидность, вердикт\n"
                    "- в блоке Аналоги запрещено повторять ту же модель, ту же линейку и соседние модификации как аналоги\n"
                    "- аналоги — это другие бренды или принципиально другие модели, сопоставимые по задаче и классу\n"
                    "- не упоминай источники, которые не относятся к объекту, даже если они есть в web_sources_for_reference_only\n"
                    "- если resolved_identity содержит evidence, опирайся сначала на него, а не на общий список web_sources_for_reference_only\n"
                    "- запрещено включать в отчет нерелевантные объекты из поиска: 3D-принтеры, радары, яхты, одноимённые бренды и unrelated pages\n"
                    "- если resolved_identity содержит модель/серию/характеристики — обязательно выведи их в отчёте\n"
                    "- если resolved_identity пустой или confidence low — прямо скажи, что точная идентификация не подтверждена\n"
                    "- сначала попытайся точно определить модель, серию, поколение и модификацию объекта\n"
                    "- перечисли все найденные технические характеристики\n"
                    "- разделяй: подтверждено / вероятно / не удалось подтвердить\n"
                    "- если найдены характеристики только частично — прямо перечисли, чего не хватает\n"
                    "- не отбрасывай слова из названия объекта как 'маркетинг' без подтверждения источниками\n"
                    "- если есть несколько возможных моделей — перечисли их и оцени вероятность\n"
                    "- запрещено писать финальную точную модель без подтверждения источниками\n"
                    "- запрещено приписывать состояние объекта: б/у, новый, грязный, рабочий, неисправный — если это не указано пользователем или не видно из входных данных\n"
                    "- если пользователь прямо уточнил модель/линию, используй это как основной контекст, но всё равно проверяй по web-источникам\n"
                    "- если web-поиск не дал характеристик, не лей воду: напиши, какие данные нужны для точной идентификации\n"
                    "Твоя задача — не болтать, а сделать практический анализ объекта по web-выдаче и данным пользователя.\n"
                    "Не заявляй точную оригинальность, серийники, гарантию или юридическую проверку.\n"
                    "Если данных мало — прямо скажи, что уверенность ограничена.\n"
                    "Если report_mode == comparison, формат строго:\n\n"
                    "⚖️ Сравнение\n"
                    "- объект 1\n"
                    "- объект 2\n\n"
                    "📊 Отличия по пунктам\n"
                    "- тяга:\n"
                    "- расход:\n"
                    "- вес:\n"
                    "- надежность:\n"
                    "- обслуживание:\n"
                    "- цена:\n"
                    "- ликвидность:\n\n"
                    "✅ Где лучше первый\n"
                    "- ...\n\n"
                    "✅ Где лучше второй\n"
                    "- ...\n\n"
                    "🧠 Вердикт\n"
                    "- ...\n\n"
                    "Если report_mode != comparison, формат строго:\n\n"
                    "🔎 Что это\n"
                    "- 1–3 строки: тип объекта, бренд/модель/серия только здесь, степень уверенности\n\n"
                    "🧾 Характеристики\n"
                    "- компактный список новых фактов без повторения полного названия объекта\n"
                    "- технические характеристики\n"
                    "- конструктивные особенности\n"
                    "- что подтверждено\n"
                    "- что не удалось подтвердить\n\n"
                    "📌 Где применяется\n"
                    "- только практическое применение; не повторяй бренд, модель и уже названные характеристики\n\n"
                    "🌐 Что пишут владельцы\n"
                    "+ ...\n"
                    "- ...\n\n"
                    "⚠️ Типовые проблемы\n"
                    "- ...\n\n"
                    "💰 По рынку\n"
                    "- примерный диапазон цен\n"
                    "- overpriced / норм / выгодно\n"
                    "- если цена не найдена — прямо сказать\n\n"
                    "🔁 Аналоги\n"
                    "- ...\n\n"
                    "🧠 Вердикт Веси\n"
                    "- короткий итог без пересказа характеристик: брать можно / спорно / лучше искать альтернативу"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"task_id: {task_id}\n"
                    f"object:\n{json.dumps(current_object, ensure_ascii=False)}\n\n"
                    f"followup:\n{followup}\n\n"
                    f"report_mode: {report_mode}\n\n"
                    f"resolved_identity:\n{json.dumps(resolved_identity, ensure_ascii=False)}\n\n"
                    f"review_density: {review_count}\n"
                    f"market_density: {market_count}\n"
                    f"spec_density: {spec_count}\n"
                    f"search_base: {_safe_search_base(object_name)}\n\n"
                    f"web_sources_for_reference_only:\n" + "\n\n".join(source_lines[:8])
                ),
            },
        ],
    )

    text = compact(getattr(resp, "output_text", "") or "")

    if not text:
        return (
            f"🔎 {object_name} — анализ объекта\n\n"
            f"ID: {task_id}\n\n"
            "Не удалось собрать вывод по источникам."
        )

    return text