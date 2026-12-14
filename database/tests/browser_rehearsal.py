"""Serve the synthetic workspace or exercise steward and member handoffs."""

import csv
from pathlib import Path
import secrets
from threading import Thread
from unittest.mock import patch

from PIL import Image
from werkzeug.serving import make_server


def rehearse_tracking_sheet(connection_options: dict, output: Path, channel: str | None, passwords: dict) -> None:
    # The HTTP integration suite has already imported the app and populated a
    # synthetic garden, its split allocations, and the restricted runtime login.
    from web import create_app

    settings = {
        "SEEDBANK_SESSION_KEY": secrets.token_urlsafe(48),
        "SEEDBANK_LOCAL_HTTP": "1",
        "DB_HOST": connection_options["host"],
        "DB_PORT": str(connection_options["port"]),
        "DB_NAME": connection_options["dbname"],
        "DB_USER": "intake_steward",
        "DB_PASSWORD": connection_options["password"],
    }
    with patch.dict("os.environ", settings):
        server = make_server("127.0.0.1", 0, create_app())
        if channel is None:
            print(
                f"Seed bank sample preview: http://127.0.0.1:{server.server_port}/login\n"
                f"Sample steward username: steward\nSample steward password: {passwords['steward']}\n"
                f"Sample member username: member\nSample member password: {passwords['member']}\n"
                "Press Ctrl+C to stop the preview and its temporary PostgreSQL server.",
                flush=True,
            )
            try:
                server.serve_forever()
            finally:
                server.server_close()
            return

        from playwright.sync_api import expect, sync_playwright

        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"

            def sign_in(page, role: str) -> None:
                page.set_default_timeout(8000)
                page.goto(f"{base_url}/tracking")
                page.get_by_label("Username").fill(role)
                page.get_by_label("Password").fill(passwords[role])
                page.get_by_role("button", name="Sign in").click()
                page.get_by_role("link", name="Tracking sheet", exact=True).click()
                expect(page.get_by_role("heading", name="Seed tracking sheet")).to_be_visible()

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=channel)
                try:
                    page = browser.new_page(viewport={"width": 320, "height": 800}, is_mobile=True)
                    sign_in(page, "steward")
                    page.get_by_label("Garden", exact=True).select_option(label="Pilot garden")
                    page.get_by_label("Sort by").select_option(label="Newest start")
                    page.get_by_role("button", name="Apply").click()
                    expect(page.get_by_role("table").locator("tbody tr")).to_have_count(3)
                    # Search, filters and the header stay in the viewport;
                    # only the tab-focusable table region may scroll sideways.
                    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
                    region = page.get_by_role("region", name="Seed tracking records")
                    expect(region).to_have_attribute("tabindex", "0")
                    region.press("ArrowRight")
                    page.wait_for_function("document.activeElement.scrollLeft > 0")
                    region.evaluate("(element) => element.scrollLeft = 0")
                    page.screenshot(path=output / "tracking-mobile.png", full_page=True)

                    with page.expect_download() as capture:
                        page.get_by_role("link", name="Download CSV").click()
                    with capture.value.path().open(encoding="utf-8", newline="") as csv_file:
                        rows = list(csv.DictReader(csv_file))
                    assert len(rows) == 3
                    assert any(row["Survived to planting"] == "Yes" for row in rows)
                    assert all(row["Garden"] == "Pilot garden" for row in rows)

                    page.get_by_role("link", name="Print view").click()
                    expect(page.get_by_role("heading", name="Garden sheet notes")).to_be_visible()
                    page.emulate_media(media="print")
                    expect(page.get_by_role("banner")).to_be_hidden()
                    page.pdf(path=output / "tracking-print.pdf", prefer_css_page_size=True)
                    page.emulate_media(media="screen")
                    page.get_by_role("link", name="Back to tracking sheet").click()
                    page.get_by_label("Survived to planting").select_option(label="Yes")
                    page.get_by_role("button", name="Apply").click()
                    expect(page.get_by_role("table").locator("tbody tr")).to_have_count(1)

                    page.get_by_role("link", name="Inventory", exact=True).click()
                    add_species = page.get_by_role("button", name="Register species")
                    add_species.click()
                    modal = page.get_by_role("dialog", name="Register species")
                    expect(modal).to_be_visible()
                    expect(modal.get_by_label("Scientific name")).to_be_focused()
                    page.keyboard.press("Escape")
                    expect(modal).not_to_be_visible()
                    expect(add_species).to_be_focused()
                    add_species.click()
                    modal.get_by_label("Scientific name").fill("Dialog test species")
                    modal.get_by_role("button", name="Register species").click()
                    expect(page.get_by_role("status")).to_contain_text("Species registered.")

                    # new_page creates a separate browser context with no steward session.
                    member = browser.new_page(viewport={"width": 320, "height": 800}, is_mobile=True)
                    sign_in(member, "member")
                    member.get_by_role("searchbox", name="Search").fill("Browser test species")
                    member.get_by_label("Survived to planting").select_option(label="Unknown")
                    member.get_by_role("button", name="Apply").click()
                    expect(member.get_by_role("table").locator("tbody tr")).to_have_count(2)
                    member.get_by_label("Survived to planting").select_option(label="Yes")
                    member.get_by_role("button", name="Apply").click()
                    split_batch = member.get_by_role("table").locator("tbody tr")
                    expect(split_batch).to_have_count(1)
                    expect(split_batch).to_contain_text("Planted (1 seedling)")
                    expect(split_batch).to_contain_text("Distributed (1 seedling)")
                    expect(member.get_by_text("Private recipient")).to_have_count(0)
                    expect(member.get_by_role("link", name="Download CSV")).to_have_count(0)
                    split_batch.get_by_role("link").click()
                    expect(member.get_by_text("7 seeds available", exact=True)).to_be_visible()
                    member.get_by_role("button", name="View observations for planting").click()
                    observations = member.get_by_role("dialog", name="View observations for planting")
                    expect(observations.get_by_text("Established: 1", exact=False)).to_be_visible()
                    expect(observations.get_by_role("button", name="Close")).to_be_focused()
                    member.keyboard.press("Escape")
                    expect(member.get_by_text("Private planting site")).to_have_count(0)
                    for output_format in ("csv", "print"):
                        response = member.request.get(f"{base_url}/tracking?format={output_format}")
                        assert response.status == 403

                    member.get_by_role("link", name="Tool library").click()
                    member.get_by_role("button", name="Instructions for Demo hand trowel").click()
                    instructions = member.get_by_role("dialog", name="Instructions for Demo hand trowel")
                    expect(instructions).to_contain_text("Brush off dirt before returning.")
                    expect(instructions.get_by_role("button", name="Close")).to_be_focused()
                    member.keyboard.press("Escape")
                    expect(instructions).not_to_be_visible()
                    member.get_by_role("button", name="Check out Demo hand trowel").click()
                    member.get_by_role("dialog").get_by_role("button", name="Confirm checkout").click()
                    expect(member.get_by_text("Checked out to you.", exact=True)).to_be_visible()
                    member.get_by_role("button", name="Return Demo hand trowel").click()
                    return_dialog = member.get_by_role("dialog", name="Return Demo hand trowel")
                    return_dialog.get_by_label("Damage or safety concern").fill("Loose handle during demo")
                    return_dialog.get_by_role("button", name="Confirm return").click()
                    expect(member.get_by_text("Awaiting inspection", exact=True)).to_be_visible()
                    expect(member.get_by_role("button", name="Check out Demo hand trowel")).to_have_count(0)
                    expect(member.get_by_text("Loose handle during demo")).to_have_count(0)

                    page.get_by_role("link", name="Tool library").click()
                    page.get_by_role("button", name="Review damage to Demo hand trowel").click()
                    review_dialog = page.get_by_role("dialog", name="Review damage to Demo hand trowel")
                    expect(review_dialog).to_contain_text("Loose handle during demo")
                    review_dialog.get_by_label("Inspection notes").fill("Checked handle; tool ready for use")
                    review_dialog.get_by_role("button", name="Mark ready to lend").click()
                    expect(page.get_by_text("Available", exact=True)).to_be_visible()
                    member.reload()
                    expect(member.get_by_role("button", name="Check out Demo hand trowel")).to_be_visible()

                    member.get_by_role("link", name="Divlab").click()
                    member.get_by_role("button", name="Offer help: Label garden tools").click()
                    offer_dialog = member.get_by_role("dialog", name="Offer help: Label garden tools")
                    offer_dialog.get_by_label("How willing are you to help?").select_option("available")
                    offer_dialog.get_by_role("button", name="Save offer").click()
                    garden_request = member.get_by_role("article").filter(
                        has=member.get_by_role("heading", name="Label garden tools", exact=True),
                    )
                    expect(garden_request.get_by_text("Your offer: Can help", exact=True)).to_be_visible()
                    member.get_by_role("link", name="Skill Share").click()
                    member.get_by_role("button", name="Share a skill").click()
                    skill_dialog = member.get_by_role("dialog", name="Share a skill")
                    skill_dialog.get_by_label("Skill", exact=True).fill("Seed packet labeling")
                    skill_dialog.get_by_role("button", name="Share skill").click()
                    expect(member.get_by_role("heading", name="Seed packet labeling")).to_be_visible()
                    page.get_by_role("link", name="Account", exact=True).click()
                    page.get_by_role("link", name="Manage accounts and invites").click()
                    page.get_by_role("button", name="Create invite").click()
                    assert len(page.get_by_label("One-time invite code").input_value()) == 43
                    visitor = browser.new_page()
                    visitor.goto(f"{base_url}/login")
                    visitor.get_by_role("link", name="Create an account").click()
                    expect(visitor.get_by_label("Invite code")).to_be_visible()
                    visitor.goto(base_url)
                    expect(visitor.get_by_role("link", name="Join with an invite")).to_be_visible()
                    member.get_by_role("link", name="Account", exact=True).click()
                    member.get_by_role("checkbox", name="Direct messages").check()
                    member.get_by_role("button", name="Save preferences").click()
                    page.get_by_role("link", name="DeOwning").click()
                    expect(page.get_by_role("heading", name="Your workspace")).to_be_visible()
                    page.get_by_role("link", name="Messages", exact=True).click()
                    page.get_by_label("Send to").select_option("member")
                    page.get_by_label("Message", exact=True).fill("Browser rehearsal: see you at the garden.")
                    page.get_by_role("button", name="Send message").click()
                    member.bring_to_front()
                    member.evaluate("window.dispatchEvent(new Event('focus'))")
                    expect(member.get_by_role("link", name="Messages", exact=True).locator(".unread-dot")).to_be_visible()
                    expect(member.get_by_role("link", name="Notifications", exact=True).locator(".unread-dot")).to_be_visible()
                    member.get_by_role("link", name="Notifications", exact=True).click()
                    member.get_by_role("link", name="Message from steward").click()
                    expect(member.get_by_text("Browser rehearsal: see you at the garden.")).to_be_visible()
                    expect(member.get_by_role("link", name="Messages", exact=True).locator(".unread-dot")).to_have_count(0)
                    member.get_by_role("link", name="Account", exact=True).click()
                    expect(member.get_by_role("heading", name="Change password")).to_be_visible()
                    expect(member.get_by_role("link", name="Manage accounts and invites")).to_have_count(0)
                    personal = member.get_by_role("navigation", name="Personal")
                    assert personal.get_by_role("link").evaluate_all(
                        "(links) => links.map(link => link.getAttribute('aria-label'))"
                    ) == ["Messages", "Notifications", "Account"]
                    assert member.evaluate("document.documentElement.scrollWidth === window.innerWidth")
                    profile_fixture = output / "sample-profile.png"
                    Image.new("RGB", (200, 120), "#88a05b").save(profile_fixture)
                    member.get_by_label("Choose a profile picture").set_input_files(profile_fixture)
                    member.get_by_role("button", name="Save profile picture").click()
                    avatar = personal.locator("img.profile-avatar")
                    expect(avatar).to_be_visible()
                    avatar.evaluate("(image) => image.decode()")
                    member.get_by_role("button", name="Remove profile picture").click()
                    expect(personal.locator("img.profile-avatar")).to_have_count(0)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()
    print(f"PASS: real-browser exports, mobile scrolling, member handoff and account screens in {output}")
