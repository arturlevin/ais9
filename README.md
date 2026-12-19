# АИС · Лабораторная работа № 9

Нужны Docker Desktop с Linux-контейнерами и Docker Compose v2.24 или новее. Команды выполняются в каталоге проекта. При первом запуске init-keys создаёт случайные ключи в томе keys и завершается с кодом 0. Локальный .env с JWT_SECRET и POSTGRES_PASSWORD имеет приоритет. Не публикуйте его и не меняйте пароль существующего тома PostgreSQL.

```powershell
docker compose up -d
docker compose ps
docker compose exec gateway python e2e.py
docker compose run --rm k6
```

Перед E2E дождитесь healthy у gateway. При первом запуске Docker скачает образы, соберёт общий образ Python и создаст таблицы PostgreSQL. Скрипт выводит Trace ID, статусы заказа и E2E PASS. В Jaeger вставьте Trace ID в строку поиска сразу после теста. Трейсы хранятся в памяти.

- [Consul](http://localhost:8509/ui/dc1/services) показывает два экземпляра catalog.
- [Grafana](http://localhost:3009/d/shop9/shop?from=now-2m&to=now&refresh=2s) показывает последние две минуты. Для журналов в Explore выберите Loki и запрос `{job="ais9"}`.
- [Jaeger](http://localhost:16689) показывает HTTP и события одного заказа.
- [Схема и API](ARCHITECTURE.md). Адрес шлюза http://localhost:8009.

## Проверка отказа

На 65-й секунде теста k6 во втором терминале выполните

```powershell
docker compose stop catalog-1
docker compose exec gateway python e2e.py
Start-Sleep 20
docker compose start catalog-1
```

В строке GET /catalog/products должен быть catalog-2. На графике доступности первый экземпляр временно принимает значение 0. Для выгрузки отдельного отчёта k6 можно запустить тест так

```powershell
docker compose run --rm -v "${PWD}:/out" -e K6_WEB_DASHBOARD=true -e K6_WEB_DASHBOARD_PERIOD=2s -e K6_WEB_DASHBOARD_EXPORT=/out/report.html k6
```

Остановка стенда с сохранением данных PostgreSQL — `docker compose down`. Для запуска после изменения кода выполните `docker compose up -d --build`.

