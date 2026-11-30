"""Generate data/mock_cache.json, sample_lookups.json/.csv, lookups.json and sample_import.csv."""
import csv
import json
import random
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import CACHE_PATH, DATA_DIR, RECORDS_PATH, SAMPLE_PATH  # noqa: E402
from core.export import records_to_csv  # noqa: E402
from core.models import LookupRecord  # noqa: E402
from core.storage import save_records  # noqa: E402

# word: (part of speech, definition, example, synonyms)
WORDS = {
    "serendipity": ("noun", "The occurrence of happy discoveries by chance.", "Finding the old bookshop was pure serendipity.", ["luck", "fortune", "chance"]),
    "ephemeral": ("adjective", "Lasting for a very short time.", "Fashions are ephemeral.", ["fleeting", "transient", "brief"]),
    "ubiquitous": ("adjective", "Present or found everywhere.", "Smartphones are now ubiquitous.", ["omnipresent", "universal"]),
    "eloquent": ("adjective", "Fluent and persuasive in speech or writing.", "She gave an eloquent speech.", ["articulate", "expressive"]),
    "resilient": ("adjective", "Able to recover quickly from difficulty.", "Children are often remarkably resilient.", ["tough", "adaptable"]),
    "pragmatic": ("adjective", "Dealing with things sensibly and realistically.", "We took a pragmatic approach to the budget.", ["practical", "realistic"]),
    "ambiguous": ("adjective", "Open to more than one interpretation.", "The ending of the film is ambiguous.", ["unclear", "vague"]),
    "benevolent": ("adjective", "Well meaning and kindly.", "A benevolent donor funded the library.", ["kind", "charitable"]),
    "candid": ("adjective", "Truthful and straightforward.", "He gave a candid account of the failure.", ["frank", "honest"]),
    "diligent": ("adjective", "Showing care and effort in one's work.", "A diligent student reviews notes daily.", ["hardworking", "careful"]),
    "enigma": ("noun", "A person or thing that is mysterious or hard to understand.", "The artist remains an enigma.", ["mystery", "puzzle"]),
    "frugal": ("adjective", "Careful about spending money or using resources.", "They lived a frugal life.", ["thrifty", "economical"]),
    "gregarious": ("adjective", "Fond of company; sociable.", "He is a gregarious host.", ["sociable", "outgoing"]),
    "hypothesis": ("noun", "A proposed explanation made as a starting point for investigation.", "The experiment tests our hypothesis.", ["theory", "premise"]),
    "intuition": ("noun", "The ability to understand something instinctively, without conscious reasoning.", "Her intuition told her something was wrong.", ["instinct", "hunch"]),
    "juxtapose": ("verb", "To place close together for contrasting effect.", "The exhibit juxtaposes old and new photographs.", ["contrast", "compare"]),
    "kinetic": ("adjective", "Relating to or resulting from motion.", "A moving ball has kinetic energy.", ["moving", "dynamic"]),
    "lucid": ("adjective", "Expressed clearly; easy to understand.", "She wrote a lucid explanation.", ["clear", "coherent"]),
    "meticulous": ("adjective", "Showing great attention to detail.", "He kept meticulous records.", ["precise", "thorough"]),
    "nostalgia": ("noun", "A sentimental longing for the past.", "The song filled him with nostalgia.", ["yearning", "reminiscence"]),
    "oblivious": ("adjective", "Not aware of or concerned about what is happening around one.", "She was oblivious to the noise.", ["unaware", "unmindful"]),
    "paradox": ("noun", "A statement that seems self-contradictory but may be true.", "It is a paradox that less can be more.", ["contradiction", "anomaly"]),
    "quintessential": ("adjective", "Representing the most perfect example of a quality.", "He is the quintessential gentleman.", ["typical", "classic"]),
    "rhetoric": ("noun", "The art of effective or persuasive speaking or writing.", "The debate was full of empty rhetoric.", ["oratory", "eloquence"]),
    "scrutinize": ("verb", "To examine closely and critically.", "Auditors scrutinize every invoice.", ["inspect", "examine"]),
    "tenacious": ("adjective", "Holding firmly to a purpose; persistent.", "A tenacious reporter chased the story.", ["persistent", "determined"]),
    "unanimous": ("adjective", "Fully in agreement.", "The vote was unanimous.", ["united", "agreed"]),
    "vivid": ("adjective", "Producing strong, clear images in the mind.", "She gave a vivid description of the storm.", ["striking", "graphic"]),
    "whimsical": ("adjective", "Playfully quaint or fanciful.", "The garden had a whimsical design.", ["playful", "quirky"]),
    "zealous": ("adjective", "Having great energy or enthusiasm for a cause.", "A zealous volunteer organised the drive.", ["fervent", "passionate"]),
    "algorithm": ("noun", "A set of rules or steps for solving a problem or doing a calculation.", "The search algorithm ranks pages.", ["procedure", "method"]),
    "entropy": ("noun", "A measure of disorder or randomness in a system.", "Entropy tends to increase over time.", ["disorder", "chaos"]),
    "catalyst": ("noun", "Something that causes or speeds up change.", "The report was a catalyst for reform.", ["trigger", "spur"]),
    "metaphor": ("noun", "A figure of speech that describes something as if it were something else.", "'Time is a river' is a metaphor.", ["figure of speech", "symbol"]),
    "paradigm": ("noun", "A typical model or pattern of something.", "The discovery shifted the scientific paradigm.", ["model", "framework"]),
    "sustainable": ("adjective", "Able to be maintained without depleting resources.", "The farm uses sustainable methods.", ["viable", "renewable"]),
    "inference": ("noun", "A conclusion reached on the basis of evidence and reasoning.", "That inference follows from the data.", ["deduction", "conclusion"]),
    "nuance": ("noun", "A subtle difference in meaning, tone or expression.", "She noticed every nuance in his voice.", ["subtlety", "shade"]),
    "bias": ("noun", "Inclination or prejudice for or against something.", "The study accounted for researcher bias.", ["prejudice", "leaning"]),
    "curiosity": ("noun", "A strong desire to know or learn something.", "Curiosity drives good science.", ["interest", "inquisitiveness"]),
}
NOT_FOUND = ["asdfgh", "qwertyuiop", "zzxyq", "o'clock", "supercalifragilisticexpialidocious", "well-being"]
CATEGORIES = {"academic": 0.30, "work": 0.20, "science": 0.18, "literature": 0.17, "daily life": 0.10, "general": 0.05}


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cache = {w: {"phonetic": "", "meanings": [{"part_of_speech": p, "definition": d, "example": e, "synonyms": s}]}
             for w, (p, d, e, s) in WORDS.items()}
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")

    rng = random.Random(114)
    end = datetime(2026, 11, 22, 18, 0)
    plan = [(w, True) for w in WORDS] + [("ephemeral", True)] * 3 + [(w, False) for w in NOT_FOUND]
    rng.shuffle(plan)
    stamps = sorted(end - timedelta(days=rng.random() * 30, minutes=rng.randint(0, 600)) for _ in plan)
    cats, weights = list(CATEGORIES), list(CATEGORIES.values())
    records = []
    for (word, found), when in zip(plan, stamps):
        source = rng.choices(["api", "cache"], weights=[0.7, 0.3])[0]
        if found:
            p, d, e, s = WORDS[word]
            if word == "bias":
                e = ""                      # edge case: found entry without an example
            records.append(LookupRecord(word, rng.choices(cats, weights)[0], "found", p, d, e, "", s,
                                        source, when.isoformat(timespec="seconds")))
        else:
            records.append(LookupRecord(word, rng.choices(cats, weights)[0], "not_found", source=source,
                                        looked_up_at=when.isoformat(timespec="seconds")))
    save_records(records, SAMPLE_PATH)
    shutil.copyfile(SAMPLE_PATH, RECORDS_PATH)
    (DATA_DIR / "sample_lookups.csv").write_text(records_to_csv(records), encoding="utf-8")

    rows = [
        ["word", "category", "part_of_speech", "definition", "example", "synonyms", "looked_up_at"],
        ["gossamer", "literature", "noun", "A fine, filmy substance; something light and insubstantial.", "A gossamer veil.", "delicate; sheer", "2026-11-20T09:15:00"],
        ["laconic", "literature", "adjective", "Using very few words.", "His laconic reply ended the talk.", "terse; concise", "2026-11-20T10:02:00"],
        ["quorum", "work", "noun", "The minimum number of members needed to hold a meeting.", "We lack a quorum.", "", "2026-11-21"],
        ["mitigate", "work", "verb", "To make less severe or serious.", "Sandbags mitigate flood damage.", "alleviate; reduce", "2026-11-21T14:30:00"],
        ["", "work", "noun", "Blank word - should be rejected.", "", "", "2026-11-21T15:00:00"],
        ["abc123", "general", "noun", "Contains digits - should be rejected.", "", "", "2026-11-21T15:05:00"],
        ["two words", "general", "noun", "Has a space - should be rejected.", "", "", "2026-11-21T15:10:00"],
        ["verbose", "academic", "adjective", "Using more words than needed.", "A verbose essay.", "wordy", "yesterday"],
        ["tangible", "science", "adjective", "", "", "", "2026-11-22T08:00:00"],
        ["laconic", "literature", "adjective", "Using very few words.", "Duplicate of an earlier row.", "terse", "2026-11-20T10:02:00"],
        ["osmosis", "science", "noun", "Gradual absorption of ideas or the movement of solvent through a membrane.", "Learned by osmosis.", "absorption", "2026-11-22T11:45:00"],
        ["a" * 50, "general", "noun", "Far too long - should be rejected.", "", "", "2026-11-22T12:00:00"],
    ]
    with open(DATA_DIR / "sample_import.csv", "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    print(f"{len(records)} sample records, {len(cache)} cached words written to {DATA_DIR}")


if __name__ == "__main__":
    main()
