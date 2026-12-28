# Приёмка посылок

FastAPI-сервис для поиска открытых пробоин на фотографии картонной коробки. Сервис выравнивает выбранную стенку, показывает найденные контуры и рассчитывает долю повреждённой площади.

## Локальный запуск

Из PowerShell:

```powershell
.\Start.ps1
```

Откройте [интерфейс](http://127.0.0.1:8000/) или [документацию API](http://127.0.0.1:8000/docs). Для другого порта используйте `./Start.ps1 -Port 8080`.

Загрузите JPEG, PNG или WebP, вставьте скопированную картинку через Ctrl+V или нажмите «Попробовать на примере». Проверьте четыре угла стенки и запустите поиск пробоин. Чтобы скорректировать результат модели, выберите «Проверить разметку». Для HTML-отчёта укажите номер отправления и решение сотрудника. Номер, решение и комментарий используются в браузере для формирования отчёта.

Фотография демонстрационного примера создана встроенным ImageGen и хранится в `static/parcel-demo.webp`.

<details>
<summary>Промпт демонстрационной фотографии</summary>

Use case: photorealistic-natural. Asset: functional sample photograph in a warehouse inbound parcel inspection interface. Create one realistic, undramatic documentation photo. Camera straight on, nearly orthographic, one broad rectangular tan corrugated cardboard box face fully visible with all four natural corners and 12% margins around the box against a clean charcoal-blue warehouse inspection table. The face nearly fills the landscape 4:3 image. There are exactly two clearly open irregular punctures in cardboard away from the border, one on the upper right a jagged oblong dark tear approximately 8% of the width and one on the lower left approximately 4% of the width. Fluted torn cardboard edges at both openings and dark interior. One muted clear tape band runs near the vertical center, with reasonable reflections, and is distinct from the punctures. Soft overhead light, restrained dark blue gray and warm brown color palette, gently textured authentic photo. Clean reference image, no text, shipping labels, address, logo, barcode, people, hands, stylized boxes, colored graphic overlays, or watermark. Balanced landscape composition.

</details>

## Контейнер

```sh
docker build -t packaging-inspection .
docker run --rm -p 8000:8000 packaging-inspection
```

Контейнер запускается на CPU и читает переменную `PORT`. По умолчанию используется порт 8000. Путь `/api/status` возвращает `automatic_available: true`, когда модель загружена.

В релизе используются веса YOLO26n-Seg v5 в `models/best.pt` и настройки в `models/best.json`. Углы стенки предлагает OpenCV. Встроенный отчёт доступен после выполнения осмотра.

## Обучение модели

Для дообучения нужны 500 фотографий и разметка в `training/dataset/punctures` (локальная копия, исключена из Git). В репозитории есть начальные веса v3 и скрипт обучения. Для запуска сервиса достаточно включённых в репозиторий весов `models/best.pt`. Команда для дообучения после установки зависимостей:

```powershell
.\.venv\Scripts\python.exe training\train.py
```

Скрипт повторно включает в обучающий список кадры с пробоинами и запускает пять эпох на CPU. Результаты записываются в `training/runs`. В `training/original` сохранены параметры, метрики по эпохам и сравнение моделей. Для сервиса по результатам валидации выбрана четвёртая эпоха (`epoch3.pt`), размер входа 768 и порог 0,45. Сервис загружает веса из `models/best.pt`.

## Проверка и сборка релиза

```powershell
.\.venv\Scripts\python.exe -m unittest -q test_inspection
.\.venv\Scripts\python.exe package_release.py
```

Релиз собирается в `deliverables/packaging-inspection.zip`.
