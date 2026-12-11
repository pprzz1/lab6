import os
from enum import Enum
from datetime import datetime
from decimal import Decimal
from sqlalchemy import ForeignKey, Numeric, DateTime, select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

engine = create_async_engine(os.environ['DATABASE_URL'], echo=True)
Session = async_sessionmaker(engine, expire_on_commit=False)

class OrderStatus(str, Enum):
    CREATED = 'CREATED'
    ACCEPTED = 'ACCEPTED'
    READY = 'READY'
    DELIVERED = 'DELIVERED'
    CANCELLED = 'CANCELLED'

class Base(DeclarativeBase):
    pass

class Restaurant(Base):
    __tablename__ = 'restaurants'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    address: Mapped[str]

class Dish(Base):
    __tablename__ = 'dishes'
    id: Mapped[int] = mapped_column(primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey('restaurants.id'))
    name: Mapped[str]
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))

class Order(Base):
    __tablename__ = 'orders'
    id: Mapped[int] = mapped_column(primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey('restaurants.id'))
    customer_name: Mapped[str]
    delivery_address: Mapped[str]
    status: Mapped[OrderStatus]
    cancel_reason: Mapped[str | None]
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class OrderItem(Base):
    __tablename__ = 'order_items'
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id'), primary_key=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey('dishes.id'), primary_key=True)
    quantity: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))

async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

async def get_restaurant(id):
    async with Session() as session:
        return await session.get(Restaurant, id)

async def get_dish(id):
    async with Session() as session:
        return await session.get(Dish, id)

async def get_order(id):
    async with Session() as session:
        return await session.get(Order, id)

async def get_items(order_id):
    async with Session() as session:
        return list(await session.scalars(select(OrderItem).where(OrderItem.order_id == order_id)))

async def list_dishes(restaurant_id):
    async with Session() as session:
        return list(await session.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id)))

async def list_restaurants():
    async with Session() as session:
        return list(await session.scalars(select(Restaurant)))

async def get_restaurants(ids):
    async with Session() as session:
        rows = await session.scalars(select(Restaurant).where(Restaurant.id.in_(ids)))
        return {row.id: row for row in rows}

async def get_dishes(ids):
    async with Session() as session:
        rows = await session.scalars(select(Dish).where(Dish.id.in_(ids)))
        return {row.id: row for row in rows}

async def get_items_by_orders(order_ids):
    async with Session() as session:
        rows = await session.scalars(select(OrderItem).where(OrderItem.order_id.in_(order_ids)))
        result = {id: [] for id in order_ids}
        for row in rows:
            result[row.order_id].append(row)
        return result

async def list_orders(status=None):
    stmt = select(Order).order_by(Order.created_at.desc())
    if status is not None:
        stmt = stmt.where(Order.status == status)
    async with Session() as session:
        return list(await session.scalars(stmt))
