"""
WebSocket server for Tripo3D 3dsMax Bridge.

Runs in a dedicated daemon thread with its own asyncio event loop.
Port: see core.constants.WS_PORT (3ds Max dedicated).
"""

import asyncio
import json
import threading
import time
import traceback
import uuid
from functools import partial
from pathlib import Path
from typing import Optional

from ..lib.websockets.server import serve
from ..lib.websockets.exceptions import ConnectionClosed
from ..utils.logger import logger
from ..i18n import tr
from .constants import WS_HOST, WS_PORT, ws_address, ws_url
from .status_manager import status
from .model_loader import ensure_cache_dir
from .file_transfer import FileTransferManager


class Server:
    """
    3ds Max WebSocket server.

    Responsibilities:
    - Manage WebSocket connections (one active client at a time)
    - Handle handshake, heartbeat, and chunked file transfer
    - Queue assembled files for import on the Max main thread
    """

    _host = WS_HOST
    _port = WS_PORT
    _server = None

    def __init__(self, port: Optional[int] = None):
        self.host = self._host
        self.port = port if port is not None else self._port

        self._sockets: dict = {}          # sid -> websocket
        self._handlers: dict = {}
        self._binary_handlers: dict = {}
        self.stop_event: Optional[asyncio.Event] = None
        # Cross-thread stop flag — set even before loop / stop_event exist so a
        # fast panel close cannot orphan a thread that later binds the port.
        self._stop_requested = threading.Event()

        self._transfer_manager: Optional[FileTransferManager] = None
        self._client_info: dict = {}       # client_id -> info dict
        self._last_ping_time: dict = {}    # client_id -> timestamp
        self._heartbeat_timeout: int = 30
        self._heartbeat_task: Optional[asyncio.Task] = None

        self.loop: Optional[asyncio.AbstractEventLoop] = None

        # Callback invoked when a file is fully received.
        # Signature: on_file_ready(file_path: str, file_type: str, file_name: str)
        self.on_file_ready = None

        # Register message handlers
        self.reg_handler("_default", self._default)
        self.reg_handler("ping", self._ping)
        self.reg_handler("handshake", self._handshake)
        self.reg_binary_handler("file_transfer", self._handle_file_transfer_blob)

    # ------------------------------------------------------------------
    # Handler registration
    # ------------------------------------------------------------------

    def reg_handler(self, event_type: str, handler):
        self._handlers[event_type] = handler

    def reg_binary_handler(self, event_type: str, handler):
        self._binary_handlers[event_type] = handler

    # ------------------------------------------------------------------
    # Thread entry-point
    # ------------------------------------------------------------------

    def run(self):
        """Run the WebSocket server — called in a dedicated daemon thread."""
        if self._stop_requested.is_set():
            logger.info("WebSocket server stop requested before start — exiting")
            return

        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            # Stop may have raced in between the check above and loop creation.
            if self._stop_requested.is_set():
                logger.info("WebSocket server stop requested during startup — exiting")
                return
            self.loop.run_until_complete(self._main())
        except Exception as e:
            # Port-in-use is handled (with auto-retry) inside _main; this only
            # catches unexpected, non-recoverable failures.
            logger.error(f"Event loop error: {e}")
            error_msg = str(e)
            status.set_server_error(f"Server error: {error_msg[:60]}")
            status.set_log(f"Server error: {error_msg[:60]}")
        finally:
            try:
                if self.loop is not None and not self.loop.is_closed():
                    self.loop.close()
                    logger.info("Event loop closed")
            except Exception as e:
                logger.error(f"Error closing event loop: {e}")
            # Server has fully stopped → truly disconnected (unless a port
            # error already set a server_error state to surface to the user).
            if not status.server_error:
                status.set_disconnected()

    def _direct_close(self):
        """Request graceful server shutdown (thread-safe).

        Always records the request on ``_stop_requested`` first so a stop that
        races ahead of ``loop`` / ``stop_event`` creation is still honored when
        the WS thread reaches ``_main``.
        """
        self._stop_requested.set()
        loop = self.loop
        stop_event = self.stop_event
        if loop is None or loop.is_closed() or stop_event is None:
            logger.info("Shutdown requested for WebSocket server (deferred until ready)")
            return
        try:
            loop.call_soon_threadsafe(stop_event.set)
            logger.info("Shutdown requested for WebSocket server")
        except Exception as e:
            logger.error(f"Error requesting shutdown: {e}")

    def _schedule_status(self, message: str):
        """Publish a status log line (thread-safe via Qt QueuedConnection).

        Do NOT use QTimer here — this runs on the WebSocket thread, which has
        no Qt event loop; singleShot from that thread often never fires, so the
        panel would stay on Disconnected until the next manual refresh.
        """
        status.set_log(message)

    # ------------------------------------------------------------------
    # Async main loop
    # ------------------------------------------------------------------

    # Seconds between bind retries while the port is occupied.
    _PORT_RETRY_INTERVAL = 3.0

    async def _main(self):
        self.stop_event = asyncio.Event()
        # Honor a stop that arrived before stop_event existed.
        if self._stop_requested.is_set():
            self.stop_event.set()

        # Keep trying to bind until we succeed or a stop is requested. This lets
        # the server recover on its own once whatever was holding the port (e.g.
        # another 3ds Max instance) is closed — instead of dying on the first
        # "address already in use" and staying stuck forever.
        announced_port_conflict = False
        while not self.stop_event.is_set() and not self._stop_requested.is_set():
            try:
                async with serve(self.handle, self.host, self.port, max_size=None) as server:
                    Server._server = server
                    status.server_address = ws_address(self.host, self.port)
                    status.set_listening()  # also clears any prior server_error
                    announced_port_conflict = False
                    logger.info(f"WebSocket server running on {ws_url(self.host, self.port)}")
                    self._schedule_status(f"Server running on port: {self.port}")

                    self._heartbeat_task = asyncio.create_task(self._check_heartbeat())

                    await self.stop_event.wait()

                    # Cancel heartbeat
                    if self._heartbeat_task:
                        self._heartbeat_task.cancel()
                        try:
                            await self._heartbeat_task
                        except asyncio.CancelledError:
                            pass

                    # Cancel remaining tasks
                    pending = [t for t in asyncio.all_tasks(self.loop) if not t.done()]
                    for t in pending:
                        t.cancel()
                    if pending:
                        try:
                            await asyncio.wait(pending, timeout=2.0)
                        except asyncio.CancelledError:
                            pass
                # serve() exited cleanly → stop was requested → leave the loop.
                break

            except OSError as e:
                if not self._is_port_in_use_error(e):
                    raise  # unexpected bind failure → let run() surface it
                if self._stop_requested.is_set():
                    break
                # Port is taken: surface it immediately (with UI notify), then
                # quietly retry so we recover when the port frees up.
                err = tr("port_in_use", port=self.port)
                status.set_server_error(err)
                if not announced_port_conflict:
                    announced_port_conflict = True
                    self._schedule_status(err)
                logger.warning(
                    f"Port {self.port} in use; retrying in {self._PORT_RETRY_INTERVAL}s"
                )
                # Sleep between retries but wake immediately on a stop request.
                try:
                    await asyncio.wait_for(
                        self.stop_event.wait(), timeout=self._PORT_RETRY_INTERVAL
                    )
                except asyncio.TimeoutError:
                    pass

    @staticmethod
    def _is_port_in_use_error(e: BaseException) -> bool:
        """True if *e* is an 'address already in use' bind failure.

        Checks errno across platforms (WSAEADDRINUSE 10048 on Windows, EADDRINUSE
        48/98 on macOS/Linux) plus a textual fallback for wrapped errors.
        """
        errno = getattr(e, "errno", None)
        if errno in (10048, 48, 98):
            return True
        msg = str(e).lower()
        return "10048" in msg or "address already in use" in msg

    # ------------------------------------------------------------------
    # Connection handler
    # ------------------------------------------------------------------

    async def handle(self, websocket, path):
        """Handle a single WebSocket connection."""
        sid = str(uuid.uuid4())
        client_id = id(websocket)

        # Close all existing connections — only one active client
        if self._sockets:
            logger.warning(f"New client: closing {len(self._sockets)} existing connection(s)")
            self._schedule_status(f"New connection replacing {len(self._sockets)} old connection(s)")
            old = list(self._sockets.items())
            self._sockets.clear()
            for old_sid, old_ws in old:
                try:
                    self._last_ping_time.pop(id(old_ws), None)
                    await old_ws.close(1000, "New client connected")
                except Exception as e:
                    logger.warning(f"Error closing old socket {old_sid}: {e}")

        self._sockets[sid] = websocket
        self._last_ping_time[client_id] = time.time()

        try:
            client_ip = websocket.remote_address[0] if websocket.remote_address else "Unknown"
            status.set_connected(f"{client_ip} ({sid[:8]})")
            status.set_log("Client connected successfully.")
        except Exception as e:
            logger.warning(f"Failed to set connected status: {e}")

        try:
            async for message in websocket:
                try:
                    if hasattr(websocket, "close_code") and websocket.close_code is not None:
                        logger.warning(f"Socket already closed but still receiving messages")

                    data_bytes = (
                        message if isinstance(message, (bytes, bytearray))
                        else message.encode("utf-8")
                    )

                    json_end = self._find_json_end(data_bytes)
                    if json_end == -1:
                        logger.error("No valid JSON header in received message")
                        continue

                    parsed = json.loads(data_bytes[:json_end].decode("utf-8"))
                    msg_type = parsed.get("type", "_default")

                    if msg_type in self._binary_handlers:
                        await self._binary_handlers[msg_type](websocket, data_bytes)
                    else:
                        if msg_type != "ping":
                            status.set_log(f"Received: {msg_type}")
                        await self._handlers.get(msg_type, self._default)(websocket, parsed)

                except ConnectionClosed:
                    raise
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.error(f"Message handling error [{sid}]: {type(e).__name__}: {e}")
                    traceback.print_exc()

            # Normal loop end (client closed cleanly)
            logger.info(f"Message loop ended normally for {sid}")
            status.set_listening()
            status.set_log("Client closed connection")

        except ConnectionClosed as e:
            reason_map = {
                1000: "Normal closure",
                1001: "Going away",
                1006: "Abnormal closure (network issue)",
            }
            reason = reason_map.get(e.code, f"Code {e.code}: {e.reason or 'no reason'}")
            logger.info(f"Client {sid} disconnected: {reason}")
            status.set_listening()
            status.set_log(f"Disconnected: {reason}")
        except Exception as e:
            logger.error(f"WebSocket error for {sid}: {e}")
            traceback.print_exc()
            status.set_listening()
            status.set_log(f"Connection error: {str(e)[:60]}")
        finally:
            self._sockets.pop(sid, None)
            self._client_info.pop(client_id, None)
            self._last_ping_time.pop(client_id, None)
            if not self._sockets:
                # No client attached, but the server is still running → listening.
                status.set_listening()
                logger.info("All connections cleaned up")

    # ------------------------------------------------------------------
    # Message handlers
    # ------------------------------------------------------------------

    async def _handshake(self, websocket, event: dict):
        payload = event.get("payload", {})
        client_name = payload.get("clientName", "Unknown")
        protocol_version = payload.get("protocolVersion", "1.0.0")

        client_id = id(websocket)
        self._client_info[client_id] = {
            "clientName": client_name,
            "protocolVersion": protocol_version,
        }

        try:
            from ..utils import version_compat
            max_ver = str(version_compat.max_build() or "unknown")
        except Exception:
            max_ver = "unknown"

        # Read the version from the package (single source of truth). Deferred
        # import avoids the circular import at module load (__init__ -> task ->
        # ws_server).
        try:
            from .. import __version__ as plugin_version
        except Exception:
            plugin_version = "unknown"

        response = {
            "type": "handshake_ack",
            "payload": {
                "success": True,
                "clientName": "3dsMax",
                "dccVersion": max_ver,
                "pluginVersion": plugin_version,
                "protocolVersion": "1.0.0",
            },
        }
        if await self._safe_send(websocket, response, "handshake_ack"):
            status.set_log(f"Connected: {client_name}")

    async def _ping(self, websocket, event: dict):
        client_id = id(websocket)
        self._last_ping_time[client_id] = time.time()
        await self._safe_send(websocket, {"type": "pong"}, "pong")

    async def _default(self, websocket, message: dict):
        logger.warning(f"Unhandled message type: {message.get('type')}")
        await self._safe_send(websocket, {"type": "default", "data": message}, "default")

    # ------------------------------------------------------------------
    # Heartbeat
    # ------------------------------------------------------------------

    async def _check_heartbeat(self):
        while not self.stop_event.is_set():
            try:
                await asyncio.sleep(5)
                current = time.time()
                timed_out = []

                for sid, ws in list(self._sockets.items()):
                    cid = id(ws)
                    last = self._last_ping_time.get(cid)
                    if last is None:
                        continue
                    elapsed = current - last
                    if elapsed > self._heartbeat_timeout:
                        logger.warning(f"Heartbeat timeout for {sid} ({elapsed:.1f}s)")
                        timed_out.append((sid, ws, elapsed))

                for sid, ws, elapsed in timed_out:
                    try:
                        await ws.close(1001, "Heartbeat timeout")
                    except Exception:
                        pass
                    finally:
                        self._sockets.pop(sid, None)
                        cid = id(ws)
                        self._last_ping_time.pop(cid, None)
                        self._client_info.pop(cid, None)

                if timed_out and not self._sockets:
                    status.set_listening()
                    status.set_log("Client disconnected (heartbeat timeout)")

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Heartbeat check error: {e}")

    # ------------------------------------------------------------------
    # File transfer
    # ------------------------------------------------------------------

    async def _handle_file_transfer_blob(self, websocket, data: bytes):
        sid = next((s for s, ws in self._sockets.items() if ws == websocket), None)

        try:
            json_end = self._find_json_end(data)
            if json_end == -1:
                await self._send_transfer_error(websocket, None, 0, 1001, "Invalid blob: JSON not found")
                return

            metadata = json.loads(data[:json_end].decode("utf-8"))
            payload = metadata.get("payload", {})

            file_type    = payload.get("fileType")
            file_id      = payload.get("fileId")
            file_name    = payload.get("fileName")
            chunk_total  = payload.get("chunkTotal")
            chunk_index  = payload.get("chunkIndex")
            chunk_size   = payload.get("chunkSize")

            blob_data = data[json_end:]

            logger.info(
                f"Chunk [{chunk_index}/{chunk_total}] file={file_id} "
                f"type={file_type} size={len(blob_data)} (expected={chunk_size})"
            )

            if self._transfer_manager is None:
                self._transfer_manager = FileTransferManager()

            session = self._transfer_manager.get_or_create_session(
                file_id, chunk_total, file_type, file_name
            )
            session.add_chunk(chunk_index, blob_data)

            # ACK the chunk FIRST — status updates must not block or raise before the ACK
            # because any exception would leave the client waiting forever.
            await self._send_transfer_ack(websocket, file_id, chunk_index, True)

            # Update receiving progress AFTER the ACK (safe to fail here without breaking transfer)
            received = len(session.chunks)
            status.set_progress(received / chunk_total * 0.7, "receiving")
            status.set_log(f"Receiving {file_name}: {received}/{chunk_total} chunks")

            if session.is_complete():
                await self._finalize_transfer(websocket, session)

        except Exception as e:
            logger.error(f"File transfer error [{sid}]: {type(e).__name__}: {e}")
            traceback.print_exc()
            if isinstance(e, (ConnectionClosed, asyncio.CancelledError)):
                raise

    async def _finalize_transfer(self, websocket, session):
        """Assemble file and hand off to main-thread import via on_file_ready callback."""
        file_id = session.file_id
        file_name = session.file_name
        file_type = session.file_type

        # Derive a safe subdirectory name from file_id. Path(...).name strips
        # leading path components (so "../../evil" -> "evil"), but pathlib does
        # NOT fold a bare ".."/".", and an empty id would land files in the
        # cache root itself — both escape the intended per-transfer subdir, so
        # fall back to a random id for these degenerate cases.
        safe_id = Path(str(file_id)).name
        if safe_id in ("", ".", ".."):
            safe_id = uuid.uuid4().hex

        try:
            status.set_progress(0.7, "extracting")
            status.set_log(f"Assembling: {file_name}")

            assembled = session.assemble()

            # Persist under the (user-configurable) cache directory.
            transfer_dir = ensure_cache_dir() / safe_id
            transfer_dir.mkdir(parents=True, exist_ok=True)

            # The frontend may send a fileName without a suffix (or a mismatched
            # one). Downstream ZIP detection keys off the extension, and FBX
            # sidecar (.fbm) lookup depends on the stem, so persist with the
            # correct fileType-derived extension.
            # Strip any path components from the client-supplied name so a
            # malicious ".." / separator can't escape transfer_dir.
            save_name = Path(file_name).name if file_name else safe_id

            # Append (never replace) the correct extension: model names may
            # legitimately contain dots/spaces, so with_suffix would mangle them.
            ext = (file_type or "").lstrip(".").lower()
            if ext and not save_name.lower().endswith(f".{ext}"):
                save_name = f"{save_name}.{ext}"

            file_path = transfer_dir / save_name
            file_path.write_bytes(assembled)

            logger.info(f"Saved assembled file: {file_path}")
            status.set_progress(0.8, "extracting")

            # Notify frontend: importing
            await self._safe_send(websocket, {
                "type": "file_transfer_complete",
                "payload": {
                    "fileId": file_id,
                    "status": "importing",
                    "message": "File transfer complete, importing model...",
                },
            }, "file_transfer_complete")

            # Queue import for the main thread (thread-safe: _on_file_ready only puts into a Queue).
            # QTimer.singleShot must NOT be called from this asyncio thread — it would post to
            # the wrong event loop and silently never execute.
            if self.on_file_ready:
                self.on_file_ready(
                    str(file_path), file_type, file_name,
                    lambda success, msg: self._notify_import_result(websocket, file_id, success, msg),
                )

            self._transfer_manager.remove_session(file_id)

        except Exception as e:
            logger.error(f"Finalize transfer error [{file_id}]: {e}")
            await self._send_transfer_error(websocket, file_id, -1, 1002, str(e))
            self._transfer_manager.remove_session(file_id)

    def _notify_import_result(self, websocket, file_id: str, success: bool, message: str):
        """Send import result back to frontend (called from main thread after import)."""
        msg = {
            "type": "import_complete",
            "payload": {
                "fileId": file_id,
                "success": success,
                "message": message,
            },
        }
        if self.loop and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(
                self._safe_send(websocket, msg, "import_complete"),
                self.loop,
            )

    async def _send_transfer_ack(self, websocket, file_id: Optional[str], chunk_index: int, success: bool):
        await self._safe_send(websocket, {
            "type": "file_transfer_ack",
            "payload": {
                "success": success,
                "fileId": file_id,
                "fileIndex": chunk_index,
            },
        }, "file_transfer_ack")

    async def _send_transfer_error(self, websocket, file_id: Optional[str], chunk_index: int,
                                   code: int, message: str = ""):
        await self._safe_send(websocket, {
            "type": "file_transfer_ack",
            "payload": {
                "success": False,
                "fileId": file_id,
                "fileIndex": chunk_index,
                "code": code,
            },
        }, "file_transfer_error")
        if message:
            logger.error(f"File transfer error {code}: {message}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _safe_send(self, websocket, message_dict: dict, context: str = "", timeout: float = 5.0) -> bool:
        """Send JSON message safely, ignoring closed-connection errors."""
        try:
            if hasattr(websocket, "close_code") and websocket.close_code is not None:
                return False
            await asyncio.wait_for(
                websocket.send(json.dumps(message_dict)),
                timeout=timeout,
            )
            return True
        except asyncio.TimeoutError:
            logger.warning(f"Timeout sending {context} (>{timeout}s)")
            return False
        except ConnectionClosed as e:
            logger.debug(f"Connection closed while sending {context}: {e}")
            return False
        except Exception as e:
            logger.warning(f"Failed to send {context}: {e}")
            return False

    @staticmethod
    def _find_json_end(data_bytes: bytes) -> int:
        """Locate the byte offset immediately after the first complete JSON object."""
        brace_count = 0
        in_string = False
        escape = False

        for i, byte in enumerate(data_bytes):
            char = chr(byte) if byte < 128 else None
            if char is None:
                continue
            if escape:
                escape = False
                continue
            if char == "\\":
                escape = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if not in_string:
                if char == "{":
                    brace_count += 1
                elif char == "}":
                    brace_count -= 1
                    if brace_count == 0:
                        return i + 1
        return -1
