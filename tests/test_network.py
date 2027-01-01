import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import socket
import tempfile

from config.settings import Settings
from core.network import get_network_transfer


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def make_settings(tmp: Path, name: str, max_file_size: int) -> Settings:
    settings = Settings()
    settings.config_path = tmp / name
    settings.config = {
        "language": "en",
        "theme": "arch_blue",
        "encryption": {"show_sha256": "ask", "iterations": 1000},
        "paths": {},
        "network": {
            "nickname": "tester",
            "max_file_size": max_file_size,
            "blacklist": {},
        },
        "first_run": False,
    }
    assert settings.save()
    return settings


class NetworkTransferIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.recv_dir = self.tmp / "recv"
        self.recv_dir.mkdir()
        self.port = free_port()

        # max_file_size = 0 означает "без лимита" и не должен отклонять файлы
        self.receiver_settings = make_settings(self.tmp, "receiver.toml", 0)
        self.sender_settings = make_settings(self.tmp, "sender.toml", 5368709120)

        self.receiver = get_network_transfer(self.receiver_settings)
        self.requests = []
        self.receiver_errors = []
        self.decision = "accept"

        async def on_request(request):
            self.requests.append(request)
            if self.decision == "accept":
                save_path = self.recv_dir / Path(request["filename"]).name
                await self.receiver.accept_transfer(save_path)
            elif self.decision == "blacklist":
                await self.receiver.reject_transfer(blacklist=True, duration="5m")

        async def on_error(error):
            self.receiver_errors.append(error)

        async def on_conn(connected, message):
            if connected and "Listening" in str(message):
                self._listening.set()

        self.receiver.on_request = on_request
        self.receiver.on_error = on_error
        self.receiver.on_connection_change = on_conn
        self._listening = asyncio.Event()

        self.server_task = asyncio.create_task(
            self.receiver.start_receiving(port=self.port, save_dir=self.recv_dir)
        )
        await asyncio.wait_for(self._listening.wait(), timeout=10)

    async def asyncTearDown(self):
        self.receiver.stop_receiving()
        self.server_task.cancel()
        try:
            await self.server_task
        except BaseException:
            pass

    def make_sender(self, errors, completes):
        sender = get_network_transfer(self.sender_settings)

        async def on_error(error):
            errors.append(error)

        async def on_complete(ok, message):
            completes.append((ok, message))

        async def on_progress(*args):
            pass

        sender.on_error = on_error
        sender.on_complete = on_complete
        sender.on_progress = on_progress
        return sender

    async def test_file_and_empty_file_roundtrip(self):
        data = bytes((i * 13 + 7) % 256 for i in range(200000))
        src = self.tmp / "payload.bin"
        src.write_bytes(data)
        empty = self.tmp / "empty.dat"
        empty.write_bytes(b"")

        errors, completes = [], []
        sender = self.make_sender(errors, completes)
        ok = await asyncio.wait_for(
            sender.send_file(src, "127.0.0.1", port=self.port, encrypt=False,
                             show_nickname=False),
            timeout=30,
        )
        self.assertTrue(ok, errors)
        self.assertEqual((self.recv_dir / "payload.bin").read_bytes(), data)

        errors2, completes2 = [], []
        sender2 = self.make_sender(errors2, completes2)
        ok2 = await asyncio.wait_for(
            sender2.send_file(empty, "127.0.0.1", port=self.port, encrypt=False,
                              show_nickname=False),
            timeout=30,
        )
        self.assertTrue(ok2, errors2)
        received_empty = self.recv_dir / "empty.dat"
        self.assertTrue(received_empty.is_file())
        self.assertEqual(received_empty.stat().st_size, 0)

    async def test_encrypted_send_roundtrip_and_temp_cleanup(self):
        src = self.tmp / "doc.txt"
        src.write_bytes(b"encrypted payload " * 500)

        errors, completes = [], []
        sender = self.make_sender(errors, completes)
        ok = await asyncio.wait_for(
            sender.send_file(src, "127.0.0.1", port=self.port, password="pw123",
                             encrypt=True, show_nickname=False),
            timeout=30,
        )
        self.assertTrue(ok, errors)

        received = self.recv_dir / "doc.txt.enc"
        self.assertTrue(received.is_file())
        self.assertTrue(received.read_bytes().startswith(b"BENC"))
        # Временный .enc.tmp возле исходного файла должен быть убран
        self.assertEqual(list(self.tmp.glob("*.enc.tmp")), [])

        from core.crypto import Crypto
        out = self.tmp / "doc.out"
        ok2, err = Crypto(iterations=1000).decrypt_file(received, out, "pw123")
        self.assertTrue(ok2, err)
        self.assertEqual(out.read_bytes(), src.read_bytes())

    async def test_blacklisted_sender_is_rejected_without_prompt(self):
        self.decision = "blacklist"
        src = self.tmp / "a.txt"
        src.write_bytes(b"hello")

        errors, completes = [], []
        sender = self.make_sender(errors, completes)
        ok = await asyncio.wait_for(
            sender.send_file(src, "127.0.0.1", port=self.port, encrypt=False,
                             show_nickname=False),
            timeout=30,
        )
        self.assertFalse(ok)
        self.assertEqual(len(self.requests), 1)
        sender_ip = self.requests[0]["ip"]
        self.assertTrue(self.receiver_settings.check_blacklist(sender_ip))

        # Вторая попытка того же IP даже не доходит до on_request
        self.decision = "accept"
        errors2 = []
        sender2 = self.make_sender(errors2, [])
        ok2 = await asyncio.wait_for(
            sender2.send_file(src, "127.0.0.1", port=self.port, encrypt=False,
                              show_nickname=False),
            timeout=30,
        )
        self.assertFalse(ok2)
        self.assertEqual(len(self.requests), 1)
        self.assertTrue(any("blacklist" in e.lower() for e in errors2))


if __name__ == "__main__":
    unittest.main()
