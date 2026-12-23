"""Opens the running application in a real browser as each role. See docs/TESTING.md."""

import os
import re
import uuid
from contextlib import contextmanager
from datetime import date

import pytest
from playwright.sync_api import Page, expect, sync_playwright

BASE_URL = os.environ.get("MEDINEXUS_URL", "http://localhost:8080")
EVERYONE = {
    "Dashboard": "Welcome",
    "Assistant": "Ask about a guideline",
    "History": "Conversation history",
    "Documents": "Documents",
}
CLAIMS = {"Claims": "Claims"}
AUTHORIZATIONS = {"Prior authorization": "Prior authorization requests"}
ADMIN = {"Admin": "Admin", "Monitoring": "Monitoring and evaluation"}
ROLES = {
    "Doctor / nurse": EVERYONE,
    "Medical researcher": EVERYONE,
    "Claims / billing staff": EVERYONE | CLAIMS,
    "Authorization coordinator": EVERYONE | AUTHORIZATIONS,
    "Knowledge manager": EVERYONE,
    "Reviewer / admin": EVERYONE | CLAIMS | AUTHORIZATIONS | ADMIN,
}


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def sign_in(browser):
    """Signs in as a role, and fails the test afterwards if the page reported an error."""

    @contextmanager
    def as_role(role: str):
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        errors = []
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE_URL)
        page.get_by_role("button", name=role).click()
        expect(page.get_by_role("heading", name="Welcome")).to_be_visible()
        yield page
        context.close()
        assert errors == []

    return as_role


def navigation(page: Page):
    return page.get_by_role("navigation", name="Main")


@pytest.mark.parametrize("role", ROLES)
def test_each_role_can_open_its_pages_and_sees_no_others(sign_in, role):
    with sign_in(role) as page:
        assert navigation(page).get_by_role("link").all_inner_texts() == list(ROLES[role])
        for link, heading in ROLES[role].items():
            navigation(page).get_by_role("link", name=link, exact=True).click()
            expect(page.get_by_role("heading", level=1)).to_contain_text(heading)
            page.wait_for_load_state("networkidle")
            expect(page.get_by_role("alert")).to_have_count(0)


def test_typing_the_address_does_not_give_access(sign_in):
    with sign_in("Doctor / nurse") as page:
        for path in ("claims", "authorizations", "admin", "monitoring"):
            page.goto(f"{BASE_URL}/{path}")
            expect(page.get_by_role("heading", name="You don't have access to this page")).to_be_visible()


def test_claim_from_form_to_approval(sign_in):
    with sign_in("Claims / billing staff") as page:
        navigation(page).get_by_role("link", name="Claims").click()
        page.get_by_role("button", name="New claim").click()
        page.get_by_label("Member reference").fill("TEST-4321")
        page.get_by_label("Service code").fill("72148")
        page.get_by_label("Description").fill("Lumbar spine MRI")
        page.get_by_label("Amount in dollars").fill("1500")
        page.get_by_label("Date of service").fill(date.today().replace(day=1).isoformat())
        page.get_by_role("button", name="Save draft").click()
        expect(page.get_by_role("heading", level=1)).to_contain_text("CLM-")
        expect(page.get_by_text("Not sent yet")).to_be_visible()

        page.get_by_role("button", name="Submit to payer").click()
        expect(page.get_by_text("Needs information", exact=True)).to_be_visible()
        page.get_by_label("Authorization number").fill("PA-00000001")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Information added")).to_be_visible()
        page.get_by_role("button", name="Submit again").click()
        expect(page.get_by_text("Approved", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Submit")).to_have_count(0)


def test_authorization_from_form_to_decision(sign_in):
    with sign_in("Authorization coordinator") as page:
        navigation(page).get_by_role("link", name="Prior authorization").click()
        page.get_by_role("button", name="New request").click()
        page.get_by_label("Member reference").fill("TEST-4321")
        page.get_by_label("Service code").fill("72148")
        page.get_by_label("Description").fill("Lumbar spine MRI")
        page.get_by_label("Supporting information").fill("Back pain continues after six weeks of treatment.")
        page.get_by_role("button", name="Save draft").click()
        page.get_by_role("button", name="Submit to payer").click()
        page.get_by_role("button", name="Check for a decision").click()
        expect(page.get_by_text("Approved", exact=True)).to_be_visible()


def test_question_is_found_in_history_and_becomes_a_gap(sign_in):
    # Letters only, because long numbers are masked before a gap is stored.
    topic = "Zone" + re.sub(r"\d", "x", uuid.uuid4().hex[:10])
    with sign_in("Medical researcher") as page:
        navigation(page).get_by_role("link", name="Assistant").click()
        page.get_by_label("Your question").fill(f"What is the {topic} parking rule?")
        page.keyboard.press("Enter")
        expect(page.get_by_text("recorded as a knowledge gap")).to_be_visible(timeout=30_000)
        expect(page).to_have_url(re.compile(r"/assistant/[0-9a-f-]{36}$"))
        page.get_by_role("button", name="Helpful", exact=True).click()

        navigation(page).get_by_role("link", name="History").click()
        page.get_by_role("searchbox").fill(topic.upper())
        page.get_by_role("button", name="Search").click()
        page.get_by_role("link", name=topic).click()
        expect(page.get_by_text("recorded as a knowledge gap")).to_be_visible()
        page.get_by_role("button", name="New conversation").click()
        expect(page.get_by_role("heading", name="Ask about a guideline")).to_be_visible()
        page.go_back()
        expect(page.get_by_text("recorded as a knowledge gap")).to_be_visible()

    with sign_in("Reviewer / admin") as page:
        navigation(page).get_by_role("link", name="Admin").click()
        gap = page.get_by_role("listitem").filter(has_text=topic)
        gap.get_by_role("button", name="Mark as resolved").click()
        expect(gap).to_have_count(0)
        page.get_by_label("Show").select_option("resolved")
        expect(gap).to_be_visible()
        page.get_by_label("Event").select_option("knowledge.gap")
        expect(page.get_by_role("cell", name="Knowledge gap", exact=True).first).to_be_visible()
        page.get_by_role("button", name="Check for changed events").click()
        expect(page.get_by_text("events are unchanged")).to_be_visible()

        navigation(page).get_by_role("link", name="Monitoring").click()
        expect(page.get_by_text("Ready", exact=True)).to_have_count(6)
        expect(page.get_by_text("Not enough evidence")).to_be_visible()
        expect(page.get_by_role("heading", name="Answer quality scores")).to_be_visible()
