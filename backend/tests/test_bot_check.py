"""The agent stops at CAPTCHAs and bot blocks instead of trying to get past them."""
import pytest

from app.agent.bot_check import bot_check_reason

CHALLENGES = [
    (["https://www.google.com/recaptcha/api2/anchor?k=x"], ""),
    (["https://newassets.hcaptcha.com/captcha/v1/x"], ""),
    (["https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x"], ""),
    (["https://geo.captcha-delivery.com/captcha/?x"], ""),
    ([], "demo.opencart.com\nPerforming security verification\nThis website uses a security service"),
    ([], "Please verify you are a human. Press & Hold the button."),
    ([], "Our systems have detected unusual traffic from your computer network."),
    ([], "Checking if the site connection is secure"),
    ([], "Access Denied. You don't have permission to access this server."),
    ([], "Sorry, you have been blocked. Error 1020"),
    ([], "Enter the characters you see below"),
]
NORMAL = [
    ([], "Robot vacuums on sale. Free delivery."),
    (["https://googleads.g.doubleclick.net/pagead/ads?x"], "Products"),
    ([], "Products\nCotton T-shirt ₹499"),
    ([], "x" * 2500 + " verify you are human"),  # deep in a long page: an article, not a challenge
]


@pytest.mark.parametrize("frames,text", CHALLENGES)
def test_challenges_stop(frames, text):
    assert bot_check_reason(frames, text)


@pytest.mark.parametrize("frames,text", NORMAL)
def test_normal_pages_pass(frames, text):
    assert bot_check_reason(frames, text) is None


def test_hidden_recaptcha_frame_is_not_a_challenge(shop_url):
    """automationexercise.com: Google ads load a display:none reCAPTCHA frame on a normal page."""
    from playwright.sync_api import sync_playwright

    from app.agent.bot_check import visible_frame_urls
    html = ('<iframe src="https://www.google.com/recaptcha/api2/aframe" width="0" height="0" style="display:none"></iframe>'
            '<iframe src="about:blank#recaptcha/api2/anchor" width="300" height="80"></iframe>')
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        page.set_content(html)
        urls = visible_frame_urls(page)
        b.close()
    assert urls == ["about:blank#recaptcha/api2/anchor"]  # the shown one only


def test_closes_ad_overlay_inside_a_frame():
    """automationexercise.com: Google's full-screen ad keeps its Close button inside an iframe."""
    from playwright.sync_api import sync_playwright

    from app.agent.runner import close_frame_overlay
    ad = ("<div id='dismiss-button' role='button' aria-label='Close ad' "
          "onclick=\"parent.postMessage('closed','*')\">Close</div><p>Exam prep? Start a Quiz</p>")
    from html import escape
    html = (f"<a href='#'>MEN</a><iframe srcdoc=\"{escape(ad)}\" style='position:fixed;inset:0;width:100%;height:100%'></iframe>"
            "<script>addEventListener('message',()=>document.querySelector('iframe').remove())</script>")
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        page.set_content(html)
        page.wait_for_timeout(300)
        assert close_frame_overlay(page) == "Close"
        page.wait_for_timeout(300)
        assert page.locator("iframe").count() == 0
        assert close_frame_overlay(page) is None  # nothing left to close
        b.close()
