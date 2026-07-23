import socketio
import asyncio
import os
import time
from pathlib import Path
from typing import Optional, Callable, Dict, Any
from datetime import datetime
from utils.helpers import get_local_ip, format_size, format_transfer_speed, calculate_eta


class NetworkTransfer:
    def __init__(self, nickname: str = "Anonymous", max_file_size: int = 5368709120):
        self.nickname = nickname
        self.max_file_size = max_file_size
        self.sio = socketio.AsyncClient(
            reconnection=True,
            reconnection_attempts=5,
            reconnection_delay=1,
            reconnection_delay_max=5
        )
        self.server_sio = socketio.AsyncServer(
            async_mode='asyncio',
            cors_allowed_origins='*',
            ping_timeout=60,
            ping_interval=25
        )

        # Колбэки
        self.on_progress: Optional[Callable] = None
        self.on_request: Optional[Callable] = None
        self.on_complete: Optional[Callable] = None
        self.on_error: Optional[Callable] = None
        self.on_connection_change: Optional[Callable] = None

        # Состояние
        self.is_receiving = False
        self.is_sending = False
        self.current_transfer = None
        self.request_queue = []
        self.ip_request_count: Dict[str, list] = {}  # IP -> список временных меток запросов

        self._setup_client_events()
        self._setup_server_events()

    def _setup_client_events(self):
        """Настроить события клиента"""

        @self.sio.event
        async def connect():
            if self.on_connection_change:
                await self.on_connection_change(True, "Connected")

        @self.sio.event
        async def disconnect():
            if self.on_connection_change:
                await self.on_connection_change(False, "Disconnected")

        @self.sio.event
        async def connect_error(data):
            if self.on_error:
                await self.on_error(f"Connection error: {data}")

        @self.sio.event
        async def transfer_progress(data):
            """Прогресс передачи"""
            if self.on_progress:
                await self.on_progress(
                    data['progress'],
                    data['bytes_sent'],
                    data['total_bytes'],
                    data.get('speed', 0)
                )

        @self.sio.event
        async def transfer_complete(data):
            """Передача завершена"""
            self.is_sending = False
            if self.on_complete:
                await self.on_complete(True, data.get('message', 'Transfer complete'))

        @self.sio.event
        async def transfer_rejected(data):
            """Передача отклонена"""
            self.is_sending = False
            reason = data.get('reason', 'rejected')

            if reason == 'blacklisted':
                if self.on_error:
                    await self.on_error("You have been blacklisted by the recipient")
            else:
                if self.on_error:
                    await self.on_error(f"Transfer rejected: {reason}")

        @self.sio.event
        async def transfer_cancelled(data):
            """Передача отменена"""
            self.is_sending = False
            if self.on_error:
                await self.on_error("Transfer cancelled by recipient")

    def _setup_server_events(self):
        """Настроить события сервера"""

        @self.server_sio.event
        async def connect(sid, environ):
            """Клиент подключился"""
            pass

        @self.server_sio.event
        async def disconnect(sid):
            """Клиент отключился"""
            # Очистить текущую передачу если она была от этого клиента
            if self.current_transfer and self.current_transfer.get('sid') == sid:
                self.current_transfer = None

        @self.server_sio.event
        async def transfer_request(sid, data):
            """Запрос на передачу файла"""
            # Получить IP отправителя
            sender_ip = data.get('ip', 'unknown')

            # Проверить лимит запросов с одного IP
            if not self._check_request_limit(sender_ip):
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'too_many_requests'
                }, room=sid)

                # Автоматически добавить в чёрный список
                if self.on_error:
                    await self.on_error(f"Too many requests from {sender_ip}, auto-blacklisted")

                return

            # Проверить размер файла
            if data['file_size'] > self.max_file_size:
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'file_too_large',
                    'max_size': self.max_file_size
                }, room=sid)
                return

            # Добавить запрос в очередь
            request = {
                'sid': sid,
                'ip': sender_ip,
                'nickname': data.get('nickname', 'Anonymous'),
                'filename': data['filename'],
                'file_size': data['file_size'],
                'timestamp': datetime.now(),
                'show_nickname': data.get('show_nickname', True),
                'encrypted': data.get('encrypted', False)
            }

            # Если уже идёт передача, поставить в очередь
            if self.current_transfer:
                self.request_queue.append(request)
            else:
                self.current_transfer = request

                # Уведомить пользователя о входящем запросе
                if self.on_request:
                    await self.on_request(request)

        @self.server_sio.event
        async def file_chunk(sid, data):
            """Получен чанк файла"""
            if not self.current_transfer or self.current_transfer.get('sid') != sid:
                return

            chunk_data = data['chunk']
            chunk_index = data['index']
            total_chunks = data['total_chunks']

            # Сохранить чанк
            if 'file_handle' in self.current_transfer:
                self.current_transfer['file_handle'].write(chunk_data)

            # Обновить прогресс
            bytes_received = (chunk_index + 1) * len(chunk_data)
            total_bytes = self.current_transfer['file_size']
            progress = min(100, int((bytes_received / total_bytes) * 100))

            # Рассчитать скорость
            if 'start_time' not in self.current_transfer:
                self.current_transfer['start_time'] = time.time()

            elapsed = time.time() - self.current_transfer['start_time']
            speed = bytes_received / elapsed if elapsed > 0 else 0

            if self.on_progress:
                await self.on_progress(progress, bytes_received, total_bytes, speed)

            # Отправить подтверждение
            await self.server_sio.emit('chunk_received', {
                'index': chunk_index,
                'progress': progress
            }, room=sid)

            # Если все чанки получены
            if chunk_index + 1 == total_chunks:
                if 'file_handle' in self.current_transfer:
                    self.current_transfer['file_handle'].close()

                await self.server_sio.emit('transfer_complete', {
                    'message': 'File received successfully'
                }, room=sid)

                if self.on_complete:
                    saved_path = self.current_transfer.get('save_path')
                    await self.on_complete(True, f"File saved to {saved_path}")

                # Перейти к следующему запросу в очереди
                self.current_transfer = None
                await self._process_next_request()

        @self.server_sio.event
        async def cancel_transfer(sid, data):
            """Отмена передачи отправителем"""
            if self.current_transfer and self.current_transfer.get('sid') == sid:
                # Закрыть и удалить файл
                if 'file_handle' in self.current_transfer:
                    self.current_transfer['file_handle'].close()

                if 'save_path' in self.current_transfer:
                    try:
                        Path(self.current_transfer['save_path']).unlink()
                    except:
                        pass

                if self.on_error:
                    await self.on_error("Transfer cancelled by sender")

                self.current_transfer = None
                await self._process_next_request()

    def _check_request_limit(self, ip: str) -> bool:
        """Проверить лимит запросов с IP"""
        current_time = time.time()

        # Очистить старые запросы (старше 5 минут)
        if ip in self.ip_request_count:
            self.ip_request_count[ip] = [
                ts for ts in self.ip_request_count[ip]
                if current_time - ts < 300
            ]
        else:
            self.ip_request_count[ip] = []

        # Проверить количество запросов
        if len(self.ip_request_count[ip]) >= 2:
            return False

        # Добавить новый запрос
        self.ip_request_count[ip].append(current_time)
        return True

    async def _process_next_request(self):
        """Обработать следующий запрос из очереди"""
        if self.request_queue:
            self.current_transfer = self.request_queue.pop(0)
            if self.on_request:
                await self.on_request(self.current_transfer)

    async def send_file(self, filepath: Path, recipient_ip: str, port: int = 5000,
                        password: Optional[str] = None, encrypt: bool = True,
                        show_nickname: bool = True) -> bool:
        """Отправить файл"""
        try:
            if not filepath.exists():
                if self.on_error:
                    await self.on_error("File not found")
                return False

            self.is_sending = True

            # Зашифровать файл если требуется
            file_to_send = filepath
            if encrypt:
                from core.crypto import get_crypto_instance
                crypto = get_crypto_instance()

                encrypted_path = filepath.parent / f"{filepath.name}.enc.tmp"
                success, result = crypto.encrypt_file(filepath, encrypted_path, password)

                if not success:
                    if self.on_error:
                        await self.on_error(f"Encryption failed: {result}")
                    return False

                file_to_send = encrypted_path

            # Подключиться к получателю
            server_url = f"http://{recipient_ip}:{port}"

            try:
                await self.sio.connect(server_url)
            except Exception as e:
                if self.on_error:
                    await self.on_error(f"Connection failed: {str(e)}")
                return False

            # Зашифровать никнейм
            nickname_to_send = self.nickname
            if show_nickname:
                from core.crypto import get_crypto_instance
                crypto = get_crypto_instance()
                nickname_to_send = crypto.encrypt_nickname(self.nickname)
            else:
                nickname_to_send = None

            # Отправить запрос на передачу
            file_size = file_to_send.stat().st_size
            local_ip = get_local_ip()

            await self.sio.emit('transfer_request', {
                'ip': local_ip,
                'nickname': nickname_to_send,
                'filename': filepath.name,  # Оригинальное имя
                'file_size': file_size,
                'show_nickname': show_nickname,
                'encrypted': encrypt
            })

            # Ждать подтверждения (с таймаутом)
            await asyncio.sleep(1)

            # Отправлять файл по частям
            chunk_size = 64 * 1024  # 64 KB
            total_chunks = (file_size + chunk_size - 1) // chunk_size

            start_time = time.time()

            with open(file_to_send, 'rb') as f:
                for i in range(total_chunks):
                    chunk = f.read(chunk_size)

                    await self.sio.emit('file_chunk', {
                        'chunk': chunk,
                        'index': i,
                        'total_chunks': total_chunks
                    })

                    # Обновить прогресс
                    bytes_sent = (i + 1) * len(chunk)
                    progress = min(100, int((bytes_sent / file_size) * 100))

                    elapsed = time.time() - start_time
                    speed = bytes_sent / elapsed if elapsed > 0 else 0

                    if self.on_progress:
                        await self.on_progress(progress, bytes_sent, file_size, speed)

                    # Небольшая задержка чтобы не перегружать сеть
                    await asyncio.sleep(0.01)

            # Удалить временный зашифрованный файл
            if encrypt and file_to_send != filepath:
                file_to_send.unlink()

            # Ждать подтверждения завершения
            await asyncio.sleep(1)

            await self.sio.disconnect()

            self.is_sending = False
            return True

        except Exception as e:
            self.is_sending = False
            if self.on_error:
                await self.on_error(f"Send error: {str(e)}")
            return False

    async def start_receiving(self, port: int = 5000, save_dir: Path = None):
        """Начать принимать файлы"""
        self.is_receiving = True

        if save_dir is None:
            save_dir = Path.cwd()

        save_dir.mkdir(parents=True, exist_ok=True)

        # Создать ASGI приложение
        from aiohttp import web

        app = web.Application()
        self.server_sio.attach(app)

        # Сохранить директорию для сохранения
        self.save_directory = save_dir

        runner = web.AppRunner(app)
        await runner.setup()

        site = web.TCPSite(runner, '0.0.0.0', port)

        try:
            await site.start()

            # Получить и показать IP адрес
            local_ip = get_local_ip()
            if self.on_connection_change:
                await self.on_connection_change(True, f"Listening on {local_ip}:{port}")

            # Держать сервер запущенным
            while self.is_receiving:
                await asyncio.sleep(1)

        except Exception as e:
            if self.on_error:
                await self.on_error(f"Server error: {str(e)}")
        finally:
            await runner.cleanup()

    def stop_receiving(self):
        """Остановить приём файлов"""
        self.is_receiving = False

    async def accept_transfer(self, save_path: Path) -> bool:
        """Принять текущую передачу"""
        if not self.current_transfer:
            return False

        try:
            # Открыть файл для записи
            save_path.parent.mkdir(parents=True, exist_ok=True)

            self.current_transfer['file_handle'] = open(save_path, 'wb')
            self.current_transfer['save_path'] = save_path

            # Отправить подтверждение
            await self.server_sio.emit('transfer_accepted', room=self.current_transfer['sid'])

            return True

        except Exception as e:
            if self.on_error:
                await self.on_error(f"Error accepting transfer: {str(e)}")
            return False

    async def reject_transfer(self, blacklist: bool = False, duration: str = None):
        """Отклонить текущую передачу"""
        if not self.current_transfer:
            return

        reason = 'rejected'

        if blacklist:
            reason = 'blacklisted'

            # Добавить в чёрный список
            if duration:
                from config.settings import settings
                sender_ip = self.current_transfer['ip']
                settings.add_to_blacklist(sender_ip, duration)

        # Отправить отклонение
        await self.server_sio.emit('transfer_rejected', {
            'reason': reason
        }, room=self.current_transfer['sid'])

        self.current_transfer = None

        # Обработать следующий запрос
        await self._process_next_request()

    async def cancel_transfer(self):
        """Отменить текущую передачу"""
        if self.is_sending and self.sio.connected:
            await self.sio.emit('cancel_transfer')
            await self.sio.disconnect()
            self.is_sending = False

        if self.current_transfer:
            # Закрыть и удалить файл
            if 'file_handle' in self.current_transfer:
                self.current_transfer['file_handle'].close()

            if 'save_path' in self.current_transfer:
                try:
                    Path(self.current_transfer['save_path']).unlink()
                except:
                    pass

            self.current_transfer = None


def get_network_transfer() -> NetworkTransfer:
    """Получить экземпляр NetworkTransfer с настройками из конфига"""
    from config.settings import settings

    nickname = settings.get('network.nickname', 'Anonymous')
    max_size = settings.get('network.max_file_size', 5368709120)

    return NetworkTransfer(nickname=nickname, max_file_size=max_size)