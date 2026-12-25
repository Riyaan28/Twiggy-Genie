"""Facts-first response with a deterministic fallback."""

from typing import Any

from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.state import GenieState


def _fact_names(value: Any) -> list[str]:
    names: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"name", "restaurant_name"} and isinstance(item, str) and item.strip():
                names.append(item.strip())
            else:
                names.extend(_fact_names(item))
    elif isinstance(value, list):
        for item in value:
            names.extend(_fact_names(item))
    return names


def names_preserved(reply: str, facts: dict[str, Any]) -> bool:
    """Reject a reply that partially mentions a known menu or restaurant name."""
    folded = reply.casefold()
    for name in _fact_names(facts):
        name_folded = name.casefold()
        if name_folded in folded:
            continue
        words = name_folded.split()
        if len(words) > 1 and any(
            " ".join(words[:size]) in folded for size in range(2, len(words))
        ):
            return False
    return True


def template(state: GenieState) -> str:
    error = state.get("error") or {}
    style = state.get("reply_style", "en")
    if error:
        return str(
            error.get("message")
            or (
                "Samajh nahi aaya, dobara bolein?"
                if style != "en"
                else "I couldn't complete that request."
            )
        )
    facts = state.get("facts", {})
    if "question" in facts:
        return str(facts["question"])
    if state.get("preview_card"):
        return (
            "Yeh aapka order preview hai. Place karne ke liye haan boliye."
            if style != "en"
            else "Here is your order preview. Please approve it to place the order."
        )
    order_view = state.get("order_view") or {}
    if order_view:
        return (
            f"Aapka order {order_view.get('status', 'ready')} hai."
            if style != "en"
            else f"Your order is {order_view.get('status', 'ready')}."
        )
    if facts.get("options"):
        return (
            "Aapki preferences ke hisaab se kuch options mile."
            if style != "en"
            else "I found a few options that fit your preferences."
        )
    if facts.get("group_link"):
        link = facts["group_link"]
        return (
            f"Group created. Share {link['join_url']} with your friends. "
            f"Group ID: {link['group_id']}."
        )
    if facts.get("group"):
        group = facts["group"]
        return f"Group {group['group_id']} is {group['status']}. Total: ₹{group['total']}."
    if facts.get("cart"):
        return "Aapka cart update ho gaya." if style != "en" else "Your cart has been updated."
    return "Aap kya khana chahenge?" if style != "en" else "What would you like to eat?"


async def respond(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    facts = state.get("facts", {})
    style = state.get("reply_style", "en")

    def say(en: str, hi: str, mixed: str) -> str:
        return {"hi_deva": hi, "hi_latn": mixed}.get(style, en)

    fallback = template(state)
    options = facts.get("options") or facts.get("alternatives") or []
    if facts.get("no_match"):
        fallback = say(
            "No exact match meets your filters.",
            "आपकी शर्तों के अनुसार कोई सटीक विकल्प नहीं मिला।",
            "Aapke filters ka exact match nahi mila.",
        )
    elif options:
        fallback = say(
            "Here are dishes that match your preferences.",
            "आपकी पसंद के अनुसार ये व्यंजन मिले हैं।",
            "Aapki pasand ke hisaab se ye dishes mili hain.",
        )
    elif style != "en":
        slot = (state.get("pending_question") or {}).get("slot")
        if slot == "city":
            fallback = say("", "किस शहर में खाना ढूँढें?", "Kis city mein khana dhoondhein?")
        elif slot == "diet":
            fallback = say(
                "", "पहले अपनी आहार पसंद सेट करें।", "Pehle apni diet preferences set karein."
            )
        elif state.get("error"):
            fallback = say(
                "",
                "यह अनुरोध पूरा नहीं हो सका। अपनी पसंद और कार्ट जाँचें।",
                "Yeh request poori nahi hui. Apni preferences aur cart check karein.",
            )
        elif state.get("order_view"):
            fallback = say("", "आपके ऑर्डर की स्थिति: ", "Aapke order ka status: ") + str(
                (state.get("order_view") or {}).get("status", "")
            )
        elif state.get("preview_card"):
            fallback = say(
                "", "ऑर्डर की समीक्षा करें और पुष्टि करें।", "Order review karke confirm karein."
            )
        elif facts.get("cart"):
            fallback = say("", "आपका कार्ट अपडेट हो गया है।", "Aapka cart update ho gaya.")
        else:
            fallback = say(
                "",
                "आप किस व्यंजन या ऑर्डर के बारे में पूछना चाहते हैं?",
                "Kis dish ya order ke baare mein poochna chahenge?",
            )
    if options or state.get("preview_card"):
        cards = [state["preview_card"]] if state.get("preview_card") else []
        if not cards and options:
            cards = [
                {
                    **{
                        key: option.get(key)
                        for key in (
                            "veg_type",
                            "allergens",
                            "spice_level",
                            "rating",
                            "prep_minutes",
                        )
                    },
                    "type": "dish",
                    "dish_id": option.get("id"),
                    "name": option.get("name"),
                    "restaurant_name": option.get("restaurant_name"),
                    "price": option.get("price"),
                    "eta_minutes": option.get("eta_minutes"),
                    "eligible": option.get("eligible", True),
                }
                for option in options[:3]
            ]
    else:
        cards = []
    if (facts or state.get("preview_card") or state.get("order_view")) and not (
        facts.get("group_link") or facts.get("group")
    ):
        try:
            phrased = await runtime.context.llm.complete(
                [
                    {
                        "role": "system",
                        "content": (
                            "Phrase the supplied food-assistant response naturally "
                            "in the requested language. "
                            "Keep facts, dishes, prices, actions, and safety claims unchanged. "
                            "Return only the phrased response."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Language style: {style}. Grounded response: {fallback}",
                    },
                ],
                structured=False,
            )
            expected_script = style == "hi_deva"
            script_matches = not expected_script or any(
                "\u0900" <= char <= "\u097f" for char in phrased
            )
            import re

            forbidden = re.search(
                r"(?i)\b(?:cnf_|tg_|confirmation|pre-approved|address|https?://)",
                phrased,
            )
            allowed_numbers = set(re.findall(r"\d+(?:\.\d+)?", str(facts)))
            new_numbers = set(re.findall(r"\d+(?:\.\d+)?", phrased)) - allowed_numbers
            if (
                phrased.strip()
                and script_matches
                and names_preserved(phrased, facts)
                and not forbidden
                and not new_numbers
            ):
                fallback = phrased.strip()[:1200]
        except Exception as error:
            from app.core.logging import get_logger

            get_logger(__name__).warning(
                "response_phrasing_unavailable", error_type=type(error).__name__
            )
    return {"assistant_message": fallback, "cards": cards}
