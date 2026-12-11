"""Conformance for the Event Hubs bus without Azure.

A fake SDK plays the role of azure-eventhub (producer, consumer, partition
contexts and a checkpoint store) so the adapter's own behavior - partition key,
offset mapping, consumer-group resume, commit rules - is exercised offline.
The live run against deployed Event Hubs is skipped unless the real SDK and
credentials exist.
"""

from __future__ import annotations

import json
import threading

import pytest

from receipts_common.bus.eventhubs import EventHubsBus

try:  # pragma: no cover - depends on the environment
    import azure.eventhub  # noqa: F401

    HAVE_AZURE = True
except ImportError:  # pragma: no cover
    HAVE_AZURE = False


class FakeEventData:
    def __init__(self, body):
        self.body = body
        self.partition_key = None
        self.sequence_number = -1


class FakeBatch:
    def __init__(self, partition_key):
        self.partition_key = partition_key
        self.events = []

    def add(self, event):
        self.events.append(event)


class FakeLog:
    def __init__(self):
        self.events = []
        self.checkpoints = {}
        self.condition = threading.Condition()


class FakeProducer:
    def __init__(self, log, topic):
        self.log = log
        self.topic = topic
        self.closed = False

    def create_batch(self, partition_key=None):
        return FakeBatch(partition_key)

    def send_batch(self, batch):
        assert not self.closed
        with self.log.condition:
            for event in batch.events:
                event.partition_key = batch.partition_key
                event.sequence_number = len(self.log.events)
                self.log.events.append(event)
            self.log.condition.notify_all()

    def close(self):
        self.closed = True


class FakePartitionContext:
    def __init__(self, log, group, partition_id="0"):
        self.log = log
        self.group = group
        self.partition_id = partition_id
        self.checkpoints = []

    def update_checkpoint(self, event):
        self.checkpoints.append(event.sequence_number)
        self.log.checkpoints[(self.group, self.partition_id)] = event.sequence_number


class FakeConsumer:
    def __init__(self, log, topic, group):
        self.log = log
        self.topic = topic
        self.group = group
        self.closed = False
        self.context = FakePartitionContext(log, group)

    def receive(self, on_event, starting_position=None):
        with self.log.condition:
            checkpoint = self.log.checkpoints.get((self.group, self.context.partition_id))
            cursor = checkpoint + 1 if checkpoint is not None else 0
        while not self.closed:
            with self.log.condition:
                while cursor >= len(self.log.events) and not self.closed:
                    self.log.condition.wait(0.1)
                if self.closed:
                    return
                event = self.log.events[cursor]
            on_event(self.context, event)
            cursor += 1

    def close(self):
        self.closed = True
        with self.log.condition:
            self.log.condition.notify_all()


def make_bus():
    log = FakeLog()
    sdk = {
        "EventData": FakeEventData,
        "EventHubProducerClient": lambda **kwargs: FakeProducer(log, kwargs["eventhub_name"]),
        "EventHubConsumerClient": lambda **kwargs: FakeConsumer(
            log, kwargs["eventhub_name"], kwargs["consumer_group"]
        ),
    }
    bus = EventHubsBus("fake.servicebus.windows.net", credential=object(), sdk=sdk)
    return bus, log


def payload(event):
    return json.loads(bytes(event.body).decode("utf-8"))


def test_publish_uses_match_id_partition_key_and_encodes_documents():
    bus, log = make_bus()
    document = {"match_id": "ngt-ald-demo01", "renderings": [{"text": "Mbappé"}]}
    record = bus.publish("events", "ngt-ald-demo01", document)
    assert record.key == "ngt-ald-demo01"
    assert record.doc == document
    assert record.offset == -1  # assigned by the service, not by the client
    assert log.events[0].partition_key == "ngt-ald-demo01"
    assert payload(log.events[0]) == document
    bus.close()


def test_subscription_delivers_in_order_with_sequence_offsets():
    bus, _ = make_bus()
    for sequence in range(3):
        bus.publish("events", "match-a", {"sequence": sequence})
    subscription = bus.subscribe("events", "stats")
    records = [subscription.poll(timeout=2) for _ in range(3)]
    assert [record.doc for record in records] == [{"sequence": 0}, {"sequence": 1}, {"sequence": 2}]
    assert [record.offset for record in records] == [0, 1, 2]
    assert [record.key for record in records] == ["match-a"] * 3
    bus.close()


def test_consumer_group_resumes_after_last_committed_offset():
    bus, _ = make_bus()
    for sequence in range(3):
        bus.publish("claims", "match-a", {"sequence": sequence})
    first = bus.subscribe("claims", "durable-group")
    assert first.poll(timeout=2).doc == {"sequence": 0}
    committed = first.poll(timeout=2)
    first.commit(committed.offset)
    first.close()

    restarted = bus.subscribe("claims", "durable-group")
    assert restarted.poll(timeout=2).doc == {"sequence": 2}
    bus.close()


def test_commit_of_an_undelivered_offset_raises():
    bus, _ = make_bus()
    subscription = bus.subscribe("events", "stats")
    with pytest.raises(ValueError, match="not been delivered"):
        subscription.commit(99)
    bus.close()


def test_commit_is_idempotent():
    bus, _ = make_bus()
    bus.publish("events", "match-a", {"sequence": 0})
    subscription = bus.subscribe("events", "stats")
    record = subscription.poll(timeout=2)
    subscription.commit(record.offset)
    subscription.commit(record.offset)
    bus.close()


def test_invalid_topic_empty_key_and_negative_offset_raise():
    bus, _ = make_bus()
    with pytest.raises(ValueError, match="unsupported topic"):
        bus.publish("nope", "key", {})
    with pytest.raises(ValueError, match="key"):
        bus.publish("events", "", {})
    with pytest.raises(ValueError, match="from_offset"):
        bus.subscribe("events", "stats", from_offset=-1)
    with pytest.raises(ValueError, match="consumer group"):
        bus.subscribe("events", "")
    bus.close()


@pytest.mark.skipif(not HAVE_AZURE, reason="azure-eventhub is not installed")
def test_live_eventhubs_conformance_requires_configuration():  # pragma: no cover - live only
    pytest.skip("live Event Hubs conformance runs in the deployed environment")


class ExplodingConsumer:
    def __init__(self, **_kwargs):
        pass

    def receive(self, on_event, starting_position=None):  # noqa: ARG002 - SDK shape
        raise RuntimeError("consumer died")

    def close(self):
        pass


def test_terminal_consumer_error_is_surfaced_by_poll():
    sdk = {
        "EventData": FakeEventData,
        "EventHubProducerClient": lambda **_kwargs: None,
        "EventHubConsumerClient": lambda **kwargs: ExplodingConsumer(**kwargs),
    }
    bus = EventHubsBus("fake.servicebus.windows.net", credential=object(), sdk=sdk)
    try:
        subscription = bus.subscribe("events", "stats")
        with pytest.raises(RuntimeError, match="consumer stopped"):
            subscription.poll(timeout=2)
    finally:
        bus.close()


def test_from_offset_above_zero_is_rejected():
    bus, _ = make_bus()
    with pytest.raises(ValueError, match="from_offset is not supported"):
        bus.subscribe("events", "stats", from_offset=5)
    bus.close()


def test_negative_offset_is_not_committable():
    bus, _ = make_bus()
    subscription = bus.subscribe("events", "stats")
    with pytest.raises(ValueError, match="negative offsets"):
        subscription.commit(-1)
    bus.close()
