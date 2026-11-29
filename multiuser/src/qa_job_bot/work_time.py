import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ZONES = {
    "us eastern": "America/New_York",
    "eastern time": "America/New_York",
    "et": "America/New_York",
    "est": "UTC-05:00",
    "edt": "UTC-04:00",
    "us pacific": "America/Los_Angeles",
    "pacific time": "America/Los_Angeles",
    "pt": "America/Los_Angeles",
    "pst": "UTC-08:00",
    "pdt": "UTC-07:00",
    "cet": "UTC+01:00",
    "cest": "UTC+02:00",
    "gmt": "UTC",
    "utc": "UTC",
}
ZONE = re.compile(
    r"\b(?:UTC[+-](?:0?\d|1[0-4])(?::[0-5]\d)?|[A-Z][a-z_]+/[A-Z][\w/-]+|"
    + "|".join(ZONES)
    + r")\b",
    re.I,
)
STANDALONE_ZONE = re.compile(
    r"\b(?:CET|CEST|UTC|GMT|EST|EDT|PST|PDT|US Eastern|US Pacific|Eastern Time|Pacific Time)\b"
    r"|[A-Z][a-z_]+/[A-Z][\w/-]+"
)
RANGE = re.compile(
    r"\b(\d{1,2}(?::[0-5]\d)?)(?:\s*(am|pm))?\s*(?:[–—-]|to)\s*"
    r"(\d{1,2}(?::[0-5]\d)?)(?:\s*(am|pm))?\b",
    re.I,
)
CONTEXT = re.compile(
    r"working hours?|work hours?|time zones?|timezone|overlap|core hours|business hours|"
    r"\b(?:work|available)\s+(?:from|between|on|during)\b|\d\s*(?:am|pm)\b|"
    r"рабоч\w* час|часов\w* пояс|пересечен",
    re.I,
)
REQUIRED = re.compile(r"must|required|mandatory|core hours|обязательно|необходимо", re.I)
OPTIONAL = re.compile(r"\b(?:optional\w*|not required|not mandatory|необязательно)\b", re.I)
CONNECTOR = re.compile(r"(?:[,;]\s*)?\b(and|or|или|и)\b|[,;]", re.I)
LOCAL_TIME = re.compile(r"\b(?:local time|местно\w* времен\w*)\b", re.I)
OVERLAP = re.compile(r"(?:at least|minimum(?: of)?|не менее)\s+(\d{1,2})\s*(?:hours?|час)", re.I)


@dataclass(frozen=True)
class WorkTime:
    evidence: str
    zone: str | None
    start: str | None
    end: str | None
    mandatory: bool
    minimum_overlap: int | None = None


def timezone_for(name):
    if name.startswith(("UTC+", "UTC-")):
        hours, _, minutes = name[4:].partition(":")
        offset = timedelta(hours=int(hours), minutes=int(minutes or 0))
        return timezone(offset if name[3] == "+" else -offset)
    return ZoneInfo(name)


def iso_clock(value, suffix):
    hour, _, minute = value.partition(":")
    number = int(hour)
    if suffix:
        if not 1 <= number <= 12:
            return None
        number = number % 12 + (12 if suffix.casefold() == "pm" else 0)
    return f"{number:02d}:{minute or '00'}" if number < 24 else None


def parsed_zone(match):
    if not match:
        return None
    value = match.group()
    zone = ZONES.get(
        value.casefold(), value.upper() if value.casefold().startswith("utc") else value
    )
    try:
        timezone_for(zone)
    except (ValueError, ZoneInfoNotFoundError):
        return None
    return zone


def parsed_window(window):
    if window is None:
        return None, None
    left, ampm, right, end_ampm = window.groups()
    start, end = iso_clock(left, ampm or end_ampm), iso_clock(right, end_ampm)
    if start and end and start > end and not ampm and end_ampm:
        start = iso_clock(left, "am" if end_ampm.casefold() == "pm" else "pm")
    return start, end


def line_windows(line, windows, shared_zone):
    prefix = line[: windows[0].start()]
    inherited_overlap = OVERLAP.search(prefix) if not OPTIONAL.search(prefix) else None
    inherited_required = not OPTIONAL.search(prefix) and bool(
        REQUIRED.search(prefix) or inherited_overlap
    )
    groups = []
    joins_previous = False
    for index, window in enumerate(windows):
        next_start = windows[index + 1].start() if index + 1 < len(windows) else len(line)
        between = line[window.end() : next_start]
        joint = CONNECTOR.search(between) if index + 1 < len(windows) else None
        suffix = between[: joint.start()] if joint else between
        clause = f"{prefix} {suffix}"
        explicit_zone = ZONE.search(suffix) or ZONE.search(prefix)
        zone = parsed_zone(explicit_zone) if explicit_zone else shared_zone
        if not explicit_zone and LOCAL_TIME.search(clause):
            zone = None
        overlap = OVERLAP.search(clause) or inherited_overlap
        required = not OPTIONAL.search(clause) and bool(
            inherited_required or REQUIRED.search(clause) or overlap
        )
        start, end = parsed_window(window)
        parsed = WorkTime(
            line.strip()[:500], zone, start, end, required, int(overlap[1]) if overlap else None
        )
        if joins_previous:
            groups[-1].append(parsed)
        else:
            groups.append([parsed])
        joins_previous = bool(joint and joint[1] and joint[1].casefold() in {"or", "или"})
        prefix = between[joint.end() :] if joint else ""
    return groups


def work_time_groups(description):
    for line in re.split(r"\n|(?<=[.!?])\s+", description):
        windows = list(RANGE.finditer(line))
        zones = list(ZONE.finditer(line))
        if not (CONTEXT.search(line) or STANDALONE_ZONE.search(line) or windows and zones):
            continue
        if windows:
            shared_zone = (
                parsed_zone(zones[0]) if len({z.group().casefold() for z in zones}) == 1 else None
            )
            yield from line_windows(line, windows, shared_zone)
        elif zones or re.search(r"\d\s*(?:am|pm)\b|working hours?|core hours", line, re.I):
            overlap = OVERLAP.search(line)
            yield [
                WorkTime(
                    line.strip()[:500],
                    parsed_zone(zones[0] if zones else None),
                    None,
                    None,
                    not OPTIONAL.search(line) and bool(REQUIRED.search(line) or overlap),
                    int(overlap[1]) if overlap else None,
                )
            ]


def work_time(description):
    return max(
        (window for group in work_time_groups(description) for window in group),
        key=lambda item: (
            item.mandatory,
            bool(item.zone and item.start and item.end),
            bool(item.zone),
        ),
        default=None,
    )


def local_window(day, start, end, zone):
    begins = datetime.combine(day, time.fromisoformat(start), timezone_for(zone))
    ends = datetime.combine(day, time.fromisoformat(end), timezone_for(zone))
    if ends <= begins:
        ends += timedelta(days=1)
    return begins.astimezone(UTC), ends.astimezone(UTC)


def time_conflicts(requirement, availability, day):
    if not (
        requirement
        and availability
        and requirement.mandatory
        and requirement.zone
        and requirement.start
        and requirement.end
    ):
        return False
    job_start, job_end = local_window(day, requirement.start, requirement.end, requirement.zone)
    expected = (
        timedelta(hours=requirement.minimum_overlap)
        if requirement.minimum_overlap
        else job_end - job_start
    )
    for shift in (-1, 0, 1):
        available_start, available_end = local_window(
            day + timedelta(days=shift),
            availability["start"],
            availability["end"],
            availability["zone"],
        )
        if min(job_end, available_end) - max(job_start, available_start) >= expected:
            return False
    return True


def display_work_time(description, availability, day: date):
    requirement = work_time(description)
    if requirement is None:
        return None
    result = {
        **asdict(requirement),
        "needs_review": not (requirement.zone and requirement.start and requirement.end),
    }
    if availability and not result["needs_review"]:
        start, end = local_window(day, requirement.start, requirement.end, requirement.zone)
        zone = timezone_for(availability["zone"])
        result.update(
            local_start=start.astimezone(zone).isoformat(),
            local_end=end.astimezone(zone).isoformat(),
        )
    return result
