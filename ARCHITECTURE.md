# Архитектура магазина

![Схема контейнеров](architecture.svg)

| Сервис | Задача |
|---|---|
| Gateway | Проверяет JWT, получает здоровые адреса из Consul и чередует экземпляры каталога. |
| Auth | Хранит соль и хеш пароля, выдаёт JWT на час. |
| Catalog | Два экземпляра читают товары из PostgreSQL. |
| Order | Фиксирует цену из таблицы products, сохраняет заказ и подтверждает его после оплаты. |
| Payment | Имитирует успешную оплату записью в payments. |
| Notification | Сохраняет уведомление о подтверждении в notices. |
| Analytics | Записывает продажи в sales и считает выручку пользователя. |

Все процессы слушают внутренний порт 8000. Наружу опубликован только HTTP API шлюза и интерфейсы диагностики. Prometheus собирает метрики каждые две секунды и принимает данные k6. Jaeger получает трейсы по OTLP. Promtail передаёт журналы событий в Loki.

## HTTP API

Тело POST передаётся в JSON. После входа нужен заголовок `Authorization: Bearer <JWT>`.

| Запрос | Тело или результат |
|---|---|
| POST /auth/register | `{"login":"student","password":"example"}` → login |
| POST /auth/login | Те же поля → token |
| GET /catalog/products | Список id, name, price |
| POST /orders | `{"product":1}` и заголовок Idempotency-Key → id, status, amount, product |
| GET /orders/{id} | Собственный заказ и статус |
| GET /notification/latest | Номер последнего подтверждённого заказа |
| GET /analytics/summary | Число продаж и выручка пользователя |

## Обмен событиями

```mermaid
sequenceDiagram
    participant O as Order
    participant R as RabbitMQ
    participant P as Payment
    participant A as Analytics
    participant N as Notification
    O->>R: OrderCreated
    R->>P: OrderCreated
    P->>R: PaymentCompleted
    R->>O: PaymentCompleted
    O->>R: OrderConfirmed
    R->>A: OrderConfirmed
    R->>N: OrderConfirmed
```

Пара login и Idempotency-Key уникальна. Повтор с другим товаром возвращает 409. Пока заказ ожидает оплаты, событие может прийти повторно. Первичный ключ по номеру заказа защищает payments, sales и notices от дубликатов. В учебной реализации транзакция БД и публикация разделены. Для восстановления после сбоя между ними потребуется transactional outbox.
