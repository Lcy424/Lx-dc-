import io
import json

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

import backend.main

BASE = "http://127.0.0.1:8000"
NOTE, ABS = "模拟私有笔记正文-ONLY-DETAIL-901", "模拟摘要正文-ONLY-DETAIL-902"


def client(db, headers=None):
    return TestClient(
        backend.main.create_app(db),
        base_url=BASE,
        headers={"Origin": BASE} if headers is None else headers,
    )


def cat(c, action, body=None, **kw):
    return c.post(f"/_library/catalog/{action}", json=body or {}, **kw)


def make_pdf(text="Mock Wind Energy Paper Page 1"):
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    cv.drawString(72, 720, text)
    cv.showPage()
    cv.save()
    return buf.getvalue()


def ids_of(items, key):
    return [x if isinstance(x, str) else (x.get(key) or x.get("id")) for x in items]


def test_catalog_crud_folders_conflict_pdf_and_reopen(tmp_path):
    db = tmp_path / "test.db"
    meta = {
        "title": "模拟风电叶片载荷分析",
        "authors": ["张明", "李华"],
        "year": 2024,
        "kind": "期刊文章",
        "journal": "虚拟新能源学报",
        "doi": "10.0000/mock-2024-01",
        "notes": NOTE,
        "abstract": ABS,
    }
    with client(db) as c:
        f1 = cat(c, "folder", {"name": "WindLab"})
        assert f1.status_code == 200
        fid1 = f1.json()["folder_id"]
        assert cat(c, "folder", {"name": "windlab"}).status_code == 409
        assert 400 <= cat(c, "folder", {"name": "  "}).status_code < 500
        fid2 = cat(c, "folder", {"name": "风力发电"}).json()["folder_id"]

        r1 = cat(c, "save", {"metadata": meta, "folders": [fid1, fid2]})
        assert r1.status_code == 200
        item_id, rev1 = r1.json()["item_id"], r1.json()["revision"]
        assert item_id.startswith("ITEM-")

        d1 = cat(c, "detail", {"item_id": item_id}).json()
        assert (
            d1["metadata"]["notes"] == NOTE
            and "collections" in d1
            and {fid1, fid2} <= set(ids_of(d1["folders"], "folder_id"))
        )
        idx = cat(c, "index").json()
        raw = json.dumps(idx["entries"], ensure_ascii=False)
        assert item_id in ids_of(idx["entries"], "item_id") and fid1 in ids_of(
            idx["folders"], "folder_id"
        )
        assert NOTE not in raw and ABS not in raw

        r2 = cat(
            c,
            "save",
            {
                "item_id": item_id,
                "revision": rev1,
                "metadata": {**meta, "title": "模拟风电叶片载荷（修订）"},
                "folders": [fid1, fid2],
            },
        )
        assert r2.status_code == 200 and r2.json()["revision"] != rev1
        assert (
            cat(
                c,
                "save",
                {
                    "item_id": item_id,
                    "revision": rev1,
                    "metadata": {**meta, "title": "旧版覆盖"},
                    "folders": [fid2],
                },
            ).status_code
            == 409
        )

        assert cat(c, "remove-folder", {"folder_id": fid1}).status_code == 200
        idx2, d2 = cat(c, "index").json(), cat(c, "detail", {"item_id": item_id}).json()
        assert fid1 not in ids_of(idx2["folders"], "folder_id") and item_id in ids_of(
            idx2["entries"], "item_id"
        )
        assert fid1 not in ids_of(d2["folders"], "folder_id") and fid2 in ids_of(
            d2["folders"], "folder_id"
        )

        rp = cat(
            c,
            "pdf",
            {
                "title": "模拟自建风电综述",
                "authors": ["王敏"],
                "body": "模拟正文用于生成PDF。",
                "folders": [fid2],
            },
        )
        assert rp.status_code == 200
        pid = rp.json()["item_id"]
        assert pid.startswith("PAPER-") and c.get(f"/api/papers/{pid}/pdf").content.startswith(
            b"%PDF"
        )

    with client(db) as c:
        d3, idx3 = cat(c, "detail", {"item_id": item_id}).json(), cat(c, "index").json()
        assert (
            d3["metadata"]["title"] == "模拟风电叶片载荷（修订）"
            and d3["metadata"]["notes"] == NOTE
            and fid2 in ids_of(d3["folders"], "folder_id")
        )
        assert pid in ids_of(idx3["entries"], "item_id") and fid2 in ids_of(
            idx3["folders"], "folder_id"
        )
        assert c.get(f"/api/papers/{pid}/pdf").content.startswith(b"%PDF")


def test_attachment_conflict_and_origin_auth_guard(tmp_path):
    db = tmp_path / "attach.db"
    with client(db) as c:
        fid = cat(c, "folder", {"name": "海上风电"}).json()["folder_id"]
        up = c.post("/api/papers", files={"file": ("a.pdf", make_pdf(), "application/pdf")})
        assert up.status_code in (200, 201)
        paper_id = up.json()["paper_id"]
        pd = cat(c, "detail", {"item_id": paper_id}).json()
        src = (
            pd.get("source")
            or pd.get("metadata", {}).get("source")
            or (pd.get("paper") or {}).get("source")
            or {}
        )
        assert src.get("name") == "本机 PDF" and pd.get("paper")

        m1_meta = {
            "title": "模拟手工条目甲",
            "authors": ["赵强"],
            "year": 2024,
            "kind": "期刊文章",
            "notes": "待附原文笔记",
        }
        m1 = cat(c, "save", {"metadata": m1_meta, "folders": [fid]}).json()
        assert (
            cat(
                c,
                "save",
                {
                    "item_id": m1["item_id"],
                    "revision": m1["revision"],
                    "metadata": m1_meta,
                    "folders": [fid],
                    "attachment": paper_id,
                },
            ).status_code
            == 200
        )
        pd2 = cat(c, "detail", {"item_id": paper_id}).json()
        assert pd2["metadata"]["notes"] == "待附原文笔记" and fid in ids_of(
            pd2["folders"], "folder_id"
        )

        m2_meta = {
            "title": "模拟手工条目乙",
            "authors": ["周宁"],
            "year": 2024,
            "kind": "期刊文章",
            "notes": "冲突后保留乙",
        }
        m2 = cat(c, "save", {"metadata": m2_meta, "folders": []}).json()
        assert (
            cat(
                c,
                "save",
                {
                    "item_id": m2["item_id"],
                    "revision": m2["revision"],
                    "metadata": m2_meta,
                    "folders": [],
                    "attachment": paper_id,
                },
            ).status_code
            == 409
        )
        k_m2, k_p = (
            cat(c, "detail", {"item_id": m2["item_id"]}),
            cat(c, "detail", {"item_id": paper_id}),
        )
        assert k_m2.status_code == 200 and k_m2.json()["metadata"]["notes"] == "冲突后保留乙"
        assert k_p.status_code == 200 and k_p.json()["metadata"]["notes"] == "待附原文笔记"

        for act, body in (("index", {}), ("folder", {"name": "越权"})):
            assert (
                400
                <= cat(c, act, body, headers={"Authorization": "Bearer fake-token"}).status_code
                < 500
            )

    with client(db, headers={}) as c_no:
        for act, body in (("index", {}), ("folder", {"name": "无源"})):
            assert 400 <= cat(c_no, act, body).status_code < 500
