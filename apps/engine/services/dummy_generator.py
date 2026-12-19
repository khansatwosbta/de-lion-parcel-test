import random
import uuid
from datetime import timedelta

from faker import Faker
from loguru import logger

from engine.services.config import EngineSettings
from engine.services.db import get_source_connection, init_databases, utc_now

STATUS_FLOW = ["CREATED", "PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "DONE"]
POS_CODES = [
    "CGK-POS-01",
    "CGK-POS-02",
    "SUB-POS-01",
    "BDG-POS-01",
    "DPS-POS-01",
    "MDN-POS-01",
    "SMG-POS-01",
    "UPG-POS-01",
    "JOG-POS-01",
    "BPN-POS-01",
]


def _make_receipt_id(ts_prefix: str) -> str:
    return f"LP-{ts_prefix}-{uuid.uuid4().hex[:8].upper()}"


def seed_initial_data(
    settings: EngineSettings,
    count: int | None = None,
    if_empty: bool = False,
) -> dict[str, int]:
    init_databases(settings)
    with get_source_connection(settings) as conn:
        if if_empty:
            existing = conn.execute("SELECT COUNT(*) AS cnt FROM public.retail_transactions").fetchone()
            if existing and existing["cnt"] > 0:
                logger.info(f"Skipping seed: retail_transactions already has {existing['cnt']} rows")
                return {"inserted": 0, "soft_deleted": 0, "existing": int(existing["cnt"])}

        total = count if count is not None else settings.seed_count
        fake = Faker("id_ID")
        now = utc_now()
        rows = []

        for _ in range(total):
            created_dt = now - timedelta(hours=random.randint(1, 72), minutes=random.randint(0, 59))
            status = random.choices(STATUS_FLOW, weights=[15, 15, 25, 15, 10, 20], k=1)[0]
            updated_dt = min(
                created_dt + timedelta(minutes=random.randint(5, 180)),
                now - timedelta(minutes=2),
            )
            deleted_dt = None
            if status == "DONE" and random.random() < 0.4:
                deleted_dt = min(
                    updated_dt + timedelta(minutes=random.randint(1, 60)),
                    now - timedelta(seconds=30),
                )

            origin, destination = random.sample(POS_CODES, 2)
            rows.append(
                (
                    _make_receipt_id(created_dt.strftime("%Y%m%d")),
                    f"CUST-{fake.random_int(min=10000, max=99999)}",
                    status,
                    origin,
                    destination,
                    created_dt,
                    updated_dt,
                    deleted_dt,
                )
            )

        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO public.retail_transactions (
                    id, customer_id, last_status, pos_origin, pos_destination,
                    created_at, updated_at, deleted_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )
        conn.commit()

    soft_deleted = sum(1 for r in rows if r[7] is not None)
    logger.info(f"Seeded {len(rows)} retail_transactions ({soft_deleted} already soft-deleted)")
    return {"inserted": len(rows), "soft_deleted": soft_deleted}


def simulate_hourly_changes(
    settings: EngineSettings,
    new_count: int = 20,
    update_count: int = 15,
    soft_delete_count: int = 10,
) -> dict[str, int]:
    init_databases(settings)
    fake = Faker("id_ID")
    now = utc_now()

    with get_source_connection(settings) as conn:
        new_rows = []
        for _ in range(new_count):
            origin, destination = random.sample(POS_CODES, 2)
            new_rows.append(
                (
                    _make_receipt_id(now.strftime("%Y%m%d")),
                    f"CUST-{fake.random_int(min=10000, max=99999)}",
                    "CREATED",
                    origin,
                    destination,
                    now,
                    now,
                    None,
                )
            )

        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO public.retail_transactions (
                    id, customer_id, last_status, pos_origin, pos_destination,
                    created_at, updated_at, deleted_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                new_rows,
            )

            candidates = cur.execute(
                """
                SELECT id, last_status FROM public.retail_transactions
                WHERE deleted_at IS NULL AND last_status != 'DONE'
                ORDER BY RANDOM()
                LIMIT %s
                """,
                (update_count,),
            ).fetchall()

            updated = 0
            for row in candidates:
                idx = STATUS_FLOW.index(row["last_status"])
                next_status = STATUS_FLOW[min(idx + 1, len(STATUS_FLOW) - 1)]
                cur.execute(
                    "UPDATE public.retail_transactions SET last_status = %s, updated_at = %s WHERE id = %s",
                    (next_status, now, row["id"]),
                )
                updated += 1

            done_candidates = cur.execute(
                """
                SELECT id FROM public.retail_transactions
                WHERE last_status = 'DONE' AND deleted_at IS NULL
                ORDER BY RANDOM()
                LIMIT %s
                """,
                (soft_delete_count,),
            ).fetchall()

            soft_deleted = 0
            for i, row in enumerate(done_candidates):
                if i % 2 == 0:
                    cur.execute(
                        "UPDATE public.retail_transactions SET deleted_at = %s, updated_at = %s WHERE id = %s",
                        (now, now, row["id"]),
                    )
                else:
                    cur.execute(
                        "UPDATE public.retail_transactions SET deleted_at = %s WHERE id = %s",
                        (now, row["id"]),
                    )
                soft_deleted += 1

        conn.commit()

    stats = {"inserted": len(new_rows), "updated": updated, "soft_deleted": soft_deleted}
    logger.info(f"Simulated source changes: {stats}")
    return stats
