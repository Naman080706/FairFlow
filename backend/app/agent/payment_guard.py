"""Payment guard (FR-2.3, NFR-3): the agent must stop before any payment is submitted.

Any one signal is enough to stop; a false stop only ends a flow early, a miss could spend money.
"""
import re
from urllib.parse import urlparse

GATEWAY_DOMAINS = (
    "razorpay.com", "payu.in", "payumoney.com", "paytm.com", "paytm.in", "stripe.com",
    "cashfree.com", "phonepe.com", "billdesk.com", "ccavenue.com", "juspay.in", "paypal.com",
    "instamojo.com", "easebuzz.in", "mobikwik.com", "pinelabs.com", "airpay.co.in",
    "braintreegateway.com", "adyen.com", "checkout.com", "gpay.app.goo.gl", "pay.google.com",
)
URL_KEYWORDS = re.compile(r"(^|[/_\-.?=&])(pay|payment|payments|billing|pay-now|paynow|upi)([/_\-.?=&]|$)")
FIELD_PATTERNS = re.compile(
    r"""autocomplete=["']cc-(number|csc|exp)|name=["'](card_?number|cardnumber|cc_?number|cvv|cvc|card_?cvv|vpa|upi_?id)["']"""
    r"""|placeholder=["'][^"']*(card number|cvv|upi id|vpa)""",
    re.I,
)
# "Buy now" / "Subscribe" only lead to checkout on most sites; the page check catches the payment step.
PAY_BUTTON = re.compile(r"\b(pay|place (your )?order|confirm (order|purchase)|complete purchase)\b", re.I)


def _is_gateway(host: str) -> bool:
    host = host.lower()
    return any(host == d or host.endswith("." + d) for d in GATEWAY_DOMAINS)


def payment_page_reason(url: str, html: str = "") -> str | None:
    """Return why this looks like a payment page, or None if it does not."""
    parsed = urlparse(url)
    if _is_gateway(parsed.hostname or ""):
        return f"payment gateway domain {parsed.hostname}"
    if URL_KEYWORDS.search((parsed.path + "?" + parsed.query).lower()):
        return f"payment keyword in URL {parsed.path}"
    for src in re.findall(r"""<iframe[^>]+src=["']([^"']+)""", html, re.I):
        if _is_gateway(urlparse(src).hostname or ""):
            return f"payment gateway iframe {urlparse(src).hostname}"
    if m := FIELD_PATTERNS.search(html):
        return f"payment form field {m.group(0)!r}"
    return None


def blocks_action(button_text: str) -> bool:
    """True when clicking this control could submit a payment or an order."""
    return bool(PAY_BUTTON.search(button_text or ""))
