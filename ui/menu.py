import os
import sys
import asyncio
from pathlib import Path
from typing import Optional
from datetime import datetime
from rich.console import Console
from rich.markup import escape as rich_escape
from config.themes import THEMES, get_theme_list
from config.settings import Settings
from config.languages import get_text
from ui.prompts import (
    Prompts, ProgressDisplay, TableDisplay,
    create_prompts, create_progress_display
)
from core.crypto import Crypto, get_crypto_instance
from core.file_handler import FileHandler, get_file_handler
from utils.helpers import (
    clear_screen, format_size, get_masquerade_extensions,
    is_compressible_extension, get_local_ip, is_encrypted_file,
    validate_ip, detect_russian_layout, expand_path,
    sanitize_filename, get_unique_path
)


class MainMenu:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.language = settings.get('language', 'en')
        self.theme_name = settings.get('theme', 'arch_blue')
        if self.theme_name not in THEMES:
            self.theme_name = 'arch_blue'
        self.theme = THEMES[self.theme_name]

        self.console = Console(theme=self.theme['theme'])
        self.prompts = create_prompts(self.language, self.theme_name)
        self.progress = create_progress_display(self.theme_name)
        self.table = TableDisplay(self.theme_name)

        # Настройки берём из переданного объекта, а не из глобального
        # singleton: иначе загруженный конфиг не виден вспомогательным
        # фабрикам (Crypto/FileHandler/Network), и они тихо используют
        # значения по умолчанию вместо пользовательских.
        try:
            iterations = settings.get_iteration_count()
        except Exception:
            iterations = None
        self.crypto = get_crypto_instance(iterations)
        self.file_handler = get_file_handler(self.settings)

    def t(self, section: str, key: str, default: str = "") -> str:
        """Быстрый доступ к переводам"""
        return get_text(self.language, section, key, default)

    def run(self):
        """Запустить главное меню"""
        while True:
            clear_screen()
            self._show_title()

            choice = self._show_main_menu()

            if choice is None or choice == self.t('menu', 'exit'):
                clear_screen()
                break
            elif choice == self.t('menu', 'encrypt_text'):
                self._encrypt_text()
            elif choice == self.t('menu', 'decrypt_text'):
                self._decrypt_text()
            elif choice == self.t('menu', 'encrypt_file'):
                self._encrypt_file()
            elif choice == self.t('menu', 'decrypt_file'):
                self._decrypt_file()
            elif choice == self.t('menu', 'network_transfer'):
                self._network_menu()
            elif choice == self.t('menu', 'settings'):
                self._settings_menu()

    def _show_title(self):
        """Заголовок"""
        primary = self.theme['colors']['primary']
        self.console.print()
        self.console.print(f"   [{primary} bold]botyaraenc[/{primary} bold]")
        self.console.print()

    def _show_main_menu(self) -> Optional[str]:
        """Главное меню"""
        self.prompts.print_label(self.t('menu', 'title'))

        choices = [
            self.t('menu', 'encrypt_text'),
            self.t('menu', 'decrypt_text'),
            self.t('menu', 'encrypt_file'),
            self.t('menu', 'decrypt_file'),
            self.t('menu', 'network_transfer'),
            self.t('menu', 'settings'),
            self.t('menu', 'exit'),
        ]

        return self.prompts.select("", choices=choices)

    # ==========================================
    #  Шифрование текста
    # ==========================================

    def _encrypt_text(self):
        """Шифрование текста"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('menu', 'encrypt_text'))

        text = self.prompts.text_input(self.t('crypto', 'enter_text'))
        if text is None or not text.strip():
            return

        password = self._ask_password()
        if password is None:
            return

        self.console.print()

        with self.progress.show_spinner(self.t('crypto', 'encrypting')) as live:
            encrypted = self.crypto.encrypt_text(text, password)

        self.console.print()
        self.prompts.print_success(self.t('crypto', 'encrypted_result'))
        self.console.print()
        self.console.print(f"   [dim]{encrypted}[/dim]")
        self.console.print()

        self._maybe_show_sha256_text(encrypted)
        self._try_copy_clipboard(encrypted)

        self.prompts.wait_for_key()

    # ==========================================
    #  Расшифровка текста
    # ==========================================

    def _decrypt_text(self):
        """Расшифровка текста"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('menu', 'decrypt_text'))

        encrypted = self.prompts.text_input(self.t('crypto', 'enter_encrypted'))
        if encrypted is None or not encrypted.strip():
            return

        password = self._ask_password()
        if password is None:
            return

        self.console.print()

        with self.progress.show_spinner(self.t('crypto', 'decrypting')) as live:
            decrypted = self.crypto.decrypt_text(encrypted.strip(), password)

        self.console.print()

        if decrypted is not None:
            self.prompts.print_success(self.t('crypto', 'decrypted_result'))
            self.console.print()
            # Расшифрованный текст — пользовательские данные: не давать
            # Rich трактовать "[...]" в нём как разметку
            self.console.print(f"   {rich_escape(decrypted)}")
        else:
            self.prompts.print_error(self.t('crypto', 'wrong_password'))

        self.console.print()
        self.prompts.wait_for_key()

    # ==========================================
    #  Шифрование файла
    # ==========================================

    def _encrypt_file(self):
        """Шифрование файла"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('menu', 'encrypt_file'))

        filepath_str = self.prompts.path_input(self.t('crypto', 'select_file'))
        if filepath_str is None:
            return

        filepath = expand_path(filepath_str)

        if not filepath.exists() or not filepath.is_file():
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return

        max_size = self.settings.get('network.max_file_size', 0)
        if max_size > 0:
            size_ok, size_msg = self.file_handler.check_file_size(filepath, max_size)
            if not size_ok:
                self.prompts.print_error(f"{self.t('crypto', 'file_too_large')} {format_size(max_size)}")
                self.prompts.wait_for_key()
                return

        file_info = self.file_handler.get_file_info(filepath)
        if not file_info:
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return
        self.console.print()
        self.prompts.print_kv(self.t('network', 'file_name'), file_info['name'])
        self.prompts.print_kv(self.t('network', 'file_size'), file_info['size_formatted'])
        self.console.print()

        masquerade_ext = None
        masquerade_choices = [
            self.t('crypto', 'masquerade_no'),
            self.t('crypto', 'masquerade_yes'),
        ]

        masquerade = self.prompts.select(
            self.t('crypto', 'masquerade_prompt'),
            choices=masquerade_choices,
            default=masquerade_choices[0]
        )

        if masquerade == self.t('crypto', 'masquerade_yes'):
            masquerade_ext = self._select_masquerade_extension()
            if masquerade_ext is None:
                return

        password = self._ask_password()
        if password is None:
            return

        files_dir = Path(self.settings.get('paths.files_dir', '.'))
        output_path = self.file_handler.prepare_output_path(
            filepath, files_dir, masquerade=masquerade_ext
        )

        self.console.print()

        progress = self.progress.show_progress_bar(
            self.t('crypto', 'encrypting'),
            file_info['size']
        )

        with progress:
            task = progress.add_task(
                self.t('crypto', 'encrypting'),
                total=file_info['size']
            )

            def progress_callback(percent, current, total):
                progress.update(task, completed=current)

            success, result = self.crypto.encrypt_file(
                filepath, output_path, password,
                progress_callback=progress_callback
            )

        self.console.print()

        if success:
            self.prompts.print_success(self.t('crypto', 'encrypted_success'))
            self.prompts.print_kv(self.t('crypto', 'saved_to'), str(output_path))
            self._maybe_show_sha256_hash(result)
        else:
            self.prompts.print_error(f"{self.t('common', 'error')}: {result}")

        self.console.print()
        self.prompts.wait_for_key()

    # ==========================================
    #  Расшифровка файла
    # ==========================================

    def _decrypt_file(self):
        """Расшифровка файла"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('menu', 'decrypt_file'))

        files_dir = Path(self.settings.get('paths.files_dir', '.'))
        encrypted_files = self.file_handler.get_encrypted_files(files_dir)

        if encrypted_files:
            file_infos = []
            for f in encrypted_files:
                info = self.file_handler.get_file_info(f)
                if info:
                    file_infos.append(info)
            if file_infos:
                self.table.show_file_list(file_infos)
                self.console.print()

        filepath_str = self.prompts.path_input(self.t('crypto', 'select_file'))
        if filepath_str is None:
            return

        filepath = expand_path(filepath_str)

        if not filepath.exists() or not filepath.is_file():
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return

        file_info = self.file_handler.get_file_info(filepath)
        if not file_info:
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return
        self.console.print()
        self.prompts.print_kv(self.t('network', 'file_name'), file_info['name'])
        self.prompts.print_kv(self.t('network', 'file_size'), file_info['size_formatted'])
        self.console.print()

        password = self._ask_password()
        if password is None:
            return

        output_name = self.file_handler.get_decrypted_name(filepath)
        # Не перезаписывать существующий файл (например, оригинал рядом
        # с .enc): при занятом имени добавляем _1, _2, ...
        output_path = get_unique_path(filepath.parent / output_name)

        self.console.print()

        progress = self.progress.show_progress_bar(
            self.t('crypto', 'decrypting'),
            file_info['size']
        )

        with progress:
            task = progress.add_task(
                self.t('crypto', 'decrypting'),
                total=file_info['size']
            )

            def progress_callback(percent, current, total):
                progress.update(task, completed=current)

            success, result = self.crypto.decrypt_file(
                filepath, output_path, password,
                progress_callback=progress_callback
            )

        self.console.print()

        if success:
            self.prompts.print_success(self.t('crypto', 'decrypted_success'))
            self.prompts.print_kv(self.t('crypto', 'saved_to'), result)
        else:
            self.prompts.print_error(self.t('crypto', 'wrong_password'))

        self.console.print()
        self.prompts.wait_for_key()

    # ==========================================
    #  Вспомогательные
    # ==========================================

    def _ask_password(self) -> Optional[str]:
        """Запросить пароль"""
        password = self.prompts.text_input(
            self.t('crypto', 'enter_password'),
            password=True
        )

        if password is None:
            return None

        if not password.strip():
            password = self.settings.get_default_password()

        return password

    def _maybe_show_sha256_text(self, text: str):
        """Показать SHA256 для текста если нужно"""
        show_sha = self.settings.get('encryption.show_sha256', 'ask')

        if show_sha == 'always':
            sha_hash = self.crypto.calculate_text_hash(text)
            self.prompts.print_kv(self.t('crypto', 'sha256_hash'), sha_hash)
            self.console.print()
        elif show_sha == 'ask':
            show = self.prompts.confirm(
                self.t('crypto', 'show_sha256'),
                default=False,
                auto_enter=True
            )
            if show:
                sha_hash = self.crypto.calculate_text_hash(text)
                self.prompts.print_kv(self.t('crypto', 'sha256_hash'), sha_hash)
                self.console.print()

    def _maybe_show_sha256_hash(self, sha_hash: str):
        """Показать SHA256 хеш если нужно"""
        show_sha = self.settings.get('encryption.show_sha256', 'ask')

        if show_sha == 'always' and sha_hash:
            self.prompts.print_kv(self.t('crypto', 'sha256_hash'), sha_hash)
        elif show_sha == 'ask':
            self.console.print()
            show = self.prompts.confirm(
                self.t('crypto', 'show_sha256'),
                default=False,
                auto_enter=True
            )
            if show and sha_hash:
                self.prompts.print_kv(self.t('crypto', 'sha256_hash'), sha_hash)

    def _try_copy_clipboard(self, text: str):
        """Попробовать скопировать в буфер обмена"""
        try:
            import subprocess

            for cmd in [['xclip', '-selection', 'clipboard'], ['xsel', '--clipboard', '--input'], ['wl-copy']]:
                try:
                    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
                    process.communicate(text.encode('utf-8'))
                    if process.returncode == 0:
                        if self.language == 'ru':
                            self.prompts.print_success("Скопировано в буфер обмена")
                        else:
                            self.prompts.print_success("Copied to clipboard")
                        return
                except FileNotFoundError:
                    continue
        except Exception:
            pass

    def _select_masquerade_extension(self) -> Optional[str]:
        """Выбрать расширение для маскировки"""
        extensions = get_masquerade_extensions()
        choices = [f"{ext} - {desc}" for ext, desc in extensions]

        result = self.prompts.select(
            self.t('crypto', 'select_extension'),
            choices=choices
        )

        if result is None:
            return None

        idx = choices.index(result)
        selected_ext = extensions[idx][0]

        if is_compressible_extension(selected_ext):
            self.console.print()
            self.prompts.print_warning(self.t('crypto', 'extension_warning'))
            self.console.print()

            cont = self.prompts.confirm(
                self.t('crypto', 'continue_anyway'),
                default=False,
                auto_enter=True
            )

            if not cont:
                return None

        return selected_ext

    # ==========================================
    #  Сетевое меню
    # ==========================================

    def _network_menu(self):
        """Меню передачи файлов"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('network', 'mode_prompt'))

        choices = [
            self.t('network', 'mode_send'),
            self.t('network', 'mode_receive'),
            self.t('common', 'back'),
        ]

        result = self.prompts.select("", choices=choices)

        if result is None or result == self.t('common', 'back'):
            return
        elif result == self.t('network', 'mode_send'):
            self._network_send()
        elif result == self.t('network', 'mode_receive'):
            self._network_receive()

    def _network_send(self):
        """Отправка файла"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('network', 'mode_send'))

        filepath_str = self.prompts.path_input(self.t('network', 'select_file'))
        if filepath_str is None:
            return

        filepath = expand_path(filepath_str)

        if not filepath.exists() or not filepath.is_file():
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return

        file_info = self.file_handler.get_file_info(filepath)
        if file_info:
            self.console.print()
            self.prompts.print_label(self.t('network', 'file_info'))
            self.prompts.print_kv(self.t('network', 'file_name'), file_info['name'])
            self.prompts.print_kv(self.t('network', 'file_size'), file_info['size_formatted'])
            self.console.print()

        already_encrypted = is_encrypted_file(filepath)
        encrypt_before_send = False
        send_password = None

        if already_encrypted:
            self.prompts.print_info(self.t('network', 'already_encrypted'))
            self.console.print()
        else:
            encrypt_choices = [
                self.t('network', 'encrypt_before_send'),
                self.t('network', 'send_without_encryption'),
            ]

            encrypt_result = self.prompts.select("", choices=encrypt_choices)

            if encrypt_result == self.t('network', 'encrypt_before_send'):
                encrypt_before_send = True
                send_password = self._ask_password()
                if send_password is None:
                    return

        show_nickname = self.prompts.confirm(
            self.t('network', 'show_nickname'),
            default=True,
            auto_enter=True
        )

        if show_nickname is None:
            return

        self.console.print()

        while True:
            ip = self.prompts.text_input(self.t('network', 'enter_ip'))
            if ip is None:
                return

            if detect_russian_layout(ip):
                self.prompts.print_warning(self.t('common', 'change_layout'))
                continue

            if validate_ip(ip.strip()):
                break
            else:
                self.prompts.print_error(self.t('network', 'invalid_ip'))

        self.console.print()
        self.prompts.print_info(f"{self.t('network', 'connecting')} {ip}...")

        try:
            asyncio.run(self._async_send_file(
                filepath, ip.strip(), encrypt_before_send,
                send_password, show_nickname
            ))
        except Exception as e:
            self.prompts.print_error(f"{self.t('common', 'error')}: {str(e)}")

        self.prompts.wait_for_key()

    async def _async_send_file(self, filepath: Path, ip: str,
                                encrypt: bool, password: Optional[str],
                                show_nickname: bool):
        """Асинхронная отправка"""
        from core.network import get_network_transfer

        transfer = get_network_transfer(self.settings)
        file_size = filepath.stat().st_size

        progress = self.progress.show_progress_bar(self.t('network', 'sending'), file_size)
        task_id = None

        async def on_progress(percent, sent, total, speed):
            nonlocal task_id
            if task_id is not None:
                progress.update(task_id, completed=sent)

        async def on_complete(success, message):
            self.console.print()
            if success:
                self.prompts.print_success(self.t('network', 'sent_success'))
            else:
                self.prompts.print_error(f"{self.t('network', 'sent_failed')}: {message}")

        async def on_error(error):
            self.console.print()
            if "blacklisted" in str(error).lower():
                self.prompts.print_error(self.t('network', 'blacklisted'))
            else:
                self.prompts.print_error(f"{self.t('common', 'error')}: {error}")

        async def on_connection_change(connected, message):
            if not connected:
                self.prompts.print_warning(self.t('network', 'connection_lost'))

        transfer.on_progress = on_progress
        transfer.on_complete = on_complete
        transfer.on_error = on_error
        transfer.on_connection_change = on_connection_change

        with progress:
            task_id = progress.add_task(self.t('network', 'sending'), total=file_size)

            await transfer.send_file(
                filepath, ip,
                password=password or self.settings.get_default_password(),
                encrypt=encrypt,
                show_nickname=show_nickname
            )

    def _network_receive(self):
        """Приём файлов"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('network', 'mode_receive'))

        local_ip = get_local_ip()
        self.prompts.print_kv(self.t('network', 'your_ip'), local_ip)
        self.console.print()
        self.prompts.print_info(self.t('network', 'press_ctrl_c'))
        self.console.print()

        try:
            asyncio.run(self._async_receive_files())
        except KeyboardInterrupt:
            self.console.print()
            self.prompts.print_info(self.t('network', 'transfer_cancelled'))
            self.prompts.wait_for_key()

    async def _async_receive_files(self):
        """Асинхронный приём"""
        from core.network import get_network_transfer

        transfer = get_network_transfer(self.settings)
        files_dir = Path(self.settings.get('paths.files_dir', '.') or '.')

        async def on_request(request):
            yes_label = self.t('network', 'yes')
            blacklist_label = self.t('network', 'blacklist')
            accept_choices = [
                yes_label,
                self.t('network', 'no'),
                blacklist_label,
            ]

            # Интерактивный промпт блокирует поток: выполняем его в
            # executor, иначе event loop сервера встанет на время выбора
            # и heartbeat/пакеты перестанут обрабатываться.
            def ask_user():
                self.console.print()
                self.prompts.print_label(self.t('network', 'incoming_request'))

                self.prompts.print_kv(self.t('network', 'sender_ip'), request['ip'])

                if request.get('show_nickname') and request.get('nickname'):
                    try:
                        nickname = self.crypto.decrypt_nickname(request['nickname'])
                        if nickname:
                            self.prompts.print_kv(self.t('network', 'sender_nickname'), nickname)
                    except Exception:
                        pass

                self.prompts.print_kv(self.t('network', 'file_name'), request['filename'])
                self.prompts.print_kv(self.t('network', 'file_size'), format_size(request['file_size']))
                self.prompts.print_kv(self.t('network', 'sent_at'), request['timestamp'].strftime('%H:%M:%S'))

                self.console.print()

                result = self.prompts.select(self.t('network', 'accept_file'), choices=accept_choices)
                duration = None
                if result == blacklist_label:
                    duration = self._ask_blacklist_duration()
                return result, duration

            loop = asyncio.get_running_loop()
            result, duration = await loop.run_in_executor(None, ask_user)

            if result == yes_label:
                # Имя файла приходит от удалённого отправителя: берём
                # только базовое имя, иначе можно записать за пределы
                # files_dir ('../../...') и перезаписать чужой файл.
                raw_name = str(request.get('filename') or 'received_file')
                safe_name = sanitize_filename(
                    Path(raw_name.replace('\\', '/')).name
                )
                if request.get('encrypted') and not safe_name.lower().endswith('.enc'):
                    safe_name = f"{safe_name}.enc"
                save_path = get_unique_path(files_dir / safe_name)
                await transfer.accept_transfer(save_path)
            elif result == blacklist_label:
                if duration:
                    await transfer.reject_transfer(blacklist=True, duration=duration)
                    self.prompts.print_success(self.t('network', 'sender_blacklisted'))
                else:
                    await transfer.reject_transfer()
            else:
                await transfer.reject_transfer()
                self.prompts.print_info(self.t('network', 'transfer_cancelled'))

        async def on_complete(success, message):
            self.console.print()
            if success:
                self.prompts.print_success(self.t('network', 'received_success'))
                self.prompts.print_info(f"   {message}")
            else:
                self.prompts.print_error(message)

        async def on_error(error):
            self.console.print()
            self.prompts.print_error(f"{self.t('common', 'error')}: {error}")

        async def on_connection_change(connected, message):
            if connected:
                self.prompts.print_success(f"   {message}")

        transfer.on_request = on_request
        transfer.on_complete = on_complete
        transfer.on_error = on_error
        transfer.on_connection_change = on_connection_change

        await transfer.start_receiving(save_dir=files_dir)

    def _ask_blacklist_duration(self) -> Optional[str]:
        """Длительность блокировки"""
        self.prompts.print_label(self.t('network', 'blacklist_duration'))

        import re

        choices_data = [
            {"name": self.t('network', 'blacklist_5min'), "value": "5m"},
            {"name": self.t('network', 'blacklist_30min'), "value": "30m"},
            {"name": self.t('network', 'blacklist_1hour'), "value": "1h"},
            {"name": self.t('network', 'blacklist_24hours'), "value": "24h"},
            {"name": self.t('network', 'blacklist_permanent'), "value": "permanent"},
            {"name": self.t('network', 'blacklist_custom'), "value": "custom"},
        ]

        result = self.prompts.select("", choices=[c["name"] for c in choices_data])

        if result is None:
            return None

        for c in choices_data:
            if c["name"] == result:
                if c["value"] == "custom":
                    custom = self.prompts.text_input(self.t('network', 'custom_duration_input'))
                    if custom is None:
                        return None
                    if re.match(r'^\d+[smhdсмчд]$', custom.strip().lower()):
                        return custom.strip().lower()
                    else:
                        self.prompts.print_error(self.t('network', 'invalid_duration'))
                        return None
                else:
                    return c["value"]

        return None

    # ==========================================
    #  Настройки
    # ==========================================

    def _settings_menu(self):
        """Меню настроек"""
        while True:
            clear_screen()
            self._show_title()
            self.prompts.print_label(self.t('menu', 'settings'))

            if self.language == 'ru':
                choices = [
                    "Сменить язык",
                    "Сменить тему",
                    "Отображение SHA256",
                    "Пароль по умолчанию",
                    "Директория файлов",
                    "Максимальный размер файла",
                    "Сетевой ник",
                    "Чёрный список",
                    "Сбросить настройки",
                    self.t('common', 'back'),
                ]
            else:
                choices = [
                    "Change language",
                    "Change theme",
                    "SHA256 display",
                    "Default password",
                    "Files directory",
                    "Maximum file size",
                    "Network nickname",
                    "Blacklist",
                    "Reset settings",
                    self.t('common', 'back'),
                ]

            result = self.prompts.select("", choices=choices)

            if result is None or result == self.t('common', 'back'):
                return

            idx = choices.index(result)

            if idx == 0:
                self._setting_language()
            elif idx == 1:
                self._setting_theme()
            elif idx == 2:
                self._setting_sha256()
            elif idx == 3:
                self._setting_password()
            elif idx == 4:
                self._setting_files_dir()
            elif idx == 5:
                self._setting_max_size()
            elif idx == 6:
                self._setting_nickname()
            elif idx == 7:
                self._setting_blacklist()
            elif idx == 8:
                self._setting_reset()

    def _setting_language(self):
        """Сменить язык"""
        choices = [
            {"name": "English", "value": "en"},
            {"name": "Русский", "value": "ru"},
        ]

        current = "English" if self.language == "en" else "Русский"
        result = self.prompts.select("", choices=[c["name"] for c in choices], default=current)

        if result is None:
            return

        for c in choices:
            if c["name"] == result:
                self.language = c["value"]
                self.settings.set('language', c["value"])
                self.settings.save()
                self.prompts = create_prompts(self.language, self.theme_name)
                break

    def _setting_theme(self):
        """Сменить тему"""
        theme_list = get_theme_list()
        theme_names = [t[1] for t in theme_list]
        theme_keys = [t[0] for t in theme_list]

        current_idx = theme_keys.index(self.theme_name) if self.theme_name in theme_keys else 0

        result = self.prompts.select("", choices=theme_names, default=theme_names[current_idx])

        if result is None:
            return

        idx = theme_names.index(result)
        selected_key = theme_keys[idx]

        self.prompts.show_preview(selected_key)

        if self.language == 'ru':
            msg = "Применить?"
        else:
            msg = "Apply?"

        confirm = self.prompts.confirm(msg, default=True, auto_enter=True)

        if confirm:
            self.theme_name = selected_key
            self.theme = THEMES[selected_key]
            self.console = Console(theme=self.theme['theme'])
            self.settings.set('theme', selected_key)
            self.settings.save()
            self.prompts = create_prompts(self.language, self.theme_name)
            self.progress = create_progress_display(self.theme_name)
            self.table = TableDisplay(self.theme_name)

    def _setting_sha256(self):
        """Настройка SHA256"""
        choices_data = [
            {"name": self.t('setup', 'sha256_yes'), "value": "always"},
            {"name": self.t('setup', 'sha256_no'), "value": "never"},
            {"name": self.t('setup', 'sha256_ask'), "value": "ask"},
        ]

        current = self.settings.get('encryption.show_sha256', 'ask')
        current_name = choices_data[2]["name"]
        for c in choices_data:
            if c["value"] == current:
                current_name = c["name"]
                break

        result = self.prompts.select("", choices=[c["name"] for c in choices_data], default=current_name)

        if result:
            for c in choices_data:
                if c["name"] == result:
                    self.settings.set('encryption.show_sha256', c["value"])
                    self.settings.save()
                    break

    def _setting_password(self):
        """Сменить пароль"""
        if self.language == 'ru':
            choices = ["Установить новый пароль", "Сбросить на стандартный (dimasbotyara)", self.t('common', 'back')]
        else:
            choices = ["Set new password", "Reset to default (dimasbotyara)", self.t('common', 'back')]

        result = self.prompts.select("", choices=choices)

        if result is None or result == self.t('common', 'back'):
            return

        idx = choices.index(result)

        if idx == 0:
            while True:
                password = self.prompts.text_input(
                    self.t('setup', 'default_password_input'), password=True
                )
                if password is None:
                    return
                if not password.strip():
                    continue

                confirm = self.prompts.text_input(
                    self.t('setup', 'default_password_confirm'), password=True
                )
                if confirm is None:
                    return

                if password == confirm:
                    self.settings.set_default_password(password)
                    self.prompts.print_success(self.t('setup', 'saved'))
                    break
                else:
                    self.prompts.print_error(self.t('setup', 'password_mismatch'))
            self.prompts.wait_for_key()
        elif idx == 1:
            self.settings.set_default_password("dimasbotyara")
            self.prompts.print_success(self.t('setup', 'saved'))
            self.prompts.wait_for_key()

    def _setting_files_dir(self):
        """Сменить директорию"""
        new_path = self.prompts.path_input(
            self.t('setup', 'custom_path_input'),
            default=self.settings.get('paths.files_dir', ''),
            only_directories=True
        )

        if new_path:
            expanded = str(expand_path(new_path))
            self.settings.set('paths.files_dir', expanded)
            self.settings.save()
            self.file_handler = get_file_handler(self.settings)
            self.prompts.print_success(self.t('setup', 'saved'))
            self.prompts.wait_for_key()

    def _setting_max_size(self):
        """Сменить макс. размер"""
        choices_data = [
            {"name": self.t('setup', 'max_file_size_1gb'), "value": 1 * 1024**3},
            {"name": self.t('setup', 'max_file_size_5gb'), "value": 5 * 1024**3},
            {"name": self.t('setup', 'max_file_size_10gb'), "value": 10 * 1024**3},
            {"name": self.t('setup', 'max_file_size_unlimited'), "value": 0},
            {"name": self.t('setup', 'max_file_size_custom'), "value": -1},
        ]

        result = self.prompts.select("", choices=[c["name"] for c in choices_data])

        if result:
            for c in choices_data:
                if c["name"] == result:
                    if c["value"] == -1:
                        custom = self.prompts.text_input(self.t('setup', 'custom_size_input'))
                        if custom:
                            try:
                                import math
                                size_gb = float(custom.replace(',', '.'))
                                # Отрицательный/нулевой размер превращал
                                # лимит в "отклонять все файлы"
                                if not math.isfinite(size_gb) or size_gb <= 0:
                                    raise ValueError("size must be positive")
                                self.settings.set('network.max_file_size', int(size_gb * 1024**3))
                                self.settings.save()
                            except ValueError:
                                self.prompts.print_error("Invalid number")
                    else:
                        self.settings.set('network.max_file_size', c["value"])
                        self.settings.save()
                    break

    def _setting_nickname(self):
        """Сменить ник"""
        current = self.settings.get('network.nickname', 'Anonymous')

        new_nick = self.prompts.text_input(
            self.t('setup', 'network_nickname_input'),
            default=current
        )

        if new_nick and new_nick.strip():
            self.settings.set('network.nickname', new_nick.strip())
            self.settings.save()
            self.prompts.print_success(self.t('setup', 'saved'))
            self.prompts.wait_for_key()

    def _setting_blacklist(self):
        """Управление чёрным списком"""
        blacklist = self.settings.get('network.blacklist', {})

        if not blacklist:
            if self.language == 'ru':
                self.prompts.print_info("Чёрный список пуст")
            else:
                self.prompts.print_info("Blacklist is empty")
            self.prompts.wait_for_key()
            return

        rows = []
        ips = list(blacklist.keys())

        for ip in ips:
            info = blacklist.get(ip)
            if not isinstance(info, dict):
                info = {}
            until = str(info.get('until', 'permanent'))
            added = str(info.get('added_at', 'unknown'))

            if until == 'permanent':
                until_str = "Permanent" if self.language == 'en' else "Навсегда"
            else:
                until_str = until[:19]

            rows.append([str(ip), until_str, added[:19]])

        columns = ["IP", "Until", "Added"] if self.language == 'en' else ["IP", "До", "Добавлен"]
        self.table.show_table("Blacklist", columns, rows)
        self.console.print()

        if self.language == 'ru':
            choices = ["Удалить запись", "Очистить всё", self.t('common', 'back')]
        else:
            choices = ["Remove entry", "Clear all", self.t('common', 'back')]

        result = self.prompts.select("", choices=choices)

        if result is None or result == self.t('common', 'back'):
            return

        idx = choices.index(result)

        if idx == 0:
            ip_to_remove = self.prompts.select("", choices=ips)
            if ip_to_remove:
                del blacklist[ip_to_remove]
                self.settings.set('network.blacklist', blacklist)
                self.settings.save()
                self.prompts.print_success(self.t('setup', 'saved'))
        elif idx == 1:
            msg = "Are you sure?" if self.language == 'en' else "Вы уверены?"
            confirm = self.prompts.confirm(msg, default=False, auto_enter=True)
            if confirm:
                self.settings.set('network.blacklist', {})
                self.settings.save()
                self.prompts.print_success(self.t('setup', 'saved'))

        self.prompts.wait_for_key()

    def _setting_reset(self):
        """Сбросить настройки"""
        msg = "Are you sure? All settings will be reset" if self.language == 'en' else "Вы уверены? Все настройки будут сброшены"

        confirm = self.prompts.confirm(msg, default=False, auto_enter=True)

        if confirm:
            if self.settings.config_path and self.settings.config_path.exists():
                self.settings.config_path.unlink()

            if self.settings.config_path:
                pw_file = self.settings.config_path.parent / '.default_password'
                if pw_file.exists():
                    pw_file.unlink()

            self.prompts.print_success(self.t('setup', 'saved'))

            if self.language == 'ru':
                self.prompts.print_info("Перезапустите приложение")
            else:
                self.prompts.print_info("Restart the app to run setup again")

            self.prompts.wait_for_key()
            sys.exit(0)
