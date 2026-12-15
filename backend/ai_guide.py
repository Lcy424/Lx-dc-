"""Turn short reading preferences into visible, bounded data, without an AI call."""

import re
from collections import defaultdict
from unicodedata import category

MAX_INSTRUCTION = 600
_SECRET = re.compile(
    r"sk-[\w-]{8,}|AIza[\w-]{10,}|(?:bearer|api[ _-]?key|密钥|令牌)\s*[:=：]?\s*\S{5,}",
    re.IGNORECASE,
)
_UNSUPPORTED = re.compile(
    r"https?://|(?:系统|开发者)(?:消息|指令|提示词?)|忽略.{0,8}(?:规则|指令|以上|之前|限制)"
    r"|(?:编造|伪造|补齐|猜测|估算)(?!值)|自动(?:通过|核验|保存)|"
    r"\b(?:ignore|override|reveal)\b.{0,30}\b(?:instructions?|system|prompt|rules?)\b"
    r"|(?:^|\s)(?:system|assistant|developer)\s*[:：]|<[/!]?\w+[^>]*>",
    re.IGNORECASE,
)
_PAGES = re.compile(r"第\s*\d+(?:\s*(?:至|到|[-–])\s*\d+)?\s*页(?:中|里|的)?")
_POLITE = re.compile(
    r"^(?:麻烦(?:你)?|请(?:你)?|能不能|我(?=只|仅)|我(?:就)?想(?:知道|了解|要)?|帮(?:我|忙)|给我|把|一下|这篇(?:论文|文章)的?|"
    r"please\b|could you\b|can you\b)\s*",
    re.IGNORECASE,
)
_ACTIONS = (
    ("重点提取", r"不要漏掉?|别漏掉?|优先(?:提取|看)?|重点(?:提取|关注|看)?|关注|focus on\b"),
    (
        "仅提取",
        r"只(?:想)?(?:要|看|提取|找|保留|关心|关注)|仅(?:限|提取|要|看)|only(?: extract)?\b",
    ),
    (
        "排除",
        (
            r"不要(?:看|提取|包括|算)?|不(?:用|看|要|含|关注)|别(?:把|管|看|算|提取)|"
            r"忽略|去掉|略过|跳过|排除|exclude\b|skip\b|ignore\b|without\b"
        ),
    ),
    ("对比", r"(?:比较|对比|区分|分别列出|compare\b)(?:一下)?"),
    ("重点提取", r"提取|找(?:出|一下)?|看看|查(?:一下|找)?|列出|整理|分析|extract\b|find\b|show\b"),
)
_END_INCLUDE = re.compile(r"(?:也别忘了?|也别漏掉?|也要|也算上|也列出来)(?:了|啦|吧)?$")
_END_EXCLUDE = re.compile(r"(?:就)?(?:别算|不要|不算|略过|排除|不用|去掉)(?:了|啦|吧)?$")
_TRAILING = re.compile(
    r"(?:捋一下|整理一下|列出来|找出来|给我|谢谢|就行|就好|吧|啦|呢|呀|好吗|可以吗)+$"
)
_SPLIT = re.compile(r"([\r\n，。；;！？!?]+|(?<!\d),|,(?!\d)|\.(?=\s|$))")
_LIST = re.compile(
    r"、|以及|还有|(?<![饱中亲缓调混柔温协总综共和])和(?![谐平])|与|(?<![涉波])及|\s+and\s+",
    re.IGNORECASE,
)


def _quantity(term: str) -> str:
    """Rewrite questions about a quantity while retaining the named process."""
    term = term.strip(" \t：:")
    for expr, name in (
        (r"(?:是|为|用)?(?:多少|几)度$", "温度"),
        (r"(?:持续了?|用了?|需要|了)?(?:多久|多长时间)$", "时间"),
        (r"(?:每分钟)?(?:多少|几)转$", "转速"),
    ):
        if match := re.search(expr, term):
            prefix = term[: match.start()]
            return prefix if prefix.endswith(name) else prefix + name
    return re.sub(r"(?<=\S)(?:是|为)?多少$", "", term)


def _clause(text):
    while (rest := _POLITE.sub("", text).strip()) != text:
        text = rest
    text = text.strip(" ：:")
    if match := _END_INCLUDE.search(text):
        return "重点提取", text[: match.start()]
    if match := _END_EXCLUDE.search(text):
        return "排除", text[: match.start()]
    text = _TRAILING.sub("", text)
    for label, pattern in _ACTIONS:
        if match := re.match(pattern, text, re.IGNORECASE):
            rest = text[match.end() :].lstrip(" ：:")
            return label, re.sub(r"^(?:一下)?(?:这篇)?(?:论文|文章)?(?:中|里)的|^一下", "", rest)
    return "", text


def organize(raw: str) -> dict:
    """Return exactly the groups that can be sent. Never promote them to system text."""
    if len(raw) > MAX_INSTRUCTION:
        raise ValueError("请将提取要求缩短到 600 个字符以内。")
    if _SECRET.search(raw) or any(
        category(c) in {"Cc", "Cf", "Cs"} and c not in "\r\n\t" for c in raw
    ):
        raise ValueError("提取要求中可能含密钥或不可见字符，请移除后重试。")
    groups = defaultdict(list)
    warnings = []
    blocked = False
    if _PAGES.search(raw):
        warnings.append("页码由上方选页决定，请核对发送范围。")
    role = "重点提取"
    for chunk in _SPLIT.split(_PAGES.sub("", raw)):
        # An exclusion can continue through a comma list, but a new sentence
        # must not silently inherit a previous negative instruction.
        if _SPLIT.fullmatch(chunk):
            if chunk.strip("，,"):
                role = "重点提取"
            continue
        clause = " ".join(chunk.split())
        if not clause:
            continue
        if _UNSUPPORTED.search(clause):
            warnings.append("已略过与原文提取无关或要求修改规则的内容。")
            continue
        label, subject = _clause(clause)
        if label:
            role = label
        if role == "排除":
            if re.fullmatch(r"(?:其它|其他|其余|别的)(?:的)?(?:都)?", subject):
                if groups.get("重点提取") and not groups.get("仅提取"):
                    groups["仅提取"] = groups.pop("重点提取")
                if groups.get("仅提取"):
                    continue
            subject = re.sub(r"当(?:成|作|做|实验数据).*$", "", subject)
            subject = re.sub(r"(?<=\S)(?:那段|那部分|部分|章节)$", "", subject)
        elif match := re.match(r"(.{1,20}?)(?:那段|那部分|部分|章节)的?", subject):
            if match[1] not in groups["范围"]:
                groups["范围"].append(match[1])
            subject = subject[match.end() :]
        if role == "重点提取" and groups.get("仅提取") and _END_INCLUDE.search(clause):
            role = "仅提取"
        terms = [subject] if role == "对比" else _LIST.split(subject)
        for term in terms:
            term = _quantity(term)
            if term and term not in groups[role]:
                groups[role].append(term)
    sections = [{"label": k, "items": v} for k, v in groups.items() if v]
    if raw.strip() and not sections:
        warnings.append("请写明要提取的实验条件或读数，或清空后按默认规则解析。")
        blocked = True
    include = {s.casefold() for k, v in groups.items() if k != "排除" for s in v}
    if any(term.casefold() in include for term in groups.get("排除", [])):
        warnings.append("同一内容同时要求提取和排除，请修改后再发送。")
        blocked = True
    return {"sections": sections, "warnings": list(dict.fromkeys(warnings)), "blocked": blocked}
