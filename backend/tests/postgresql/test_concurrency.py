from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.models.business import Business
from app.models.business_member import BusinessMember
from app.models.customer import Customer
from app.models.inventory import Inventory
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.order import Order
from app.models.product import Product, ProductVariant
from app.routers.customers import delete_customer
from app.routers.orders import cancel_order, confirm_order, create_order
from app.routers.products import delete_product
from app.schemas.order import OrderCreate, OrderItemCreate
from concurrency import ConcurrentTransactions, TransactionWorker, wait_for_event


pytestmark = pytest.mark.postgresql


@dataclass(frozen=True)
class Scenario:
    business_id: UUID
    member: BusinessMember


@pytest.fixture
def scenario(postgres_session_factory: sessionmaker):
    business_id = uuid4()
    user_id = uuid4()
    with postgres_session_factory() as db:
        db.add(
            Business(
                id=business_id,
                name=f"PostgreSQL integration {business_id}",
                business_type="retail",
            )
        )
        db.add(
            BusinessMember(
                id=uuid4(), business_id=business_id, user_id=user_id, role="owner"
            )
        )
        db.commit()

    result = Scenario(
        business_id=business_id,
        member=BusinessMember(
            id=uuid4(), business_id=business_id, user_id=user_id, role="owner"
        ),
    )
    yield result

    # Delete only this test's orders before its business; all other scenario
    # rows are scoped to and cascade from that business.
    with postgres_session_factory() as db:
        db.execute(delete(Order).where(Order.business_id == business_id))
        db.execute(delete(Business).where(Business.id == business_id))
        db.commit()


def add_product(
    postgres_session_factory: sessionmaker,
    scenario: Scenario,
    name: str,
    *,
    inventory_quantity: int | None = None,
) -> tuple[UUID, UUID, UUID | None]:
    product_id, variant_id = uuid4(), uuid4()
    inventory_id = uuid4() if inventory_quantity is not None else None
    with postgres_session_factory() as db:
        db.add(
            Product(
                id=product_id,
                business_id=scenario.business_id,
                name=name,
                is_active=True,
            )
        )
        db.add(
            ProductVariant(
                id=variant_id,
                product_id=product_id,
                name="Standard",
                price=Decimal("2.00"),
            )
        )
        if inventory_id is not None:
            db.add(
                Inventory(
                    id=inventory_id,
                    variant_id=variant_id,
                    quantity=inventory_quantity,
                )
            )
        db.commit()
    return product_id, variant_id, inventory_id


def add_customer(postgres_session_factory: sessionmaker, scenario: Scenario) -> UUID:
    customer_id = uuid4()
    with postgres_session_factory() as db:
        db.add(
            Customer(
                id=customer_id,
                business_id=scenario.business_id,
                name="Concurrency customer",
                phone=customer_phone(customer_id),
            )
        )
        db.commit()
    return customer_id


def customer_phone(customer_id: UUID) -> str:
    return f"pg-{customer_id.hex[:20]}"


def order_data(
    variant_ids: list[UUID], *, quantity: int = 1, customer_id: UUID | None = None
) -> OrderCreate:
    return OrderCreate(
        customer_id=customer_id,
        customer_name=None if customer_id else "Guest customer",
        payment_method="cash",
        items=[
            OrderItemCreate(variant_id=variant_id, quantity=quantity)
            for variant_id in variant_ids
        ],
    )


def capture_http(operation):
    try:
        return "ok", operation()
    except HTTPException as error:
        return "http", error.status_code


def assert_ok(result):
    assert result[0] == "ok", result
    return result[1]


def assert_http(result, status_code: int):
    assert result == ("http", status_code)


def start_gated(
    transactions: ConcurrentTransactions,
    name: str,
    operation,
    statement_fragment: str,
):
    armed = Event()
    gates = []

    def run(db, _worker: TransactionWorker):
        gates.append(transactions.pause_after_statement(db, statement_fragment))
        armed.set()
        return capture_http(lambda: operation(db))

    worker = transactions.start(name, run)
    wait_for_event(armed, f"{name} lock gate setup")
    gate = gates[0]
    wait_for_event(gate.acquired, f"{name} lock acquisition")
    return worker, gate


@pytest.mark.parametrize("lock_winner", ["order", "archive"])
def test_product_archive_and_order_creation_serialize(
    postgres_session_factory, scenario, lock_winner
):
    product_id, variant_id, _ = add_product(
        postgres_session_factory, scenario, "Archive race"
    )
    operations = {
        "order": lambda db: create_order(
            order_data([variant_id]), scenario.member, db
        ),
        "archive": lambda db: delete_product(product_id, scenario.member, db),
    }
    loser_name = "archive" if lock_winner == "order" else "order"

    with ConcurrentTransactions(postgres_session_factory) as transactions:
        winner, gate = start_gated(
            transactions,
            f"archive-order-{lock_winner}-winner",
            operations[lock_winner],
            "FOR UPDATE OF products",
        )
        loser = transactions.start(
            f"archive-order-{lock_winner}-loser",
            lambda db, _worker: capture_http(lambda: operations[loser_name](db)),
        )
        transactions.wait_for_lock_contention(loser)
        gate.release.set()
        winner_result, loser_result = winner.join(), loser.join()

    assert_ok(winner_result)
    if lock_winner == "order":
        assert_ok(loser_result)
        expected_order_count = 1
    else:
        assert_http(loser_result, 404)
        expected_order_count = 0

    with postgres_session_factory() as db:
        product = db.get(Product, product_id)
        orders = db.scalars(
            select(Order).where(Order.business_id == scenario.business_id)
        ).all()
        assert product is not None and not product.is_active
        assert len(orders) == expected_order_count


def seed_order(
    postgres_session_factory: sessionmaker,
    scenario: Scenario,
    variant_ids: list[UUID],
    *,
    quantity: int,
) -> UUID:
    with postgres_session_factory() as db:
        return create_order(
            order_data(variant_ids, quantity=quantity), scenario.member, db
        ).id


def test_two_order_confirmations_serialize_stock_deduction(
    postgres_session_factory, scenario
):
    _, variant_id, inventory_id = add_product(
        postgres_session_factory,
        scenario,
        "Competing stock",
        inventory_quantity=5,
    )
    first_id = seed_order(postgres_session_factory, scenario, [variant_id], quantity=4)
    second_id = seed_order(postgres_session_factory, scenario, [variant_id], quantity=4)

    with ConcurrentTransactions(postgres_session_factory) as transactions:
        first, gate = start_gated(
            transactions,
            "confirm-first-order",
            lambda db: confirm_order(first_id, scenario.member, db),
            "FOR UPDATE OF product_variants",
        )
        second = transactions.start(
            "confirm-second-order",
            lambda db, _worker: capture_http(
                lambda: confirm_order(second_id, scenario.member, db)
            ),
        )
        transactions.wait_for_lock_contention(second)
        gate.release.set()
        outcomes = [first.join(), second.join()]

    successes = [result for result in outcomes if result[0] == "ok"]
    assert len(successes) == 1
    assert outcomes.count(("http", 409)) == 1

    with postgres_session_factory() as db:
        inventory = db.get(Inventory, inventory_id)
        orders = db.scalars(
            select(Order).where(Order.business_id == scenario.business_id)
        ).all()
        adjustments = db.scalars(
            select(InventoryAdjustment).where(
                InventoryAdjustment.inventory_id == inventory_id
            )
        ).all()
        assert inventory is not None and inventory.quantity == 1
        assert sorted(order.status for order in orders) == ["confirmed", "pending"]
        assert len(adjustments) == 1
        assert (adjustments[0].quantity_before, adjustments[0].quantity_after) == (5, 1)
        assert adjustments[0].quantity_delta == -4
        assert adjustments[0].order_id == successes[0][1].id


@pytest.mark.parametrize("lock_winner", ["confirm", "cancel"])
def test_order_confirmation_and_cancellation_serialize(
    postgres_session_factory, scenario, lock_winner
):
    _, variant_id, inventory_id = add_product(
        postgres_session_factory,
        scenario,
        "Confirm cancel stock",
        inventory_quantity=5,
    )
    order_id = seed_order(postgres_session_factory, scenario, [variant_id], quantity=2)
    operations = {
        "confirm": lambda db: confirm_order(order_id, scenario.member, db),
        "cancel": lambda db: cancel_order(order_id, scenario.member, db),
    }
    loser_name = "cancel" if lock_winner == "confirm" else "confirm"

    with ConcurrentTransactions(postgres_session_factory) as transactions:
        winner, gate = start_gated(
            transactions,
            f"confirm-cancel-{lock_winner}-winner",
            operations[lock_winner],
            "FOR UPDATE OF orders",
        )
        loser = transactions.start(
            f"confirm-cancel-{lock_winner}-loser",
            lambda db, _worker: capture_http(lambda: operations[loser_name](db)),
        )
        transactions.wait_for_lock_contention(loser)
        gate.release.set()
        winner_result, loser_result = winner.join(), loser.join()

    assert_ok(winner_result)
    if lock_winner == "confirm":
        assert_ok(loser_result)
    else:
        assert_http(loser_result, 409)

    with postgres_session_factory() as db:
        order = db.get(Order, order_id)
        inventory = db.get(Inventory, inventory_id)
        adjustments = db.scalars(
            select(InventoryAdjustment).where(
                InventoryAdjustment.order_id == order_id
            )
        ).all()
        assert order is not None and order.status == "cancelled"
        assert inventory is not None and inventory.quantity == 5
        if lock_winner == "confirm":
            assert {adjustment.reason for adjustment in adjustments} == {
                "Order confirmation",
                "Order cancellation",
            }
            assert sorted(adjustment.quantity_delta for adjustment in adjustments) == [
                -2,
                2,
            ]
        else:
            assert adjustments == []


@pytest.mark.parametrize("lock_winner", ["create", "delete"])
def test_customer_deletion_and_order_creation_serialize(
    postgres_session_factory, scenario, lock_winner
):
    _, variant_id, _ = add_product(
        postgres_session_factory, scenario, "Customer race product"
    )
    customer_id = add_customer(postgres_session_factory, scenario)
    registered_order = order_data([variant_id], customer_id=customer_id)
    operations = {
        "create": lambda db: create_order(registered_order, scenario.member, db),
        "delete": lambda db: delete_customer(customer_id, scenario.member, db),
    }
    loser_name = "delete" if lock_winner == "create" else "create"
    statement_fragment = (
        "FOR UPDATE OF customers"
        if lock_winner == "create"
        else "DELETE FROM public.customers"
    )

    with ConcurrentTransactions(postgres_session_factory) as transactions:
        winner, gate = start_gated(
            transactions,
            f"customer-order-{lock_winner}-winner",
            operations[lock_winner],
            statement_fragment,
        )
        loser = transactions.start(
            f"customer-order-{lock_winner}-loser",
            lambda db, _worker: capture_http(lambda: operations[loser_name](db)),
        )
        transactions.wait_for_lock_contention(loser)
        gate.release.set()
        winner_result, loser_result = winner.join(), loser.join()

    assert_ok(winner_result)
    if lock_winner == "create":
        assert_ok(loser_result)
        expected_order_count = 1
    else:
        assert_http(loser_result, 404)
        expected_order_count = 0

    with postgres_session_factory() as db:
        assert db.get(Customer, customer_id) is None
        orders = db.scalars(
            select(Order).where(Order.business_id == scenario.business_id)
        ).all()
        assert len(orders) == expected_order_count
        if orders:
            assert orders[0].customer_id is None
            assert orders[0].customer_name == "Concurrency customer"
            assert orders[0].customer_phone == customer_phone(customer_id)


def test_reverse_input_order_product_locks_complete_and_confirm(
    postgres_session_factory, scenario
):
    _, first_variant_id, first_inventory_id = add_product(
        postgres_session_factory,
        scenario,
        "Reverse lock product A",
        inventory_quantity=10,
    )
    _, second_variant_id, second_inventory_id = add_product(
        postgres_session_factory,
        scenario,
        "Reverse lock product B",
        inventory_quantity=10,
    )
    ordered_ids = [first_variant_id, second_variant_id]
    reversed_ids = list(reversed(ordered_ids))

    with ConcurrentTransactions(postgres_session_factory) as transactions:
        first, gate = start_gated(
            transactions,
            "reverse-products-first-create",
            lambda db: create_order(
                order_data(ordered_ids, quantity=2), scenario.member, db
            ),
            "FOR UPDATE OF products",
        )
        second = transactions.start(
            "reverse-products-second-create",
            lambda db, _worker: capture_http(
                lambda: create_order(
                    order_data(reversed_ids, quantity=2), scenario.member, db
                )
            ),
        )
        transactions.wait_for_lock_contention(second)
        gate.release.set()
        first_order = assert_ok(first.join())
        second_order = assert_ok(second.join())

        first_confirm, confirm_gate = start_gated(
            transactions,
            "reverse-products-first-confirm",
            lambda db: confirm_order(first_order.id, scenario.member, db),
            "FOR UPDATE OF product_variants",
        )
        second_confirm = transactions.start(
            "reverse-products-second-confirm",
            lambda db, _worker: capture_http(
                lambda: confirm_order(second_order.id, scenario.member, db)
            ),
        )
        transactions.wait_for_lock_contention(second_confirm)
        confirm_gate.release.set()
        assert_ok(first_confirm.join())
        assert_ok(second_confirm.join())

    with postgres_session_factory() as db:
        orders = db.scalars(
            select(Order).where(Order.business_id == scenario.business_id)
        ).all()
        inventories = {
            inventory.id: inventory.quantity
            for inventory in db.scalars(
                select(Inventory).where(
                    Inventory.id.in_([first_inventory_id, second_inventory_id])
                )
            ).all()
        }
        adjustments = db.scalars(
            select(InventoryAdjustment).where(
                InventoryAdjustment.inventory_id.in_(
                    [first_inventory_id, second_inventory_id]
                )
            )
        ).all()
        assert len(orders) == 2
        assert {order.status for order in orders} == {"confirmed"}
        assert inventories == {first_inventory_id: 6, second_inventory_id: 6}
        assert len(adjustments) == 4
