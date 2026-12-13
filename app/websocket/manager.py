
import asyncio
import logging

from uuid import uuid4

from app.schemas.events import TelemetryUpdatedEvent


logger = logging.getLogger(__name__)


class ConnectionManager:

    """Manage bounded, per-client outbound WebSocket queues.

    All methods are intentionally synchronous and non-blocking. They are
    called by coroutines already running on the FastAPI event loop, while
    queue consumers await messages independently in the WebSocket sender
    task for each client.
    """

    def __init__(self, max_queue_size: int = 256):

        if max_queue_size <= 0:
            raise ValueError("Invalid queue size")

        self.max_queue_size = max_queue_size

        self._connections: dict[
            str,
            asyncio.Queue[str | None]
        ] = {}

    def connect(
        self
    ) -> tuple[str, asyncio.Queue[str | None]]:

        connection_id = str(uuid4())

        queue = asyncio.Queue(
            maxsize=self.max_queue_size
        )

        self._connections[connection_id] = queue

        logger.info(
            "WebSocket connected: %s | Active clients: %d",
            connection_id,
            self.active_connections
        )

        return connection_id, queue

    def disconnect(
        self,
        connection_id: str
    ) -> None:

        queue = self._connections.pop(
            connection_id,
            None
        )

        if queue is not None:

            self._drain(queue)

            logger.info(
                "WebSocket disconnected: %s | Active clients: %d",
                connection_id,
                self.active_connections
            )

    @property
    def active_connections(self) -> int:

        return len(self._connections)

    def broadcast(
        self,
        event: TelemetryUpdatedEvent
    ) -> None:

        message = event.model_dump_json()

        for connection_id, queue in list(
            self._connections.items()
        ):

            try:

                queue.put_nowait(message)

            except asyncio.QueueFull:

                logger.warning(
                    "Slow WebSocket client: %s",
                    connection_id
                )

                self._close_connection(
                    connection_id,
                    queue
                )

    def close_all(self) -> None:

        for connection_id, queue in list(
            self._connections.items()
        ):

            self._close_connection(
                connection_id,
                queue
            )

    @staticmethod
    def _drain(
        queue: asyncio.Queue[str | None]
    ) -> None:

        while True:

            try:

                queue.get_nowait()

            except asyncio.QueueEmpty:

                return

    def _close_connection(
        self,
        connection_id: str,
        queue: asyncio.Queue[str | None]
    ) -> None:

        self._connections.pop(
            connection_id,
            None
        )

        # Clear queued events so the close sentinel can always be inserted.
        self._drain(queue)

        queue.put_nowait(None)

        logger.info(
            "WebSocket closed by manager: %s | Active clients: %d",
            connection_id,
            self.active_connections
        )
