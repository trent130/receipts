"""Azure Event Hubs EventBus implementation.

Local mode equals cloud mode: this class implements the same protocol as
``LocalEventBus`` (publish, subscribe with consumer groups, poll and commit).
The Azure SDKs are imported lazily so the foundation installs and tests run
without them. The conformance test injects a fake SDK offline; the same suite
runs against deployed resources when credentials and SDKs exist.
"""

from __future__ import annotations

import copy
import json
import queue
import threading
from collections import defaultdict
from typing import Any

from .base import BUS_TOPICS, BusRecord

CHECKPOINT_CONTAINER = "checkpoints"


def _load_sdk() -> dict[str, Any]:
    try:
        from azure.eventhub import EventData, EventHubConsumerClient, EventHubProducerClient
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "Event Hubs support needs azure-eventhub; install the azure dependencies"
        ) from exc
    return {
        "EventData": EventData,
        "EventHubConsumerClient": EventHubConsumerClient,
        "EventHubProducerClient": EventHubProducerClient,
    }


def _load_credential() -> Any:
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "Event Hubs support needs azure-identity; install the azure dependencies"
        ) from exc
    return DefaultAzureCredential()


def _load_checkpoint_store(account_url: str, credential: Any) -> Any:
    try:
        from azure.eventhub.extensions.checkpointstoreblob import BlobCheckpointStore
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "Event Hubs checkpointing needs azure-eventhub-checkpointstoreblob"
        ) from exc
    return BlobCheckpointStore(
        blob_account_url=account_url,
        container_name=CHECKPOINT_CONTAINER,
        credential=credential,
    )


class EventHubsBus:
    """EventBus backed by one Event Hub per topic and a blob checkpoint store."""

    def __init__(
        self,
        namespace: str,
        *,
        credential: Any | None = None,
        checkpoint_store: Any | None = None,
        checkpoint_account_url: str | None = None,
        sdk: dict[str, Any] | None = None,
        starting_position: str = "-1",
    ) -> None:
        if not namespace:
            raise ValueError("Event Hubs namespace must be non-empty")
        self._namespace = namespace
        self._credential = credential
        self._sdk = sdk or _load_sdk()
        self._starting_position = starting_position
        self._checkpoint_store = checkpoint_store
        self._checkpoint_account_url = checkpoint_account_url
        self._producers: dict[str, Any] = {}
        self._subscriptions: list[EventHubsSubscription] = []
        self._lock = threading.Lock()
        self._closed = False

    @property
    def namespace(self) -> str:
        return self._namespace

    def _ensure_credential(self) -> Any:
        if self._credential is None:
            self._credential = _load_credential()
        return self._credential

    def _ensure_checkpoint_store(self) -> Any:
        if self._checkpoint_store is None:
            if not self._checkpoint_account_url:
                return None
            self._checkpoint_store = _load_checkpoint_store(
                self._checkpoint_account_url, self._ensure_credential()
            )
        return self._checkpoint_store

    def _producer(self, topic: str) -> Any:
        with self._lock:
            if self._closed:
                raise RuntimeError("EventHubsBus is closed")
            producer = self._producers.get(topic)
            if producer is None:
                producer = self._sdk["EventHubProducerClient"](
                    fully_qualified_namespace=self._namespace,
                    eventhub_name=topic,
                    credential=self._ensure_credential(),
                )
                self._producers[topic] = producer
            return producer

    def publish(self, topic: str, key: str, doc: dict[str, Any]) -> BusRecord:
        if topic not in BUS_TOPICS:
            raise ValueError(f"unsupported topic {topic!r}")
        if not key:
            raise ValueError("record key must be non-empty")
        producer = self._producer(topic)
        batch = producer.create_batch(partition_key=key)
        payload = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        batch.add(self._sdk["EventData"](body=payload))
        producer.send_batch(batch)
        # Event Hubs assigns the offset; the publish call does not return one.
        return BusRecord(topic, key, -1, copy.deepcopy(doc))

    def subscribe(self, topic: str, group: str, from_offset: int = 0) -> EventHubsSubscription:
        if topic not in BUS_TOPICS:
            raise ValueError(f"unsupported topic {topic!r}")
        if not group:
            raise ValueError("consumer group must be non-empty")
        if from_offset < 0:
            raise ValueError("from_offset cannot be negative")
        with self._lock:
            if self._closed:
                raise RuntimeError("EventHubsBus is closed")
            consumer = self._sdk["EventHubConsumerClient"](
                fully_qualified_namespace=self._namespace,
                eventhub_name=topic,
                consumer_group=group,
                credential=self._ensure_credential(),
                checkpoint_store=self._ensure_checkpoint_store(),
            )
            subscription = EventHubsSubscription(
                consumer,
                topic=topic,
                group=group,
                starting_position=self._starting_position,
            )
            self._subscriptions.append(subscription)
            return subscription

    def close(self) -> None:
        with self._lock:
            self._closed = True
            producers = list(self._producers.values())
            subscriptions = list(self._subscriptions)
            self._producers.clear()
            self._subscriptions.clear()
        for subscription in subscriptions:
            subscription.close()
        for producer in producers:
            producer.close()


class EventHubsSubscription:
    """Pull-style subscription over the SDK's push callback.

    Offsets are Event Hubs sequence numbers. Commits are checkpoints through the
    partition context, so a restarted consumer resumes from the checkpoint store.
    """

    def __init__(
        self,
        consumer: Any,
        *,
        topic: str,
        group: str,
        starting_position: str = "-1",
    ) -> None:
        self._consumer = consumer
        self.topic = topic
        self.group = group
        self._starting_position = starting_position
        self._queue: queue.Queue[BusRecord | None] = queue.Queue()
        self._delivered: dict[int, list[tuple[str, Any, Any]]] = defaultdict(list)
        self._committed: dict[str, int] = {}
        self._error: Exception | None = None
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._thread = threading.Thread(
            target=self._pump, name=f"eventhubs-{topic}-{group}", daemon=True
        )
        self._thread.start()

    def _pump(self) -> None:
        try:
            self._consumer.receive(
                on_event=self._on_event,
                starting_position=self._starting_position,
            )
        except Exception as exc:  # terminal pump error, recorded for the caller
            self._error = exc
            self._queue.put(None)
        finally:
            self._queue.put(None)

    def _on_event(self, partition_context: Any, event: Any) -> None:
        body = event.body
        if isinstance(body, (bytes, bytearray, memoryview)):
            payload = bytes(body).decode("utf-8")
        else:
            payload = str(body)
        record = BusRecord(
            topic=self.topic,
            key=event.partition_key or "",
            offset=int(event.sequence_number),
            doc=json.loads(payload),
        )
        with self._lock:
            self._delivered[record.offset].append(
                (partition_context.partition_id, partition_context, event)
            )
        self._queue.put(record)

    def poll(self, timeout: float | None = None) -> BusRecord | None:
        if timeout is not None and timeout < 0:
            raise ValueError("timeout cannot be negative")
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def commit(self, offset: int) -> None:
        with self._lock:
            entries = self._delivered.get(offset, [])
            if not entries:
                if any(offset <= committed for committed in self._committed.values()):
                    return
                raise ValueError("cannot commit an offset that has not been delivered")
            if len(entries) > 1:
                raise ValueError("offset is ambiguous across partitions; commit per partition")
            partition_id, partition_context, event = entries[0]
            if offset <= self._committed.get(partition_id, -1):
                return
            partition_context.update_checkpoint(event)
            self._committed[partition_id] = offset
            for sequence in [
                sequence
                for sequence, delivered in self._delivered.items()
                if delivered[0][0] == partition_id and sequence <= offset
            ]:
                del self._delivered[sequence]

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        try:
            self._consumer.close()
        finally:
            self._queue.put(None)
        self._thread.join(timeout=5)
