import re

from langdetect import DetectorFactory, LangDetectException, detect_langs

from qa_job_bot.company_origin import is_russian_company

DetectorFactory.seed = 0

ENGLISH = r"english|английск\w*"
RUSSIAN = r"russian|русск\w*"
UKRAINIAN = r"ukrainian|украинск\w*|українськ\w*"
OTHER_LANGUAGES = (
    r"arabic|chinese|czech|dutch|french|german|hindi|italian|japanese|korean|"
    r"polish|portuguese|serbian|spanish|turkish|"
    r"арабск\w*|голландск\w*|испанск\w*|итальянск\w*|китайск\w*|корейск\w*|"
    r"немецк\w*|нидерландск\w*|польск\w*|португальск\w*|сербск\w*|турецк\w*|"
    r"французск\w*|хинди|чешск\w*|японск\w*"
)
LANGUAGE = rf"\b(?:{ENGLISH}|{RUSSIAN}|{UKRAINIAN}|{OTHER_LANGUAGES})\b"
LANGUAGE_NAME = re.compile(LANGUAGE)
SEPARATOR = r"(?:\s*(?:,\s*(?:(?:and|or|и|или)\s+)?|[/&+])\s*|\s+(?:and|or|и|или)\s+)"
LANGUAGE_LIST = rf"{LANGUAGE}(?:{SEPARATOR}{LANGUAGE})*"
LANGUAGE_NAMES = {
    "en": rf"\b(?:{ENGLISH}|англоязычн\w*)\b",
    "ru": rf"\b(?:{RUSSIAN}|русскоязычн\w*)\b",
    "uk": rf"\b(?:{UKRAINIAN}|украиноязычн\w*|україномовн\w*)\b",
}
WORK_LANGUAGE = re.compile(
    r"\b(?:(?:working|work|company|team|internal|communication) languages?"
    r"(?: (?:of|in) (?:the |our )?(?:company|team|workplace))?(?: (?:is|are))?|"
    r"(?:(?:the|our) (?:team|company)|we) (?:speaks?|communicates? in|works? in)|"
    r"(?:team|internal) communication (?:is|takes place) in|"
    r"рабоч(?:ий|ие) язык(?:и)?(?: (?:в |у )?(?:команд[еы]|компани[ии]))?|"
    r"язык(?:и)? (?:(?:работы|общения|коммуникации) )?(?:в |внутри )?(?:команд[еы]|компани[ии])|"
    r"язык(?:и)? (?:работы|общения|коммуникации)|"
    r"(?:(?:команда|компания|мы) (?:говор\w*|обща\w*|работа\w*)|"
    r"(?:в команде |в компании )?(?:говорим|общаемся|работаем)) на|"
    r"робоча мова|мова (?:команди|спілкування)|(?:ми |у команді )?спілкуємося)"
    rf"[ \t]*(?:[:—–-][ \t]*)?({LANGUAGE_LIST})"
    rf"|({LANGUAGE_LIST})\s+(?:is|are) (?:our|the) (?:primary )?"
    r"(?:working|work|company|team) languages?\b"
)
SPEAKING_TEAM = re.compile(
    r"(?<!\bnot a )(?<!\bnot an )(?<!\bnot )(?<!\bне )(?<!\bnon-)"
    rf"\b(?:({LANGUAGE})[- ]speaking (?:team|company)\b|"
    r"((?:русскоязычн|англоязычн|украиноязычн|україномовн)\w*) (?:команд|компан)\w*)"
)


def language_codes(text):
    return [code for code, pattern in LANGUAGE_NAMES.items() if re.search(pattern, text)]


def team_language_declarations(normalized):
    return WORK_LANGUAGE.findall(normalized) or SPEAKING_TEAM.findall(normalized)


def working_languages(description: str, company: str = "") -> set[str]:
    text = description[:20000].strip()
    normalized = text.casefold()
    declarations = team_language_declarations(normalized)
    if declarations:
        evidence = "\n".join(first or second for first, second in declarations)
        return set(language_codes(evidence))
    if is_russian_company(text, company):
        return {"ru"}
    if len(text) < 40:
        return set()
    try:
        guess = detect_langs(text)[0]
    except LangDetectException:
        return set()
    return {guess.lang} if guess.lang in LANGUAGE_NAMES and guess.prob >= 0.75 else set()


REQUIRED_HEADING = re.compile(
    r"^(?:requirements?|qualifications?|languages? required|требования|обязательные языки|"
    r"вимоги|обов'язкові мови)"
    r"\s*(?::\s*(.*))?$",
    re.I,
)
REQUIRED_WORDS = re.compile(
    r"\brequir\w*\b|\bmust\b|\bfluency\b|\bfluent\b|\bproficiency\b|"
    r"обязател\w*|требу|владение|володіння|обов[’']язков\w*",
    re.I,
)
OPTIONAL_WORDS = re.compile(
    r"nice.to.have|\bpreferred\b|\boptional\b|\bplus\b|плюсом|желательно|бажано",
    re.I,
)
LANGUAGE_ALTERNATIVE = re.compile(r"\s+(?:or|или|або)\s+|\s*/\s*", re.I)
LANGUAGE_CLAUSE = re.compile(r"[;•]+|(?<=[.!?])\s+")
NON_LANGUAGE_CONTEXT = re.compile(
    rf"{LANGUAGE}(?:[- ](?:speaking|language))?\s+"
    r"(?:markets?|customers?|clients?|content|citizens?|locali[sz]ation|команд\w*|"
    r"рын\w*|клиент\w*|контент\w*|граждан\w*)\b"
)
NOT_REQUIRED = re.compile(
    rf"{LANGUAGE}(?:\s+[abc][12])?(?:\s+(?:is|are))?"
    r"\s+(?:not (?:required|needed)|не (?:требу\w*|обязател\w*)|не обов[’']язков\w*)"
)
LEVEL = re.compile(r"\b[ABC][12]\b", re.I)


def requirement_clauses(line):
    for sentence in LANGUAGE_CLAUSE.split(line):
        clause = ""
        for part in sentence.split(","):
            if (
                LANGUAGE_NAME.search(clause)
                and (REQUIRED_WORDS.search(clause) or OPTIONAL_WORDS.search(clause))
                and LANGUAGE_NAME.search(part)
                and (REQUIRED_WORDS.search(part) or OPTIONAL_WORDS.search(part))
            ):
                yield clause
                clause = part
            else:
                clause = f"{clause}, {part}" if clause else part
        yield clause


def language_evidence(description):
    lines = description[:20000].splitlines()
    evidence = []
    in_requirements = False
    in_preferences = False
    for original in lines:
        line = original.strip(" \t•*-#")
        if not line:
            in_requirements = False
            in_preferences = False
            continue
        heading = REQUIRED_HEADING.match(line)
        if heading:
            in_requirements = True
            in_preferences = False
            line = heading[1] or ""
        elif line.endswith(":") or re.fullmatch(
            r"nice.to.have|preferred qualifications|будет плюсом", line, re.I
        ):
            in_requirements = False
            in_preferences = bool(OPTIONAL_WORDS.search(line))
        normalized = line.casefold()
        declarations = team_language_declarations(normalized)
        if declarations:
            value = " ".join(first or second for first, second in declarations)
            languages = language_codes(value)
            if languages:
                evidence.append(
                    {"kind": "team", "languages": languages, "evidence": original[:350]}
                )
        remaining = WORK_LANGUAGE.sub("", SPEAKING_TEAM.sub("", normalized))
        for clause in requirement_clauses(remaining):
            clause = NOT_REQUIRED.sub("", NON_LANGUAGE_CONTEXT.sub("", clause))
            preferred = in_preferences or bool(OPTIONAL_WORDS.search(clause))
            required = in_requirements or bool(
                REQUIRED_WORDS.search(clause) or LEVEL.search(clause)
            )
            if not (preferred or required):
                continue
            alternatives = [language_codes(part) for part in LANGUAGE_ALTERNATIVE.split(clause)]
            alternatives = [item for item in alternatives if item]
            if alternatives:
                codes = sorted(set().union(*map(set, alternatives)))
                item = {
                    "kind": "preferred" if preferred else "required",
                    "languages": codes,
                    "alternatives": alternatives,
                    "evidence": original[:350],
                }
                levels = LEVEL.findall(clause)
                if len(codes) == len(levels) == 1:
                    item["level"] = levels[0].upper()
                evidence.append(item)
    return evidence


def matches_working_languages(description, company, selected):
    explicit = [item for item in language_evidence(description) if item["kind"] == "required"]
    if explicit:
        return all(
            any(set(alternative) <= set(selected) for alternative in item["alternatives"])
            for item in explicit
        )
    return not working_languages(description, company).isdisjoint(selected)


def working_language_status(description, company, selected):
    selected = set(selected)
    evidence = language_evidence(description)
    required = [item for item in evidence if item["kind"] == "required"]
    if required:
        return (
            "allowed"
            if all(
                any(set(option) <= selected for option in item["alternatives"]) for item in required
            )
            else "blocked"
        )
    inferred = working_languages(description, company)
    if team_language_declarations(description[:20000].casefold()):
        return "blocked" if inferred.isdisjoint(selected) else "allowed"
    return "unknown" if inferred.isdisjoint(selected) else "allowed"


def language_display(description, company):
    evidence = language_evidence(description)
    if any(item["kind"] in {"team", "required"} for item in evidence):
        return evidence
    if is_russian_company(description, company):
        return [*evidence, {"kind": "company_inferred", "languages": ["ru"], "evidence": ""}]
    inferred = sorted(working_languages(description, ""))
    if inferred:
        evidence.append({"kind": "inferred", "languages": inferred, "evidence": ""})
    return evidence
