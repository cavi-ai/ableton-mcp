"""Exercise queued connections through the production Unix listener."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from bridge import SocketBridge
from protocol import encode_message
from test_dispatch import Song


class SocketListenerTests(unittest.TestCase):
    def test_context_reads_connect_during_a_brief_listener_delay(self):
        original_socket = socket.socket
        listening, accept_ready = threading.Event(), threading.Event()

        class DelayedListener(original_socket):
            def listen(self, backlog):
                super().listen(backlog)
                listening.set()

            def accept(self):
                if not accept_ready.wait(3):
                    raise socket.timeout()
                return super().accept()

        class Surface:
            def __init__(self):
                self.document = Song()

            def song(self):
                return self.document

            def application(self):
                return None

        def receive(client):
            data = b""
            while b"\n" not in data:
                chunk = client.recv(65536)
                self.assertTrue(chunk, "connection closed before its response")
                data += chunk
            return json.loads(data)

        with tempfile.TemporaryDirectory(prefix="ab-listen-") as directory:
            path = os.path.join(directory, "b.sock")
            bridge = SocketBridge(Surface(), path)
            clients = []
            try:
                with patch("bridge.socket.socket", DelayedListener):
                    bridge.start()
                    self.assertTrue(listening.wait(2))
                    # Concurrent MCP calls can arrive before the accept thread
                    # runs again. Keep this deterministic instead of racing it.
                    for _ in range(8):
                        client = original_socket(socket.AF_UNIX, socket.SOCK_STREAM)
                        clients.append(client)
                        client.settimeout(1)
                        client.connect(path)
                    accept_ready.set()
                    for index, client in enumerate(clients):
                        client.sendall(encode_message({"id": "hello", "method": "get_bridge_protocol"}))
                        self.assertEqual(receive(client)["result"]["version"], 2)
                        client.sendall(encode_message({"id": index, "method": "get_live_state", "params": {},
                                                      "deadlineUnixMs": time.time() * 1000 + 5000}))
                    deadline = time.monotonic() + 2
                    while bridge.requests.qsize() < len(clients) and time.monotonic() < deadline:
                        time.sleep(.005)
                    self.assertEqual(bridge.requests.qsize(), len(clients))
                    bridge.drain()
                    for index, client in enumerate(clients):
                        response = receive(client)
                        self.assertEqual(response["id"], index)
                        self.assertEqual(response["result"]["tempo"], 120)
                        self.assertEqual(response["result"]["stateVersion"], 1)
            finally:
                accept_ready.set()
                for client in clients:
                    client.close()
                bridge.stop()
                bridge.thread.join(2)
                self.assertFalse(bridge.thread.is_alive())

    def test_bound_socket_is_owner_only(self):
        class Surface:
            def song(self):
                return Song()

            def application(self):
                return None

        with tempfile.TemporaryDirectory(prefix="ab-mode-") as directory:
            path = os.path.join(directory, "b.sock")
            bridge = SocketBridge(Surface(), path)
            try:
                bridge.start()
                deadline = time.monotonic() + 2
                while not os.path.exists(path) and time.monotonic() < deadline:
                    time.sleep(.005)
                self.assertTrue(os.path.exists(path))
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            finally:
                bridge.stop()
                bridge.thread.join(2)
                self.assertFalse(bridge.thread.is_alive())

    def test_second_bridge_cannot_steal_a_socket_between_bind_and_listen(self):
        original_socket = socket.socket
        bound, allow_listen, listening = threading.Event(), threading.Event(), threading.Event()

        class DelayedListener(original_socket):
            def listen(self, backlog):
                bound.set()
                if not allow_listen.wait(3):
                    raise socket.timeout()
                super().listen(backlog)
                listening.set()

        class Surface:
            def song(self):
                return Song()

            def application(self):
                return None

        def receive(client):
            data = b""
            while b"\n" not in data:
                chunk = client.recv(65536)
                self.assertTrue(chunk, "connection closed before its response")
                data += chunk
            return json.loads(data)

        with tempfile.TemporaryDirectory(prefix="ab-steal-") as directory:
            path = os.path.join(directory, "b.sock")
            first = SocketBridge(Surface(), path)
            second = SocketBridge(Surface(), path)
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                with patch("bridge.socket.socket", DelayedListener):
                    first.start()
                    self.assertTrue(bound.wait(2))
                    identity = os.lstat(path).st_ino
                    second.start()
                    second.thread.join(1)
                    self.assertFalse(second.thread.is_alive())
                    second.stop()
                    self.assertEqual(os.lstat(path).st_ino, identity)
                    allow_listen.set()
                    self.assertTrue(listening.wait(2))
                client.settimeout(1)
                client.connect(path)
                client.sendall(encode_message({"id": "hello", "method": "get_bridge_protocol"}))
                self.assertEqual(receive(client)["result"]["version"], 2)
            finally:
                allow_listen.set()
                client.close()
                second.stop()
                first.stop()
                first.thread.join(2)
                second.thread.join(2)
            self.assertFalse(os.path.exists(path))

    def test_client_cap_closes_extra_connections(self):
        previous = os.environ.get("ABLETON_MCP_BRIDGE_MAX_CLIENTS")
        os.environ["ABLETON_MCP_BRIDGE_MAX_CLIENTS"] = "1"

        class Surface:
            def song(self):
                return Song()

            def application(self):
                return None

        with tempfile.TemporaryDirectory(prefix="ab-cap-") as directory:
            path = os.path.join(directory, "b.sock")
            bridge = SocketBridge(Surface(), path)
            first = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            second = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                bridge.start()
                deadline = time.monotonic() + 2
                while not os.path.exists(path) and time.monotonic() < deadline:
                    time.sleep(.005)
                first.settimeout(1)
                first.connect(path)
                first.sendall(encode_message({"id": "hello", "method": "get_bridge_protocol"}))
                data = b""
                while b"\n" not in data:
                    data += first.recv(65536)
                second.settimeout(1)
                second.connect(path)
                second.sendall(encode_message({"id": "hello2", "method": "get_bridge_protocol"}))
                closed = False
                try:
                    chunk = second.recv(65536)
                    closed = chunk == b""
                except (socket.timeout, ConnectionResetError, BrokenPipeError):
                    closed = True
                self.assertTrue(closed)
            finally:
                first.close()
                second.close()
                bridge.stop()
                bridge.thread.join(2)
                if previous is None:
                    os.environ.pop("ABLETON_MCP_BRIDGE_MAX_CLIENTS", None)
                else:
                    os.environ["ABLETON_MCP_BRIDGE_MAX_CLIENTS"] = previous

    def test_stop_disconnects_an_idle_client(self):
        class Surface:
            def song(self):
                return Song()

        with tempfile.TemporaryDirectory(prefix="ab-stop-") as directory:
            path = os.path.join(directory, "b.sock")
            bridge = SocketBridge(Surface(), path)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                bridge.start()
                try:
                    deadline = time.monotonic() + 2
                    while not os.path.exists(path) and time.monotonic() < deadline:
                        time.sleep(.005)
                    client.settimeout(1)
                    client.connect(path)
                    client.sendall(encode_message({"id": "hello", "method": "get_bridge_protocol"}))
                    with client.makefile("rb") as replies:
                        self.assertEqual(json.loads(replies.readline())["result"]["version"], 2)
                finally:
                    bridge.stop()
                self.assertEqual(client.recv(1), b"")

    def test_drain_budget_leaves_remaining_requests_queued(self):
        previous = os.environ.get("ABLETON_MCP_BRIDGE_DRAIN_BUDGET")
        os.environ["ABLETON_MCP_BRIDGE_DRAIN_BUDGET"] = "1"

        class Surface:
            def song(self):
                return Song()

            def application(self):
                return None

        with tempfile.TemporaryDirectory(prefix="ab-drain-") as directory:
            path = os.path.join(directory, "b.sock")
            bridge = SocketBridge(Surface(), path)
            clients = []
            try:
                bridge.start()
                deadline = time.monotonic() + 2
                while not os.path.exists(path) and time.monotonic() < deadline:
                    time.sleep(.005)
                for index in range(2):
                    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    client.settimeout(1)
                    client.connect(path)
                    client.sendall(encode_message({"id": "hello", "method": "get_bridge_protocol"}))
                    data = b""
                    while b"\n" not in data:
                        data += client.recv(65536)
                    client.sendall(encode_message({"id": index, "method": "get_live_state", "params": {},
                                                  "deadlineUnixMs": time.time() * 1000 + 5000}))
                    clients.append(client)
                deadline = time.monotonic() + 2
                while bridge.requests.qsize() < 2 and time.monotonic() < deadline:
                    time.sleep(.005)
                self.assertEqual(bridge.requests.qsize(), 2)
                bridge.drain()
                self.assertEqual(bridge.requests.qsize(), 1)
            finally:
                for client in clients:
                    client.close()
                bridge.stop()
                bridge.thread.join(2)
                if previous is None:
                    os.environ.pop("ABLETON_MCP_BRIDGE_DRAIN_BUDGET", None)
                else:
                    os.environ["ABLETON_MCP_BRIDGE_DRAIN_BUDGET"] = previous
