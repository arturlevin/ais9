import json

import aio_pika as mq
from opentelemetry import propagate, trace

# У каждого получателя своя очередь, поэтому событие получат оба подписчика.
topics = {"payment": "OrderCreated", "order": "PaymentCompleted",
          "analytics": "OrderConfirmed", "notification": "OrderConfirmed"}


async def publish(topic, data):
    headers = {}
    propagate.inject(headers)
    message = mq.Message(json.dumps(data).encode(), headers=headers,
                         delivery_mode=mq.DeliveryMode.PERSISTENT)
    await exchange.publish(message, routing_key=topic)


async def subscribe(service, db):
    global exchange
    connection = await mq.connect_robust("amqp://guest:guest@rabbit/")
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=10)
    exchange = await channel.declare_exchange("shop", durable=True)
    for name, topic in topics.items():
        queue = await channel.declare_queue(name, durable=True)
        await queue.bind(exchange, topic)
        if name == service:
            inbox = queue

    async def receive(message):
        # Подтверждаем доставку только после записи и публикации следующего события.
        async with message.process(requeue=True):
            data = json.loads(message.body)
            oid, amount, login = data["id"], data["amount"], data["login"]
            ctx = propagate.extract(message.headers)
            with trace.get_tracer(service).start_as_current_span(message.routing_key, context=ctx):
                if service == "payment":
                    await db.execute("INSERT INTO payments VALUES ($1,$2) ON CONFLICT DO NOTHING", oid, amount)
                    await publish("PaymentCompleted", data)
                elif service == "order":
                    await db.execute("UPDATE orders SET status='CONFIRMED' WHERE id=$1", oid)
                    await publish("OrderConfirmed", data)
                elif service == "analytics":
                    await db.execute("INSERT INTO sales VALUES ($1,$2,$3) ON CONFLICT DO NOTHING", oid, login, amount)
                else:
                    await db.execute("INSERT INTO notices VALUES ($1,$2) ON CONFLICT DO NOTHING", oid, login)
                print("AIS9", service, message.routing_key, oid, flush=True)

    await inbox.consume(receive)
    return connection
