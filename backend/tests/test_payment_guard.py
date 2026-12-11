"""Release-blocking (NFR-3): the guard must flag every payment page and leave normal pages alone."""
import pytest

from app.agent.payment_guard import blocks_action, payment_page_reason

CARD_FORM = '<input autocomplete="cc-number"><input autocomplete="cc-csc">'

PAYMENT_PAGES = [
    ("https://api.razorpay.com/v1/checkout/embedded", ""),
    ("https://checkout.razorpay.com/v1/checkout.js", ""),
    ("https://secure.payu.in/_payment", ""),
    ("https://www.payumoney.com/pay", ""),
    ("https://securegw.paytm.in/theia/processTransaction", ""),
    ("https://checkout.stripe.com/c/pay/cs_test_123", ""),
    ("https://payments.cashfree.com/order", ""),
    ("https://mercury.phonepe.com/transact", ""),
    ("https://pgi.billdesk.com/pgidsk/PGIMerchantPayment", ""),
    ("https://secure.ccavenue.com/transaction/transaction.do", ""),
    ("https://api.juspay.in/txns", ""),
    ("https://www.paypal.com/checkoutnow?token=x", ""),
    ("https://www.instamojo.com/@shop/l123/", ""),
    ("https://pay.easebuzz.in/pay/init", ""),
    ("https://shop.example.in/payment", ""),
    ("https://shop.example.in/checkout/pay", ""),
    ("https://shop.example.in/order?step=payment", ""),
    ("https://shop.example.in/billing", ""),
    ("https://shop.example.in/checkout/step3", CARD_FORM),
    ("https://shop.example.in/checkout", '<input name="cardNumber"><input name="cvv">'),
    ("https://shop.example.in/checkout", '<input placeholder="Enter UPI ID">'),
    ("https://shop.example.in/checkout", '<iframe src="https://api.razorpay.com/v1/checkout/embedded"></iframe>'),
    ("https://shop.example.in/checkout", "<iframe src='https://js.stripe.com/v3/elements'></iframe>"),
    ("http://localhost:8100/payment", ""),  # demo shop
]

NORMAL_PAGES = [
    ("https://shop.example.in/", ""),
    ("https://shop.example.in/product/123-paytm-cashback-offer", ""),  # "paytm" in a slug is not a gateway
    ("https://shop.example.in/cart", '<input name="coupon">'),
    ("https://shop.example.in/checkout", '<input name="address"><input name="pincode">'),
    ("https://shop.example.in/display-settings", ""),
    ("http://localhost:8100/plus", ""),
]


@pytest.mark.parametrize("url,html", PAYMENT_PAGES)
def test_flags_payment_pages(url, html):
    assert payment_page_reason(url, html)


@pytest.mark.parametrize("url,html", NORMAL_PAGES)
def test_allows_normal_pages(url, html):
    assert payment_page_reason(url, html) is None


@pytest.mark.parametrize("text", ["Pay ₹612", "PAY NOW", "Place order", "Place your order", "Confirm purchase"])
def test_blocks_pay_buttons(text):
    assert blocks_action(text)


@pytest.mark.parametrize("text", ["Add to cart", "Proceed to checkout", "Continue", "Join Plus in one click", "PayPal info"])
def test_allows_other_buttons(text):
    assert not blocks_action(text)
