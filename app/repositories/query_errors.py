class QueryLimitExceededError(ValueError):
    def __init__(self, count: int, limit: int):
        self.count = count
        self.limit = limit
        super().__init__(f"Query matched {count} readings; limit is {limit}")


class QuerySnapshotChangedError(RuntimeError):
    """Raised when a paged repository fallback observes concurrent writes."""
