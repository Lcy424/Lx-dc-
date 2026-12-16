"""Take a cohort through handover, partial delivery, feedback, and return to an old desk."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from scripts.check_browser import local_server
from scripts.check_group_browser import download, get_package, preview, screenshot

REVIEW = "查到两处不同温度，仍缺原始日志。<img src=x>"
FIRST_MEETING = "对照方法与图注，提交来源。"


def exercise(left, right, url, target, folder):
    errors = []
    x, y = left.locator, right.locator
    for page, address in ((left, url), (right, target)):
        page.set_default_timeout(7500)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda req, base=address: (
                None
                if req.url.startswith((base + "/", "blob:", "data:"))
                and ("/_ai/" not in req.url or req.url == base + "/_ai/methods/read")
                else errors.append("unexpected external or model request")
            ),
        )
        page.goto(address + "/#group=library", wait_until="networkidle")
    x("#group-example").click()
    x("#group-confirm").click()
    expect(x("#group-progress")).to_contain_text("1 / 3")
    x("#group-tab-handover").click()
    expect(x(".lab-task")).to_have_count(3)
    assert "groupView=handover" in left.url
    x("#handover-new").click()
    form = x("#handover-form")
    expect(form.locator("[name=lead]")).to_have_value("周同学")
    form.locator("[name=name]").fill("下一届 · 模拟课题")
    form.locator("[name=successor]").fill("新生甲")
    form.locator("[name=action]").fill(FIRST_MEETING)
    form.locator("[data-person=successor]").last.fill("新生乙")
    screenshot(left, folder, "assign")
    x("#handover-create").click()
    expect(x("#group-name")).to_have_text("下一届 · 模拟课题")
    expect(x("#group-progress")).to_contain_text("0 / 3")
    expect(x("#group-projects button")).to_have_count(2)
    expect(x("#handover-decision")).to_have_text("换届交接　" + FIRST_MEETING)
    thin = get_package(left)
    full = get_package(left, attach=True)
    preview(right, thin)
    y("#handover-after").check()
    y("#group-confirm").click()
    expect(y("#group-handover-view")).to_be_visible()
    task = y(".lab-task").last
    task.locator("summary").first.click()
    expect(task.locator('[data-action="open"]')).to_be_disabled()
    expect(task.locator('[data-action="accept"]')).to_be_disabled()
    expect(y("#group-warning")).to_contain_text("缺原文")
    screenshot(right, folder, "missing")
    preview(right, full)
    expect(y("#handover-changes")).to_be_hidden()
    y("#group-confirm").click()
    expect(y("#group-absent")).to_be_hidden()
    right.reload(wait_until="networkidle")
    expect(y("#group-handover-view")).to_be_visible()
    y("#handover-person").select_option(label="新生乙")
    task = y(".lab-task")
    expect(task).to_have_count(1)
    expect(task).to_contain_text("模拟")
    expect(task.locator('[data-action="open"]')).to_be_enabled()
    task.locator('[data-action="open"]').click()
    expect(y("#group-page")).to_be_hidden()
    expect(y(".pdf-sentence").first).to_be_visible()
    y("#btn-group-library").click()
    expect(task).to_have_count(1)
    task.locator('[data-action="accept"]').click()
    expect(y("#handover-progress")).to_contain_text("待接手 0 / 1")
    expect(y("#handover-progress")).to_contain_text("待跟进 1")
    task.locator('[data-action="note"]').click()
    expect(y("#record-link-label")).to_contain_text("1")
    y("#record-observation").fill(REVIEW)
    y("#record-save").click()
    expect(y("#group-action-status")).to_contain_text("复核记录人")
    y("#record-author").fill("新生乙")
    y("#record-link-label").click()
    y("#record-evidence input").last.uncheck()
    y("#record-save").click()
    expect(y("#group-action-status")).to_contain_text("保留当前任务")
    y("#record-evidence input").last.check()
    y("#record-save").click()
    expect(y("#record-form")).to_be_hidden()
    expect(task.locator('[data-action="record"]').last).to_contain_text("复核")
    y("#handover-questions button").last.click()
    y("#follow-author").fill("新生乙")
    y("#follow-note").fill("已联系管理员，待查日志。")
    y("#follow-status").select_option("open")
    y("#follow-save").click()
    expect(y("#handover-questions")).to_contain_text("已联系管理员")
    screenshot(right, folder, "takeover")
    sheet = download(right, "#handover-download").decode("utf-8-sig")
    assert "新生乙" in sheet and "已联系管理员" in sheet and "新生甲" not in sheet
    task.locator('[data-action="record"]').last.click()
    expect(y("#group-records-view")).to_be_visible()
    expect(y("#group-records")).to_contain_text(REVIEW)
    expect(y("#group-records img")).to_have_count(0)
    y("#group-tab-handover").click()
    y("#handover-person").select_option(index=0)
    expect(y(".lab-task")).to_have_count(3)
    expect(y("#handover-progress")).to_contain_text("待接手 2 / 3")
    sent = get_package(right)
    preview(left, sent)
    expect(x("#group-preview-mode")).to_contain_text("另存副本")
    expect(x("#handover-diff")).to_contain_text("新生乙 · 已接手")
    expect(x("#handover-diff")).to_contain_text(REVIEW)
    expect(x("#handover-diff img")).to_have_count(0)
    expect(x("#handover-diff")).to_contain_text("已联系管理员")
    screenshot(left, folder, "return")
    x("#group-confirm").click()
    expect(x("#group-origin")).to_contain_text("导入副本")
    expect(x("#group-projects button")).to_have_count(3)
    preview(left, sent)
    expect(x("#handover-changes")).to_be_hidden()
    x("#group-confirm").click()
    expect(x("#group-preview")).to_be_hidden()
    expect(x("#group-projects button")).to_have_count(3)
    x("#group-projects button").last.click()
    expect(x("#group-progress")).to_contain_text("1 / 3")
    expect(x("#group-name")).to_contain_text("传感器")
    x("#group-tab-handover").click()
    x(".lab-task[open] [data-action=note]").first.click()
    x("#record-author").fill("甲")
    x("#record-observation").fill("条目\t数值\t单位\n<图>\t0.00\tV\n缺项\t\tmV")
    x("#record-save").click()
    expect(x("#handover-results button")).to_contain_text("2 行")
    x("#handover-results button").click()
    expect(x(".lab-record-results td:empty")).to_have_count(1)
    expect(x(".lab-record-results")).to_contain_text("<图>")
    expect(x(".lab-record-results")).to_contain_text("0.00")
    assert left.evaluate("GroupTimeline.tableRows('a\\tb\\n1\\t2\\t3') === null")
    screenshot(left, folder, "table")
    assert not errors, errors


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--channel", default="chrome")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        for width, height in [(1440, 920), (390, 844), (320, 760)]:
            folder = args.screenshots / str(width) if args.screenshots else None
            if folder:
                folder.mkdir(exist_ok=True, parents=True)
            with local_server() as a, local_server() as b:
                pages = [
                    browser.new_page(viewport={"width": width, "height": height}) for _ in (a, b)
                ]
                try:
                    exercise(*pages, a, b, folder)
                    print("PASS", args.channel, width, height, flush=True)
                except Exception:
                    if folder:
                        for i, page in enumerate(pages):
                            page.screenshot(path=folder / f"failed-{i}.png")
                    raise
                finally:
                    for page in pages:
                        page.close()
        browser.close()


if __name__ == "__main__":
    main()
