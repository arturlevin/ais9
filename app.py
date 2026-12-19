import asyncio
import hashlib
import hmac
import os
from pathlib import Path
from contextlib import asynccontextmanager
from itertools import count
from time import time, perf_counter

import asyncpg
import httpx
import jwt
from fastapi import FastAPI, Request, HTTPException, Response
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Histogram, generate_latest

import events

node = os.environ["SERVICE"]
role = node.split("-")[0]
# Приоритет у локального .env, после клонирования ключи создаёт init-keys.
def setting(name):
    return os.getenv(name) or (Path("/keys") / name).read_text().strip()


secret = setting("JWT_SECRET")
consul = "http://consul:8500/v1"
provider = TracerProvider(resource=Resource.create({"service.name": node}))
provider.add_span_processor(BatchSpanProcessor(
    OTLPSpanExporter(endpoint="http://jaeger:4318/v1/traces"), schedule_delay_millis=1000))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer(node)
duration = Histogram("shop_seconds", "HTTP", ["route"])
errors = Counter("shop_errors", "HTTP errors")
routes = {}
turn = count()


async def discover():
    # Обновляем адреса в фоне, чтобы не обращаться в Consul на каждый запрос.
    while True:
        try:
            for name in ("catalog", "auth", "order", "analytics", "notification"):
                result = await client.get(f"{consul}/health/service/{name}?passing=true")
                routes[name] = [r["Service"]["Address"] for r in result.json()]
        except httpx.HTTPError:
            pass
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    global db, client
    async with httpx.AsyncClient(timeout=5) as client:
        if role != "gateway":
            db = await asyncpg.create_pool(host="postgres", user="postgres", min_size=1,
                                          password=setting("POSTGRES_PASSWORD"))
        if role in events.topics:
            broker = await events.subscribe(role, db)
        result = await client.put(consul + "/agent/service/register", json={
            "ID": node, "Name": role, "Address": node, "Port": 8000,
            "Check": {"HTTP": f"http://{node}:8000/health", "Interval": "2s", "Timeout": "1s"}})
        result.raise_for_status()
        if role == "gateway":
            task = asyncio.create_task(discover())
        yield
        if role == "gateway":
            task.cancel()
        else:
            if role in events.topics:
                await broker.close()
            await db.close()
        provider.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health():
    return {"ok": role}


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type="text/plain")


async def proxy(req, path):
    target = "order" if path.startswith("orders") else path.split("/")[0]
    headers = {"Content-Type": "application/json"}
    if path not in ("auth/login", "auth/register"):
        try:
            token = req.headers.get("authorization", "").removeprefix("Bearer ")
            headers["user"] = jwt.decode(token, secret, algorithms=["HS256"])["sub"]
        except jwt.InvalidTokenError:
            raise HTTPException(401, "Invalid token")
    headers["Idempotency-Key"] = req.headers.get("Idempotency-Key", "")
    propagate.inject(headers)
    hosts = routes.get(target, [])
    # При отказе повторяем чтение на следующем экземпляре каталога.
    start = next(turn) if target == "catalog" else 0
    for i in range(len(hosts)):
        host = hosts[(start+i) % len(hosts)]
        try:
            r = await client.request(req.method, f"http://{host}:8000/{path}",
                                     content=await req.body(), headers=headers)
            if r.status_code >= 500 and target == "catalog":
                continue
            return Response(r.content, r.status_code, {"X-Instance": host}, "application/json")
        except httpx.RequestError:
            continue
    raise HTTPException(503, "Service unavailable")


async def auth(path, data):
    login, password = data.get("login"), data.get("password")
    if not login or not password:
        raise HTTPException(400)
    row = await db.fetchrow("SELECT * FROM users WHERE login=$1", login)
    salt = row["salt"] if row else os.urandom(16)
    digest = await asyncio.to_thread(hashlib.pbkdf2_hmac, "sha256", password.encode(), salt, 100000)
    if path == "auth/register":
        result = await db.execute("INSERT INTO users VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                                  login, salt, digest)
        if result.endswith("0"):
            raise HTTPException(409)
        return {"login": login}
    if not row or not hmac.compare_digest(row["digest"], digest):
        raise HTTPException(401)
    return {"token": jwt.encode({"sub": login, "exp": int(time())+3600}, secret, algorithm="HS256")}


async def create_order(req, user):
    key = req.headers.get("Idempotency-Key")
    product = (await req.json()).get("product")
    if not key or not isinstance(product, int):
        raise HTTPException(400)
    # Повтор запроса возвращает прежний номер заказа.
    row = await db.fetchrow("""
        INSERT INTO orders(login,request_key,product,amount)
        SELECT $1,$2,id,price FROM products WHERE id=$3
        ON CONFLICT(login,request_key) DO UPDATE SET request_key=excluded.request_key
        RETURNING id,status,amount,product""", user, key, product)
    if not row:
        raise HTTPException(404)
    if row["product"] != product:
        raise HTTPException(409)
    if row["status"] == "PENDING":
        await events.publish("OrderCreated", dict(id=row["id"], amount=row["amount"], login=user))
    return dict(row)


async def handle(req, path):
    if role == "gateway":
        return await proxy(req, path)
    user = req.headers.get("user")
    if req.method == "POST":
        if role == "auth" and path in ("auth/register", "auth/login"):
            return await auth(path, await req.json())
        if role == "order" and path == "orders":
            return await create_order(req, user)
    elif role == "catalog" and path == "catalog/products":
        return [dict(r) for r in await db.fetch("SELECT * FROM products ORDER BY id")]
    elif role == "order" and path.startswith("orders/") and path[7:].isdigit():
        row = await db.fetchrow("SELECT id,status FROM orders WHERE id=$1 AND login=$2",
                                int(path[7:]), user)
        if row:
            return dict(row)
    elif role == "analytics" and path == "analytics/summary":
        return dict(await db.fetchrow("SELECT count(*) AS orders, coalesce(sum(amount),0) AS revenue FROM sales WHERE login=$1", user))
    elif role == "notification" and path == "notification/latest":
        return {"confirmed": await db.fetchval("SELECT max(id) FROM notices WHERE login=$1", user)}
    raise HTTPException(404)


@app.api_route("/{path:path}", methods=["GET", "POST"])
async def dispatch(req: Request, path: str):
    route = "orders/{id}" if path.startswith("orders/") else path
    start = perf_counter()
    with tracer.start_as_current_span(route, context=propagate.extract(req.headers)):
        try:
            result = await handle(req, path)
            if isinstance(result, Response) and result.status_code >= 400:
                errors.inc()
            return result
        except Exception:
            errors.inc()
            raise
        finally:
            duration.labels(route).observe(perf_counter()-start)

