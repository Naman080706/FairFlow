"""CAPTCHA and bot-check stop (PRD ethics rules): FairFlow never solves or bypasses one.

When a page shows a challenge the run ends as partial and says why; a person can finish by hand.
"""
import re

# Matched against frames the visitor can see: ad scripts load hidden zero-size reCAPTCHA frames on normal pages.
CHALLENGE_SRC = re.compile(
    r"(recaptcha|hcaptcha\.com|challenges\.cloudflare\.com|captcha-delivery\.com|arkoselabs\.com|funcaptcha|geo\.captcha)",
    re.I)
CHALLENGE_TEXT = re.compile(
    r"i'?m not a robot|verify (that )?you are (a )?human|are you a robot|press (and|&) hold|"
    r"unusual traffic from your (computer|network)|checking (if the site connection is secure|your browser)|"
    r"complete the security check|performing security verification|enter the characters you see|type the characters", re.I)
BLOCKED_TEXT = re.compile(r"\baccess denied\b|you have been blocked|request (was )?blocked|\berror 1020\b", re.I)


def bot_check_reason(frame_urls: list[str], page_text: str) -> str | None:
    """Why this page is a CAPTCHA or a bot block, or None. Page text is checked only in its first
    2,000 characters: a challenge page is short, a normal page mentioning 'robot' further down is not one.
    frame_urls: URLs of the frames shown on screen (see visible_frame_urls)."""
    for url in frame_urls:
        if m := CHALLENGE_SRC.search(url):
            return f"CAPTCHA widget ({m.group(1).lower()})"
    head = page_text[:2000]
    if m := CHALLENGE_TEXT.search(head):
        return f"bot check: {m.group(0)!r}"
    if m := BLOCKED_TEXT.search(head):
        return f"blocked by the site: {m.group(0)!r}"
    return None


def visible_frame_urls(page) -> list[str]:
    """URLs of child frames at least 30x30 px on screen."""
    urls = []
    for f in page.frames[1:]:
        try:
            box = f.frame_element().bounding_box()
        except Exception:  # frame detached while we looked
            continue
        if box and box["width"] >= 30 and box["height"] >= 30:
            urls.append(f.url)
    return urls
