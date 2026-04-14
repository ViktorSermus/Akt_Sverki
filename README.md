# Локальный AI-сервис сверки актов (MVP)

Проект сравнивает два акта сверки из файлов PDF/XLSX/DOCX/JPG/PNG:
- извлекает строки;
- нормализует номер/дату/сумму;
- делает exact + fuzzy matching;
- отправляет только обезличенные данные в AI scoring (локальный endpoint);
- выводит `Совпало`, `Требует проверки`, `Не совпало`;
- поддерживает экспорт результатов в XLSX/CSV.

## Безопасность
- Режим по умолчанию: `Strict Local`.
- Обезличивание включено перед AI-слоем.
- Чувствительные поля: ИНН, КПП, номер договора, ФИО, адреса, назначения платежей.

## Запуск
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run main.py
```

## Структура
- `app/ingestion.py` — чтение PDF/Excel/Word/JPG
- `app/extraction.py` — извлечение и нормализация полей
- `app/deidentification.py` — токенизация чувствительных данных
- `app/matching.py` — exact + fuzzy matching
- `app/ai_scoring.py` — локальный AI scoring для review queue
- `app/ui_streamlit.py` — интерфейс ручной проверки
- `app/export.py` — выгрузка отчета
- `app/validation.py` — метрики качества и предупреждения
- `config/mvp_metrics.yaml` — пороги и целевые метрики MVP

## Проверка качества
Цели зафиксированы в `config/mvp_metrics.yaml`:
- precision >= 0.95
- recall >= 0.85
- manual_review_share <= 0.30
