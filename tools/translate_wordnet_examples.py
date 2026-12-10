"""Attach Chinese translations to the bundled WordNet example sentences.

Uses Google's public web translation endpoint for this local learning prototype.
Run from the project root with Python's standard library only.
"""
from __future__ import annotations

import concurrent.futures
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path


DATA = Path("data/cet6-vocabulary.js")
PREFIX = "window.CET6_VOCABULARY="
MARKER = "ZZZX{index:06d}ZZZ"
MAX_BATCH_CHARS = 2600


def translate_batch(batch: list[tuple[int, str]]) -> dict[int, str]:
    prompt = "\n".join(f"{MARKER.format(index=i)}\n{text}" for i, text in batch)
    url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
        {"client": "gtx", "sl": "en", "tl": "zh-CN", "dt": "t", "q": prompt}
    )
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            translated = "".join(part[0] for part in payload[0] if part and part[0])
            pieces = re.split(r"ZZZX(\d{6})ZZZ", translated)
            result: dict[int, str] = {}
            for pos in range(1, len(pieces) - 1, 2):
                text = pieces[pos + 1].strip(" \t\r\n:：")
                if text:
                    result[int(pieces[pos])] = text
            if len(result) == len(batch):
                return result
            raise ValueError(f"translated {len(result)} of {len(batch)} marked sentences")
        except Exception:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    return {}


def main() -> None:
    raw = DATA.read_text(encoding="utf-8")
    rows = json.loads(raw.removeprefix(PREFIX).removesuffix(";\n"))
    sentences = list(dict.fromkeys(
        sentence
        for word in rows
        for sense in word.get("examples", [])
        for sentence in sense.get("examples", [])
    ))
    batches: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    chars = 0
    for index, sentence in enumerate(sentences):
        size = len(sentence) + 16
        if current and chars + size > MAX_BATCH_CHARS:
            batches.append(current)
            current, chars = [], 0
        current.append((index, sentence))
        chars += size
    if current:
        batches.append(current)

    translations: dict[int, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(translate_batch, batch) for batch in batches]
        for done, future in enumerate(concurrent.futures.as_completed(futures), start=1):
            translations.update(future.result())
            if done % 10 == 0 or done == len(futures):
                print(f"Translated {done}/{len(futures)} batches")

    missing = [sentences[i] for i in range(len(sentences)) if i not in translations]
    if missing:
        raise SystemExit(f"Missing translations for {len(missing)} sentences; source file unchanged")

    lookup = {sentence: translations[index] for index, sentence in enumerate(sentences)}
    for word in rows:
        for sense in word.get("examples", []):
            sense["translations"] = [lookup[sentence] for sentence in sense["examples"]]
    DATA.write_text(PREFIX + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"Saved Chinese translations for {len(sentences)} unique examples")


if __name__ == "__main__":
    main()
