import socketio
import asyncio
import os
import time
from pathlib import Path
from typing import Optional, Callable, Dict, Any
from datetime import datetime
from utils.helpers import (
    get_local_ip, format_size, format_transfer_speed, calculate_eta,
    is_encrypted_file, validate_ip
)


class NetworkTransfer:
    def __init__(self, nickname: str = "Anonymous", max_file_size: int = 5368709120,
                 settings_obj=None):
        self.nickname = nickname
        self.max_file_size = max_file_size
        # Явные настройки (например, из меню). Если не переданы,
        # используется глобальный singleton из config.settings.
        self._settings_obj = settings_obj
        self.sio = socketio.AsyncClient(
            reconnection=True,
            reconnection_attempts=5,
            reconnection_delay=1,
            reconnection_delay_max=5
        )
        self.server_sio = socketio.AsyncServer(
            async_mode='aiohttp',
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
        self._peer_ips: Dict[str, str] = {}  # sid -> реальный IP пира (из environ)
        self.save_directory: Optional[Path] = None

        # Синхронизация отправителя: события принятия/завершения
        self._accept_event: Optional[asyncio.Event] = None
        self._done_event: Optional[asyncio.Event] = None
        self._send_outcome: Optional[str] = None
        self._intentional_disconnect = False

        self._setup_client_events()
        self._setup_server_events()

    # ------------------------------------------------------------------
    # Внутренние помощники
    # ------------------------------------------------------------------

    def _get_settings(self):
        """Объект настроек: переданный явно или глобальный singleton"""
        if self._settings_obj is not None:
            return self._settings_obj
        try:
            from config.settings import settings
            return settings
        except Exception:
            return None

    def _blacklist_status(self, ip: str):
        """True/'permanent'/datetime, если IP в чёрном списке, иначе None"""
        settings = self._get_settings()
        if settings is None:
            return None
        try:
            return settings.check_blacklist(ip)
        except Exception:
            return None

    def _add_to_blacklist(self, ip: str, duration: str) -> bool:
        settings = self._get_settings()
        if settings is None:
            return False
        try:
            return bool(settings.add_to_blacklist(ip, duration))
        except Exception:
            return False

    def _crypto(self):
        """Crypto с числом итераций из настроек"""
        from core.crypto import Crypto
        settings = self._get_settings()
        iterations = 100000
        if settings is not None:
            try:
                iterations = settings.get_iteration_count()
            except Exception:
                try:
                    iterations = settings.get('encryption.iterations', 100000)
                except Exception:
                    iterations = 100000
        try:
            return Crypto(iterations=iterations)
        except Exception:
            return Crypto(iterations=100000)

    def _default_password(self) -> str:
        settings = self._get_settings()
        if settings is not None:
            try:
                return settings.get_default_password()
            except Exception:
                pass
        return "dimasbotyara"

    def _set_send_outcome(self, outcome: str, *, done: bool = False):
        """Зафиксировать результат ожидания со стороны отправителя"""
        self._send_outcome = outcome
        if self._accept_event is not None:
            self._accept_event.set()
        if done and self._done_event is not None:
            self._done_event.set()

    def _cleanup_current_transfer(self, delete_partial: bool = True):
        """Закрыть и (при необходимости) удалить текущую принимаемую передачу"""
        current = self.current_transfer
        if not current:
            return

        handle = current.pop('file_handle', None)
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass

        save_path = current.get('save_path')
        if delete_partial and save_path:
            try:
                Path(save_path).unlink()
            except Exception:
                pass

        self.current_transfer = None

    # ------------------------------------------------------------------
    # Клиентская сторона (отправка)
    # ------------------------------------------------------------------

    def _setup_client_events(self):
        """Настроить события клиента"""

        @self.sio.event
        async def connect():
            if self.on_connection_change:
                await self.on_connection_change(True, "Connected")

        @self.sio.event
        async def disconnect():
            # Незавершённое ожидание принятия не должно висеть до таймаута
            if self._accept_event is not None and not self._accept_event.is_set():
                self._set_send_outcome('disconnected', done=True)
            if self.on_connection_change and not self._intentional_disconnect:
                await self.on_connection_change(False, "Disconnected")

        @self.sio.event
        async def connect_error(data):
            if self.on_error:
                await self.on_error(f"Connection error: {data}")

        @self.sio.event
        async def transfer_accepted(data=None):
            """Получатель принял передачу — теперь можно отправлять чанки"""
            self._set_send_outcome('accepted')

        @self.sio.event
        async def chunk_received(data):
            """Подтверждение чанка от получателя (прогресс ведём сами)"""
            pass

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
            self._set_send_outcome('completed', done=True)
            if self.on_complete:
                await self.on_complete(True, data.get('message', 'Transfer complete'))

        @self.sio.event
        async def transfer_rejected(data):
            """Передача отклонена"""
            self.is_sending = False
            reason = data.get('reason', 'rejected') if isinstance(data, dict) else 'rejected'
            self._set_send_outcome('rejected', done=True)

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
            self._set_send_outcome('cancelled', done=True)
            if self.on_error:
                await self.on_error("Transfer cancelled by recipient")

    # ------------------------------------------------------------------
    # Серверная сторона (приём)
    # ------------------------------------------------------------------

    def _setup_server_events(self):
        """Настроить события сервера"""

        @self.server_sio.event
        async def connect(sid, environ):
            """Клиент подключился: запоминаем его реальный IP"""
            remote_addr = None
            if isinstance(environ, dict):
                remote_addr = environ.get('REMOTE_ADDR') or environ.get('HTTP_REMOTE_ADDR')
            if remote_addr:
                # Доверяем только адресу соединения, а не полю 'ip'
                # в пакете: его отправитель может подделать.
                self._peer_ips[sid] = str(remote_addr).split(',')[0].strip()

        @self.server_sio.event
        async def disconnect(sid):
            """Клиент отключился"""
            self._peer_ips.pop(sid, None)
            # Очистить текущую передачу, если она была от этого клиента,
            # и перейти к следующему запросу в очереди
            if self.current_transfer and self.current_transfer.get('sid') == sid:
                self._cleanup_current_transfer(delete_partial=True)
                await self._process_next_request()

        @self.server_sio.event
        async def transfer_request(sid, data):
            """Запрос на передачу файла"""
            if not isinstance(data, dict):
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'invalid_request'
                }, room=sid)
                return

            # Реальный IP из соединения; заявленный в пакете — только запасной
            sender_ip = self._peer_ips.get(sid) or data.get('ip') or 'unknown'
            if not isinstance(sender_ip, str) or not validate_ip(sender_ip):
                sender_ip = data.get('ip') if validate_ip(str(data.get('ip', ''))) else 'unknown'

            # Валидация обязательных полей: битые пакеты не должны ронять обработчик
            filename = data.get('filename')
            file_size = data.get('file_size')
            if isinstance(file_size, bool) or not isinstance(file_size, (int, float)):
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'invalid_request'
                }, room=sid)
                return
            file_size = int(file_size)
            if not isinstance(filename, str) or not filename.strip() or file_size < 0:
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'invalid_request'
                }, room=sid)
                return

            # Чёрный список должен проверяться до всего остального,
            # иначе блокировки ни на что не влияют.
            if self._blacklist_status(sender_ip):
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'blacklisted'
                }, room=sid)
                return

            # Проверить лимит запросов с одного IP
            if not self._check_request_limit(sender_ip):
                await self.server_sio.emit('transfer_rejected', {
                    'reason': 'too_many_requests'
                }, room=sid)

                # Автоматически добавить в чёрный список (обещанное сообщение)
                if validate_ip(sender_ip) and self._add_to_blacklist(sender_ip, 'permanent'):
                    if self.on_error:
                        await self.on_error(f"Too many requests from {sender_ip}, auto-blacklisted")

                return

            # Проверить размер файла (0 в настройках означает "без лимита")
            if self.max_file_size and self.max_file_size > 0 and file_size > self.max_file_size:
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
                'filename': filename,
                'file_size': file_size,
                'timestamp': datetime.now(),
                'show_nickname': bool(data.get('show_nickname', True)),
                'encrypted': bool(data.get('encrypted', False)),
                'bytes_received': 0,
                'expected_index': 0,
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
            if not isinstance(data, dict):
                return

            chunk_data = data.get('chunk')
            if isinstance(chunk_data, str):
                chunk_data = chunk_data.encode('utf-8')
            elif isinstance(chunk_data, (bytearray, memoryview)):
                chunk_data = bytes(chunk_data)
            elif not isinstance(chunk_data, bytes):
                return

            chunk_index = data.get('index')
            total_chunks = data.get('total_chunks')
            if not isinstance(chunk_index, int) or isinstance(chunk_index, bool):
                return
            if not isinstance(total_chunks, int) or isinstance(total_chunks, bool):
                return
            if chunk_index < 0 or total_chunks <= 0 or chunk_index >= total_chunks:
                return

            # Принимаем только ожидаемый по порядку чанк: дубли/пропуски
            # ломали бы содержимое файла.
            if chunk_index != self.current_transfer.get('expected_index', 0):
                return

            # Файл ещё не открыт (пользователь не принял передачу):
            # чанки корректного отправителя сюда не попадают, потому что
            # он ждёт transfer_accepted. Не теряем молча и не подтверждаем ложно.
            if 'file_handle' not in self.current_transfer:
                return

            self.current_transfer['file_handle'].write(chunk_data)
            self.current_transfer['bytes_received'] = (
                self.current_transfer.get('bytes_received', 0) + len(chunk_data)
            )
            self.current_transfer['expected_index'] = chunk_index + 1

            # Обновить прогресс по фактически принятым байтам
            bytes_received = self.current_transfer['bytes_received']
            total_bytes = self.current_transfer['file_size']
            progress = 100 if total_bytes == 0 else min(
                100, int((bytes_received / total_bytes) * 100))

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
                if bytes_received != total_bytes:
                    # Размер не сошёлся: файл повреждён, удаляем его
                    save_path = self.current_transfer.get('save_path')
                    self._cleanup_current_transfer(delete_partial=True)
                    await self.server_sio.emit('transfer_rejected', {
                        'reason': 'corrupted'
                    }, room=sid)
                    if self.on_error:
                        await self.on_error(
                            f"Received size mismatch for {save_path}: "
                            f"expected {total_bytes} bytes, got {bytes_received}"
                        )
                    await self._process_next_request()
                    return

                handle = self.current_transfer.pop('file_handle', None)
                if handle is not None:
                    try:
                        handle.close()
                    except Exception:
                        pass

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
        async def cancel_transfer(sid, data=None):
            """Отмена передачи отправителем"""
            if self.current_transfer and self.current_transfer.get('sid') == sid:
                self._cleanup_current_transfer(delete_partial=True)

                if self.on_error:
                    await self.on_error("Transfer cancelled by sender")

                await self._process_next_request()

    def _check_request_limit(self, ip: str) -> bool:
        """Проверить лимит запросов с IP"""
        current_time = time.time()

        # Очистить старые запросы (старше 5 минут), не копя пустые ключи
        timestamps = [
            ts for ts in self.ip_request_count.get(ip, [])
            if current_time - ts < 300
        ]

        # Проверить количество запросов
        if len(timestamps) >= 2:
            self.ip_request_count[ip] = timestamps
            return False

        # Добавить новый запрос
        timestamps.append(current_time)
        self.ip_request_count[ip] = timestamps
        return True

    async def _process_next_request(self):
        """Обработать следующий запрос из очереди"""
        if self.request_queue:
            self.current_transfer = self.request_queue.pop(0)
            if self.on_request:
                await self.on_request(self.current_transfer)

    # ------------------------------------------------------------------
    # Отправка
    # ------------------------------------------------------------------

    async def send_file(self, filepath: Path, recipient_ip: str, port: int = 5000,
                        password: Optional[str] = None, encrypt: bool = True,
                        show_nickname: bool = True) -> bool:
        """Отправить файл

        Отправитель ждёт явного transfer_accepted от получателя и
        только после этого шлёт чанки. Иначе чанки, отправленные пока
        пользователь думает, терялись, а обе стороны считали передачу
        успешной.
        """
        filepath = Path(filepath)
        file_to_send = filepath
        temp_path: Optional[Path] = None
        connected = False

        # События handshake создаём до подключения, чтобы обработчики
        # не пропустили быстрый reject/accept.
        self._accept_event = asyncio.Event()
        self._done_event = asyncio.Event()
        self._send_outcome = None
        self._intentional_disconnect = False
        self.is_sending = True

        try:
            if not filepath.is_file():
                if self.on_error:
                    await self.on_error("File not found")
                return False

            crypto = self._crypto()

            # Зашифровать файл если требуется
            if encrypt:
                if password is None:
                    password = self._default_password()

                temp_path = filepath.parent / f"{filepath.name}.enc.tmp"
                success, result = crypto.encrypt_file(filepath, temp_path, password)

                if not success:
                    if self.on_error:
                        await self.on_error(f"Encryption failed: {result}")
                    return False

                file_to_send = temp_path

            # Подключиться к получателю
            server_url = f"http://{recipient_ip}:{port}"

            try:
                await self.sio.connect(server_url)
                connected = True
            except Exception as e:
                if self.on_error:
                    await self.on_error(f"Connection failed: {str(e)}")
                return False

            # Зашифровать никнейм
            if show_nickname:
                nickname_to_send = crypto.encrypt_nickname(self.nickname)
            else:
                nickname_to_send = None

            file_size = file_to_send.stat().st_size
            local_ip = get_local_ip()

            transmitted_name = file_to_send.name
            if encrypt and not transmitted_name.lower().endswith('.enc'):
                transmitted_name = f"{filepath.name}.enc"
            encrypted_flag = bool(encrypt or is_encrypted_file(filepath))

            await self.sio.emit('transfer_request', {
                'ip': local_ip,
                'nickname': nickname_to_send,
                'filename': transmitted_name,
                'file_size': file_size,
                'show_nickname': show_nickname,
                'encrypted': encrypted_flag
            })

            # Ждать именно принятия/отклонения, а не фиксированную паузу
            try:
                await asyncio.wait_for(self._accept_event.wait(), timeout=120)
            except (asyncio.TimeoutError, TimeoutError):
                if self.on_error:
                    await self.on_error("Timed out waiting for recipient response")
                return False

            if self._send_outcome != 'accepted':
                # Причина уже сообщена через on_error в обработчике reject
                return False

            # Отправлять файл по частям. Пустой файл передаётся одним
            # пустым чанком, иначе получатель никогда не узнает о конце.
            chunk_size = 64 * 1024  # 64 KB
            total_chunks = max(1, (file_size + chunk_size - 1) // chunk_size)

            start_time = time.time()
            bytes_sent = 0

            with open(file_to_send, 'rb') as f:
                for i in range(total_chunks):
                    if self._send_outcome in ('rejected', 'cancelled', 'disconnected'):
                        return False

                    chunk = f.read(chunk_size)

                    await self.sio.emit('file_chunk', {
                        'chunk': chunk,
                        'index': i,
                        'total_chunks': total_chunks
                    })

                    bytes_sent += len(chunk)
                    progress = 100 if file_size == 0 else min(
                        100, int((bytes_sent / file_size) * 100))

                    elapsed = time.time() - start_time
                    speed = bytes_sent / elapsed if elapsed > 0 else 0

                    if self.on_progress:
                        await self.on_progress(progress, bytes_sent, file_size, speed)

                    # Небольшая задержка чтобы не перегружать сеть
                    await asyncio.sleep(0.01)

            # Дождаться подтверждения завершения от получателя
            if not self._done_event.is_set():
                try:
                    await asyncio.wait_for(self._done_event.wait(), timeout=10)
                except (asyncio.TimeoutError, TimeoutError):
                    if self.on_error:
                        await self.on_error("Timed out waiting for transfer confirmation")
                    return False

            return self._send_outcome == 'completed'

        except Exception as e:
            if self.on_error:
                await self.on_error(f"Send error: {str(e)}")
            return False
        finally:
            self.is_sending = False

            # Всегда убираем временный зашифрованный файл
            if temp_path is not None:
                try:
                    if temp_path.is_file():
                        temp_path.unlink()
                except Exception:
                    pass

            if connected:
                self._intentional_disconnect = True
                try:
                    if self.sio.connected:
                        await self.sio.disconnect()
                except Exception:
                    pass

            self._accept_event = None
            self._done_event = None
            self._send_outcome = None
            self._intentional_disconnect = False

    # ------------------------------------------------------------------
    # Приём
    # ------------------------------------------------------------------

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

        try:
            await runner.setup()

            site = web.TCPSite(runner, '0.0.0.0', port)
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
            save_path = Path(save_path)
            save_path.parent.mkdir(parents=True, exist_ok=True)

            # Закрыть предыдущий дескриптор, если accept вызван повторно
            old_handle = self.current_transfer.pop('file_handle', None)
            if old_handle is not None:
                try:
                    old_handle.close()
                except Exception:
                    pass

            self.current_transfer['file_handle'] = open(save_path, 'wb')
            self.current_transfer['save_path'] = save_path
            self.current_transfer['bytes_received'] = 0
            self.current_transfer['expected_index'] = 0
            self.current_transfer.pop('start_time', None)

            # Отправить подтверждение: отправитель только после этого
            # начинает слать чанки
            await self.server_sio.emit('transfer_accepted', {}, room=self.current_transfer['sid'])

            return True

        except Exception as e:
            if self.on_error:
                await self.on_error(f"Error accepting transfer: {str(e)}")
            # Не оставлять "висящий" запрос без активного состояния
            self._cleanup_current_transfer(delete_partial=True)
            await self._process_next_request()
            return False

    async def reject_transfer(self, blacklist: bool = False, duration: str = None):
        """Отклонить текущую передачу"""
        if not self.current_transfer:
            return

        reason = 'rejected'
        sender_ip = self.current_transfer.get('ip')
        sid = self.current_transfer.get('sid')

        if blacklist:
            reason = 'blacklisted'
            if sender_ip and validate_ip(str(sender_ip)):
                self._add_to_blacklist(str(sender_ip), duration or 'permanent')

        # Отправить отклонение
        await self.server_sio.emit('transfer_rejected', {
            'reason': reason
        }, room=sid)

        self._cleanup_current_transfer(delete_partial=False)

        # Обработать следующий запрос
        await self._process_next_request()

    async def cancel_transfer(self):
        """Отменить текущую передачу"""
        if self.is_sending and self.sio.connected:
            self._intentional_disconnect = True
            await self.sio.emit('cancel_transfer')
            await self.sio.disconnect()
            self.is_sending = False

        if self.current_transfer:
            self._cleanup_current_transfer(delete_partial=True)
            await self._process_next_request()


def get_network_transfer(settings_obj=None) -> NetworkTransfer:
    """Получить экземпляр NetworkTransfer с настройками из конфига"""
    if settings_obj is None:
        from config.settings import settings as settings_obj

    nickname = settings_obj.get('network.nickname', 'Anonymous') or 'Anonymous'
    max_size = settings_obj.get('network.max_file_size', 5368709120)
    if isinstance(max_size, bool) or not isinstance(max_size, int):
        try:
            max_size = int(max_size)
        except Exception:
            max_size = 5368709120

    return NetworkTransfer(
        nickname=nickname,
        max_file_size=max_size,
        settings_obj=settings_obj,
    )
