"""Full UI with a synthetic local library. SMTP delivery is replaced by a recording stub."""

import argparse
from email.message import EmailMessage
from pathlib import Path
from secrets import token_hex
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from backend import inquiry_mail
from scripts.check_browser import local_server
from scripts.check_group_browser import download, screenshot


def exercise(page, url, folder):
    errors = []
    submitted = []

    def deliver(host, port, code, msg):
        assert host == "smtp.example.org" and port == 465
        submitted.append(msg)
        return inquiry_mail.Result("accepted", "发件服务器已接受")

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda d: d.accept())
    page.on(
        "request",
        lambda req: (
            None
            if req.url.startswith((url + "/", "blob:", "data:"))
            else errors.append("external request")
        ),
    )
    page.set_default_timeout(8000)
    page.goto(url + "/#group=library", wait_until="networkidle")
    x = page.locator
    x("#group-example").click()
    x("#group-confirm").click()
    expect(x("#group-progress")).to_contain_text("1 / 3")
    x("#ask-show").click()
    x("#ask-people").click()
    x("#ask-new-name").fill("林同学")
    x("#ask-new-address").fill("alumni@example.org")
    x("#ask-contact-save").click()
    expect(x("#ask-contacts")).to_contain_text("alumni@example.org")
    card = download(page, "#ask-contacts button:first-of-type")
    x("#ask-contacts button:last-child").click()
    expect(x("#ask-contacts button")).to_have_count(0)
    x("#ask-card-file").set_input_files(
        {"name": "name.vcf", "mimeType": "text/vcard", "buffer": card}
    )
    expect(x("#ask-new-name")).to_have_value("林同学")
    expect(x("#ask-contacts button")).to_have_count(0)
    x("#ask-contact-save").click()
    expect(x("#ask-contacts")).to_contain_text("林同学")
    x("#group-cancel").click()
    x("#group-tab-handover").click()
    row = x(".lab-task").nth(1)
    if not row.evaluate("el=>el.open"):
        row.locator("summary").click()
    row.locator('[data-action="ask"]').click()
    expect(x("#ask-contact option:checked")).to_contain_text("alumni@example.org")
    x("#ask-raw").click()
    x("#ask-preview").click()
    expect(x("#ask-settings")).to_be_visible()
    x("#ask-sender").fill("student@example.org")
    x("#ask-host").fill("smtp.example.org")
    x("#ask-config-save").click()
    expect(x("#ask-question")).not_to_have_value("")
    screenshot(page, folder, "draft")
    x("#ask-preview").click()
    expect(x("#ask-body")).to_contain_text("第 2 页")
    screenshot(page, folder, "preview")
    x("#ask-code").fill(token_hex(12))
    x("#ask-back").click()
    expect(x("#ask-code")).to_have_value("")
    assert not submitted
    x("#ask-preview").click()
    x("#ask-code").fill(token_hex(12))
    with patch.object(inquiry_mail, "deliver", deliver):
        x("#ask-send").dblclick()
        expect(x("#ask-state")).to_contain_text("已接受")
    assert len(submitted) == 1
    expect(x("#ask-code")).to_have_value("")
    answer = EmailMessage()
    answer["From"] = "alumni@example.org"
    answer["In-Reply-To"] = submitted[0]["Message-ID"]
    answer.set_content("模拟来信。仍应核查。<img src=unknown>\n私人签名")
    x("#ask-file").set_input_files(
        {"name": "reply.eml", "mimeType": "message/rfc822", "buffer": answer.as_bytes()}
    )
    expect(x("#ask-original-reply")).to_contain_text("<img src=unknown>")
    expect(x("#ask-original-reply img")).to_have_count(0)
    expect(x("#ask-note")).to_have_value("")
    x("#ask-original-reply").evaluate("""e=>{
      const range=document.createRange();range.setStart(e.firstChild,0);range.setEnd(e.firstChild,10);
      getSelection().removeAllRanges();getSelection().addRange(range)
    }""")
    x("#ask-extract").click()
    expect(x("#ask-note")).to_have_value("模拟来信。仍应核查。")
    screenshot(page, folder, "reply")
    x("#ask-save").click()
    expect(x("#group-action")).not_to_be_visible()
    expect(x(".lab-record[open]")).to_contain_text("模拟来信。仍应核查。")
    x("#group-export").click()
    data = download(page, "#group-download")
    assert not any(v in data for v in (b"@example.org", b"In-Reply-To", "私人签名".encode()))
    page.reload(wait_until="networkidle")
    x("#ask-show").click()
    expect(x("#ask-threads")).to_contain_text("已归档")
    x("#ask-from").click()
    expect(x("#ask-sender")).to_have_value("")
    assert not errors, errors


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--channel", default="chrome")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    with (
        sync_playwright() as pw,
        patch.object(inquiry_mail, "connect_public", side_effect=AssertionError("unexpected SMTP")),
    ):
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        for width, height in ((1440, 920), (390, 844), (320, 760)):
            folder = args.screenshots / str(width) if args.screenshots else None
            if folder:
                folder.mkdir(exist_ok=True, parents=True)
            with local_server() as url:
                page = browser.new_page(viewport={"width": width, "height": height})
                try:
                    exercise(page, url, folder)
                    print("PASS", args.channel, width, height, flush=True)
                finally:
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
