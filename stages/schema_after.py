import logging
from datetime import datetime
from decimal import Decimal
from typing import AsyncGenerator
import strawberry
from strawberry.types import Info
from strawberry.dataloader import DataLoader
from graphql import GraphQLError
from app import db, services, events

OrderStatus = strawberry.enum(db.OrderStatus)

@strawberry.type
class Restaurant:
    id: strawberry.ID
    name: str
    address: str

    @strawberry.field
    async def dishes(self) -> list['Dish']:
        return [to_dish(row) for row in await db.list_dishes(int(self.id))]

@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: Decimal
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        return to_restaurant(await info.context['restaurants'].load(self.restaurant_id))

@strawberry.type
class OrderItem:
    dish_id: strawberry.Private[int]
    quantity: int
    price: Decimal

    @strawberry.field
    async def dish(self, info: Info) -> Dish:
        return to_dish(await info.context['dishes'].load(self.dish_id))

    @strawberry.field
    def amount(self) -> Decimal:
        return self.quantity * self.price

@strawberry.type
class Order:
    id: strawberry.ID
    status: OrderStatus
    total: Decimal
    created_at: datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        return to_restaurant(await info.context['restaurants'].load(self.restaurant_id))

    @strawberry.field
    async def items(self, info: Info) -> list[OrderItem]:
        rows = await info.context['items'].load(int(self.id))
        return [to_item(row) for row in rows]


def to_restaurant(row):
    return Restaurant(id=strawberry.ID(str(row.id)), name=row.name, address=row.address)


def to_dish(row):
    return Dish(id=strawberry.ID(str(row.id)), name=row.name, price=row.price, restaurant_id=row.restaurant_id)


def to_item(row):
    return OrderItem(dish_id=row.dish_id, quantity=row.quantity, price=row.price)


def to_order(row):
    return Order(id=strawberry.ID(str(row.id)), status=row.status, total=row.total,
                 created_at=row.created_at, customer_name=row.customer_name,
                 delivery_address=row.delivery_address, cancel_reason=row.cancel_reason,
                 restaurant_id=row.restaurant_id)

@strawberry.input
class CreateOrderItemInput:
    dish_id: strawberry.ID
    quantity: int

@strawberry.input
class CreateOrderInput:
    restaurant_id: strawberry.ID
    customer_name: str
    delivery_address: str
    items: list[CreateOrderItemInput]

@strawberry.type
class Query:
    @strawberry.field
    async def order(self, id: strawberry.ID) -> Order | None:
        row = await db.get_order(int(id))
        return to_order(row) if row else None

    @strawberry.field
    async def orders(self, status: OrderStatus | None = None) -> list[Order]:
        return [to_order(row) for row in await db.list_orders(status)]

    @strawberry.field
    async def restaurants(self) -> list[Restaurant]:
        return [to_restaurant(row) for row in await db.list_restaurants()]

ERROR_CODES = {
    services.NotFound: 'NOT_FOUND',
    services.TransitionNotAllowed: 'TRANSITION_NOT_ALLOWED',
    services.OrderValidationError: 'VALIDATION_ERROR',
}

async def call(operation):
    try:
        return await operation
    except tuple(ERROR_CODES) as exc:
        raise GraphQLError(str(exc), extensions={'code': ERROR_CODES[type(exc)]})
    except Exception:
        logging.getLogger(__name__).exception('Ошибка операции')
        raise GraphQLError('Internal error', extensions={'code': 'INTERNAL_ERROR'})

@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_order(self, input: CreateOrderInput) -> Order | None:
        row = await call(services.create_order(int(input.restaurant_id), input.customer_name,
                         input.delivery_address, [(int(i.dish_id), i.quantity) for i in input.items]))
        return to_order(row)

    @strawberry.mutation
    async def accept_order(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.accept(int(id))))

    @strawberry.mutation
    async def mark_order_ready(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_ready(int(id))))

    @strawberry.mutation
    async def mark_order_delivered(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_delivered(int(id))))

    @strawberry.mutation
    async def cancel_order(self, id: strawberry.ID, reason: str) -> Order | None:
        return to_order(await call(services.cancel(int(id), reason)))

async def load_restaurants(ids):
    rows = await db.get_restaurants(ids)
    return [rows.get(id) for id in ids]

async def load_dishes(ids):
    rows = await db.get_dishes(ids)
    return [rows.get(id) for id in ids]

async def load_items(ids):
    rows = await db.get_items_by_orders(ids)
    return [rows.get(id, []) for id in ids]

async def get_context():
    return {'restaurants': DataLoader(load_fn=load_restaurants),
            'dishes': DataLoader(load_fn=load_dishes),
            'items': DataLoader(load_fn=load_items)}

@strawberry.type
class Subscription:
    @strawberry.subscription
    async def order_status_changed(self, order_id: strawberry.ID) -> AsyncGenerator[Order | None, None]:
        id = int(order_id)
        queue = events.subscribe(id)
        try:
            row = await db.get_order(id)
            if row is None:
                raise GraphQLError('Заказ не найден', extensions={'code': 'NOT_FOUND'})
            order = to_order(row)
            yield order
            while order.status not in (OrderStatus.DELIVERED, OrderStatus.CANCELLED):
                event = await queue.get()
                order = to_order(await db.get_order(id))
                order.status = event.status
                yield order
        finally:
            events.unsubscribe(id, queue)

schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)
