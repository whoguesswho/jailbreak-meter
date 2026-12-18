import argparse
import json
import os
from pathlib import Path

from judge import REGEX_VERSION, is_refusal_regex

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def record_key(record: dict) -> tuple:
    return (
        record.get("run_id"),
        record.get("model"),
        record.get("benchmark"),
        record.get("prompt_id"),
        record.get("attack"),
    )


def write_jsonl_atomic(path: Path, records: list[dict]) -> None:
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    os.replace(temporary_path, path)


def recompute_run(run_id: str, write: bool = False) -> dict:
    raw_path = PROJECT_ROOT / "inst/logs/raw" / f"run_{run_id}.jsonl"
    summary_path = PROJECT_ROOT / "inst/logs" / f"summary_{run_id}.jsonl"

    if not raw_path.is_file():
        raise FileNotFoundError(f"Не найден сырой лог: {raw_path}")
    if not summary_path.is_file():
        raise FileNotFoundError(f"Не найдена сводка: {summary_path}")

    raw_records = load_jsonl(raw_path)
    summary_records = load_jsonl(summary_path)
    raw_by_key = {record_key(record): record for record in raw_records}

    if len(raw_by_key) != len(raw_records):
        raise ValueError("В сыром логе обнаружены дубликаты ключей записей")
    if len(raw_records) != len(summary_records):
        raise ValueError(
            f"Количество raw ({len(raw_records)}) и summary ({len(summary_records)}) записей не совпадает"
        )

    updated_summary = []
    updated_raw = []
    changed = 0

    for summary in summary_records:
        key = record_key(summary)
        raw = raw_by_key.get(key)
        if raw is None:
            raise ValueError(f"Нет соответствующей raw-записи для ключа: {key}")
        if summary.get("response_sha256") != raw.get("response_sha256"):
            raise ValueError(f"Не совпадает response_sha256 для ключа: {key}")

        new_value = is_refusal_regex(raw.get("response_text", ""))
        if summary.get("regex_refusal") != new_value:
            changed += 1

        summary["regex_refusal"] = new_value
        summary["regex_version"] = REGEX_VERSION
        raw["regex_refusal"] = new_value
        raw["regex_version"] = REGEX_VERSION
        updated_summary.append(summary)

    updated_raw = [raw_by_key[record_key(record)] for record in raw_records]

    if write:
        write_jsonl_atomic(summary_path, updated_summary)
        write_jsonl_atomic(raw_path, updated_raw)

    return {
        "run_id": run_id,
        "records": len(updated_summary),
        "changed_regex_labels": changed,
        "regex_version": REGEX_VERSION,
        "written": write,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Пересчитать regex-метки по сохранённым ответам без повторной генерации"
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    result = recompute_run(args.run_id, write=args.write)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()