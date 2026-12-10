import re, glob

MATCHED_FILENAME = 'matched_pairs.txt'   # matched pairs are moved here

srt_files = sorted(glob.glob("*.srt"))
dict_files = sorted(glob.glob("dict_*.txt"))   # English / Hindi pairs, blank line between
if not srt_files:
    raise FileNotFoundError("No .srt file found!")
if not dict_files:
    raise FileNotFoundError("No dict_*.txt file found!")
SRT_FILENAME = srt_files[0]
DICT_FILENAME = dict_files[0]


def read_pairs(path):
    """Read 'English line / Hindi line / blank line' pairs."""
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            text = f.read()
    except FileNotFoundError:
        return []
    pairs = []
    for chunk in re.split(r'\n\s*\n', text.strip()):
        lines = [l.strip() for l in chunk.split('\n') if l.strip()]
        if len(lines) >= 2:
            pairs.append((lines[0], ' '.join(lines[1:])))
    return pairs


def write_pairs(path, pairs):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(''.join(f"{en}\n{hi}\n\n" for en, hi in pairs))


def srt_sentences(path):
    """Join subtitle lines into full sentences (ending in . ? or !)."""
    with open(path, 'r', encoding='utf-8-sig') as f:
        content = f.read()
    texts = []
    for block in re.split(r'\n\s*\n', content.strip()):
        lines = block.strip().split('\n')
        if len(lines) >= 3:
            texts.append(' '.join(lines[2:]))

    sentences, parts = [], []
    for i, t in enumerate(texts):
        parts.append(t)
        combined = re.sub(r'\s+', ' ', ' '.join(parts)).strip()
        if re.search(r'[.?!]$', combined) or i == len(texts) - 1:
            sentences.append(combined)
            parts = []
    return sentences


def simplify(text):
    """Lowercase and turn punctuation into spaces, for comparing sentences."""
    text = re.sub(r"[^\w\s]", " ", text.lower())
    return ' ' + re.sub(r'\s+', ' ', text).strip() + ' '


def move_matched_pairs():
    print(f"Using {SRT_FILENAME} and {DICT_FILENAME}")
    srt_list = [simplify(s) for s in srt_sentences(SRT_FILENAME)]

    matched, remaining = [], []
    for en, hi in read_pairs(DICT_FILENAME):
        key = simplify(en)
        # Full match, or the dict sentence appears inside an SRT sentence
        found = key.strip() != '' and any(key in s for s in srt_list)
        (matched if found else remaining).append((en, hi))

    if matched:
        # Add matched pairs to matched_pairs.txt, removing duplicates
        all_pairs = []
        for pair in read_pairs(MATCHED_FILENAME) + matched:
            if pair not in all_pairs:
                all_pairs.append(pair)
        write_pairs(MATCHED_FILENAME, all_pairs)
        # Remove them from the dict file
        write_pairs(DICT_FILENAME, remaining)

    print(f"Pairs moved to {MATCHED_FILENAME}: {len(matched)}")
    print(f"Pairs left in {DICT_FILENAME}:   {len(remaining)}")


if __name__ == '__main__':
    move_matched_pairs()
