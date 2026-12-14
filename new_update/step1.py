"""Add sentence pairs from .txt files to the JSON dictionary.

Usage: python step1.py

Cleans the .txt files, adds their pairs to sentence_dict.json, then reports
and deletes duplicate entries and saves the JSON sorted by English sentence.

A duplicate is a repeated English sentence, ignoring case and extra spaces.
Different punctuation makes a different sentence. The spelling starting with
a capital letter is preferred. The newest .txt translation wins.
"""
import json
import glob
import os
import re
import shutil

DEFAULT_INPUT_DIR = "./Need for subtitles"
UNPAIRED_FILENAME = "unpaired.txt"
# Sentences still waiting for Hindi (written by step2.py)
UNTRANSLATED_FILENAME = "untranslated.txt"

# Hardcoded output JSON (replaces the old -o/--output argument)
OUTPUT_JSON = "sentence_dict.json"

# Folder where .bak copies of processed files are stored
BACKUP_DIR = "backup"

# Regex to detect Devanagari (Hindi) characters
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
# Regex to detect Latin letters
LATIN_RE = re.compile(r"[A-Za-z]")


def looks_hindi(s):
    """True if string contains any Devanagari characters."""
    return bool(DEVANAGARI_RE.search(s))


def looks_english(s):
    """True if string has Latin letters and NO Devanagari characters."""
    return bool(LATIN_RE.search(s)) and not looks_hindi(s)


def classify_line(s):
    """Return 'en', 'hi', or 'unknown' based on script content."""
    if looks_english(s):
        return "en"
    if looks_hindi(s):
        return "hi"
    return "unknown"


def normalize(text):
    """Key used to compare English sentences: ignores case and extra spaces."""
    return " ".join(text.split()).casefold()


def starts_capital(text):
    return next((c.isupper() for c in text if c.isalpha()), False)


def atomic_write(path, text):
    """
    Write to a temporary file first, then swap it into place.
    If the script is interrupted, the old file stays complete.
    """
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())  # make sure the data is really on disk
    os.replace(tmp_path, path)


def save_unpaired(lines):
    """Add lines to unpaired.txt, keeping what is already there."""
    old_text = ""
    if os.path.exists(UNPAIRED_FILENAME):
        with open(UNPAIRED_FILENAME, "r", encoding="utf-8") as f:
            old_text = f.read()
    separator = "\n" if old_text else ""
    new_text = "\n\n".join(lines) + "\n"
    atomic_write(UNPAIRED_FILENAME, old_text + separator + new_text)


def load_saved_unpaired():
    """Return the lines already in unpaired.txt, ignoring capital letters."""
    try:
        with open(UNPAIRED_FILENAME, "r", encoding="utf-8-sig") as f:
            return {line.strip().casefold() for line in f if line.strip()}
    except FileNotFoundError:
        return set()


class JsonObject(list):
    """A JSON object read as a list of pairs, so repeated keys are not lost."""


def load_existing_pairs(output_path):
    """Return every (english, hindi) entry in the JSON, duplicates included."""
    try:
        with open(output_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f, object_pairs_hook=JsonObject)
    except FileNotFoundError:
        return []
    if not isinstance(data, JsonObject):
        raise ValueError("expected a { english: hindi } object")
    # Remove a hidden BOM character saved by earlier runs
    return [(k.lstrip("\ufeff"), v) for k, v in data]


def remove_duplicates(pairs):
    """
    Keep one entry per sentence: the version starting with a capital letter,
    otherwise the first one.
    Returns (kept, duplicates): kept maps normalized key -> (english, hindi),
    duplicates is a list of (removed_english, kept_english).
    """
    kept = {}
    dropped = []  # (normalized key, removed english)
    for english, hindi in pairs:
        norm = normalize(english)
        if norm not in kept:
            kept[norm] = (english, hindi)
            continue
        keep, drop = kept[norm], (english, hindi)
        if starts_capital(drop[0]) and not starts_capital(keep[0]):
            keep, drop = drop, keep
        kept[norm] = keep
        dropped.append((norm, drop[0]))
    return kept, [(removed, kept[norm][0]) for norm, removed in dropped]


def smart_pair(non_empty):
    """
    Pair lines using script detection so a missing Hindi line doesn't
    shift every subsequent pair.

    Returns (pairs, unpaired) where:
        pairs    = list of (english, hindi)
        unpaired = list of stray lines (missing a partner)
    """
    pairs = []
    unpaired = []
    i = 0
    n = len(non_empty)

    while i < n - 1:
        a, b = non_empty[i], non_empty[i + 1]
        ca, cb = classify_line(a), classify_line(b)

        if ca == "en" and cb == "hi":
            pairs.append((a, b))
            i += 2

        elif ca == "en" and cb == "en":
            # English followed by English → the first has no Hindi partner
            unpaired.append(a)
            i += 1

        elif ca == "hi" and cb == "hi":
            pairs.append((a, b))
            i += 2

        elif ca == "hi" and cb == "en":
            # Hindi with no English partner
            unpaired.append(a)
            i += 1

        else:
            # "unknown" script (numbers, punctuation, emoji, etc.)
            pairs.append((a, b))
            i += 2

    if i < n:
        unpaired.append(non_empty[i])

    return pairs, unpaired


def backup_file(file_path):
    """
    Save the current version of the file in BACKUP_DIR, replacing the
    previous backup. Returns the backup path.
    """
    os.makedirs(BACKUP_DIR, exist_ok=True)

    base = os.path.basename(file_path)
    backup_path = os.path.join(BACKUP_DIR, base + ".bak")

    # Copy to a temporary file first, so the old backup is never half replaced
    tmp_path = backup_path + ".tmp"
    shutil.copy2(file_path, tmp_path)
    os.replace(tmp_path, backup_path)
    return backup_path


def clean_and_update_txt_files(txt_files):
    """
    Clean each file independently.
    Returns (pairs_by_file, count of unpaired sentences).
    """
    pairs_by_file = {}
    unpaired_total = 0
    # Lines saved in earlier runs, so they are not added again
    saved_unpaired = load_saved_unpaired()
    seen_unpaired = set()  # different stray lines found in this run
    added_count = 0

    # ---- GLOBAL dedup set: spans ALL input files ----
    # Created once outside the loop so a sentence already seen in an earlier
    # file is removed from every later file too.
    seen_english = set()

    print("Cleaning and deduplicating text files (preserving formatting)...")

    # Newest files first, so the latest translation of a sentence is kept
    for file_path in sorted(txt_files, key=os.path.getmtime, reverse=True):
        old_times = os.stat(file_path)
        with open(file_path, "r", encoding="utf-8-sig") as f:
            lines = [line.rstrip("\r\n") for line in f]

        non_empty = [l.strip() for l in lines if l.strip()]

        # --- Smart pairing (handles misaligned files) ---
        raw_pairs, unpaired = smart_pair(non_empty)

        # --- GLOBAL dedup (across all files, not just within this one) ---
        file_valid_pairs = []
        removed_count = 0

        # Read from the bottom up, so the later line wins inside a file too
        for eng, hin in reversed(raw_pairs):
            key = normalize(eng)  # ignore capitals and extra spaces
            if key in seen_english:
                removed_count += 1
            else:
                seen_english.add(key)
                file_valid_pairs.append((eng, hin))
        file_valid_pairs.reverse()  # back to the original order
        pairs_by_file[file_path] = file_valid_pairs  # remembered for the JSON

        # --- Save unpaired lines BEFORE removing them from the source ---
        new_unpaired = []
        for line in unpaired:
            key = line.casefold()
            seen_unpaired.add(key)
            if key not in saved_unpaired:
                saved_unpaired.add(key)
                new_unpaired.append(line)
        if new_unpaired:
            save_unpaired(new_unpaired)
            added_count += len(new_unpaired)
        unpaired_total += len(unpaired)

        # --- Rebuild file with ONLY valid pairs ---
        new_file_lines = []
        for eng, hin in file_valid_pairs:
            new_file_lines.append(eng)
            new_file_lines.append(hin)
            new_file_lines.append("")

        new_text = "".join(line + "\n" for line in new_file_lines)

        with open(file_path, "r", encoding="utf-8") as f:
            current_text = f.read()

        # Back up and rewrite only if the file is really going to change
        backup_note = ""
        if new_text != current_text:
            backup_note = f" (backup: {backup_file(file_path)})"
            atomic_write(file_path, new_text)
            # Keep the file's old date, so cleaning doesn't make it look new
            os.utime(file_path, ns=(old_times.st_atime_ns, old_times.st_mtime_ns))

        print(
            f"  {file_path}: {len(file_valid_pairs)} pair(s), "
            f"removed {removed_count} duplicate(s), "
            f"{len(unpaired)} unpaired{backup_note}"
        )

    if seen_unpaired:
        print(
            f"Unpaired sentences: {len(seen_unpaired)} unique, "
            f"{unpaired_total} total; {added_count} new added to "
            f"{UNPAIRED_FILENAME}"
        )
    else:
        print("No unpaired sentences found. Skipping unpaired.txt.")

    return pairs_by_file, len(seen_unpaired)


def remove_empty_txt_files(txt_files):
    """
    Delete any of the given .txt files that ended up empty after cleaning.
    Never touches unpaired.txt, .bak files, or anything in BACKUP_DIR.
    Returns the list of removed file paths.
    """
    removed = []
    for path in txt_files:
        base = os.path.basename(path)
        if base == UNPAIRED_FILENAME or base.endswith(".bak"):
            continue
        if os.path.dirname(os.path.abspath(path)) == os.path.abspath(BACKUP_DIR):
            continue
        if os.path.isfile(path) and os.path.getsize(path) == 0:
            try:
                os.remove(path)
                removed.append(path)
                print(f"🗑️  Removed empty file: {path}")
            except OSError as e:
                print(f"⚠️  Could not remove {path}: {e}")

    if not removed:
        print("✅ No empty .txt files to remove.")
    return removed


def update_dictionary(existing_pairs, new_pairs):
    """
    Remove duplicates from the saved entries, add the new pairs, and save the
    JSON sorted by English sentence. Prints a report.
    """
    entries, duplicates = remove_duplicates(existing_pairs)
    remaining_before = len(entries)
    skipped_count = 0
    new_count = 0
    updated_count = 0

    for english, hindi in new_pairs:
        norm = normalize(english)
        if norm not in entries:
            new_count += 1
            entries[norm] = (english, hindi)
            continue
        old_english, old_hindi = entries[norm]
        if old_hindi == hindi:
            skipped_count += 1
        else:
            updated_count += 1
        # Don't replace a capitalized spelling with a lowercase one
        if starts_capital(old_english) and not starts_capital(english):
            english = old_english
        entries[norm] = (english, hindi)

    ordered = dict(sorted(entries.values(),
                          key=lambda kv: (kv[0].casefold(), kv[0])))
    atomic_write(OUTPUT_JSON, json.dumps(ordered, ensure_ascii=False, indent=2))

    print(f"\n--- JSON Summary ---")
    print(f"Items previously saved:       {len(existing_pairs)}")
    print(f"Duplicates found in JSON:     {len(duplicates)}")
    for removed, kept in duplicates:
        print(f"  removed {removed!r}, kept {kept!r}")
    print(f"Items after removal:          {remaining_before}")
    print(f"New pairs added this run:     {new_count}")
    print(f"Translations updated:         {updated_count}")
    print(f"Duplicate pairs skipped:      {skipped_count}")
    print(f"Total pairs in {OUTPUT_JSON}: {len(ordered)}")


def main():
    # Auto-discover input .txt files in DEFAULT_INPUT_DIR
    input_files = sorted(glob.glob(os.path.join(DEFAULT_INPUT_DIR, "*.txt")))
    input_files = [
        f for f in input_files
        if os.path.basename(f) not in (UNPAIRED_FILENAME, UNTRANSLATED_FILENAME)
        and not os.path.basename(f).endswith(".bak")
    ]

    if not input_files:
        print(f"No .txt files found in '{DEFAULT_INPUT_DIR}/'.")
        if not os.path.exists(OUTPUT_JSON):
            return  # nothing to do; let step2.py still run

    # Check the JSON first, so a damaged file stops us before any changes
    try:
        existing_pairs = load_existing_pairs(OUTPUT_JSON)
    except ValueError as e:
        print(f"ERROR: {OUTPUT_JSON} is damaged: {e}")
        print("No files were changed. Fix the JSON file and run again.")
        raise SystemExit(1)

    # No new text: still remove duplicates and sort the saved dictionary
    if not input_files:
        update_dictionary(existing_pairs, [])
        return

    # Step 1: Clean text files + write unpaired.txt (if any)
    pairs_by_file, unpaired_count = clean_and_update_txt_files(input_files)

    # Step 2: Update, deduplicate and sort the JSON dictionary
    new_pairs = [pair for path in input_files for pair in pairs_by_file[path]]
    update_dictionary(existing_pairs, new_pairs)
    print(f"Unpaired sentences:           {unpaired_count}")
    print(f"Saved combined dictionary to {OUTPUT_JSON}")

    # Step 3: Remove any source files that ended up empty
    print()
    remove_empty_txt_files(input_files)


if __name__ == "__main__":
    main()
