"""Hand-built Data Structures & Algorithms for Poorna Pragna Medical & Neuro Centre.

1. QueueNode & PatientQueue (Linked-List FIFO Queue):
   Maintains the doctor's consultation queue with O(1) enqueue and O(1) dequeue.
2. merge_sort_appointments():
   Hand-written O(n log n) Merge Sort to order appointments chronologically by time slot.
3. binary_search_by_token():
   Hand-written O(log n) Binary Search over sorted appointment tokens.
"""

from datetime import datetime


def time_slot_minutes(slot_str: str) -> int:
    """Convert '10:30 AM' to minutes since midnight for deterministic comparison."""
    try:
        t = datetime.strptime(slot_str.strip(), "%I:%M %p")
        return t.hour * 60 + t.minute
    except ValueError:
        return 24 * 60


class QueueNode:
    """Single node in a singly linked FIFO queue."""

    def __init__(self, data):
        self.data = data
        self.next = None


class PatientQueue:
    """Hand-built Linked-List FIFO Queue for OPD patient token management (O(1) enqueue/dequeue)."""

    def __init__(self):
        self.head = None
        self.tail = None
        self._size = 0

    def is_empty(self) -> bool:
        return self._size == 0

    def __len__(self) -> int:
        return self._size

    def enqueue(self, item) -> None:
        node = QueueNode(item)
        if self.tail is None:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self._size += 1

    def dequeue(self):
        if self.is_empty():
            return None
        node = self.head
        self.head = self.head.next
        if self.head is None:
            self.tail = None
        self._size -= 1
        return node.data

    def peek(self):
        return self.head.data if self.head else None

    def to_list(self) -> list:
        result = []
        curr = self.head
        while curr is not None:
            result.append(curr.data)
            curr = curr.next
        return result


def merge_sort_appointments(items: list) -> list:
    """Stable O(n log n) Merge Sort sorting appointment records chronologically by time_slot."""
    if len(items) <= 1:
        return list(items)

    mid = len(items) // 2
    left = merge_sort_appointments(items[:mid])
    right = merge_sort_appointments(items[mid:])

    merged = []
    i = j = 0
    while i < len(left) and j < len(right):
        if time_slot_minutes(left[i]["time_slot"]) <= time_slot_minutes(right[j]["time_slot"]):
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1

    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged


def binary_search_by_token(sorted_records: list, target_token: str):
    """O(log n) Binary Search for an appointment record in a token-sorted list."""
    target = target_token.strip().upper()
    lo = 0
    hi = len(sorted_records) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        mid_tok = sorted_records[mid]["token_number"].upper()
        if mid_tok == target:
            return sorted_records[mid]
        if mid_tok < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return None
