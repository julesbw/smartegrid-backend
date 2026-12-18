
import asyncio
import logging

from fastapi import (
    APIRouter,
    WebSocket,
    WebSocketDisconnect
)

from app.websocket.manager import ConnectionManager


logger = logging.getLogger(__name__)

router = APIRouter()

SEND_TIMEOUT_SECONDS = 10.0
CLOSE_CODE_SLOW_OR_SHUTTING_DOWN = 1013


async def send_messages(
    websocket: WebSocket,
    queue: asyncio.Queue[str | None],
    send_timeout: float = SEND_TIMEOUT_SECONDS
) -> None:

    while True:

        message = await queue.get()

        if message is None:

            await websocket.close(
                code=CLOSE_CODE_SLOW_OR_SHUTTING_DOWN,
                reason="Reconnect and retrieve latest readings"
            )

            return

        await asyncio.wait_for(
            websocket.send_text(message),
            timeout=send_timeout
        )


async def receive_messages(
    websocket: WebSocket
) -> None:

    while True:

        # Monitor client messages and disconnections.
        await websocket.receive_text()


@router.websocket("/ws/live")
async def live_telemetry(
    websocket: WebSocket
):

    manager: ConnectionManager = (
        websocket.app.state.connection_manager
    )

    await websocket.accept()

    connection_id, queue = manager.connect()

    sender = asyncio.create_task(
        send_messages(websocket, queue)
    )

    receiver = asyncio.create_task(
        receive_messages(websocket)
    )

    tasks = {sender, receiver}

    try:

        done, _ = await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED
        )

        for task in done:

            task.result()

    except WebSocketDisconnect:

        pass

    except TimeoutError:

        logger.warning(
            "WebSocket send timeout: %s",
            connection_id
        )

        try:
            await websocket.close(
                code=CLOSE_CODE_SLOW_OR_SHUTTING_DOWN,
                reason="Reconnect and retrieve latest readings"
            )
        except (RuntimeError, OSError):
            pass

    except (RuntimeError, OSError) as error:

        logger.warning(
            "WebSocket connection error: %s",
            error
        )

    finally:

        for task in tasks:

            if not task.done():
                task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True
        )

        manager.disconnect(connection_id)
