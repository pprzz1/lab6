import asyncio
from decimal import Decimal
from app import db, services

async def main():
    await db.create_tables()
    if await db.list_restaurants():
        return
    async with db.Session() as session:
        for i in range(1, 6):
            restaurant = db.Restaurant(name=f'Ресторан {i}', address=f'Улица Ленина, {i}')
            session.add(restaurant)
            await session.flush()
            for j in range(1, 11):
                session.add(db.Dish(restaurant_id=restaurant.id, name=f'Блюдо {j}', price=Decimal(100 + j * 50)))
        await session.commit()
    restaurants = await db.list_restaurants()
    for i in range(100):
        restaurant = restaurants[i % 5]
        dishes = await db.list_dishes(restaurant.id)
        order = await services.create_order(restaurant.id, f'Клиент {i+1}', f'Улица Мира, {i+1}',
                                           [(dishes[0].id, 1), (dishes[1].id, 2)])
        state = i // 5 % 5
        if state in (1, 2, 3):
            await services.accept(order.id)
        if state in (2, 3):
            await services.mark_ready(order.id)
        if state == 3:
            await services.mark_delivered(order.id)
        if state == 4:
            await services.cancel(order.id, 'Клиент отменил заказ')
    await db.engine.dispose()

if __name__ == '__main__':
    asyncio.run(main())
