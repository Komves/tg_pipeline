"""Model settings and API options shared by Vesya. Never read or log API keys."""
import os
import json
import re

DEFAULT_DIALOG_MODEL = "gpt-6-luna"
DEFAULT_ANALYTICS_MODEL = "gpt-5.4-mini"
DEFAULT_TRANSCRIBE_MODEL = "gpt-transcribe"


def response_options(model: str) -> dict:
    """Luna defaults to medium reasoning; keep ordinary requests fast and cheap."""
    options = {"model": model}
    if model == DEFAULT_DIALOG_MODEL or model.startswith(DEFAULT_DIALOG_MODEL + "-"):
        options["reasoning"] = {"effort": "none"}
    return options


def chat_options(model: str) -> dict:
    """Keep JSON/vision Chat Completions compatible with Luna and temperature."""
    options = {"model": model}
    if model == DEFAULT_DIALOG_MODEL or model.startswith(DEFAULT_DIALOG_MODEL + "-"):
        options["reasoning_effort"] = "none"
    return options


def model_config_summary() -> dict:
    """Only nonsecret model identifiers. Used for deploy verification."""
    dialog = os.getenv("V_DIALOG_MODEL", DEFAULT_DIALOG_MODEL)
    return {
        "dialog": dialog,
        "vision": os.getenv("V_VISION_MODEL", dialog),
        "analytics": os.getenv("V_ANALYTICS_MODEL", DEFAULT_ANALYTICS_MODEL),
        "persona": os.getenv("V_CHAT_MODEL", DEFAULT_DIALOG_MODEL),
        "gmail": os.getenv("V_GMAIL_SUMMARY_MODEL") or dialog,
        "secretary": os.getenv("V_SECRETARY_MODEL", DEFAULT_DIALOG_MODEL),
        "receipt": os.getenv("GPT_RECEIPT_MODEL", DEFAULT_DIALOG_MODEL),
        "news": os.getenv("NEWS_OPENAI_MODEL", os.getenv("C_OPENAI_MODEL", DEFAULT_DIALOG_MODEL)),
        "birthday": os.getenv("V_BIRTHDAY_MODEL") or dialog,
        "voice_stt": os.getenv("V_VOICE_STT_MODEL", DEFAULT_TRANSCRIBE_MODEL),
        "file_stt": os.getenv("V_TRANSCRIBE_MODEL", DEFAULT_TRANSCRIBE_MODEL),
    }


def unwrap_dialog_reply(text: str) -> str:
    """Extract user-facing text only from known internal intent/reply envelopes.

    Do not strip arbitrary JSON (the user may explicitly ask for JSON).
    Never use a leaked intent to trigger an action.
    """
    value = (text or "").strip()
    for _ in range(3):
        candidate = value
        fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", candidate, re.IGNORECASE)
        if fenced:
            candidate = fenced.group(1).strip()
        if not candidate.startswith("{"):
            break
        try:
            obj = json.loads(candidate)
        except (ValueError, TypeError):
            break
        if not isinstance(obj, dict) or not isinstance(obj.get("intent"), str):
            break
        if not isinstance(obj.get("reply"), str):
            break
        if obj["intent"].strip().lower() not in {
            "chat", "news", "content", "web_search", "youtube_search",
            "research_count", "research_aggregate", "research_clarify", "end",
        }:
            break
        if not set(obj).issubset({"intent", "reply", "query", "action", "object", "confidence"}):
            break
        value = obj["reply"].strip()
    return value
