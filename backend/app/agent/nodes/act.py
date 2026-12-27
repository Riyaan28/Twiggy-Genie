"""Deterministic commerce operations through the private MCP gateway."""

import re
from typing import Any

from langgraph.runtime import Runtime

from app.agent.deps import Deps
from app.agent.nodes.clarify_gate import question
from app.agent.policies.decisions import allowed, stricter
from app.agent.policies.item_references import resolve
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


def effective_diet(state: GenieState) -> str | None:
    return stricter(state.get("profile_view", {}).get("diet"), state.get("session_diet"))


async def candidates(
    state: GenieState, deps: Deps, *, alternatives: bool = False, more: bool = False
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
    seen = {item["id"] for item in state.get("shown_items", {}).values()} if more else set()
    seen_names = (
        {
            (item["restaurant_id"], (item["name"] or "").casefold())
            for item in state.get("shown_items", {}).values()
        }
        if more
        else set()
    )
    ref = intent.get("restaurant_ref")
    for term in terms or [None]:
        args = dict(filters)
        if term and not ref:
            args["dish_query"] = term
        if more and deps.catalogue:
            # Expand the same eligible catalogue search without changing its public response.
            result = await deps.catalogue.search(deps.caller, args, match_limit=25)
            restaurants = [row.model_dump(mode="json") for row in result.restaurants]
        else:
            restaurants = (await deps.tool("search_restaurants", args))["restaurants"]
        if ref:
            restaurants = [r for r in restaurants if r["name"].casefold() == ref.casefold().strip()]
            if not restaurants:
                break
        for restaurant in restaurants if more else restaurants[:3]:
            if more and not ref:
                dishes = restaurant.get("matching_dishes", [])
            else:
                menu = await deps.tool("get_menu", {"restaurant_id": restaurant["id"]})
                dishes = menu["dishes"]
            # Search applies additional allergens and rejects unknown allergen data.
            verified = {dish["id"] for dish in restaurant.get("matching_dishes", [])}
            for dish in dishes:
                if dish["id"] in seen:
                    continue
                if exclusions and dish["id"] not in verified:
                    continue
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
    ranked = sorted(
        found.values(),
        key=lambda dish: score(
            dish,
            price_cap=cap,
            eta_cap=cap_eta,
            cuisine_match=bool(intent.get("cuisine")),
            term_match=bool(terms),
            spice_fit=bool(spice),
        ),
    )
    options = []
    for dish in ranked:
        key = (dish["restaurant_id"], dish["name"].casefold())
        if key in seen_names:
            continue
        seen_names.add(key)
        options.append(dish)
        if len(options) == 3:
            break
    return options


async def checked_dish(
    state: GenieState, deps: Deps, selected: dict[str, Any]
) -> dict[str, Any] | None:
    menu = await deps.tool("get_menu", {"restaurant_id": selected["restaurant_id"]})
    dish = next((item for item in menu["dishes"] if item["id"] == selected["id"]), None)
    if not dish or not allowed(dish, effective_diet(state), state.get("session_exclusions", set())):
        return None
    return {**dish, "restaurant_name": menu.get("restaurant", {}).get("name") or "this restaurant"}


def diet_offer(
    state: GenieState,
    dish: dict[str, Any],
    quantity: int,
    cap: int | None,
) -> dict[str, Any] | None:
    conflicts = state.get("diet_conflicts", {})
    term = next((term for term in conflicts if matches(dish["name"], [term])), None)
    if not term:
        return None
    cart = state.get("cart_view", {})
    if cart.get("restaurant_id") and cart["restaurant_id"] != dish["restaurant_id"]:
        return {
            "facts": {
                "question": f"{dish['name']} fits your current diet, but your cart "
                "contains items from another restaurant. Finish or clear that cart, "
                "then ask for this dish again."
            },
            "pending_question": None,
        }
    return question(
        "diet_cart_ok",
        f"{quantity} × {dish['name']} from {dish['restaurant_name']} fits your current diet. "
        "Type yes to add it to your cart, or no to leave the cart unchanged.",
        target=dish["id"],
        quantity=quantity,
        cap=cap,
        restaurant_id=dish["restaurant_id"],
        cart_version=cart.get("version", 0),
        name=dish["name"],
        restaurant_name=dish["restaurant_name"],
        conflict_term=term,
    )


def cart_switch(
    state: GenieState,
    dish: dict[str, Any],
    quantity: int,
    cap: int | None,
    *,
    cart_only: bool,
) -> dict[str, Any] | None:
    cart = state.get("cart_view", {})
    if not cart.get("restaurant_id") or cart["restaurant_id"] == dish["restaurant_id"]:
        return None
    return question(
        "new_cart_ok",
        f"Replace your current cart with {quantity} × {dish['name']}?",
        target=dish["id"],
        quantity=quantity,
        cap=cap,
        cart_only=cart_only,
        cart_version=cart.get("version", 0),
    )


async def act(state: GenieState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context
    intent, plan = state.get("intent", {}), state.get("plan", {})
    branch = plan.get("branch")
    cart = state.get("cart_view", {})
    pending = state.get("pending_question") or {}
    cap = intent.get("max_total")
    add_mode = "set"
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
            deps.group_invites.append(
                {"group_id": group["group_id"], "join_url": group["join_url"]}
            )
            return {
                "group_id": group["group_id"],
                "facts": {"group_created": True},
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
    if branch == "more_options":
        if not state.get("discovery_intent"):
            return question("craving", "What would you like me to look for?")
        options = await candidates(state, deps, more=True)
        if not options:
            return {"facts": {"more_exhausted": True}, "pending_question": None}
        return {"facts": {"options": options}, "candidates": options, "pending_question": None}
    if branch == "checkout":
        return await preview(state, deps, cart, cap)
    if branch == "replacement_choice":
        updated = await deps.tool("replace_cart_item", pending["replacement"])
        return {"cart_view": updated, "facts": {"cart": updated}, "pending_question": None}
    if branch == "decline":
        return {"facts": {"question": "Okay, I won't make that change."}, "pending_question": None}
    if branch == "diet_cart_ok":
        target, quantity, cap = pending["target"], pending["quantity"], pending.get("cap")
        menu = await deps.tool("get_menu", {"restaurant_id": pending["restaurant_id"]})
        dish = next((row for row in menu["dishes"] if row["id"] == target), None)
        if not dish or not allowed(
            dish,
            stricter(state.get("profile_view", {}).get("diet"), state.get("session_diet")),
            state.get("session_exclusions", set()),
        ):
            return {
                "facts": {
                    "question": "This dish no longer fits your current restrictions. "
                    "I haven't added it to your cart."
                },
                "pending_question": None,
            }
        if cart.get("version", 0) != pending["cart_version"]:
            return {
                "facts": {
                    "question": "Your cart has changed. Please request the dish again "
                    "so I can show an updated offer."
                },
                "pending_question": None,
            }
    elif branch == "new_cart_ok":
        if "cart_version" in pending and pending["cart_version"] != cart.get("version", 0):
            return {
                "facts": {"question": "Your cart has changed. Please make your request again."},
                "pending_question": None,
            }
        target, quantity, cap = pending["target"], pending["quantity"], pending.get("cap")
    elif branch == "option_choice" or (
        branch == "add_item"
        and (
            not intent.get("dish_terms")
            or any(ref.get("kind") != "name" for ref in intent.get("references", []))
        )
    ):
        selected = resolve(state, adding=True)
        if not selected:
            return question(
                "add_target",
                "Which item should I add? Tell me its item number or name.",
                quantity=intent.get("quantity") or pending.get("quantity"),
            )
        picked = await checked_dish(state, deps, selected)
        if not picked:
            return {
                "facts": {"question": "That item is no longer eligible. Please choose another."},
                "pending_question": None,
            }
        target = picked["id"]
        quantity = intent.get("quantity") or pending.get("quantity") or 1
        cap = cap or pending.get("cap") or selected.get("max_total")
        if update := diet_offer(state, picked, quantity, cap):
            return update
        cart_only = branch == "add_item" or bool(pending.get("cart_only"))
        if update := cart_switch(state, picked, quantity, cap, cart_only=cart_only):
            return update
        if cart_only:
            add_mode = "add"
    elif branch == "cart_edit":
        modification = (intent.get("modification") or {}).get("kind")
        if intent.get("action") == "replace_item" or modification:
            lines = cart.get("items", [])
            selected = resolve(state)
            target = selected["id"] if selected else None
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
        selected = resolve(state)
        if selected is None:
            return question("target_item", "Which cart item should I change?", intent=intent)
        target = selected["id"]
        old = selected["quantity"]
        action = intent.get("action")
        requested = intent.get("quantity")
        if action == "remove_item":
            if requested and requested > old:
                return question(
                    "quantity",
                    f"There are only {old} portions. How many should I remove?",
                    intent=intent,
                )
            quantity = old - requested if requested else 0
        else:
            quantity = requested or 1
            if action == "add_more":
                if old + quantity > 20:
                    return question("quantity", "A cart item can have at most 20 portions.")
                add_mode = "add"
    else:
        if branch == "usual":
            usual = await deps.tool("get_usual_orders", {})
            options = usual["usual_orders"][0]["dishes"] if usual["usual_orders"] else []
        else:
            if len(intent.get("dish_terms", [])) > 1 and plan.get("commitment") == "order":
                return question("dish", "Which dish should I add first?")
            if branch == "recommend":
                exclusions = state.get("session_exclusions", set())
                recommendation_args: dict[str, Any] = {"limit": 10}
                if exclusions:
                    recommendation_args["exclude_allergens"] = sorted(exclusions)
                for source, target_key in (
                    ("city", "city"),
                    ("max_total", "max_price"),
                    ("cuisine", "cuisine"),
                ):
                    if intent.get(source):
                        recommendation_args[target_key] = intent[source]
                recommended = await deps.tool("get_recommendations", recommendation_args)
                diet = stricter(
                    state.get("profile_view", {}).get("diet"), state.get("session_diet")
                )
                options = [
                    dish
                    for dish in recommended.get("dishes", [])
                    if allowed(dish, diet, exclusions)
                ]
            else:
                options = await candidates(state, deps)
        if not options:
            terms = intent.get("dish_terms", [])
            profile = state.get("profile_view", {})
            city = intent.get("city") or profile.get("city")
            if (
                branch in {"search_order", "add_item"}
                and deps.catalogue
                and city
                and len(terms) == 1
            ):
                block = await deps.catalogue.explain_dish_block(
                    deps.caller,
                    city=city,
                    term=terms[0],
                    cuisine=intent.get("cuisine"),
                    restaurant=intent.get("restaurant_ref"),
                    exclusions=tuple(sorted(state.get("session_exclusions", set()))),
                )
                alternatives = (
                    await candidates(state, deps, alternatives=True)
                    if block in {"allergy", "diet", "closed"}
                    else []
                )
                if block == "closed":
                    return {
                        "facts": {"restaurant_closed": True, "alternatives": alternatives},
                        "candidates": alternatives,
                        "pending_question": None,
                    }
                if block == "allergy":
                    return {
                        "facts": {"allergy_conflict": True, "alternatives": alternatives},
                        "candidates": alternatives,
                        "pending_question": None,
                    }
                if block == "diet":
                    return {
                        "facts": {
                            "diet_conflict": profile.get("diet") or "veg",
                            "alternatives": alternatives,
                        },
                        "diet_conflicts": {
                            **state.get("diet_conflicts", {}),
                            terms[0].strip().casefold(): intent.get("quantity") or 1,
                        },
                        "candidates": alternatives,
                        "pending_question": None,
                    }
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
        conflicts = state.get("diet_conflicts", {})
        offer = next(
            (
                (dish, term)
                for dish in options
                for term in conflicts
                if matches(dish["name"], [term])
            ),
            None,
        )
        if branch in {"search_order", "add_item"} and offer:
            dish, term = offer
            if update := diet_offer(state, dish, intent.get("quantity") or conflicts[term], cap):
                return update
        cart_only = branch == "add_item"
        if plan.get("commitment") != "order" and branch not in {"usual", "add_item"}:
            return {"candidates": options, "facts": {"options": options}, "pending_question": None}
        prices = [dish["price"] for dish in options]
        terms = intent.get("dish_terms", [])
        exact = [
            dish
            for dish in options
            if dish["name"].casefold() in {term.casefold() for term in terms}
        ]
        price_choice = (
            max(prices) > 1.3 * min(prices) and "recommend" not in state.get("text", "").casefold()
        )
        if (cart_only and len(options) > 1 and len(exact) != 1) or (not cart_only and price_choice):
            return {
                **question(
                    "option_choice",
                    "Which of these options would you like?",
                    quantity=intent.get("quantity") or 1,
                    cap=cap,
                    cart_only=cart_only,
                ),
                "candidates": options,
                "facts": {"question": "Which option would you like?", "options": options},
            }
        picked = exact[0] if cart_only and len(exact) == 1 else options[0]
        target, quantity = picked["id"], intent.get("quantity") or 1
        if update := cart_switch(state, picked, quantity, cap, cart_only=cart_only):
            return update
        if cart_only:
            add_mode = "add"
    if quantity > 20:
        return question("quantity", "How many portions would you like, up to 20 per dish?")
    params = {
        "dish_id": target,
        "quantity": quantity,
        "mode": add_mode,
        "exclude_allergens": sorted(state.get("session_exclusions", set())),
        "start_new_cart": branch == "new_cart_ok",
    }
    if cap:
        params["budget_cap"] = cap
    new_cart = await deps.tool("add_to_cart", params)
    if (
        branch in ("search_order", "new_cart_ok", "usual", "option_choice")
        and not pending.get("cart_only")
        and add_mode != "add"
    ) or state.get("recovery") == "modified_preview":
        result = await preview(state, deps, new_cart, cap)
    else:
        result = {"cart_view": new_cart, "facts": {"cart": new_cart}, "pending_question": None}
    if branch == "diet_cart_ok":
        result["diet_conflicts"] = {
            term: quantity
            for term, quantity in state.get("diet_conflicts", {}).items()
            if term != pending["conflict_term"]
        }
    return {**result, "last_touched_dish_id": target}
