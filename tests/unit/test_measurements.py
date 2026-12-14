import pytest

from backend.demo import DEMO_CSV
from backend.measurements import MAX_ROWS, export_csv, parse_csv


def test_csv_roundtrip_includes_origin():
    table = parse_csv(DEMO_CSV.read_bytes())
    x, y = table.columns[:2]
    assert len(table.preview()["rows"]) == 5
    points = table.points(x, y, "simulated")
    assert points[-1] == (500, 269.6)
    plot = {"plot_config": {"x": x, "y": y}, "data_origin": "simulated", "points": points}
    exported = parse_csv(export_csv(plot))
    assert exported.points(x, y, "simulated") == points
    with pytest.raises(ValueError, match="来源"):
        table.points(x, y, "real")


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"a,b\n",
        b"x,x\n1,2",
        b"x,\n1,2",
        b"x,y\n1",
        b"x,y\n1,2,3",
        b"\xff",
        b'x,y\n"unterminated,2',
        b"=cmd,y\n1,2",
        b"x,y\n" + b"1,2\n" * (MAX_ROWS + 1),
    ],
)
def test_invalid_csv(data):
    with pytest.raises(ValueError):
        parse_csv(data)


@pytest.mark.parametrize("entry", ["", "nan", "inf", "-inf", "12a", "1e309"])
def test_bad_number_reports_row_and_column(entry):
    table = parse_csv(f"x,y\n1,2\n3,{entry}".encode())
    with pytest.raises(ValueError, match="3 行.*y"):
        table.points("x", "y", "public")


def test_bom_quoted_headers_and_newlines():
    table = parse_csv('\ufeff"x, axis",y,notes\r\n-1,3.2e2,"a\nb"\r\n'.encode())
    assert table.points("y", "x, axis", "real") == [(320.0, -1)]
    with pytest.raises(ValueError, match="不同"):
        table.points("y", "y", "public")
