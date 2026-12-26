"""Deterministic commerce operations through the private MCP gateway."""

import re
from typing import Any

from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.nodes.clarify_gate import question
from app.agent.policies.decisions import allowed, stricter
from app.agent.policies.ranking import matches, score
from app.agent.state import GenieState
from app.core.errors import AppError, ErrorCode


async def preview(
    state: GenieState, deps: Deps, cart: dict[str, Any], budget: int | None
) -> dict[str, Any]:
    if cart.get("items"):
        menu = await deps.tool("get_menu", {"restaurant_id": cart["restaurant_id"]})
        dishes = {dish["id"]: dish for dish in menu["dishes"]}
        for item in cart["items"]:
            if not allowed(
                dishes.get(item["dish_id"], {}),
                stricter(state.get("profile_view", {}).get("diet"), state.get("session_diet")),
                state.get("session_exclusions", set()),
            ):
                raise AppError(ErrorCode.CONFIRMATION_STALE, details={"session_restriction": True})
    raw = await deps.tool("preview_order", {"budget_cap": budget} if budget else {})
    card = {key: value for key, value in raw.items() if key != "confirmation_id"}
    return {
        "preview_card": card,
        "confirmation_id": raw["confirmation_id"],
        "cart_view": cart,
        "gate": {
            "pending": True,
            "stage": "approval",
            "ack_given": False,
            "expires_at": card["expires_at"],
            "requires_high_value_ack": card["requires_high_value_ack"],
        },
        "constraints": {"max_total": budget},
        "pending_question": None,
        "error": None,
        "facts": {},
        "assistant_message": "",
    }


def order_key(text: str, state: GenieState) -> str | None:
    match = re.search(r"\bORD-[A-Z2-7]{6}\b", text.upper())
    return match[0] if match else state.get("latest_order_id")


def selection(state: GenieState) -> str | None:
    intent, cart = state.get("intent", {}), state.get("cart_view", {})
    lines = cart.get("items", [])
    for ref in intent.get("references", []):
        if ref.get("kind") == "ordinal" and ref.get("index"):
            candidates = state.get("candidates", [])
            index = ref["index"] - 1
            return str(candidates[index]["id"]) if index < len(candidates) else None
    terms = intent.get("dish_terms", [])
    matching = [line for line in lines if terms and matches(line["name"], terms)]
    if terms and len(matching) != 1:
        return None
    known = state.get("last_touched_dish_id")
    if matching:
        return str(matching[0]["dish_id"])
    if any(line["dish_id"] == known for line in lines):
        return known
    return str(lines[0]["dish_id"]) if len(lines) == 1 else None


async def candidates(
    state: GenieState, deps: Deps, *, alternatives: bool = False
) -> list[dict[str, Any]]:
    intent = state.get("intent", {})
    exclusions = state.get("session_exclusions", set())
    terms = [] if alternatives else intent.get("dish_terms", [])
    qty = intent.get("quantity") or 1
    cap = intent.get("max_total") or state.get("profile_view", {}).get("default_budget")
    cap_eta = intent.get("max_eta_minutes")
    spice = intent.get("spice")
    filters: dict[str, Any] = {"limit": 25, "exclude_allergens": sorted(exclusions)}
    city = intent.get("city") or state.get("profile_view", {}).get("city")
    if city:
        filters["city"] = city
    if intent.get("cuisine"):
        filters["cuisine"] = intent["cuisine"]
    if cap:
        filters["max_price"] = max(1, cap // qty)
    if cap_eta:
        filters["max_eta_minutes"] = cap_eta
    if spice:
        if spice["op"] in ("eq", "gte"):
            filters["spice_min"] = spice["level"]
        if spice["op"] in ("eq", "lte"):
            filters["spice_max"] = spice["level"]
    found: dict[str, dict[str, Any]] = {}
    ref = intent.get("restaurant_ref")
    for term in terms or [None]:
        args = dict(filters)
        if term and not ref:
            args["dish_query"] = term
        result = await deps.tool("search_restaurants", args)
        restaurants = result["restaurants"]
        if ref:
            restaurants = [r for r in restaurants if r["name"].casefold() == ref.casefold().strip()]
            if not restaurants:
                break
        for restaurant in restaurants[:3]:
            menu = await deps.tool("get_menu", {"restaurant_id": restaurant["id"]})
            for dish in menu["dishes"]:
                if not allowed(
                    dish,
                    stricter(state.get("profile_view", {}).get("diet"), state.get("session_diet")),
                    exclusions,
                ):
                    continue
                if not matches(dish["name"], [term] if term else []):
                    continue
                if cap and dish["price"] * qty > cap or cap_eta and dish["eta_minutes"] > cap_eta:
                    continue
                if dish["spice_level"] < filters.get("spice_min", 0):
                    continue
                if dish["spice_level"] > filters.get("spice_max", 5):
                    continue
                if strict_ref := intent.get("restaurant_ref"):
                    if restaurant["name"].casefold() != strict_ref.casefold().strip():
                        continue
                found[dish["id"]] = {**dish, "restaurant_name": restaurant["name"]}
    return sorted(
        found.values(),
        key=lambda dish: score(
            dish,
            price_cap=cap,
            eta_cap=cap_eta,
            cuisine_match=bool(intent.get("cuisine")),
            term_match=bool(terms),
            spice_fit=bool(spice),
        ),
    )[:3]


async def act(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context
    intent, plan = state.get("intent", {}), state.get("plan", {})
    branch = plan.get("branch")
    cart = state.get("cart_view", {})
    pending = state.get("pending_question") or {}
    cap = intent.get("max_total")
    if state.get("recovery") == "re_preview":
        cap = state.get("constraints", {}).get("max_total")
        return await preview(state, deps, (await deps.tool("view_cart", {})), cap)
    if state.get("recovery") == "alternatives":
        options = await candidates(state, deps, alternatives=True)
        return {"facts": {"alternatives": options}, "candidates": options}
    if branch in ("track", "confirm_cancel"):
        key = (
            pending.get("order_id")
            if branch == "confirm_cancel"
            else order_key(state.get("text", ""), state)
        )
        if not key:
            return question("order", "Which order would you like me to look up?")
        order = await deps.tool(
            "cancel_order" if branch == "confirm_cancel" else "track_order", {"order_id": key}
        )
        return {"order_view": order, "facts": {"order": order}, "pending_question": None}
    if branch == "group":
        group_match = re.search(
            r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b",
            state.get("text", ""),
        )
        if group_match:
            summary = await deps.tool("get_group_summary", {"group_id": group_match[0]})
            if re.search(r"\b(preview|checkout|place)\b", state.get("text", ""), re.I):
                result = await deps.tool(
                    "preview_group_order",
                    {"group_id": group_match[0], "expected_version": summary["version"]},
                )
                card = {key: value for key, value in result.items() if key != "confirmation_id"}
                return {
                    "group_id": group_match[0],
                    "preview_card": card,
                    "confirmation_id": result["confirmation_id"],
                    "gate": {
                        "pending": True,
                        "stage": "approval",
                        "ack_given": False,
                        "expires_at": result["expires_at"],
                        "requires_high_value_ack": result["requires_high_value_ack"],
                    },
                    "facts": {"group": summary},
                }
            return {"facts": {"group": summary}}
        restaurant_match = re.search(r"\bR[0-9]{3}\b", state.get("text", ""), re.I)
        restaurant_id = restaurant_match[0].upper() if restaurant_match else None
        if not restaurant_id and intent.get("restaurant_ref"):
            search = await deps.tool(
                "search_restaurants",
                {"city": intent.get("city") or state.get("profile_view", {}).get("city")},
            )
            restaurants = [
                row
                for row in search["restaurants"]
                if row["name"].casefold() == intent["restaurant_ref"].casefold()
            ]
            if len(restaurants) == 1:
                restaurant_id = restaurants[0]["id"]
        if restaurant_id:
            group = await deps.tool(
                "create_group_order",
                {"restaurant_id": restaurant_id, "budget_cap_total": cap}
                if cap
                else {"restaurant_id": restaurant_id},
            )
            return {
                "group_id": group["group_id"],
                "facts": {
                    "group_link": {"group_id": group["group_id"], "join_url": group["join_url"]}
                },
            }
        result = await deps.tool(
            "get_recommendations",
            {"city": intent.get("city") or state.get("profile_view", {}).get("city"), "limit": 10},
        )
        options = [dish for dish in result.get("dishes", []) if dish.get("eligible")]
        if not options:
            return {"facts": {"no_match": True, "options": []}, "candidates": []}
        return {"facts": {"options": options}, "candidates": options}
    unsupported = intent.get("unsupported_exclusions", []) or state.get("sniffed", {}).get(
        "unsupported"
    )
    if unsupported:
        return {
            "facts": {
                "unverifiable": True,
                "question": "I cannot verify that this menu excludes "
                + ", ".join(unsupported)
                + ". Please choose a dish with verified ingredients.",
            },
            "pending_question": None,
        }
    if branch == "checkout":
        return await preview(state, deps, cart, cap)
    if branch == "replacement_choice":
        updated = await deps.tool("replace_cart_item", pending["replacement"])
        return {"cart_view": updated, "facts": {"cart": updated}, "pending_question": None}
    if branch == "new_cart_ok":
        target, quantity, cap = pending["target"], pending["quantity"], pending.get("cap")
    elif branch == "cart_edit":
        modification = (intent.get("modification") or {}).get("kind")
        if intent.get("action") == "replace_item" or modification:
            lines = cart.get("items", [])
            target = state.get("last_touched_dish_id")
            if len(lines) == 1:
                target = lines[0]["dish_id"]
            old_line = next((line for line in lines if line["dish_id"] == target), None)
            if not old_line:
                return question("target_item", "Which cart item should I replace?")
            menu = await deps.tool("get_menu", {"restaurant_id": cart["restaurant_id"]})
            choices = [
                dish
                for dish in menu["dishes"]
                if dish["id"] != target
                and allowed(
                    dish,
                    stricter(state.get("profile_view", {}).get("diet"), state.get("session_diet")),
                    state.get("session_exclusions", set()),
                )
                and (modification != "cheaper" or dish["price"] < old_line["unit_price"])
                and (modification != "less_spicy" or dish["spice_level"] < old_line["spice_level"])
                and (modification != "more_spicy" or dish["spice_level"] > old_line["spice_level"])
                and matches(dish["name"], intent.get("dish_terms", []))
            ]
            if not choices:
                return {"facts": {"no_match": True}, "pending_question": None}
            dish = min(choices, key=lambda item: (item["price"], item["id"]))
            return question(
                "replacement_choice",
                f"Replace {old_line['name']} with {dish['name']}? Reply yes to swap.",
                replacement={
                    "dish_id": dish["id"],
                    "old_dish_id": target,
                    "quantity": old_line["quantity"],
                    "expected_version": cart["version"],
                    "mode": "add",
                    "exclude_allergens": sorted(state.get("session_exclusions", set())),
                },
            )
        target = selection(state)
        if target is None:
            raise AppError(ErrorCode.UNRESOLVED_REFERENCE)
        old = next((i["quantity"] for i in cart.get("items", []) if i["dish_id"] == target), 0)
        action = intent.get("action")
        quantity = 0 if action == "remove_item" else (intent.get("quantity") or 1)
        if action == "add_more":
            quantity += old
    else:
        if branch == "usual":
            usual = await deps.tool("get_usual_orders", {})
            options = usual["usual_orders"][0]["dishes"] if usual["usual_orders"] else []
        else:
            if len(intent.get("dish_terms", [])) > 1 and plan.get("commitment") == "order":
                return question("dish", "Which dish should I add first?")
            if branch == "recommend":
                recommendation_args: dict[str, Any] = {"limit": 10}
                for source, target_key in (
                    ("city", "city"),
                    ("max_total", "max_price"),
                    ("cuisine", "cuisine"),
                ):
                    if intent.get(source):
                        recommendation_args[target_key] = intent[source]
                recommended = await deps.tool("get_recommendations", recommendation_args)
                options = [dish for dish in recommended.get("dishes", []) if dish.get("eligible")]
            else:
                options = await candidates(state, deps)
        if not options:
            if intent.get("restaurant_ref"):
                nearby = await candidates(state, deps, alternatives=True)
                return {
                    "facts": {
                        "question": "That restaurant has no matching dishes. "
                        "Here are eligible alternatives nearby.",
                        "options": nearby,
                    },
                    "candidates": nearby,
                    "pending_question": None,
                }
            nearby = await candidates(state, deps, alternatives=True)
            return {
                "facts": {"no_match": True, "alternatives": nearby},
                "candidates": nearby,
                "pending_question": None,
            }
        if plan.get("commitment") != "order" and branch != "usual":
            return {"candidates": options, "facts": {"options": options}, "pending_question": None}
        prices = [dish["price"] for dish in options]
        if max(prices) > 1.3 * min(prices) and "recommend" not in state.get("text", "").casefold():
            return {
                **question("option_choice", "Which of these options would you like?"),
                "candidates": options,
                "facts": {"question": "Which option would you like?", "options": options},
            }
        picked = options[0]
        target, quantity = picked["id"], intent.get("quantity") or 1
        if cart.get("restaurant_id") and cart["restaurant_id"] != picked["restaurant_id"]:
            return question(
                "new_cart_ok",
                "Start a new cart for this restaurant?",
                target=target,
                quantity=quantity,
                cap=cap,
            )
    if quantity > 20:
        return question("quantity", "How many portions would you like, up to 20 per dish?")
    params = {
        "dish_id": target,
        "quantity": quantity,
        "mode": "set",
        "exclude_allergens": sorted(state.get("session_exclusions", set())),
        "start_new_cart": branch == "new_cart_ok",
    }
    if cap:
        params["budget_cap"] = cap
    new_cart = await deps.tool("add_to_cart", params)
    if (
        branch in ("search_order", "new_cart_ok", "usual")
        or state.get("recovery") == "modified_preview"
    ):
        result = await preview(state, deps, new_cart, cap)
    else:
        result = {"cart_view": new_cart, "facts": {"cart": new_cart}, "pending_question": None}
    return {**result, "last_touched_dish_id": target}
