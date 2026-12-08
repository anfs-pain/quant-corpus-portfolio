"""Offline retrieval fixture around the original Markdown chunking module."""
from collections import Counter
import argparse
import json
import math
from pathlib import Path
import re
from chunker import chunk_markdown

def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())

def retrieve(query, directory, limit=5):
    terms = set(tokens(query))
    if not terms or type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("query must contain words and limit must be 1–50")
    index = []
    for path in sorted(Path(directory).glob("*.md")):
        for chunk in chunk_markdown(path.read_text(encoding="utf-8")):
            counts = Counter(tokens(chunk.text))
            frequency = sum(1 + math.log(counts[t]) for t in terms if counts[t])
            if frequency:
                index.append({"document":path.name,"section":chunk.section,"chunk":chunk.index,
                              "score":round(frequency,6),"text":chunk.text})
    index.sort(key=lambda row: (-row["score"],row["document"],row["chunk"]))
    return index[:limit]

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--fixtures", type=Path, default=Path(__file__).with_name("fixtures"))
    a = p.parse_args()
    print(json.dumps(retrieve(a.query,a.fixtures,a.limit),indent=2))
