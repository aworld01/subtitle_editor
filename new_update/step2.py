import json, re, glob, os

# ---------------------------------------------------------------- input detect
all_srts = glob.glob("*.srt")

# Remove stale hindi_* output files from previous runs
for f in all_srts:
    if f.startswith("hindi"):
        os.remove(f)

srt_files = [f for f in glob.glob("*.srt") if not f.startswith("hindi")]
if not srt_files:
    raise FileNotFoundError("No input SRT file found!")

file = srt_files[0]
name = file
OUTPUT_FILENAME = f'hindi_{name}'
UNTRANSLATED_FILENAME = 'untranslated.txt'
PARTIAL_FILENAME = 'partially_translated.txt'
db = "sentence_dict.json"

TRAILING_PUNCT_RE = re.compile(r'[.!?,;:…।॥]+\s*$')

# Source terminal punctuation -> Hindi terminal punctuation
PUNCT_MAP = {
    '.': '।',
}


def normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r'\s+', ' ', text).strip()


def strip_trailing_punct(text: str) -> str:
    return TRAILING_PUNCT_RE.sub('', text).rstrip()


def get_trailing_punct(text: str) -> str:
    m = TRAILING_PUNCT_RE.search(text)
    return m.group(0).strip() if m else ''


def map_trailing_punct(p: str) -> str:
    return PUNCT_MAP.get(p, p)


def build_regex(key: str):
    words = re.findall(r'\w+', key.lower())
    if not words:
        return None
    # Words must have at least one space, comma, apostrophe or hyphen between them
    return re.compile(
        r"\b" + r"[\s,'’\-]+".join(re.escape(w) for w in words) + r"\b",
        re.IGNORECASE,
    )


def translate_srt_partial(srt_filename, json_filename, output_filename):
    with open(json_filename, 'r', encoding='utf-8') as f:
        trans_dict = json.load(f)

    sorted_keys = sorted(trans_dict.keys(), key=len, reverse=True)

    norm_dict = {}
    for k in sorted_keys:
        nk = normalize_text(k)
        if nk and nk not in norm_dict:
            norm_dict[nk] = trans_dict[k]

    patterns, seen = [], set()
    for k in sorted_keys:
        pat = build_regex(k)
        if pat is None or pat.pattern in seen:
            continue
        seen.add(pat.pattern)
        patterns.append((pat, strip_trailing_punct(trans_dict[k])))

    with open(srt_filename, 'r', encoding='utf-8') as f:
        content = f.read()

    raw_blocks = re.split(r'\n\s*\n', content.strip())
    blocks = []
    for b in raw_blocks:
        lines = b.strip().split('\n')
        if len(lines) >= 3:
            m = re.match(r'([\d:,]+)\s*-->\s*([\d:,]+)', lines[1])
            blocks.append({
                'start': m.group(1) if m else "",
                'end':   m.group(2) if m else "",
                'text':  ' '.join(lines[2:]),
            })

    sentences, pending_sentences = [], []
    partial_items = []   # (english, partly translated) pairs
    full_count = partial_count = none_count = 0
    current_group_times, current_text_parts = [], []

    for block in blocks:
        if not current_group_times:
            current_group_times = [block['start'], block['end']]
        else:
            current_group_times[1] = block['end']

        current_text_parts.append(block['text'])
        combined = re.sub(r'\s+', ' ', ' '.join(current_text_parts)).strip()

        if re.search(r'[.?!]$', combined) or block == blocks[-1]:
            translated_text = combined
            matched = False

            # (a) whole-sentence match
            norm_sentence = normalize_text(combined)
            if norm_sentence in norm_dict:
                body     = strip_trailing_punct(norm_dict[norm_sentence])
                trailing = map_trailing_punct(get_trailing_punct(combined))
                translated_text = body + trailing
                matched = True
            else:
                # (b) partial replacement (phrase inside a longer sentence)
                for pat, repl in patterns:
                    new_text, n = pat.subn(repl, translated_text)
                    if n:
                        translated_text, matched = new_text, True

            # Count as full, partial (English words left) or not translated
            whole = norm_sentence in norm_dict
            english_left = re.search(r'[A-Za-z]', re.sub(r'<[^>]*>', '', translated_text))
            if whole or (matched and not english_left):
                full_count += 1
            else:
                if matched:
                    partial_count += 1
                    partial_items.append((combined, translated_text))
                else:
                    none_count += 1
                # Keep the original English sentence for a full Hindi translation
                pending_sentences.append(combined)

            sentences.append({
                'start': current_group_times[0],
                'end':   current_group_times[1],
                'text':  translated_text,
            })
            current_group_times, current_text_parts = [], []

    # --------------------------------------------------- output SRT (conditional)
    if full_count or partial_count:
        with open(output_filename, 'w', encoding='utf-8') as f:
            for i, item in enumerate(sentences, 1):
                f.write(f"{i}\n{item['start']} --> {item['end']}\n{item['text']}\n\n")
    else:
        if os.path.exists(output_filename):
            os.remove(output_filename)
            print(f"Nothing translated — removed stale {output_filename}.")
        else:
            print(f"Nothing translated — skipping creation of {output_filename}.")

    # ------------------------------- partially_translated.txt (fresh each run)
    seen_partial, unique_partial = set(), []
    for en, hi in partial_items:
        if en not in seen_partial:
            seen_partial.add(en); unique_partial.append((en, hi))

    if unique_partial:
        with open(PARTIAL_FILENAME, 'w', encoding='utf-8') as f:
            for en, hi in unique_partial:
                f.write(f"EN: {en}\nHI: {hi}\n\n")
    elif os.path.exists(PARTIAL_FILENAME):
        os.remove(PARTIAL_FILENAME)

    # ------------------------------------------- untranslated.txt (always run)
    seen, unique = set(), []
    for s in pending_sentences:
        if s not in seen:
            seen.add(s); unique.append(s)

    # Add new sentences to the end; if there are none, leave the file as it is
    old_text = ''
    if os.path.exists(UNTRANSLATED_FILENAME):
        with open(UNTRANSLATED_FILENAME, 'r', encoding='utf-8-sig') as f:
            old_text = f.read().strip()

    old_lines = {l.strip() for l in old_text.splitlines()}
    new_lines = [s for s in unique if s.strip() not in old_lines]

    if new_lines:
        parts = [old_text] if old_text else []
        with open(UNTRANSLATED_FILENAME, 'w', encoding='utf-8') as f:
            f.write('\n\n'.join(parts + new_lines) + '\n')

    print(f"Total sentences:          {len(sentences)}")
    print(f"Fully translated:         {full_count}")
    print(f"Partly translated:        {partial_count}")
    print(f"Not translated:           {none_count}")
    print(f"Lines in {PARTIAL_FILENAME}: {len(unique_partial)}")
    print(f"New lines added to {UNTRANSLATED_FILENAME}: {len(new_lines)}")


if __name__ == '__main__':
    translate_srt_partial(file, db, OUTPUT_FILENAME)
