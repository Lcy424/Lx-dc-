"""Case-sensitive unit grammar shared by inline readings and explicit table headers."""

import re
from unicodedata import category

_SPACE = r"[^\S\r\n]"
_MICRO = r"[μµu]"
_PER_LITRE = rf"(?:{_SPACE}*/{_SPACE}*m?L|(?:{_SPACE}+|[·⋅])m?L(?:[−-]1|⁻¹))"
# Keep the spelling in the evidence. A prefix alone cannot distinguish mM from mm.
UNITS = {
    "temperature": ("温度", rf"[°∘◦º˚]{_SPACE}*C|℃|K"),
    "time": ("时间", rf"{_MICRO}s|ns|ms|min|s|h|小时|分钟|秒"),
    "concentration": (
        "浓度",
        rf"(?:{_MICRO}|[mnp])?M|(?:{_MICRO}|[mn])?(?:mol|g){_PER_LITRE}",
    ),
    "length": ("长度", rf"nm|{_MICRO}m|mm|cm|m|Å|Å|A˚"),
    "mass": ("质量", rf"{_MICRO}g|ng|mg|kg|g"),
    "volume": ("体积", rf"{_MICRO}L|mL|L"),
    "voltage": ("电压", "mV|V"),
    "current": ("电流", rf"{_MICRO}A|mA|(?<!\d)A(?![˚°̊])"),
    "resistance": ("电阻", "[kM]?[ΩΩ]"),
    "illuminance": ("照度", "lx"),
    "pressure": ("压强或模量", "[kMG]?Pa"),
    "frequency": ("频率", "[kMG]?Hz"),
    "power": ("功率", "mW|W"),
    "energy": ("能量", "eV"),
    "percentage": ("百分比", "%|％"),
}
UNIT = re.compile("|".join(f"(?P<{key}>{pattern})" for key, (_, pattern) in UNITS.items()))

_SIGN = r"[+−-]?"
_DECIMAL = r"(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
_EXP = rf"(?:[eE]{_SIGN}\d+|{_SPACE}*[×·]{_SPACE}*10(?:\^?{_SIGN}\d+|[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))?"
_NUMBER = _DECIMAL + _EXP
_RANGE = rf"(?:{_SPACE}*(?:[-−–—~～至到±]|to){_SPACE}*{_SIGN}{_NUMBER})?"
VALUE = re.compile(r"[+−±-]?" + _NUMBER + _RANGE)


def is_currency(unit: str) -> bool:
    return len(unit) == 1 and category(unit) == "Sc"


def value_key(value: str) -> str:
    """Group minus glyph variants without rounding or changing any source quote."""
    return value.replace("−", "-")


# Do not shorten unsupported compound units (e.g. mA/cm², m s⁻¹) to a simple one.
UNIT_END = (
    r"(?![a-zA-Z0-9μµΩΩ²³⁰¹⁴-⁹⁻⁺^]|[−–-]\d)"
    rf"(?!{_SPACE}*[/·⋅]|{_SPACE}+[a-zA-Zμµ]{{1,4}}(?:[−–-]\d|⁻))"
)
MEASUREMENT = re.compile(
    rf"(?<![a-zA-Z0-9_.+−±-])(?<!\d,)(?P<number>{VALUE.pattern})"
    rf"{_SPACE}*(?:{UNIT.pattern}){UNIT_END}"
)
