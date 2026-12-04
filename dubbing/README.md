# bmidub — конвейер закадровой озвучки BMIRussian

Python-утилита, которая готовит японское видео к русской закадровой озвучке. Это первый этап (milestone 1) плана:
субтитры → проверенный японский текст с точными таймингами → спикеры → черновой перевод → таблица для редакторов.
Генерация голоса (клон тембра оригинальных актёров), автоотбор дублей и сведение будут следующими этапами.

## Что делает

| Этап | Что происходит | Результат в `<видео>.bmidub/` |
|---|---|---|
| `extract` | ffmpeg вытаскивает звук | `audio.wav` |
| `separate` | BS-RoFormer отделяет голоса от фона (мотор, музыка) | `vocals.wav`, `background.wav` |
| `segments` | Берёт ваш готовый Whisper-SRT, заново распознаёт каждую реплику на чистом голосе (faster-whisper large-v3), уточняет тайминги по словам, помечает сомнительные реплики, добавляет речь, которой нет в SRT | `segments.json` |
| `diarize` | Голосовые эмбеддинги (ECAPA) + кластеризация → `SPK1`, `SPK2`…; лучшие чистые фразы каждого спикера сохраняются как образцы для будущего клонирования | `speakers/SPKn/*.wav` |
| `translate` | LLM (любой OpenAI-совместимый API) переводит с учётом контекста, глоссария и лимита букв на слот, пишет ремарку подачи (`direction`) для будущего TTS | `segments.json` |
| `table` | Таблица для редактуры и SRT | `script.xlsx`, `ja.refined.srt`, `ru.srt` |

Флаги в колонке `flags`:
`mismatch` — SRT и новое распознавание сильно расходятся; `asr_replaced` — текст SRT заменён уверенным распознаванием;
`low_conf` / `no_speech` / `no_asr` — распознаватель не уверен; `missing_in_srt` — речь, которой не было в SRT;
`overlap`, `long`, `short` — проблемы с таймингом; `too_long` — перевод не влезает в слот; `untranslated`.

## Установка (Windows, RTX 4060)

Нужны Python 3.11+ и ffmpeg в `PATH` (`winget install Gyan.FFmpeg`).

```powershell
cd G:\projects\bmi\bmirussian_ru\dubbing
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -e ".[all]"
copy bmidub.example.toml bmidub.toml   # и поправить под себя
$env:OPENAI_API_KEY = "..."            # ключ для перевода
```

Модели (≈3 ГБ Whisper, ≈600 МБ BS-RoFormer, ECAPA) скачиваются при первом запуске в `~/.cache`.
На 8 ГБ VRAM модели загружаются по одной на этап, поэтому всё помещается.

## Использование

```powershell
# SRT ищется рядом с видео: ep01.ja.srt, ep01.jp.srt или ep01.srt
bmidub run G:\videos\ep01.mp4
bmidub run "G:\videos\BM 1995\*.mp4"          # пачкой
bmidub run ep01.mp4 --srt other.srt --stages segments,diarize,table --force
```

Готовые этапы пропускаются; `--stages` запускает указанные принудительно, `--force` перезапускает всё
(и перезаписывает уже назначенных спикеров и переводы). Этап `segments` поверх существующего
`segments.json` без `--force` не запускается: пересборка стирает правки из таблицы.

### Редактура

1. Откройте `script.xlsx`. Правьте `speaker` (например, `SPK1` → `Цутия`), `ja`, `ru`, `direction`,
   тайминги `start`/`end`; `x` в `skip` исключает реплику. Новая строка без `id` (с `start`/`end`) станет новой репликой.
   Колонка `chars` считает символы без пробелов и краснеет, если перевод длиннее `max_letters`.
2. Следующий `bmidub run` сам подтянет правки из таблицы (или явно: `bmidub import ep01.bmidub`).
3. Чтобы перевести заново только часть реплик — очистите их `ru` и запустите `bmidub run ep01.mp4 --stages translate,table`.
   Спикеры, указанные вручную, `diarize` не трогает.

Перед перезаписью таблицы старая версия сохраняется как `script.<дата>.xlsx`.

## Разработка

```sh
pip install -e ".[dev]" scikit-learn
pytest
```
