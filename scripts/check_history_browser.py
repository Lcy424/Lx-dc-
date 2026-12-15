"""Verify the local project log, its evidence and its transfer to another library."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from scripts.check_browser import local_server
from scripts.check_group_browser import get_package, preview, screenshot


def exercise(left, right, url, target, folder):
    x, y = left.locator, right.locator
    problems = []
    for page, base in ((left, url), (right, target)):
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on(
            "request",
            lambda req, address=base: (
                None
                if req.url.startswith((address + "/", "blob:", "data:"))
                and "/_ai/parse" not in req.url
                else problems.append("unexpected request")
            ),
        )
        page.goto(base + "/#group=library", wait_until="networkidle")
    x("#group-example").click()
    expect(x("#group-preview-info")).to_contain_text("4 条研究记录")
    x("#group-confirm").click()
    expect(x("#group-progress")).to_contain_text("1 / 3")
    x("#group-tab-history").click()
    rows = x("#group-records .lab-record")
    expect(rows).to_have_count(5)
    assert "groupView=history" in left.url
    left.reload(wait_until="networkidle")
    expect(rows).to_have_count(5)
    expect(rows.first).to_contain_text("实际温度")
    x("#record-order").click()
    expect(rows.first).to_contain_text("标称条件")
    x("#record-order").click()
    x("#record-open").click()
    expect(rows).to_have_count(1)
    x("#record-open").click()
    x("#group-tab-experience").click()
    expect(rows).to_have_count(2)
    x("#record-filter").select_option("failure")
    expect(rows).to_have_count(1)
    rows.first.locator("summary").click()
    expect(rows.first).to_contain_text("记录已拆开")
    screenshot(left, folder, "failures")
    rows.first.locator('[data-action="open"]').nth(1).click()
    expect(x("#page-select")).to_have_value("2")
    expect(x(".pdf-sentence").first).to_be_visible()
    x("#btn-group-library").click()
    expect(x("#group-tab-experience")).to_have_attribute("aria-pressed", "true")
    x("#group-tab-history").click()
    rows.first.locator("summary").click()
    screenshot(left, folder, "timeline")
    x("#group-tab-reading").click()
    task = x(".group-reading-row").nth(1)
    task.locator("summary").click()
    task.locator('[data-action="record"]').click()
    expect(x("#record-evidence input:checked")).to_have_count(1)
    x("#record-kind").select_option("failure")
    expect(x("#record-pending")).to_be_checked()
    x("#record-date").fill("2024-02-29")
    x("#record-title").fill("读数未匹配 <b>模拟</b>")
    x("#record-author").fill("甲")
    x("#record-observation").fill("两份登记表的序号不同。")
    x("#record-cause").fill("可能是数据排序方向不同。")
    x("#record-action").fill("回查批次索引。")
    screenshot(left, folder, "editor")
    x("#record-save").click()
    entry = rows.filter(has_text="读数未匹配")
    expect(entry).to_have_count(1)
    expect(entry.locator("b")).to_have_count(0)
    expect(entry.locator('[data-action="open"]')).to_have_count(1)
    entry.locator('[data-action="edit"]').click()
    x("#record-action").fill("先核对批次索引。")
    x("#record-save").click()
    expect(entry).to_contain_text("先核对")
    entry.locator('[data-action="follow"]').click()
    expect(x("#follow-date")).to_have_attribute("min", "2024-02-29")
    x("#follow-date").fill("2024-03-01")
    x("#follow-author").fill("乙")
    x("#follow-note").fill("核对后已匹配。")
    x("#follow-status").select_option("resolved")
    x("#follow-save").click()
    expect(entry).to_have_count(2)
    expect(x("#group-progress")).to_contain_text("1 / 3")
    x("#group-failures").click()
    x("#group-find").fill("核对后已匹配")
    expect(x("#group-hits button")).to_have_count(1)
    x("#group-hits button").click()
    expect(x("#group-tab-experience")).to_have_attribute("aria-pressed", "true")
    expect(entry).to_have_count(1)
    expect(entry.locator("summary")).to_contain_text("已解决")
    expect(entry.locator(".lab-record-body")).to_be_visible()
    entry.locator('[data-action="follow"]').click()
    x("#follow-date").fill("2024-03-02")
    x("#follow-note").fill("发现另一版索引，需要再查。")
    x("#follow-status").select_option("open")
    x("#follow-save").click()
    expect(entry.locator("summary")).to_contain_text("待跟进")
    x("#record-query").fill("数据排序")
    expect(rows).to_have_count(1)
    x("#group-tab-reading").click()
    task.locator('[data-action="edit"]').click()
    x("#entry-remove").click()
    expect(x("#group-action-status")).to_contain_text("解除")
    x("#group-cancel").click()
    brief = get_package(left)
    package = get_package(left, attach=True)
    preview(right, brief)
    expect(y("#group-preview-info")).to_contain_text("5 条研究记录")
    y("#group-confirm").click()
    y("#group-tab-history").click()
    expect(y("#group-records .lab-record")).to_have_count(8)
    missing_row = y(".lab-record").filter(has_text="实际温度仍待确认").first
    missing_row.locator("summary").click()
    expect(missing_row.locator('[data-action="open"]').last).to_be_disabled()
    preview(right, package)
    y("#group-confirm").click()
    expect(y("#group-absent")).to_be_hidden()
    y("#group-unresolved").click()
    expect(y("#group-hits button")).to_have_count(2)
    y("#group-hits button").filter(has_text="读数未匹配").click()
    expect(y(".lab-record[open]")).to_contain_text("发现另一版")
    expect(y(".lab-record[open] [data-action=open]")).to_be_enabled()
    y("#group-tab-experience").click()
    y("#record-new").click()
    y("#record-title").fill("无需论文也能记录")
    y("#record-observation").fill("人工观察记录。")
    y("#record-save").click()
    added = y(".lab-record").filter(has_text="无需论文")
    expect(added).to_have_count(1)
    added.locator('[data-action="edit"]').click()
    right.once("dialog", lambda dialog: dialog.accept())
    y("#record-remove").click()
    expect(added).to_have_count(0)
    y("#group-edit").click()
    y("#group-archive").click()
    expect(y("#group-restore")).to_be_visible()
    y("#group-failures").click()
    y("#group-find").fill("数据排序")
    expect(y("#group-hits button")).to_have_count(1)
    y("#group-hits button").click()
    expect(y("#record-new")).to_be_hidden()
    expect(y(".lab-record [data-action=edit]")).to_have_count(0)
    screenshot(right, folder, "archived")
    assert not problems, problems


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
