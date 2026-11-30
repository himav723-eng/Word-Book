"""Dictionary API client with timeout handling and an offline cache fallback."""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from config import API_TIMEOUT_SECONDS, API_URL, CACHE_PATH
from core.models import STATUS_FOUND, STATUS_NOT_FOUND, LookupRecord, now_iso

STATUS_UNAVAILABLE = "unavailable"   # network down and word not cached


class ApiUnavailable(Exception):
    """Network problem, timeout, or unusable API response."""


@dataclass
class LookupResult:
    word: str
    status: str                      # found | not_found | unavailable
    source: str = ""                 # api | cache
    phonetic: str = ""
    meanings: list = field(default_factory=list)   # [{part_of_speech, definition, example, synonyms}]
    message: str = ""

    def to_record(self, category: str = "general") -> LookupRecord:
        first = self.meanings[0] if self.meanings else {}
        synonyms: list = []
        for m in self.meanings:
            for s in m.get("synonyms", []):
                if s not in synonyms:
                    synonyms.append(s)
        return LookupRecord(
            word=self.word,
            category=category,
            status=self.status,
            part_of_speech=first.get("part_of_speech", ""),
            definition=first.get("definition", ""),
            example=first.get("example", ""),
            phonetic=self.phonetic,
            synonyms=synonyms[:8],
            source=self.source,
            looked_up_at=now_iso(),
        )


# --------------------------------------------------------------------------- API
def parse_api_payload(payload) -> tuple:
    """Convert dictionaryapi.dev JSON into (phonetic, meanings)."""
    if not isinstance(payload, list) or not payload:
        raise ApiUnavailable("Unexpected response format")
    phonetic = ""
    meanings = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        phonetic = phonetic or entry.get("phonetic") or next(
            (p.get("text", "") for p in entry.get("phonetics", []) if p.get("text")), "")
        for m in entry.get("meanings", []):
            pos = m.get("partOfSpeech", "")
            entry_syn = list(m.get("synonyms", []))
            for d in m.get("definitions", [])[:2]:
                meanings.append({
                    "part_of_speech": pos,
                    "definition": d.get("definition", ""),
                    "example": d.get("example", ""),
                    "synonyms": list(dict.fromkeys(list(d.get("synonyms", [])) + entry_syn))[:6],
                })
    meanings = [m for m in meanings if m["definition"]]
    if not meanings:
        raise ApiUnavailable("Response contained no definitions")
    return phonetic, meanings


def fetch_api(word: str, timeout: float = API_TIMEOUT_SECONDS):
    """Returns (phonetic, meanings), or None when the API says the word doesn't exist."""
    url = API_URL.format(word=urllib.parse.quote(word))
    req = urllib.request.Request(url, headers={"User-Agent": "dictionary-lookup-tool/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise ApiUnavailable(f"API returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
        raise ApiUnavailable(f"network problem: {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ApiUnavailable("API returned unreadable data") from exc
    return parse_api_payload(payload)


# ------------------------------------------------------------------------- cache
def load_cache(path=CACHE_PATH) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}


def save_cache(cache: dict, path=CACHE_PATH) -> None:
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # cache is best-effort


# ------------------------------------------------------------------------ lookup
def lookup_word(word: str, offline: bool = False, cache_path=CACHE_PATH,
                fetcher=fetch_api) -> LookupResult:
    """Look a word up online, falling back to the local cache when the network fails."""
    reason = "Offline mode is on."
    if not offline:
        try:
            fetched = fetcher(word)
        except ApiUnavailable as exc:
            reason = f"Couldn't reach the dictionary service ({exc})."
        else:
            if fetched is None:
                return LookupResult(word, STATUS_NOT_FOUND, "api",
                                    message="The dictionary has no entry for this word.")
            phonetic, meanings = fetched
            cache = load_cache(cache_path)
            cache[word] = {"phonetic": phonetic, "meanings": meanings}
            save_cache(cache, cache_path)
            return LookupResult(word, STATUS_FOUND, "api", phonetic, meanings)

    cached = load_cache(cache_path).get(word)
    if cached and cached.get("meanings"):
        return LookupResult(word, STATUS_FOUND, "cache", cached.get("phonetic", ""),
                            cached["meanings"], message=f"{reason} Showing the saved copy.")
    return LookupResult(word, STATUS_UNAVAILABLE, "",
                        message=f"{reason} \"{word}\" isn't in the offline cache.")
