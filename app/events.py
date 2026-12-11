import asyncio
from dataclasses import dataclass
from app.db import OrderStatus

@dataclass
class OrderStatusChanged:
    order_id: int
    status: OrderStatus

subscribers = {}

def subscribe(order_id):
    queue = asyncio.Queue()
    subscribers.setdefault(order_id, []).append(queue)
    return queue

def unsubscribe(order_id, queue):
    subscribers[order_id].remove(queue)
    if not subscribers[order_id]:
        del subscribers[order_id]

def publish(event):
    for queue in subscribers.get(event.order_id, []):
        queue.put_nowait(event)
