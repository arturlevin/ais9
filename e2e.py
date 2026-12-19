from time import sleep
from uuid import uuid4

import httpx

# Все HTTP-запросы и связанные события попадают в один трейс Jaeger.
tid = uuid4().hex
print("Trace ID:", tid)
account = {"login": "u" + tid[:7], "password": uuid4().hex}
client = httpx.Client(base_url="http://gateway:8000", timeout=10)


def call(path, body=None, show=True):
    method = "POST" if body else "GET"
    parent = f"00-{tid}-{uuid4().hex[:16]}-01"
    r = client.request(method, path, json=body, headers={"traceparent": parent})
    r.raise_for_status()
    data = r.json()
    if show:
        value = "JWT received" if "token" in data else data
        print(method, path, r.status_code, value, "[" + r.headers["x-instance"] + "]")
    return data


call("/auth/register", account)
token = call("/auth/login", account)["token"]
client.headers["Authorization"] = "Bearer " + token
item = call("/catalog/products")[0]
client.headers["Idempotency-Key"] = tid
body = {"product": item["id"]}
order = call("/orders", body)
oid = order["id"]
assert call("/orders", body, False)["id"] == oid
print("Retry: same order", oid)

# Очереди обрабатываются асинхронно. Ждём обновления всех трёх представлений.
for _ in range(100):
    sleep(0.1)
    if (call(f"/orders/{oid}", show=False)["status"] == "CONFIRMED"
            and call("/notification/latest", show=False)["confirmed"] == oid
            and call("/analytics/summary", show=False)["orders"] == 1):
        break
else:
    raise TimeoutError("Order processing")
call(f"/orders/{oid}")
call("/notification/latest")
assert call("/analytics/summary") == {"orders": 1, "revenue": item["price"]}
print("E2E PASS")
