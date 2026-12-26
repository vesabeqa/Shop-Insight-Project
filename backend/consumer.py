import json
import logging
import time

from confluent_kafka import Consumer
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from backend.database import SessionLocal
from backend.kafka_utils import BOOTSTRAP, TOPIC, ensure_topic
from backend.models import ProcessedEvent, User
from backend.schemas import SaleCreate, SaleItemCreate
from backend.services.sales import SaleError, create_sale

import os

GROUP_ID = os.getenv("SALES_CONSUMER_GROUP", "sales-consumer")
MAX_PAYLOAD_CHARS = 5000

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("sales-consumer")


class SaleEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    business_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    items: list[SaleItemCreate] = Field(min_length=1, max_length=100)


def reject(event_id, business_id, reason: str, raw: bytes) -> None:
    payload = raw.decode("utf-8", errors="replace")[:MAX_PAYLOAD_CHARS]
    with SessionLocal() as db:
        db.execute(
            text(
                "INSERT INTO rejected_events (event_id, business_id, reason, payload) "
                "VALUES (:event_id, :business_id, :reason, :payload)"
            ),
            {
                "event_id": event_id,
                "business_id": business_id,
                "reason": reason[:500],
                "payload": payload,
            },
        )
        db.commit()
    log.warning("REJECTED %s: %s", event_id or "(no id)", reason[:200])


def _already_processed(db, event_id: str) -> bool:
    return (
        db.scalar(
            select(ProcessedEvent.id).where(ProcessedEvent.event_id == event_id)
        )
        is not None
    )


def handle(raw: bytes) -> str:
    """Process one message. Returns 'processed', 'duplicate' or 'rejected'."""
    # 1. It must be valid JSON
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        reject(None, None, "invalid_json", raw)
        return "rejected"

    # 2. It must have the required fields with valid values
    try:
        event = SaleEvent.model_validate(data)
    except ValidationError as exc:
        reason = "invalid_event: " + "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        event_id = data.get("event_id") if isinstance(data, dict) else None
        business_id = data.get("business_id") if isinstance(data, dict) else None
        reject(
            str(event_id)[:100] if event_id else None,
            business_id if isinstance(business_id, int) else None,
            reason,
            raw,
        )
        return "rejected"

    with SessionLocal() as db:
        # 3. Repeated events are ignored
        if _already_processed(db, event.event_id):
            log.info("DUPLICATE %s ignored", event.event_id)
            return "duplicate"

        # 4. The user must exist and belong to the business of the event
        user = db.get(User, event.user_id)
        if user is None or user.business_id != event.business_id:
            reject(event.event_id, event.business_id, "unknown_user", raw)
            return "rejected"

        # 5. The sale follows the same rules as the API
        try:
            sale = create_sale(
                db,
                user,
                SaleCreate(items=event.items),
                event_id=event.event_id,
            )
        except SaleError as exc:
            if _already_processed(db, event.event_id):  # lost a race
                log.info("DUPLICATE %s ignored", event.event_id)
                return "duplicate"
            detail = (
                exc.detail
                if isinstance(exc.detail, str)
                else json.dumps(exc.detail, default=str)
            )
            reject(
                event.event_id,
                event.business_id,
                f"business_rule {exc.status_code}: {detail}",
                raw,
            )
            return "rejected"

        log.info(
            "PROCESSED %s -> sale %s (total %s)",
            event.event_id,
            sale.id,
            sale.total_amount,
        )
        return "processed"


def main() -> None:
    ensure_topic(log)

    consumer = Consumer(
        {
            "bootstrap.servers": BOOTSTRAP,
            "group.id": GROUP_ID,
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([TOPIC])
    log.info("Consumer started: topic '%s', group '%s'", TOPIC, GROUP_ID)

    counts = {"processed": 0, "duplicate": 0, "rejected": 0}

    while True:
        message = consumer.poll(1.0)
        if message is None:
            continue
        if message.error():
            log.warning("Kafka: %s", message.error())
            continue

        raw = message.value() or b""

        while True:
            try:
                outcome = handle(raw)
                break
            except OperationalError:
                # database not reachable: wait and try the same message again
                log.error("Database not reachable. Retrying in 5 seconds")
                time.sleep(5)
            except Exception:
                # never let one bad message stop the stream
                log.exception("Unexpected error. The event is stored as rejected")
                try:
                    reject(None, None, "internal_error", raw)
                except Exception:
                    log.exception("Could not store the rejected event")
                outcome = "rejected"
                break

        counts[outcome] += 1
        consumer.commit(message=message, asynchronous=False)
        log.info("Totals: %s", counts)


if __name__ == "__main__":
    main()