import re

HYBRID = re.compile(
    r"^\s*(?:(?:format|workplace|формат)\s*[:–—-]\s*)?(?:hybrid(?!\s+cloud)|гибрид)\b"
    r"|\bhybrid\s+(?:role|position|work(?:ing)?|schedule|setup|model|format)\b"
    r"|\b(?:work|working)\s+hybrid\b|гибридн\w*\s+(?:работ\w*|формат\w*|график\w*|режим\w*)",
    re.I | re.M,
)
HYBRID_NEGATED = re.compile(r"\b(?:no|not(?: an?)?)\s*$|\bне\s*$", re.I)
REMOTE = re.compile(
    r"\b(?:fully remote|remote role|remote position|remote-first|100% remote|work remotely)\b"
    r"|удал[её]н\w*|дистанционн\w*",
    re.I,
)
ON_SITE = re.compile(
    r"\bon[ -]?site\b|from our .*office|office work|офисн\w*\s+(?:работ\w*|формат\w*)", re.I
)


def infer_workplace(location, description):
    if re.search(r"\bhybrid\b|гибрид", location, re.I):
        return "hybrid"
    if any(
        not HYBRID_NEGATED.search(description[max(0, match.start() - 32) : match.start()])
        for match in HYBRID.finditer(description)
    ):
        return "hybrid"
    if re.search(r"\bremote\b|удал[её]н|дистанцион", location, re.I) or REMOTE.search(description):
        return "remote"
    if ON_SITE.search(location) or ON_SITE.search(description):
        return "on-site"
    return ""
