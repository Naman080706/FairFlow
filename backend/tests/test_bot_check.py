"""The agent stops at CAPTCHAs and bot blocks instead of trying to get past them."""
import pytest

from app.agent.bot_check import bot_check_reason

CHALLENGES = [
    ('<iframe src="https://www.google.com/recaptcha/api2/anchor?k=x"></iframe>', ""),
    ('<script src="https://js.hcaptcha.com/1/api.js"></script>', ""),
    ('<iframe src="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x"></iframe>', ""),
    ('<script src="https://ct.captcha-delivery.com/c.js"></script>', ""),
    ("", "Please verify you are a human. Press & Hold the button."),
    ("", "Our systems have detected unusual traffic from your computer network."),
    ("", "Checking if the site connection is secure"),
    ("", "Access Denied. You don't have permission to access this server."),
    ("", "Sorry, you have been blocked. Error 1020"),
    ("", "Enter the characters you see below"),
]
NORMAL = [
    ('<a href="/robot-vacuums">Robot vacuums</a>', "Robot vacuums on sale. Free delivery."),
    ("", "Products\nCotton T-shirt ₹499"),
    ("", "x" * 2500 + " verify you are human"),  # deep in a long page: an article, not a challenge
]


@pytest.mark.parametrize("html,text", CHALLENGES)
def test_challenges_stop(html, text):
    assert bot_check_reason(html, text)


@pytest.mark.parametrize("html,text", NORMAL)
def test_normal_pages_pass(html, text):
    assert bot_check_reason(html, text) is None
