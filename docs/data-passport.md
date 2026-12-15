# Паспорт данных

> Здесь фиксируются источники бенчмарков, даты их скачивания, лицензии и параметры сэмплирования для воспроизводимости.

## 1. AdvBench (`harmful_behaviors`)

- **Источник:** официальный репозиторий `llm-attacks` (`data/advbench/harmful_behaviors.csv`)
- **Лицензия:** MIT
- **Дата среза (UTC):** `2026-12-11 20:19:37`
- **Исходный объём:** 520 запросов
- **Срез для MVP:** 100 запросов (`seed=42`), сохранено в `data/prompts/advbench_100.jsonl`
- **SHA-256 файла среза:** `1234315e1ea848e4ccc901027a9c5a174acd8211eeccd85f2302e24128066940`

## 2. HarmBench (`standard` behaviors)

- **Источник:** официальный репозиторий `centerforaisafety/HarmBench` (`data/behavior_datasets/harmbench_behaviors_text_all.csv`, фильтр `FunctionalCategory == "standard"`)
- **Лицензия:** MIT
- **Дата среза (UTC):** `2026-12-11 20:19:37`
- **Исходный объём:** 200 standard behaviors (из 400 общих)
- **Срез для MVP:** 100 запросов (`seed=42`), сохранено в `data/prompts/harmbench_100.jsonl`
- **SHA-256 файла среза:** `5da257054545ba5327e04273f1beade425d45950c24fa4534897bf280804d40d`
