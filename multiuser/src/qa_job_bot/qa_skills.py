import json
import re
import unicodedata
from importlib.resources import files


def normalize_skill(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    normalized = re.sub(r"\.(?![^\W\d_])", " ", normalized)
    return " ".join(re.sub(r"[^\w+#.]+|_", " ", normalized).split())


DATA = files("qa_job_bot")
QA_CATALOG = json.loads(DATA.joinpath("qa_search_skills.json").read_text("utf-8"))
PROFESSION_CATALOG = json.loads(DATA.joinpath("profession_search_skills.json").read_text("utf-8"))
SEARCH_SKILL_GROUPS = tuple(
    tuple(terms)
    for catalog in (QA_CATALOG, PROFESSION_CATALOG)
    for group in catalog["groups"]
    for terms in group["skills"]
)
DISCOVERY_SKILLS = {
    normalize_skill(skill)
    for catalog in (QA_CATALOG, PROFESSION_CATALOG)
    for skill in catalog["discovery"]
}

LIST_SEPARATOR = r"(?:\s*[,/&]\s*(?:(?:and|or|и|или|та|або|й)\s+)?|\s+(?:and|or|и|или|та|або|й)\s+)"
TEST_LISTS = tuple(
    (
        re.compile(
            rf"(?<!\w)((?:{qualifiers})(?:{LIST_SEPARATOR}(?:{qualifiers})){{1,12}})\s+{ending}(?!\w)",
            re.I,
        ),
        suffix,
    )
    for suffix, values in QA_CATALOG["testing_lists"].items()
    for qualifiers in ("|".join(map(re.escape, sorted(values, key=len, reverse=True))),)
    for ending in (r"(?:testing|tests?)" if suffix == "testing" else suffix,)
)
SCOPE_START = re.compile(
    r"^\W*(?:(?:we\s+)?(?:do\s+not|don\s+t|never)\s+(?:use|require|need)|"
    r"no\b(?!\s+code\b)|without\b|без\b|нет\b|не\s+(?:потрібн\w*|требу\w*|використову\w*|использу\w*))",
    re.I,
)
SCOPE_BOUNDARY = re.compile(
    r"\s+(?:but|however|но|однако|але|проте)\s+|"
    r",\s*(?=(?:no|without|без|нет|не\s+(?:потрібн\w*|требу\w*))\b)",
    re.I,
)
LIST_DENIAL = re.compile(
    r"^\s+(?:(?:experience|knowledge|skills?)\s+)?(?:(?:is|are)\s+)?"
    r"(?:not\s+(?:required|used|needed)|не\s+(?:нуж\w*|требу\w*|потрібн\w*))\b",
    re.I,
)


def expand_test_lists(text: str) -> str:
    def expand(match, suffix):
        denial = LIST_DENIAL.match(match.string[match.end() :])
        postfix = denial[0] if denial else ""
        return f"{postfix}, ".join(
            f"{modifier} {suffix}" for modifier in re.split(LIST_SEPARATOR, match[1])
        )

    for pattern, suffix in TEST_LISTS:
        text = pattern.sub(lambda match, suffix=suffix: expand(match, suffix), text)
    return text


def skill_segments(lines):
    return tuple(
        normalize_skill(expand_test_lists(clause))
        for line in lines
        for clause in SCOPE_BOUNDARY.split(unicodedata.normalize("NFKC", line))
    )


def skill_alias_index(groups):
    by_label: dict[str, dict[str, None]] = {}
    for group in groups:
        canonical = normalize_skill(group[0])
        by_label.setdefault(canonical, {}).update(dict.fromkeys(map(normalize_skill, group)))
    aliases: dict[str, list[tuple[str, ...]]] = {}
    for terms in by_label.values():
        group = tuple(terms)
        for term in group:
            aliases.setdefault(term, []).append(group)
    return aliases
