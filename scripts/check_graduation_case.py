"""Run the real-paper rehearsal with three independent local libraries, no AI or network."""

import argparse
import csv
import hashlib
import json
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from backend import group_package
from scripts.check_browser import local_server
from scripts.check_group_browser import download, get_package, preview, screenshot
from scripts.graduation_case import MEETING, STUDIES, initial_package

COHORT = "微风发电 · 新生接手（演练）"
NEXT = "微风发电 · 再次交班（演练）"
FIRST, SECOND = "陈宁", "许舟"
RESULT = "组会复算表"


def meeting_sheet(out):
    # Keep the paper's units, stated values, and the independent arithmetic in separate fields.
    lines = ["表号\t风速 m/s\t电压 V\t电流\t表列 W\t复算 W\t差值 W\t结论"]
    with (out / "复算表.csv").open(encoding="utf-8-sig", newline="") as source:
        for row in list(csv.reader(source))[1:]:
            note = "表缺数" if not row[10] else "一致" if row[13].startswith("显示") else "末位差"
            current = f"{row[6]} {row[7]}" if row[6] else ""
            values = (row[2], row[4], row[5], current, row[9], row[10], row[11], note)
            lines.append("\t".join(values))
    return "\n".join(lines)


def check_sheet(page, out=None):
    page.locator("#handover-results button").filter(has_text=RESULT).click()
    table = page.locator(".lab-record[open] .lab-record-results")
    expect(table).to_be_visible()
    expect(table.locator("tbody tr")).to_have_count(12)
    expect(table.locator("tbody tr").nth(1).locator("td").nth(4)).to_have_text("0.3250")
    expect(table.locator("tbody tr").nth(1).locator("td").nth(6)).to_have_text("0.00008")
    expect(table.locator("td:empty")).to_have_count(12)
    links = page.locator(".lab-record[open] .lab-record-evidence-btn")
    expect(links).to_have_count(4)
    assert len(set(links.all_text_contents())) == 4
    if out:
        table.scroll_into_view_if_needed()
        screenshot(page, out, "08-组会复算表")
        for index in range(4):
            links.nth(index).click()
            expect(page.locator("#group-page")).to_be_hidden()
            expect(page.locator("#page-select")).to_have_value("12" if not index else "9")
            expect(page.locator(".pdf-sentence").first).to_be_visible()
            page.locator("#btn-group-library").click()
            expect(table).to_be_visible()
    page.locator("#group-tab-handover").click()


def inspect(data, attached):
    with ZipFile(BytesIO(data)) as z:
        manifest = group_package.Manifest.model_validate_json(z.read("manifest.json"))
        assert manifest.format == "Paper2Lab/group-v2"
        assert len(manifest.attached) == attached
        assert len(manifest.document.sources) == 2
        for study in STUDIES:
            key = "PAPER-" + study["sha"][:24]
            source = manifest.document.sources[key]
            assert not source.demo and source.sha256 == study["sha"]
            if attached:
                pdf = z.read(group_package.pdf_name(key))
                assert hashlib.sha256(pdf).hexdigest() == study["sha"]
        return manifest.document.project


def receive(page, package, expected, prepared=False):
    if not prepared:
        preview(page, package)
    page.locator("#handover-after").check()
    page.locator("#group-confirm").click()
    expect(page.locator("#group-preview")).to_be_hidden(timeout=25000)
    expect(page.locator("#group-name")).to_have_text(expected)
    expect(page.locator("#group-handover-view")).to_be_visible()


def assign(page, title, lead, first, second, agenda, folder=None):
    x = page.locator
    x("#handover-new").click()
    form = x("#handover-form")
    form.locator("[name=name]").fill(title)
    form.locator("[name=lead]").fill(lead)
    form.locator("[name=successor]").fill(first)
    form.locator("[name=action]").fill(agenda)
    for i in (2, 3):
        form.locator("[data-person=successor]").nth(i).fill(second)
    if folder:
        screenshot(page, folder, "01-毕业分工")
    if title == NEXT:
        fields = form.locator("#handover-plan fieldset")
        for i in range(4):
            field = fields.nth(i)
            field.locator("summary").click()
            expect(field.locator("button")).to_have_count(1)
            field.locator("button").click()
            expect(field.locator("summary")).to_contain_text("已调整下一步")
        fields.nth(2).locator("textarea").fill("索取高风速三行的同步电流、负载和测量记录")
        fields.nth(3).locator("textarea").fill("核对 14.28 W 的原始测点，补证前不写入表内")
    x("#handover-create").click()
    expect(x("#group-name")).to_have_text(title)
    expect(x("#group-progress")).to_contain_text("已接手 0 / 4")
    expect(x("#handover-decision")).to_contain_text(agenda)


def take(page, index, folder):
    y = page.locator
    task = y(".lab-task").nth(index % 2)
    if not task.evaluate("el => el.open"):
        task.locator(".lab-task-summary").click()
    expect(task.locator(".lab-task-order")).to_have_text(f"{index + 1:02}")
    task.locator('[data-action="open"]').click()
    expect(y("#group-page")).to_be_hidden()
    study = STUDIES[0 if index == 0 else 1]
    expect(y("#page-select")).to_have_value(str(study["page"]))
    lines = y(".pdf-sentence")
    expect(lines.first).to_be_visible()
    assert study["sha"][:24] in page.url
    anchors = lines.count()
    screenshot(page, folder, "04-原页-" + str(index + 1))
    y("#btn-group-library").click()
    expect(task).to_be_visible()
    task.locator('[data-action="accept"]').click()
    expect(task.locator(".lab-task-status")).to_have_text("已接手")
    return anchors


def review(page, index, author, title, observation, action, pending, links=()):
    y = page.locator
    task = y(".lab-task").nth(index)
    task.locator('[data-action="note"]').click()
    y("#record-title").fill(title)
    y("#record-author").fill(author)
    y("#record-observation").fill(observation)
    y("#record-action").fill(action)
    y("#record-pending").set_checked(pending)
    if links:
        y("#record-link-label").click()
        for number in links:
            y("#record-evidence input").nth(number).check()
    y("#record-save").click()
    expect(y("#record-form")).to_be_hidden()
    expect(task.locator(".lab-task-record").last).to_contain_text(title)


def follow(page, title, author, note, resolved):
    y = page.locator
    issue = y("#handover-questions > div").filter(has_text=title)
    issue.locator("button").last.click()
    y("#follow-author").fill(author)
    y("#follow-note").fill(note)
    y("#follow-status").select_option("resolved" if resolved else "open")
    y("#follow-save").click()
    expect(y("#record-follow-form")).to_be_hidden()
    if resolved:
        expect(issue).to_have_count(0)
    else:
        expect(issue).to_contain_text(note)


def exercise(senior, junior, next_desk, seed, out):
    x, y, z = senior.locator, junior.locator, next_desk.locator
    original = inspect(seed, 2)
    receive(senior, seed, original.name)
    expect(x("#group-progress")).to_contain_text("已接手 4 / 4")
    assign(senior, COHORT, "林岚", FIRST, SECOND, MEETING, out)
    full, thin = get_package(senior, attach=True), get_package(senior)
    first = inspect(full, 2)
    assert first == inspect(thin, 0)
    assert first.records[:-1] == original.records and first.id != original.id
    assert all(not r.checked and not r.accepted_at for r in first.entries)
    assert [r.owner or first.lead for r in first.entries] == ["林岚", "何远", "何远", "何远"]
    (out / "01-新生交接包-含原文.zip").write_bytes(full)
    (out / "02-新生交接包-不含原文.zip").write_bytes(thin)

    receive(junior, thin, COHORT)
    expect(y("#group-warning")).to_contain_text("2 篇缺原文")
    expect(y('.lab-task [data-action="open"]:enabled')).to_have_count(0)
    screenshot(junior, out, "02-原文未到")
    preview(junior, full)
    expect(y("#group-preview-mode")).to_contain_text("保留本机修改")
    receive(junior, full, COHORT, prepared=True)
    expect(y("#group-absent")).to_be_hidden()
    expect(y("#group-projects button")).to_have_count(1)
    junior.reload(wait_until="networkidle")
    expect(y("#handover-tasks .lab-task")).to_have_count(4)
    screenshot(junior, out, "03-新生接手")
    anchors = []
    for i, student in enumerate([FIRST, SECOND]):
        y("#handover-person").select_option(label=student)
        expect(y(".lab-task")).to_have_count(2)
        (out / f"接手单-{student}.txt").write_bytes(download(junior, "#handover-download"))
        anchors.extend(take(junior, n, out) for n in range(i * 2, i * 2 + 2))
        expect(y("#handover-progress")).to_contain_text("待接手 0 / 2")
        if i == 0:
            follow(
                junior,
                "毫安",
                student,
                "4.5 V × 0.130 A = 0.585 W。两篇均保留原单位，换算问题已解决。",
                True,
            )
            review(
                junior,
                0,
                student,
                "表 3 有两处末位差异",
                "3.06 和 5.68 m/s 处复算为 0.32508 和 2.77488 W，各比表列高 0.00008 W。",
                "索取未舍入读数及取舍规则，保留表值。",
                True,
            )
            review(
                junior,
                1,
                student,
                "表 4 的功率口径待确认",
                "前四行电压乘电流按两位小数均与电功率栏一致，但表列电功率均高于机械功率。",
                "查明采样时刻和测量边界，暂不据此计算效率。",
                True,
            )
        else:
            follow(
                junior,
                "高风速",
                student,
                "原页 6.50、7.50、8.50 m/s 三行缺电流、电功率和风功率。需索取同步电流、负载与测量记录。",
                False,
            )
            review(
                junior,
                1,
                student,
                "14.28 W 仅作正文陈述",
                "8.5 m/s 的 14.28 W 来自正文。表列 11.42 W 属机械功率，不能拿来填电功率。",
                "保留空值。原始记录到手后再核对。",
                False,
                links=(2,),
            )
    y("#handover-person").select_option(index=0)
    if not y(".lab-task").first.evaluate("el => el.open"):
        y(".lab-task-summary").first.click()
    table_text = meeting_sheet(out)
    review(
        junior,
        0,
        FIRST,
        RESULT,
        table_text,
        "差值为复算减表列值。一致仅表示按表列小数位四舍五入后相同。空白为原表缺数或不能计算。表 3 与表 4 来自不同论文。",
        False,
        links=(1, 2, 3),
    )
    check_sheet(junior, out)
    expect(y("#group-progress")).to_contain_text("已接手 4 / 4")
    expect(y("#handover-heading")).to_have_text("待跟进 · 3")
    junior.reload(wait_until="networkidle")
    screenshot(junior, out, "05-新生反馈")
    returned = get_package(junior)
    (out / "03-新生回传-不含原文.zip").write_bytes(returned)
    after = inspect(returned, 0)
    assert after.id == first.id and all(row.checked and row.accepted_at for row in after.entries)
    assert [r.status for r in after.records].count("open") == 3
    assert after.records[1].status == "resolved" and after.records[3].status == "open"
    assert after.records[-2].entry_ids == [row.id for row in after.entries[2:]]
    assert after.records[-1].observation == table_text
    assert after.records[-1].entry_ids == [row.id for row in after.entries]
    assert [len(row.updates) for row in after.records].count(1) == 2
    preview(senior, returned)
    expect(x("#group-preview-mode")).to_contain_text("另存副本")
    for label in ["14.28 W", "0.00008", "已解决", "待跟进", FIRST, SECOND]:
        expect(x("#handover-diff")).to_contain_text(label)
    screenshot(senior, out, "06-回传差异")
    change_count = x("#handover-diff li").count()
    receive(senior, returned, COHORT, prepared=True)
    expect(x("#group-origin")).to_contain_text("导入副本")
    check_sheet(senior)
    expect(x("#group-projects button")).to_have_count(3)
    receive(senior, returned, COHORT)
    expect(x("#group-projects button")).to_have_count(3)
    for doc, checked in [(original, 4), (first, 0)]:
        x(f'#group-projects [data-project="{doc.id}"]').click()
        expect(x("#group-progress")).to_contain_text(f"已接手 {checked} / 4")
        assert inspect(get_package(senior), 0) == doc

    assign(junior, NEXT, FIRST, "孙言", "高齐", "复查三项遗留问题，保留补证前的原表空格。")
    again = get_package(junior, attach=True)
    third = inspect(again, 2)
    (out / "04-再次交班-含原文.zip").write_bytes(again)
    assert third.id != after.id and third.records[:-1] == after.records
    assert third.entries[0].next == after.records[5].action
    assert third.entries[1].next == after.records[6].action
    for previous, current in zip(after.entries, third.entries, strict=True):
        assert previous.next != current.next and previous.excerpt == current.excerpt
    assert all(not r.checked and not r.accepted_at for r in third.entries)
    assert [r.owner or third.lead for r in third.entries] == [FIRST, FIRST, SECOND, SECOND]
    receive(next_desk, again, NEXT)
    expect(z("#handover-heading")).to_have_text("待跟进 · 3")
    expect(z("#group-progress")).to_contain_text("已接手 0 / 4")
    screenshot(next_desk, out, "07-再传下一届")
    check_sheet(next_desk)
    return {
        "old": original.id,
        "new": first.id,
        "next": third.id,
        "locations": anchors,
        "returned_differences": change_count,
        "records": len(after.records),
        "issues": [r.title for r in third.records if r.status == "open"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--papers", type=Path, required=True, help="wind.pdf and turbine.pdf")
    parser.add_argument("--output", type=Path, required=True, help="New private rehearsal folder")
    parser.add_argument("--channel", choices=["chrome", "msedge"], default="chrome")
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    seed = initial_package(args.papers, out)
    (out / "00-毕业生底稿-含原文.zip").write_bytes(seed)
    errors = []
    with sync_playwright() as pw, ExitStack() as stack:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        stack.callback(browser.close)
        pages = []
        for _ in range(3):
            url = stack.enter_context(local_server())
            page = browser.new_page(
                viewport={"width": 1500, "height": 1040}, service_workers="block"
            )
            page.set_default_timeout(12000)
            page.on("pageerror", lambda error: errors.append(str(error)))

            def local_only(route, *, origin=url):
                target = route.request.url
                if target.startswith((origin + "/", "data:", "blob:")) and (
                    "/_ai/" not in target or target == origin + "/_ai/methods/read"
                ):
                    return route.continue_()
                errors.append("external or model request")
                return route.abort()

            page.route("**/*", local_only)
            page.goto(url + "/#group=library", wait_until="networkidle")
            pages.append(page)
        try:
            result = exercise(*pages, seed, out)
            assert not errors, errors
            result.update(channel=args.channel, libraries=len(pages), external_requests=len(errors))
            (out / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
            print("PASS", result)
        except Exception:
            for i, page in enumerate(pages):
                page.screenshot(path=out / f"failure-{i}.png")
            raise


if __name__ == "__main__":
    main()
