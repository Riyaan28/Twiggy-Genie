"""Single error module and catalogue for REST, MCP, and Genie (SRS Chapter 37, DEV-01)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Authoritative error codes from SRS Chapter 37.2."""

    # 37.2.1 Validation and generic
    VALIDATION_ERROR = "VALIDATION_ERROR"
    QUANTITY_INVALID = "QUANTITY_INVALID"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    RATE_LIMITED = "RATE_LIMITED"
    TOO_MANY_STREAMS = "TOO_MANY_STREAMS"
    NOT_FOUND = "NOT_FOUND"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    # 37.2.2 Authentication and authorization
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    FORBIDDEN_TOKEN_KIND = "FORBIDDEN_TOKEN_KIND"  # noqa: S105
    TOKEN_LIMIT = "TOKEN_LIMIT"  # noqa: S105
    CONVERSATION_NOT_FOUND = "CONVERSATION_NOT_FOUND"
    CART_NOT_FOUND = "CART_NOT_FOUND"

    # 37.2.3 Catalogue, safety and budget
    ALLERGEN_BLOCKED = "ALLERGEN_BLOCKED"
    ALLERGEN_DATA_UNKNOWN = "ALLERGEN_DATA_UNKNOWN"
    DIET_BLOCKED = "DIET_BLOCKED"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    RESTAURANT_CLOSED = "RESTAURANT_CLOSED"
    RESTAURANT_NOW_CLOSED = "RESTAURANT_NOW_CLOSED"
    RESTAURANT_NOT_FOUND = "RESTAURANT_NOT_FOUND"
    DISH_NOT_FOUND = "DISH_NOT_FOUND"
    DISH_UNAVAILABLE = "DISH_UNAVAILABLE"
    CART_RESTAURANT_MISMATCH = "CART_RESTAURANT_MISMATCH"
    CART_EMPTY = "CART_EMPTY"
    PRICE_CHANGED = "PRICE_CHANGED"
    UNRESOLVED_REFERENCE = "UNRESOLVED_REFERENCE"
    NO_SUGGESTIONS = "NO_SUGGESTIONS"

    # 37.2.4 Confirmation and ordering
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_NOT_FOUND = "CONFIRMATION_NOT_FOUND"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CONFIRMATION_STALE = "CONFIRMATION_STALE"
    CONFIRMATION_SUPERSEDED = "CONFIRMATION_SUPERSEDED"
    CONFIRMATION_ALREADY_USED = "CONFIRMATION_ALREADY_USED"
    HIGH_VALUE_ACK_REQUIRED = "HIGH_VALUE_ACK_REQUIRED"
    NO_PENDING_PREVIEW = "NO_PENDING_PREVIEW"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    CANCEL_NOT_ALLOWED = "CANCEL_NOT_ALLOWED"
    ALREADY_CANCELLED = "ALREADY_CANCELLED"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    GATE_VIOLATION = "GATE_VIOLATION"

    # 37.2.5 Group
    GROUP_EXPIRED = "GROUP_EXPIRED"
    GROUP_FULL = "GROUP_FULL"
    GROUP_LOCKED = "GROUP_LOCKED"
    GROUP_VERSION_CONFLICT = "GROUP_VERSION_CONFLICT"

    # 37.2.6 Infrastructure and providers
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_RATE_LIMITED = "LLM_RATE_LIMITED"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    DB_CONFLICT = "DB_CONFLICT"
    MCP_TRANSPORT_ERROR = "MCP_TRANSPORT_ERROR"
    GATEWAY_DEGRADED = "GATEWAY_DEGRADED"
    VOICE_PROVIDER_FAILED = "VOICE_PROVIDER_FAILED"
    WEATHER_UNAVAILABLE = "WEATHER_UNAVAILABLE"
    EVAL_CAPACITY = "EVAL_CAPACITY"


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    http_status: int
    retryable: bool
    message_en: str
    message_hinglish: str


ERROR_CATALOGUE: dict[ErrorCode, ErrorSpec] = {
    ErrorCode.VALIDATION_ERROR: ErrorSpec(
        422, False, "Some details aren't valid.", "Kuch details sahi nahi hain."
    ),
    ErrorCode.QUANTITY_INVALID: ErrorSpec(
        422,
        False,
        "That quantity is too high (max 20 per item, 50 per order).",
        "Itni quantity allowed nahi hai (max 20 per item, 50 per order).",
    ),
    ErrorCode.PAYLOAD_TOO_LARGE: ErrorSpec(
        413, False, "That message is too long.", "Ye message bahut lamba hai."
    ),
    ErrorCode.RATE_LIMITED: ErrorSpec(
        429,
        True,
        "Too many requests, please try again in a moment.",
        "Bahut zyada requests ho gayi, thodi der mein try karein.",
    ),
    ErrorCode.TOO_MANY_STREAMS: ErrorSpec(
        429, True, "Too many open connections.", "Bahut saare connections khule hain."
    ),
    ErrorCode.NOT_FOUND: ErrorSpec(404, False, "Not found.", "Nahi mila."),
    ErrorCode.INTERNAL_ERROR: ErrorSpec(
        500, True, "Something went wrong on our side.", "Hamari taraf se kuch gadbad ho gayi."
    ),
    ErrorCode.UNAUTHENTICATED: ErrorSpec(
        401, False, "Please sign in again.", "Kripya phir se sign in karein."
    ),
    ErrorCode.INVALID_CREDENTIALS: ErrorSpec(
        401, False, "Email or password is incorrect.", "Email ya password galat hai."
    ),
    ErrorCode.EMAIL_TAKEN: ErrorSpec(
        409, False, "An account with this email exists.", "Is email se account pehle se hai."
    ),
    ErrorCode.FORBIDDEN_TOKEN_KIND: ErrorSpec(
        403, False, "This token can't do that.", "Ye token ye action nahi kar sakta."
    ),
    ErrorCode.TOKEN_LIMIT: ErrorSpec(
        409, False, "You have reached the token limit.", "Token limit poori ho gayi hai."
    ),
    ErrorCode.CONVERSATION_NOT_FOUND: ErrorSpec(
        404, False, "I couldn't find that.", "Ye nahi mila."
    ),
    ErrorCode.CART_NOT_FOUND: ErrorSpec(404, False, "I couldn't find that.", "Ye nahi mila."),
    ErrorCode.ALLERGEN_BLOCKED: ErrorSpec(
        409,
        False,
        "This dish contains an allergen on your list.",
        "Is dish mein aapka allergen hai.",
    ),
    ErrorCode.ALLERGEN_DATA_UNKNOWN: ErrorSpec(
        409,
        False,
        "I can't confirm this is safe for your allergies.",
        "Allergy safety confirm nahi ho pa rahi hai.",
    ),
    ErrorCode.DIET_BLOCKED: ErrorSpec(
        409,
        False,
        "This dish violates your diet preference.",
        "Ye aapki diet ke hisaab se nahi hai.",
    ),
    ErrorCode.BUDGET_EXCEEDED: ErrorSpec(
        409, False, "Total exceeds your budget cap.", "Total aapke budget se zyada hai."
    ),
    ErrorCode.RESTAURANT_CLOSED: ErrorSpec(
        409, False, "That restaurant is closed right now.", "Ye restaurant abhi band hai."
    ),
    ErrorCode.RESTAURANT_NOW_CLOSED: ErrorSpec(
        200,
        False,
        "This restaurant has closed since you added items.",
        "Items add karne ke baad restaurant band ho gaya.",
    ),
    ErrorCode.RESTAURANT_NOT_FOUND: ErrorSpec(
        404, False, "I couldn't find that restaurant.", "Ye restaurant nahi mila."
    ),
    ErrorCode.DISH_NOT_FOUND: ErrorSpec(
        404, False, "I couldn't find that dish.", "Ye dish nahi mili."
    ),
    ErrorCode.DISH_UNAVAILABLE: ErrorSpec(
        409, False, "This dish isn't available right now.", "Ye dish abhi available nahi hai."
    ),
    ErrorCode.CART_RESTAURANT_MISMATCH: ErrorSpec(
        409,
        False,
        "Your cart has items from another restaurant. Start a new cart?",
        "Aapke cart mein doosre restaurant ke items hain. Naya cart shuru karein?",
    ),
    ErrorCode.CART_EMPTY: ErrorSpec(409, False, "Your cart is empty.", "Aapka cart khaali hai."),
    ErrorCode.PRICE_CHANGED: ErrorSpec(
        409,
        False,
        "Prices changed, please review again.",
        "Prices badal gaye hain, kripya phir se dekhein.",
    ),
    ErrorCode.UNRESOLVED_REFERENCE: ErrorSpec(
        422, False, "Which dish do you mean?", "Aap kaunsi dish ki baat kar rahe hain?"
    ),
    ErrorCode.NO_SUGGESTIONS: ErrorSpec(
        200,
        False,
        "Nothing open matches your profile right now.",
        "Abhi aapki profile ke hisaab se kuch khula nahi hai.",
    ),
    ErrorCode.CONFIRMATION_REQUIRED: ErrorSpec(
        422, False, "Please review your order first.", "Pehle apna order review karein."
    ),
    ErrorCode.CONFIRMATION_NOT_FOUND: ErrorSpec(
        404, False, "I can't find that confirmation.", "Ye confirmation nahi mila."
    ),
    ErrorCode.CONFIRMATION_EXPIRED: ErrorSpec(
        409,
        False,
        "That review expired. Let me prepare it again.",
        "Wo review expire ho gaya. Phir se tayar karta hoon.",
    ),
    ErrorCode.CONFIRMATION_STALE: ErrorSpec(
        409,
        False,
        "Your cart changed, let me show you the new total.",
        "Cart badal gaya hai, naya total dikhata hoon.",
    ),
    ErrorCode.CONFIRMATION_SUPERSEDED: ErrorSpec(
        409,
        False,
        "A newer review replaced that one.",
        "Ek naye review ne use replace kar diya hai.",
    ),
    ErrorCode.CONFIRMATION_ALREADY_USED: ErrorSpec(
        409, False, "That order was already placed.", "Ye order pehle hi place ho chuka hai."
    ),
    ErrorCode.HIGH_VALUE_ACK_REQUIRED: ErrorSpec(
        409,
        False,
        "This order is above ₹2,000. Please confirm again.",
        "Ye order ₹2,000 se upar hai. Kripya dobara confirm karein.",
    ),
    ErrorCode.NO_PENDING_PREVIEW: ErrorSpec(
        409,
        False,
        "There's nothing waiting for your approval.",
        "Approval ke liye abhi kuch pending nahi hai.",
    ),
    ErrorCode.ORDER_NOT_FOUND: ErrorSpec(
        404, False, "I couldn't find that order.", "Ye order nahi mila."
    ),
    ErrorCode.CANCEL_NOT_ALLOWED: ErrorSpec(
        409,
        False,
        "This order can no longer be cancelled.",
        "Ye order ab cancel nahi ho sakta.",
    ),
    ErrorCode.ALREADY_CANCELLED: ErrorSpec(
        409, False, "That order is already cancelled.", "Ye order pehle hi cancel ho chuka hai."
    ),
    ErrorCode.INVALID_TRANSITION: ErrorSpec(
        500, False, "Something went wrong.", "Kuch gadbad ho gayi."
    ),
    ErrorCode.GATE_VIOLATION: ErrorSpec(
        500,
        False,
        "I couldn't place that order safely.",
        "Main ye order safely place nahi kar paya.",
    ),
    ErrorCode.GROUP_EXPIRED: ErrorSpec(
        410, False, "This group order has expired.", "Ye group order expire ho gaya hai."
    ),
    ErrorCode.GROUP_FULL: ErrorSpec(
        409, False, "This group is full.", "Ye group full ho gaya hai."
    ),
    ErrorCode.GROUP_LOCKED: ErrorSpec(
        409, False, "The host has locked this order.", "Host ne ye order lock kar diya hai."
    ),
    ErrorCode.GROUP_VERSION_CONFLICT: ErrorSpec(
        409,
        False,
        "The order changed, review the latest.",
        "Order badal gaya hai, latest dekhein.",
    ),
    ErrorCode.LLM_UNAVAILABLE: ErrorSpec(
        503,
        True,
        "Genie is busy. You can still order from the menu.",
        "Genie abhi busy hai. Aap menu se order kar sakte hain.",
    ),
    ErrorCode.LLM_RATE_LIMITED: ErrorSpec(
        503, True, "LLM provider rate-limited.", "LLM provider rate-limit ho gaya."
    ),
    ErrorCode.LLM_TIMEOUT: ErrorSpec(
        503, True, "LLM provider timed out.", "LLM provider timeout ho gaya."
    ),
    ErrorCode.DB_UNAVAILABLE: ErrorSpec(
        503,
        True,
        "Waking up the database, one moment.",
        "Database start ho raha hai, ek moment.",
    ),
    ErrorCode.DB_CONFLICT: ErrorSpec(409, True, "Please try again.", "Kripya phir se try karein."),
    ErrorCode.MCP_TRANSPORT_ERROR: ErrorSpec(
        502, True, "Tool transport failed.", "Tool transport fail ho gaya."
    ),
    ErrorCode.GATEWAY_DEGRADED: ErrorSpec(
        503, True, "Fallback gateway active.", "Fallback gateway active hai."
    ),
    ErrorCode.VOICE_PROVIDER_FAILED: ErrorSpec(
        502,
        True,
        "I couldn't hear that, please type.",
        "Sunai nahi diya, kripya type karein.",
    ),
    ErrorCode.WEATHER_UNAVAILABLE: ErrorSpec(
        200,
        False,
        "(Weather isn't available, so this is based on the time of day.)",
        "(Weather available nahi hai, ye time ke hisaab se hai.)",
    ),
    ErrorCode.EVAL_CAPACITY: ErrorSpec(
        503, True, "Evaluation user capacity reached.", "Eval capacity full ho gayi hai."
    ),
}


class AppError(Exception):
    """Structured domain exception converted consistently for REST, MCP, and Genie."""

    def __init__(
        self,
        code: ErrorCode,
        *,
        http_status: int | None = None,
        message_en: str | None = None,
        message_hinglish: str | None = None,
        retryable: bool | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        spec = ERROR_CATALOGUE[code]
        self.code = code
        self.http_status = http_status if http_status is not None else spec.http_status
        self.message_en = message_en if message_en is not None else spec.message_en
        self.message_hinglish = (
            message_hinglish if message_hinglish is not None else spec.message_hinglish
        )
        self.retryable = retryable if retryable is not None else spec.retryable
        self.details: dict[str, Any] = details if details is not None else {}
        super().__init__(f"{self.code.value}: {self.message_en}")

    def to_payload(self, request_id: str | None) -> dict[str, Any]:
        """Return the canonical REST/tool error envelope (SRS Chapter 36.8 & 37.1)."""
        return {
            "error": {
                "code": self.code.value,
                "message": self.message_en,
                "details": self.details,
                "retryable": self.retryable,
                "request_id": request_id,
            }
        }
