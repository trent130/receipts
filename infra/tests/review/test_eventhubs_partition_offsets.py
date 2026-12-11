"""Lane-review test: Event Hubs offsets are per-partition sequence numbers.

`BusRecord.offset` is a single int but Event Hubs assigns sequence numbers per
partition, and `Subscription.commit(offset)` has no partition id. When a
consumer has two events with the same sequence number from different
partitions in flight, commit() raises `offset is ambiguous across partitions`
and there is no API to commit per partition, so the checkpoint is lost.
"""

from __future__ import annotations

import json
import threading

from receipts_common.bus.eventhubs import EventHubsBus


class FakeEvent:
    def __init__(self, body: bytes, partition_key: str, sequence: int) -> None:
        self.body = body
        self.partition_key = partition_key
        self.sequence_number = sequence


class FakePartitionContext:
    def __init__(self, partition_id: str) -> None:
        self.partition_id = partition_id
        self.checkpoints: list[int] = []

    def update_checkpoint(self, event: FakeEvent) -> None:
        self.checkpoints.append(event.sequence_number)


class TwoPartitionConsumer:
    """Delivers partition 0 and partition 1 events that share sequence numbers."""

    def __init__(self, **_kwargs) -> None:
        self.closed = False
        self.contexts = {"0": FakePartitionContext("0"), "1": FakePartitionContext("1")}

    def receive(self, on_event, starting_position=None):  # noqa: ARG002 - SDK shape
        on_event(self.contexts["0"], FakeEvent(json.dumps({"p": 0}).encode(), "m-a", 0))
        on_event(self.contexts["1"], FakeEvent(json.dumps({"p": 1}).encode(), "m-b", 0))
        while not self.closed:
            threading.Event().wait(0.02)

    def close(self) -> None:
        self.closed = True


def test_records_returned_by_poll_can_be_committed_across_partitions():
    sdk = {
        "EventData": FakeEvent,
        "EventHubProducerClient": lambda **_kwargs: None,
        "EventHubConsumerClient": lambda **kwargs: TwoPartitionConsumer(**kwargs),
    }
    bus = EventHubsBus("fake.servicebus.windows.net", credential=object(), sdk=sdk)
    try:
        subscription = bus.subscribe("events", "stats")
        first = subscription.poll(timeout=2)
        second = subscription.poll(timeout=2)
        assert first is not None and second is not None
        # Both were delivered before either commit; each must still be committable.
        subscription.commit(first.offset)
        subscription.commit(second.offset)
    finally:
        bus.close()
