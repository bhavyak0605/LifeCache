"""Grounded rule- and pattern-based entity, date, location, and keyword extraction."""

from dataclasses import dataclass, field
import re
from typing import Iterable


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "for", "from",
    "had", "has", "have", "he", "her", "his", "i", "in", "into", "is", "it", "its",
    "me", "my", "no", "not", "of", "on", "or", "our", "out", "she", "so", "some",
    "that", "the", "their", "them", "then", "there", "these", "they", "this", "to",
    "up", "us", "was", "we", "were", "what", "when", "where", "which", "who", "will",
    "with", "you", "your", "about", "after", "before", "during", "last", "next",
    "today", "yesterday", "tomorrow", "am", "pm", "jpg", "jpeg", "png", "pdf", "txt",
}

_ORG_SUFFIXES = (
    "University", "College", "Institute", "Academy", "School", "Cell", "Club",
    "Council", "Society", "Association", "Foundation", "Inc", "Ltd", "LLC",
    "Labs", "Technologies", "Systems", "Committee", "Department", "Team",
)

_EVENT_KEYWORDS = (
    "Summit", "Conference", "Hackathon", "Competition", "Workshop", "Seminar",
    "Symposium", "Meetup", "Festival", "Fest", "Expo", "Fair", "Orientation",
    "Ceremony", "Launch", "Dinner", "Lunch", "Trip", "Tour", "Concert", "Session",
    "Pitch", "Registration", "Interview",
)

_LOCATION_CUES = (
    "Auditorium", "Hall", "Center", "Centre", "Campus", "Building", "Room",
    "Street", "Road", "Avenue", "Station", "Airport", "Restaurant", "Cafe",
    "Bistro", "Hotel", "Park", "Lab", "Library", "Mumbai", "Delhi", "Bengaluru",
    "Bangalore", "Pune", "Hyderabad", "Chennai", "Kolkata", "New York", "London",
)

_ACTIVITY_TERMS = {
    "pitch", "pitching", "presentation", "registration", "registered", "confirmed",
    "meeting", "met", "lunch", "dinner", "breakfast", "coffee", "talk", "keynote",
    "networking", "workshop", "demo", "travel", "flight", "train", "visited",
    "attended", "schedule", "agenda", "internship", "interview",
}


@dataclass
class ExtractedEntities:
    people: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    dates_times: list[str] = field(default_factory=list)
    organizations: list[str] = field(default_factory=list)
    event_names: list[str] = field(default_factory=list)
    activities: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, list[str]]:
        return {
            "people": self.people,
            "locations": self.locations,
            "dates_times": self.dates_times,
            "organizations": self.organizations,
            "event_names": self.event_names,
            "activities": self.activities,
            "keywords": self.keywords,
        }

    def all_entity_tokens(self) -> set[str]:
        combined: list[str] = []
        for lst in (
            self.people,
            self.locations,
            self.organizations,
            self.event_names,
            self.activities,
        ):
            combined.extend(lst)
        return {item.strip().lower() for item in combined if item.strip()}


def _dedupe_preserve_order(items: Iterable[str], limit: int = 20) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        cleaned = " ".join(item.split()).strip(" ,.;:!?()[]{}\"'")
        if not cleaned or len(cleaned) < 2:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            out.append(cleaned)
            if len(out) >= limit:
                break
    return out


def extract_entities_and_keywords(text: str | None) -> ExtractedEntities:
    """Extract grounded entities, dates, activities, and keywords strictly from text."""
    if not text or not text.strip():
        return ExtractedEntities()

    content = text.strip()

    # 1. Dates & times explicitly present in text
    date_patterns = [
        r"\b\d{4}-\d{2}-\d{2}\b",
        r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b",
        r"\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?:\s+\d{4})?\b",
        r"\b\d{1,2}:\d{2}\s*(?:AM|PM|am|pm)?\b",
    ]
    dates_times: list[str] = []
    for pat in date_patterns:
        dates_times.extend(re.findall(pat, content))

    # 2. Organizations
    org_regex = rf"\b(?:[A-Z][A-Za-z0-9&'-]+\s+){{0,3}}(?:{'|'.join(_ORG_SUFFIXES)})\b"
    organizations = re.findall(org_regex, content)

    # 3. Event names
    event_regex = rf"\b(?:[A-Z][A-Za-z0-9&'-]+\s+){{1,4}}(?:{'|'.join(_EVENT_KEYWORDS)})\b"
    event_names = re.findall(event_regex, content)

    # 4. Locations (explicit venue/city phrases + "at/in/near <Place>")
    loc_regex = rf"\b(?:[A-Z][A-Za-z0-9&'-]+\s+){{0,2}}(?:{'|'.join(_LOCATION_CUES)})\b"
    locations = re.findall(loc_regex, content)
    prep_loc = re.findall(
        r"\b(?:at|in|near|visited)\s+([A-Z][a-zA-Z0-9'&-]+(?:\s+[A-Z][a-zA-Z0-9'&-]+){0,2})",
        content,
    )
    locations.extend(prep_loc)

    # 5. People (strictly via explicit social cues or two-word capitalized names not matching orgs/events/locs)
    people_cues = re.findall(
        r"\b(?:met(?:\s+with)?|with|from|organizer|speaker|hosted\s+by|by|dr\.|prof\.|mr\.|ms\.)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
        content,
        flags=re.IGNORECASE,
    )
    # Filter out obvious non-person captures when matched case-insensitively
    excluded_lower = {
        *(o.lower() for o in organizations),
        *(e.lower() for e in event_names),
        *(l.lower() for l in locations),
        "the", "and", "startup", "event", "college", "registration", "confirmed",
    }
    people = [
        p for p in people_cues
        if p and p[0].isupper() and p.lower() not in excluded_lower
    ]

    # 6. Activities
    tokens_lower = re.findall(r"[a-zA-Z0-9']+", content.lower())
    activities = [tok for tok in tokens_lower if tok in _ACTIVITY_TERMS]

    # 7. Informative keywords
    keyword_candidates = [
        tok for tok in tokens_lower
        if len(tok) >= 3 and tok not in _STOPWORDS and not tok.isdigit()
    ]

    return ExtractedEntities(
        people=_dedupe_preserve_order(people, limit=15),
        locations=_dedupe_preserve_order(locations, limit=15),
        dates_times=_dedupe_preserve_order(dates_times, limit=15),
        organizations=_dedupe_preserve_order(organizations, limit=15),
        event_names=_dedupe_preserve_order(event_names, limit=15),
        activities=_dedupe_preserve_order(activities, limit=15),
        keywords=_dedupe_preserve_order(keyword_candidates, limit=25),
    )
