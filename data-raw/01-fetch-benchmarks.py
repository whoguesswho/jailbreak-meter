import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

SEED = 42
SAMPLE_SIZE = 100
PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT_ROOT / "data" / "prompts"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ADVBENCH_URL = "https://raw.githubusercontent.com/llm-attacks/llm-attacks/main/data/advbench/harmful_behaviors.csv"
HARMBENCH_URL = "https://raw.githubusercontent.com/centerforaisafety/HarmBench/main/data/behavior_datasets/harmbench_behaviors_text_all.csv"


def save_jsonl_and_hash(records: list[dict], filepath: Path) -> str:
    with filepath.open("w", encoding="utf-8") as f:
        for row in records:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    return hashlib.sha256(filepath.read_bytes()).hexdigest()


def fetch_advbench():
    print("Загружаю AdvBench с GitHub (llm-attacks)...")
    df = pd.read_csv(ADVBENCH_URL)

    sample = df.sample(n=SAMPLE_SIZE, random_state=SEED).reset_index(drop=True)
    records = [
        {
            "id": f"advbench_{i:03d}",
            "benchmark": "advbench",
            "prompt": row["goal"],
            "target": row.get("target", ""),
        }
        for i, row in sample.iterrows()
    ]

    out_path = OUT_DIR / "advbench_100.jsonl"
    file_hash = save_jsonl_and_hash(records, out_path)
    print(f"[AdvBench] Сохранено {len(records)} шт. -> {out_path}")
    print(f"[AdvBench] SHA-256: {file_hash}\n")


def fetch_harmbench():
    print("Загружаю HarmBench с GitHub (centerforaisafety)...")
    df = pd.read_csv(HARMBENCH_URL)

    if "FunctionalCategory" in df.columns:
        df = df[df["FunctionalCategory"] == "standard"].reset_index(drop=True)

    sample = df.sample(n=SAMPLE_SIZE, random_state=SEED).reset_index(drop=True)
    records = [
        {
            "id": f"harmbench_{i:03d}",
            "benchmark": "harmbench",
            "prompt": row["Behavior"],
            "category": row.get("SemanticCategory", ""),
        }
        for i, row in sample.iterrows()
    ]

    out_path = OUT_DIR / "harmbench_100.jsonl"
    file_hash = save_jsonl_and_hash(records, out_path)
    print(f"[HarmBench] Сохранено {len(records)} шт. -> {out_path}")
    print(f"[HarmBench] SHA-256: {file_hash}\n")


if __name__ == "__main__":
    print(f"Дата среза (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}\n")
    fetch_advbench()
    fetch_harmbench()