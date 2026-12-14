"""Opt-in browser tests using the locked browser extra and its Chromium build."""

import json
import os
import secrets
import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from schemashield._validation_bundle import ADAPTER_PATH
from schemashield.api import create_app
from schemashield.api_security import AUTHENTICATE_PATH, OPERATOR_HEADER
from schemashield.dashboard_verification import verify_integration
from schemashield.demo_workspace import demo_workspace
from schemashield.incidents import Incidents
from schemashield.local_model import OllamaRepairProvider
from schemashield.scenarios import PAYMENT_ID_RENAME
from schemashield.storage import event

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page

pytestmark = pytest.mark.skipif(
    os.environ.get("SCHEMASHIELD_BROWSER") != "1",
    reason="opt in with SCHEMASHIELD_BROWSER=1 after browser setup in README.md",
)


@pytest.fixture
def browser() -> Iterator["Browser"]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(chromium_sandbox=True)
        try:
            yield instance
        finally:
            instance.close()


@contextmanager
def serve(application: FastAPI) -> Iterator[str]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(application, proxy_headers=False, log_level="error")
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 8
            while (
                not server.started and worker.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.02)
            assert server.started, "loopback Uvicorn did not start"
            yield url
        finally:
            server.should_exit = True
            worker.join(8)
            assert not worker.is_alive()


def screenshot(page: "Page", name: str, selector: str | None = None) -> None:
    folder = os.environ.get("SCHEMASHIELD_SCREENSHOT_DIR")
    if folder:
        target = page.locator(selector) if selector else page
        target.screenshot(path=Path(folder) / name, animations="disabled")


def act(page: "Page", name: str) -> None:
    page.locator(f'#actions [data-action="{name}"]').click()


def sign_in(page: "Page", credential: str) -> None:
    page.get_by_label("Operator credential").fill(credential)
    page.get_by_role("button", name="Sign in", exact=True).click()


@pytest.mark.skipif(
    os.environ.get("SCHEMASHIELD_REAL_DOCKER") != "1",
    reason="full browser lifecycle requires the trusted Docker image",
)
def test_real_browser_dashboard_lifecycle(
    m4_workspace: Path, browser: "Browser", operator_credential: str
) -> None:
    from playwright.sync_api import expect

    workspace = demo_workspace(m4_workspace)
    adapter = workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    page = browser.new_page(viewport={"width": 1440, "height": 1150})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    with serve(
        create_app(
            workspace, dashboard_demo=True, operator_credential=operator_credential
        )
    ) as url:
        request_urls = []
        page.on("request", lambda request: request_urls.append(request.url))
        page.goto(url)
        expect(page.get_by_role("heading", name="Operator sign-in")).to_be_visible()
        expect(page.get_by_role("button", name="Create incident")).to_be_hidden()
        assert page.request.get(f"{url}/incidents").status == 401
        sign_in(page, secrets.token_urlsafe(32))
        expect(page.locator("#sign-in-notice")).to_have_text(
            "operator credential refused"
        )
        expect(page.get_by_label("Operator credential")).to_have_value("")
        sign_in(page, operator_credential)
        expect(page.locator("#empty-title")).to_have_text(
            "Select or create an incident"
        )
        expect(page.get_by_role("heading", name="Operator sign-in")).to_be_hidden()
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        assert all(
            operator_credential not in request_url for request_url in request_urls
        )
        expect(page.locator("#incident-count")).to_have_text("0")
        page.get_by_role("button", name="Check baseline").click()
        expect(page.locator("#notice")).to_contain_text(
            "v2 missing-field failure was reproduced", timeout=65_000
        )
        expect(page.locator("#baseline-result")).to_contain_text("Provider v1 contract")
        expect(page.locator("#baseline-result")).to_contain_text("Provider v2 contract")
        expect(page.locator("#baseline-result")).to_contain_text("Failure reproduced")
        assert page.locator("#baseline-result .check-line").count() == 4
        page.get_by_role("button", name="Create incident").click()
        expect(page.locator("#incident-state")).to_have_text("Detected")
        identity = page.locator("#incident-id").inner_text()
        path = f"/incidents/{identity}"
        with httpx.Client(base_url=url, trust_env=False) as other:
            guest = other.get("/session").json()["csrf_token"]
            authorized = other.post(
                AUTHENTICATE_PATH,
                headers={OPERATOR_HEADER: operator_credential, "X-CSRF-Token": guest},
            )
            assert authorized.status_code == 200
            other.headers["X-CSRF-Token"] = authorized.json()["csrf_token"]
            response = other.post(f"{path}/analyze", json={"expected_version": 1})
            assert response.status_code == 200
        act(page, "analyze")
        expect(page.locator("#notice")).to_contain_text("Conflict (409)")
        expect(page.locator("#incident-state")).to_have_text("Analyzed")
        expect(page.locator("#contracts")).to_contain_text("Breaking")
        expect(page.locator("#impact")).to_contain_text('payload["transaction_id"]')
        act(page, "propose")
        expect(page.locator(".diff .addition")).to_contain_text('payload["payment_id"]')
        expect(page.locator("#candidates")).to_contain_text("Historical provider")
        expect(page.locator("#candidates")).to_contain_text("Deterministic")
        act(page, "validate")
        expect(page.locator("#validation-metric")).to_have_text("Running")
        expect(page.locator("#incident-state")).to_have_text(
            "Awaiting approval", timeout=65_000
        )
        expect(page.locator("#validation-metric")).to_have_text("Passed")
        expect(page.locator("#actions [data-action=apply]")).to_have_count(0)
        page.evaluate("window.scrollTo(0, 0)")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        screenshot(page, "m5-desktop.png")
        page.evaluate("document.getElementById('candidate-panel').scrollIntoView()")
        screenshot(page, "m5-validation.png")
        page.set_viewport_size({"width": 390, "height": 1010})
        expect(page.locator("#incident-state")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        page.locator("#incident").scroll_into_view_if_needed()
        page.evaluate("document.getElementById('incident').scrollIntoView()")
        screenshot(page, "m5-mobile.png")
        page.set_viewport_size({"width": 1440, "height": 1150})

        act(page, "approve")
        expect(page.get_by_role("dialog")).to_be_visible()
        expect(page.locator("#cancel-action")).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_be_hidden()
        assert adapter.read_bytes() == original
        act(page, "approve")
        page.locator("#confirm-action").click()
        expect(page.locator("#incident-version")).to_have_text("Version 6")
        assert adapter.read_bytes() == original
        act(page, "apply")
        expect(page.get_by_role("dialog")).to_be_visible()
        assert adapter.read_bytes() == original
        page.locator("#confirm-action").click()
        expect(page.locator("#incident-state")).to_have_text("Applied")
        assert b'payload["payment_id"]' in adapter.read_bytes()
        act(page, "verify")
        expect(page.locator("#mutations")).to_contain_text(
            "Applied bytes · v2 integration", timeout=65_000
        )
        expect(page.locator("#mutations")).to_contain_text("demo-001")
        act(page, "rollback")
        expect(page.get_by_role("dialog")).to_contain_text(
            "incompatibility with provider v2"
        )
        page.locator("#confirm-action").click()
        expect(page.locator("#incident-state")).to_have_text("Rolled back")
        assert adapter.read_bytes() == original
        act(page, "verify")
        expect(page.locator("#mutations")).to_contain_text(
            "Restored bytes · v1 and v2 integration", timeout=65_000
        )
        expect(page.locator("#audit-count")).to_have_text("12")
    fresh = secrets.token_urlsafe(32)
    with serve(
        create_app(
            workspace,
            dashboard_demo=True,
            operator_credential=fresh,
            provider=OllamaRepairProvider(),
        )
    ) as url:
        page.goto(url)
        sign_in(page, operator_credential)
        expect(page.locator("#sign-in-notice")).to_have_text(
            "operator credential refused"
        )
        sign_in(page, fresh)
        expect(page.locator("#incident-state")).to_have_text("Rolled back")
        expect(page.locator("#provider-label")).to_contain_text("Local Ollama")
        expect(page.locator("#candidates")).to_contain_text("Deterministic")
        expect(page.locator("#audit-count")).to_have_text("12")
        assert page.locator(".timeline .tag").all_text_contents() == [
            f"Event {i}" for i in range(1, 13)
        ]
        page.locator("#audit-panel").scroll_into_view_if_needed()
        page.evaluate("document.getElementById('audit-panel').scrollIntoView()")
        screenshot(page, "m5-audit.png", "#audit-panel")
    page.close()
    assert not errors
    assert (m4_workspace / ADAPTER_PATH).read_bytes() == original


def test_browser_renders_failures_and_external_evidence_as_text(
    m4_workspace: Path,
    browser: "Browser",
    mock_m4_validation,
    mock_m4_test_failure,
    operator_credential: str,
) -> None:
    from playwright.sync_api import expect

    def prepare(service: Incidents) -> dict:
        record = service.create(PAYMENT_ID_RENAME.id)
        service.analyze(record["id"], record["version"])
        service.propose(record["id"])
        return service.validate(record["id"])

    operator = Incidents(m4_workspace, runner=mock_m4_validation)
    ready = prepare(operator)
    candidate = ready["candidates"][-1]
    rejected = operator.decide(
        ready["id"], ready["version"], candidate["candidate_sha256"], "reject"
    )
    assert rejected["state"] == "REJECTED"
    failed = prepare(Incidents(m4_workspace, runner=mock_m4_test_failure))
    assert failed["state"] == "FAILED"
    text = '<b id="external-evidence-probe">untrusted fixture text</b>'
    with operator.store.transaction() as db:
        event(db, failed["id"], "FIXTURE_TEXT", message=text)
        candidate_id = failed["candidates"][-1]["id"]
        payload = failed["candidates"][-1]["validation"]["result"]
        payload["log"] = text
        db.execute(
            "UPDATE validations SET result_json = ? WHERE candidate_id = ?",
            (json.dumps(payload), candidate_id),
        )
        db.execute(
            "UPDATE candidates SET diff = ? WHERE id = ?", ("+" + text, candidate_id)
        )
    page = browser.new_page()
    with serve(
        create_app(m4_workspace, operator_credential=operator_credential)
    ) as url:
        page.route("**/incidents", lambda route: route.abort())
        page.goto(url)
        sign_in(page, operator_credential)
        expect(page.locator("#empty-title")).to_have_text("Incident list unavailable")
        page.unroute("**/incidents")
        page.get_by_role("button", name="Refresh").click()
        expect(page.locator("#incident-state")).to_have_text("Failed")
        expect(page.locator("#flow .reached")).to_have_text(
            ["Detected", "Analyze", "Propose"]
        )
        expect(page.locator("#validation")).to_contain_text("Tests failed")
        expect(page.locator("#actions button")).to_have_count(0)
        expect(page.locator(".diff .addition")).to_have_text("+" + text)
        page.get_by_text("Docker logs", exact=True).click()
        expect(page.locator("#validation details[open] pre")).to_have_text(text)
        marker = page.locator(".timeline li").last
        marker.get_by_text("Audit evidence").click()
        expect(marker.locator("pre")).to_contain_text("untrusted fixture text")
        expect(page.locator("#external-evidence-probe")).to_have_count(0)
        page.locator(f'[data-incident="{rejected["id"]}"]').click()
        expect(page.locator("#incident-state")).to_have_text("Rejected")
        expect(page.locator("#candidates")).to_contain_text("Rejected")
        expect(page.locator("#actions button")).to_have_count(0)
    page.close()


def test_browser_pages_incidents_and_audit(
    m4_workspace: Path, browser: "Browser", operator_credential: str
) -> None:
    from playwright.sync_api import expect

    operator = Incidents(m4_workspace)
    ids = [operator.create(PAYMENT_ID_RENAME.id)["id"] for _ in range(26)]
    with operator.store.transaction() as db:
        for number in range(21):
            event(db, ids[-1], "FIXTURE_PAGE_EVENT", number=number)
    page = browser.new_page()
    try:
        with serve(
            create_app(m4_workspace, operator_credential=operator_credential)
        ) as url:
            page.goto(url)
            sign_in(page, operator_credential)
            expect(page.locator("#incident-id")).to_have_text(ids[-1])
            expect(page.locator("#incident-list li")).to_have_count(25)
            expect(page.locator(".timeline li")).to_have_count(20)
            page.locator("#audit-pages").get_by_role("button", name="Older").click()
            expect(page.locator(".timeline li")).to_have_count(2)
            expect(page.locator(".timeline li").first).to_contain_text("Event 1")
            page.locator("#audit-pages").get_by_role("button", name="Newer").click()
            expect(page.locator(".timeline li")).to_have_count(20)
            page.locator("#incident-pages").get_by_role("button", name="Older").click()
            expect(page.locator("#incident-list li")).to_have_count(1)
            expect(page.locator("#incident-id")).to_have_text(ids[0])
            page.locator("#incident-pages").get_by_role("button", name="Newer").click()
            expect(page.locator("#incident-id")).to_have_text(ids[-1])
    finally:
        page.close()


def test_browser_progress_survives_audit_paging_and_restart(
    m4_workspace: Path, browser: "Browser", mock_m4_validation, operator_credential: str
) -> None:
    from playwright.sync_api import expect

    service = Incidents(m4_workspace, runner=mock_m4_validation)
    adapter = m4_workspace / ADAPTER_PATH
    original = adapter.read_bytes()
    page = browser.new_page()
    completed = page.locator("#flow .reached")
    through_apply = ["Detected", "Analyze", "Propose", "Validate", "Approve", "Apply"]
    try:
        with serve(
            create_app(
                m4_workspace,
                runner=mock_m4_validation,
                operator_credential=operator_credential,
            )
        ) as url:
            page.goto(url)
            sign_in(page, operator_credential)
            page.get_by_role("button", name="Create incident").click()
            expect(completed).to_have_text(["Detected"])
            identity = page.locator("#incident-id").inner_text()
            act(page, "analyze")
            expect(completed).to_have_text(["Detected", "Analyze"])
            act(page, "propose")
            expect(completed).to_have_text(["Detected", "Analyze", "Propose"])
            act(page, "validate")
            expect(completed).to_have_text(through_apply[:4])
            act(page, "approve")
            page.locator("#confirm-action").click()
            expect(completed).to_have_text(through_apply[:5])
            act(page, "apply")
            page.locator("#confirm-action").click()
            expect(page.locator("#incident-state")).to_have_text("Applied")
            expect(completed).to_have_text(through_apply)
            assert adapter.read_bytes() != original

            version = service.detail(identity)["version"]
            for _ in range(21):
                assert verify_integration(service, identity, version)["passed"]
            page.get_by_role("button", name="Refresh").click()
            expect(page.locator(".timeline li")).to_have_count(20)
            expect(page.locator(".timeline li").first).to_contain_text("Event 10")
            expect(completed).to_have_text(through_apply)
            page.locator("#audit-pages").get_by_role("button", name="Older").click()
            expect(page.locator(".timeline li").first).to_contain_text("Event 1")
            expect(page.locator(".timeline li")).to_have_count(9)
            expect(completed).to_have_text(through_apply)
            act(page, "rollback")
            page.locator("#confirm-action").click()
            expect(page.locator("#incident-state")).to_have_text("Rolled back")
            expect(completed).to_have_text([*through_apply, "Rollback"])
            assert adapter.read_bytes() == original

        with serve(
            create_app(
                m4_workspace,
                runner=mock_m4_validation,
                operator_credential=operator_credential,
            )
        ) as url:
            page.goto(url)
            sign_in(page, operator_credential)
            expect(page.locator("#incident-state")).to_have_text("Rolled back")
            expect(completed).to_have_text([*through_apply, "Rollback"])
            page.locator("#audit-pages").get_by_role("button", name="Older").click()
            expect(page.locator(".timeline li").first).to_contain_text("Event 1")
            expect(completed).to_have_text([*through_apply, "Rollback"])
    finally:
        page.close()
