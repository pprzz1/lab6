from datetime import datetime, timezone
from decimal import Decimal
from app import db, events
from app.db import OrderStatus as S

class NotFound(Exception):
    pass

class TransitionNotAllowed(Exception):
    pass

class OrderValidationError(Exception):
    pass

async def create_order(restaurant_id, customer_name, delivery_address, items):
    if not 1 <= len(items) <= 10:
        raise OrderValidationError('Количество позиций должно быть от 1 до 10')
    if not customer_name.strip() or not delivery_address.strip():
        raise OrderValidationError('Укажите имя и адрес доставки')
    async with db.Session() as session:
        if await session.get(db.Restaurant, restaurant_id) is None:
            raise NotFound('Ресторан не найден')
        seen = set()
        total = Decimal('0.00')
        positions = []
        for dish_id, quantity in items:
            if dish_id in seen:
                raise OrderValidationError('Блюдо повторяется')
            seen.add(dish_id)
            if not 1 <= quantity <= 20:
                raise OrderValidationError('Количество порций должно быть от 1 до 20')
            dish = await session.get(db.Dish, dish_id)
            if dish is None:
                raise NotFound('Блюдо не найдено')
            if dish.restaurant_id != restaurant_id:
                raise OrderValidationError('Блюдо принадлежит другому ресторану')
            total += dish.price * quantity
            positions.append((dish_id, quantity, dish.price))
        order = db.Order(restaurant_id=restaurant_id, customer_name=customer_name,
                         delivery_address=delivery_address, status=S.CREATED,
                         cancel_reason=None, total=total, created_at=datetime.now(timezone.utc))
        session.add(order)
        await session.flush()
        for dish_id, quantity, price in positions:
            session.add(db.OrderItem(order_id=order.id, dish_id=dish_id, quantity=quantity, price=price))
        await session.commit()
    events.publish(events.OrderStatusChanged(order.id, order.status))
    return order

async def transition(order_id, event, allowed, target, reason=None):
    async with db.Session() as session:
        order = await session.get(db.Order, order_id, with_for_update=True)
        if order is None:
            raise NotFound('Заказ не найден')
        if order.status not in allowed:
            raise TransitionNotAllowed(f'Событие {event} недопустимо в состоянии {order.status.value}')
        if target == S.CANCELLED and not 3 <= len(reason) <= 200:
            raise OrderValidationError('Длина причины отмены должна быть от 3 до 200 символов')
        order.status = target
        order.cancel_reason = reason
        await session.commit()
    events.publish(events.OrderStatusChanged(order.id, order.status))
    return order

async def accept(order_id):
    return await transition(order_id, 'accept', [S.CREATED], S.ACCEPTED)

async def mark_ready(order_id):
    return await transition(order_id, 'mark_ready', [S.ACCEPTED], S.READY)

async def mark_delivered(order_id):
    return await transition(order_id, 'mark_delivered', [S.READY], S.DELIVERED)

async def cancel(order_id, reason):
    return await transition(order_id, 'cancel', [S.CREATED, S.ACCEPTED], S.CANCELLED, reason)
