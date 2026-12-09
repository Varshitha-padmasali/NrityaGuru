"""Flatten a stored FeedbackResult into the plain text the results page shows."""


def feedback_text(result_json: dict) -> str:
    body = result_json.get("feedback")
    if not isinstance(body, dict) or not isinstance(body.get("overall_summary"), str):
        return ""
    parts = [result_json["notice"]] if isinstance(result_json.get("notice"), str) else []
    parts.append(body["overall_summary"])
    for title, key in (("What was measured", "observations"), ("Try next", "suggestions")):
        lines = [f"- {item['text']}" for item in body.get(key) or [] if isinstance(item, dict) and item.get("text")]
        if lines:
            parts.append("\n".join([f"{title}:", *lines]))
    return "\n\n".join(parts)
