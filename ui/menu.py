import os
import sys
import asyncio
from pathlib import Path
from typing import Optional
from datetime import datetime
from rich.console import Console
from rich.live import Live
from rich.text import Text
from config.themes import THEMES
from config.settings import Settings
from config.languages import get_text
from ui.prompts import Prompts, ProgressDisplay, TableDisplay, create_prompts, create_progress_display
from core.crypto import Crypto, get_crypto_instance
from core.file_handler import FileHandler, get_file_handler
from utils.helpers import (
    clear_screen, format_size, get_masquerade_extensions,
    is_compressible_extension, get_local_ip, is_encrypted_file,
    validate_ip, detect_russian_layout, expand_path
)


class MainMenu:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.language = settings.get('language', 'en')
        self.theme_name = settings.get('theme', 'arch_blue')
        self.theme = THEMES[self.theme_name]

        self.console = Console(theme=self.theme['theme'])
        self.prompts = create_prompts(self.language, self.theme_name)
        self.progress = create_progress_display(self.theme_name)
        self.table = TableDisplay(self.theme_name)

        self.crypto = get_crypto_instance()
        self.file_handler = get_file_handler()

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
        """Показать заголовок"""
        primary = self.theme['colors']['primary']
        self.console.print()
        self.console.print(f"   [{primary}]botyaraenc[/{primary}]", style="bold")
        self.console.print()

    def _show_main_menu(self) -> Optional[str]:
        """Показать главное меню"""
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
        """Шифрование текстового сообщения"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('menu', 'encrypt_text'))

        # Ввод текста
        text = self.prompts.text_input(self.t('crypto', 'enter_text'))
        if text is None or not text.strip():
            return

        # Ввод пароля
        password = self._ask_password()
        if password is None:
            return

        # Шифрование
        self.console.print()

        with self.progress.show_spinner(self.t('crypto', 'encrypting')) as live:
            encrypted = self.crypto.encrypt_text(text, password)

        self.console.print()
        self.prompts.print_success(self.t('crypto', 'encrypted_result'))
        self.console.print()
        self.console.print(f"   [dim]{encrypted}[/dim]")
        self.console.print()

        # SHA256
        show_sha = self.settings.get('encryption.show_sha256', 'ask')

        if show_sha == 'always':
            sha_hash = self.crypto.calculate_text_hash(encrypted)
            self.prompts.print_kv(self.t('crypto', 'sha256_hash'), sha_hash)
            self.console.print()
        elif show_sha == 'ask':
            show = self.prompts.confirm(
                f"   {self.t('crypto', 'sha256_hash').rstrip(':')}?",
                default=False,
                auto_enter=True
            )
            if show:
                sha_hash = self.crypto.calculate_text_hash(encrypted)
                self.prompts.print_kv(self.t('crypto', 'sha256_hash'), sha_hash)
                self.console.print()

        # Копировать в буфер обмена
        try:
            import subprocess
            process = subprocess.Popen(
                ['xclip', '-selection', 'clipboard'],
                stdin=subprocess.PIPE
            )
            process.communicate(encrypted.encode('utf-8'))

            if self.language == 'ru':
                self.prompts.print_success("Скопировано в буфер обмена")
            else:
                self.prompts.print_success("Copied to clipboard")
        except:
            pass

        self.prompts.wait_for_key()

    # ==========================================
    #  Расшифровка текста
    # ==========================================

    def _decrypt_text(self):
        """Расшифровка текстового сообщения"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('menu', 'decrypt_text'))

        # Ввод зашифрованного текста
        encrypted = self.prompts.text_input(self.t('crypto', 'enter_encrypted'))
        if encrypted is None or not encrypted.strip():
            return

        # Ввод пароля
        password = self._ask_password()
        if password is None:
            return

        # Расшифровка
        self.console.print()

        with self.progress.show_spinner(self.t('crypto', 'decrypting')) as live:
            decrypted = self.crypto.decrypt_text(encrypted.strip(), password)

        self.console.print()

        if decrypted is not None:
            self.prompts.print_success(self.t('crypto', 'decrypted_result'))
            self.console.print()
            self.console.print(f"   {decrypted}")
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

        # Ввод пути к файлу
        filepath_str = self.prompts.path_input(self.t('crypto', 'select_file'))
        if filepath_str is None:
            return

        filepath = expand_path(filepath_str)

        if not filepath.exists():
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return

        # Проверить размер
        max_size = self.settings.get('network.max_file_size', 0)
        if max_size > 0:
            size_ok, size_msg = self.file_handler.check_file_size(filepath, max_size)
            if not size_ok:
                self.prompts.print_error(f"{self.t('crypto', 'file_too_large')} {format_size(max_size)}")
                self.prompts.wait_for_key()
                return

        # Показать инфо о файле
        file_info = self.file_handler.get_file_info(filepath)
        if file_info:
            self.console.print()
            self.prompts.print_kv(self.t('network', 'file_name'), file_info['name'])
            self.prompts.print_kv(self.t('network', 'file_size'), file_info['size_formatted'])
            self.console.print()

        # Маскировка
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

        # Ввод пароля
        password = self._ask_password()
        if password is None:
            return

        # Путь для сохранения
        files_dir = Path(self.settings.get('paths.files_dir', '.'))
        output_path = self.file_handler.prepare_output_path(
            filepath, files_dir, masquerade=masquerade_ext
        )

        # Шифрование с прогрессбаром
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

            # SHA256
            show_sha = self.settings.get('encryption.show_sha256', 'ask')

            if show_sha == 'always' and result:
                self.prompts.print_kv(self.t('crypto', 'sha256_hash'), result)
            elif show_sha == 'ask':
                self.console.print()
                show = self.prompts.confirm(
                    f"   {self.t('crypto', 'sha256_hash').rstrip(':')}?",
                    default=False,
                    auto_enter=True
                )
                if show and result:
                    self.prompts.print_kv(self.t('crypto', 'sha256_hash'), result)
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

        # Показать список зашифрованных файлов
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

        # Ввод пути
        filepath_str = self.prompts.path_input(self.t('crypto', 'select_file'))
        if filepath_str is None:
            return

        filepath = expand_path(filepath_str)

        if not filepath.exists():
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return

        # Показать инфо
        file_info = self.file_handler.get_file_info(filepath)
        if file_info:
            self.console.print()
            self.prompts.print_kv(self.t('network', 'file_name'), file_info['name'])
            self.prompts.print_kv(self.t('network', 'file_size'), file_info['size_formatted'])
            self.console.print()

        # Ввод пароля
        password = self._ask_password()
        if password is None:
            return

        # Путь для сохранения
        output_name = self.file_handler.get_decrypted_name(filepath)
        output_path = filepath.parent / output_name

        # Расшифровка с прогрессбаром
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
    #  Маскировка расширений
    # ==========================================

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

        # Предупреждение для сжимаемых расширений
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
    #  Ввод пароля
    # ==========================================

    def _ask_password(self) -> Optional[str]:
        """Запросить пароль или использовать пароль по умолчанию"""
        password = self.prompts.text_input(
            self.t('crypto', 'enter_password'),
            password=True
        )

        if password is None:
            return None

        # Если пароль пустой, использовать пароль по умолчанию
        if not password.strip():
            password = self.settings.get_default_password()

        return password

    # ==========================================
    #  Сетевое меню
    # ==========================================

    def _network_menu(self):
        """Меню передачи файлов по сети"""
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
        """Отправка файла по сети"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('network', 'mode_send'))

        # Выбор файла
        filepath_str = self.prompts.path_input(self.t('network', 'select_file'))
        if filepath_str is None:
            return

        filepath = expand_path(filepath_str)

        if not filepath.exists():
            self.prompts.print_error(self.t('crypto', 'file_not_found'))
            self.prompts.wait_for_key()
            return

        # Инфо о файле
        file_info = self.file_handler.get_file_info(filepath)
        if file_info:
            self.console.print()
            self.prompts.print_label(self.t('network', 'file_info'))
            self.prompts.print_kv(self.t('network', 'file_name'), file_info['name'])
            self.prompts.print_kv(self.t('network', 'file_size'), file_info['size_formatted'])
            self.console.print()

        # Проверить - зашифрован ли уже
        already_encrypted = is_encrypted_file(filepath)

        encrypt_before_send = False
        send_password = None

        if already_encrypted:
            self.prompts.print_info(self.t('network', 'already_encrypted'))
            self.console.print()
        else:
            # Спросить о шифровании
            encrypt_choices = [
                self.t('network', 'encrypt_before_send'),
                self.t('network', 'send_without_encryption'),
            ]

            encrypt_result = self.prompts.select("", choices=[
                self.t('network', 'encrypt_before_send'),
                self.t('network', 'send_without_encryption'),
            ])

            if encrypt_result == self.t('network', 'encrypt_before_send'):
                encrypt_before_send = True
                send_password = self._ask_password()
                if send_password is None:
                    return

        # Показывать ник
        show_nickname = self.prompts.confirm(
            self.t('network', 'show_nickname'),
            default=True,
            auto_enter=True
        )

        if show_nickname is None:
            return

        # Ввод IP адреса
        self.console.print()

        while True:
            ip = self.prompts.text_input(self.t('network', 'enter_ip'))
            if ip is None:
                return

            # Проверить раскладку
            if detect_russian_layout(ip):
                self.prompts.print_warning(self.t('common', 'change_layout'))
                continue

            if validate_ip(ip.strip()):
                break
            else:
                self.prompts.print_error(self.t('network', 'invalid_ip'))

        # Отправить файл
        self.console.print()
        self.prompts.print_info(f"{self.t('network', 'connecting')} {ip}...")

        asyncio.run(self._async_send_file(
            filepath, ip.strip(), encrypt_before_send,
            send_password, show_nickname
        ))

        self.prompts.wait_for_key()

    async def _async_send_file(self, filepath: Path, ip: str,
                               encrypt: bool, password: Optional[str],
                               show_nickname: bool):
        """Асинхронная отправка файла"""
        from core.network import get_network_transfer

        transfer = get_network_transfer()

        # Колбэки
        file_size = filepath.stat().st_size

        progress = self.progress.show_progress_bar(
            self.t('network', 'sending'),
            file_size
        )

        task_id = None

        async def on_progress(percent, sent, total, speed):
            nonlocal task_id
            if task_id is not None:
                progress.update(task_id, completed=sent)

        async def on_complete(success, message):
            if success:
                self.console.print()
                self.prompts.print_success(self.t('network', 'sent_success'))
            else:
                self.console.print()
                self.prompts.print_error(f"{self.t('network', 'sent_failed')} {message}")

        async def on_error(error):
            self.console.print()
            if "blacklisted" in str(error).lower():
                self.prompts.print_error(self.t('network', 'blacklisted'))
            else:
                self.prompts.print_error(f"{self.t('common', 'error')}: {error}")

        async def on_connection_change(connected, message):
            if not connected:
                self.prompts.print_warning(self.t('network', 'connection_lost'))
            else:
                self.prompts.print_info(message)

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
        """Приём файлов по сети"""
        clear_screen()
        self._show_title()
        self.prompts.print_label(self.t('network', 'mode_receive'))

        # Показать IP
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

    async def _async_receive_files(self):
        """Асинхронный приём файлов"""
        from core.network import get_network_transfer

        transfer = get_network_transfer()
        files_dir = Path(self.settings.get('paths.files_dir', '.'))

        async def on_request(request):
            """Обработка входящего запроса"""
            self.console.print()
            self.prompts.print_label(self.t('network', 'incoming_request'))

            # Показать информацию
            self.prompts.print_kv(
                self.t('network', 'sender_ip'),
                request['ip']
            )

            # Расшифровать ник
            if request.get('show_nickname') and request.get('nickname'):
                try:
                    from core.crypto import get_crypto_instance
                    crypto = get_crypto_instance()
                    nickname = crypto.decrypt_nickname(request['nickname'])
                    if nickname:
                        self.prompts.print_kv(
                            self.t('network', 'sender_nickname'),
                            nickname
                        )
                except:
                    pass

            self.prompts.print_kv(
                self.t('network', 'file_name'),
                request['filename']
            )
            self.prompts.print_kv(
                self.t('network', 'file_size'),
                format_size(request['file_size'])
            )
            self.prompts.print_kv(
                self.t('network', 'sent_at'),
                request['timestamp'].strftime('%H:%M:%S')
            )

            self.console.print()

            # Спросить пользователя
            accept_choices = [
                self.t('network', 'yes'),
                self.t('network', 'no'),
                self.t('network', 'blacklist'),
            ]

            result = self.prompts.select(
                self.t('network', 'accept_file'),
                choices=accept_choices
            )

            if result == self.t('network', 'yes'):
                # Принять файл
                save_path = files_dir / request['filename']
                await transfer.accept_transfer(save_path)

            elif result == self.t('network', 'blacklist'):
                # Добавить в чёрный список
                duration = await self._ask_blacklist_duration()
                if duration:
                    await transfer.reject_transfer(blacklist=True, duration=duration)
                    self.prompts.print_success(self.t('network', 'sender_blacklisted'))
                else:
                    await transfer.reject_transfer()
            else:
                await transfer.reject_transfer()
                self.prompts.print_info(self.t('network', 'transfer_cancelled'))

        async def on_progress(percent, received, total, speed):
            # Прогресс обрабатывается через rich progress
            pass

        async def on_complete(success, message):
            self.console.print()
            if success:
                self.prompts.print_success(self.t('network', 'received_success'))
                self.prompts.print_info(message)
            else:
                self.prompts.print_error(message)

        async def on_error(error):
            self.console.print()
            if "too many" in str(error).lower():
                self.prompts.print_warning(self.t('network', 'too_many_requests'))
            else:
                self.prompts.print_error(f"{self.t('common', 'error')}: {error}")

        async def on_connection_change(connected, message):
            if connected:
                self.prompts.print_success(message)
            else:
                self.prompts.print_warning(self.t('network', 'connection_lost'))

        transfer.on_request = on_request
        transfer.on_progress = on_progress
        transfer.on_complete = on_complete
        transfer.on_error = on_error
        transfer.on_connection_change = on_connection_change

        await transfer.start_receiving(save_dir=files_dir)

    async def _ask_blacklist_duration(self) -> Optional[str]:
        """Спросить длительность блокировки"""
        self.prompts.print_label(self.t('network', 'blacklist_duration'))

        choices_data = [
            {"name": self.t('network', 'blacklist_5min'), "value": "5m"},
            {"name": self.t('network', 'blacklist_30min'), "value": "30m"},
            {"name": self.t('network', 'blacklist_1hour'), "value": "1h"},
            {"name": self.t('network', 'blacklist_24hours'), "value": "24h"},
            {"name": self.t('network', 'blacklist_permanent'), "value": "permanent"},
            {"name": self.t('network', 'blacklist_custom'), "value": "custom"},
        ]

        result = self.prompts.select(
            "",
            choices=[c["name"] for c in choices_data]
        )

        if result is None:
            return None

        for c in choices_data:
            if c["name"] == result:
                if c["value"] == "custom":
                    custom = self.prompts.text_input(
                        self.t('network', 'custom_duration_input')
                    )

                    if custom is None:
                        return None

                    # Валидация формата
                    import re
                    if re.match(r'^\d+[smhdсмчд]$', custom.lower()):
                        return custom.lower()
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

            lang = self.language

            if lang == 'ru':
                choices = [
                    "Сменить язык",
                    "Сменить тему",
                    "Формат даты",
                    "Редактор",
                    "Уровень шифрования",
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
                    "Date format",
                    "Editor",
                    "Encryption strength",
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
                self._setting_date_format()
            elif idx == 3:
                self._setting_editor()
            elif idx == 4:
                self._setting_encryption()
            elif idx == 5:
                self._setting_sha256()
            elif idx == 6:
                self._setting_password()
            elif idx == 7:
                self._setting_files_dir()
            elif idx == 8:
                self._setting_max_size()
            elif idx == 9:
                self._setting_nickname()
            elif idx == 10:
                self._setting_blacklist()
            elif idx == 11:
                self._setting_reset()

    def _setting_language(self):
        """Сменить язык"""
        choices = [
            {"name": "English", "value": "en"},
            {"name": "Русский", "value": "ru"},
        ]

        result = self.prompts.select(
            "",
            choices=[c["name"] for c in choices],
            default="English" if self.language == "en" else "Русский"
        )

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
        from ui.setup import SetupWizard

        theme_list = get_theme_list()
        theme_names = [t[1] for t in theme_list]
        theme_keys = [t[0] for t in theme_list]

        current_idx = theme_keys.index(self.theme_name) if self.theme_name in theme_keys else 0

        result = self.prompts.select(
            "",
            choices=theme_names,
            default=theme_names[current_idx]
        )

        if result is None:
            return

        idx = theme_names.index(result)
        selected_key = theme_keys[idx]

        # Предпросмотр
        self.prompts.show_preview(selected_key)

        confirm = self.prompts.confirm(
            self.t('setup', 'save_confirm') if self.language == 'en' else "Применить?",
            default=True,
            auto_enter=True
        )

        if confirm:
            self.theme_name = selected_key
            self.theme = THEMES[selected_key]
            self.console = Console(theme=self.theme['theme'])
            self.settings.set('theme', selected_key)
            self.settings.save()
            self.prompts = create_prompts(self.language, self.theme_name)
            self.progress = create_progress_display(self.theme_name)

    def _setting_date_format(self):
        """Сменить формат даты"""
        choices_data = [
            {"name": self.t('setup', 'date_human'), "value": "human"},
            {"name": self.t('setup', 'date_iso'), "value": "iso"},
            {"name": self.t('setup', 'date_short'), "value": "short"},
        ]

        current = self.settings.get('date_format', 'human')
        current_name = choices_data[0]["name"]
        for c in choices_data:
            if c["value"] == current:
                current_name = c["name"]
                break

        result = self.prompts.select("", choices=[c["name"] for c in choices_data], default=current_name)

        if result:
            for c in choices_data:
                if c["name"] == result:
                    self.settings.set('date_format', c["value"])
                    self.settings.save()
                    break

    def _setting_editor(self):
        """Сменить редактор"""
        editors = ["nano", "vim", "nvim", "micro", "vi", "emacs", "code", "helix"]
        available = []
        for editor in editors:
            if os.system(f"which {editor} > /dev/null 2>&1") == 0:
                available.append(editor)

        if not available:
            available = ["nano"]

        current = self.settings.get('editor', 'nano')

        result = self.prompts.select("", choices=available, default=current if current in available else available[0])

        if result:
            self.settings.set('editor', result)
            self.settings.save()

    def _setting_encryption(self):
        """Сменить уровень шифрования"""
        choices_data = [
            {"name": self.t('setup', 'encryption_standard'), "value": "standard"},
            {"name": self.t('setup', 'encryption_strong'), "value": "strong"},
            {"name": self.t('setup', 'encryption_maximum'), "value": "maximum"},
        ]

        current = self.settings.get('encryption.strength', 'standard')
        current_name = choices_data[0]["name"]
        for c in choices_data:
            if c["value"] == current:
                current_name = c["name"]
                break

        result = self.prompts.select("", choices=[c["name"] for c in choices_data], default=current_name)

        if result:
            for c in choices_data:
                if c["name"] == result:
                    iterations_map = {'standard': 100000, 'strong': 500000, 'maximum': 1000000}
                    self.settings.set('encryption.strength', c["value"])
                    self.settings.set('encryption.iterations', iterations_map[c["value"]])
                    self.settings.save()
                    self.crypto = get_crypto_instance()
                    break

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
        """Сменить пароль по умолчанию"""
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
                    self.t('setup', 'default_password_input'),
                    password=True
                )
                if password is None:
                    return
                if not password.strip():
                    continue

                confirm = self.prompts.text_input(
                    self.t('setup', 'default_password_confirm'),
                    password=True
                )
                if confirm is None:
                    return

                if password == confirm:
                    self.settings.set_default_password(password)
                    self.prompts.print_success(self.t('setup', 'saved'))
                    break
                else:
                    self.prompts.print_error(self.t('setup', 'password_mismatch'))
        elif idx == 1:
            self.settings.set_default_password("dimasbotyara")
            self.prompts.print_success(self.t('setup', 'saved'))

        self.prompts.wait_for_key()

    def _setting_files_dir(self):
        """Сменить директорию файлов"""
        new_path = self.prompts.path_input(
            self.t('setup', 'custom_path_input'),
            default=self.settings.get('paths.files_dir', ''),
            only_directories=True
        )

        if new_path:
            expanded = str(expand_path(new_path))
            self.settings.set('paths.files_dir', expanded)
            self.settings.save()
            self.file_handler = get_file_handler()
            self.prompts.print_success(self.t('setup', 'saved'))
            self.prompts.wait_for_key()

    def _setting_max_size(self):
        """Сменить максимальный размер файла"""
        choices_data = [
            {"name": self.t('setup', 'max_file_size_1gb'), "value": 1 * 1024 ** 3},
            {"name": self.t('setup', 'max_file_size_5gb'), "value": 5 * 1024 ** 3},
            {"name": self.t('setup', 'max_file_size_10gb'), "value": 10 * 1024 ** 3},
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
                                size_gb = float(custom.replace(',', '.'))
                                self.settings.set('network.max_file_size', int(size_gb * 1024 ** 3))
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
                self.prompts.print_info("   Чёрный список пуст")
            else:
                self.prompts.print_info("   Blacklist is empty")
            self.prompts.wait_for_key()
            return

        # Показать список
        rows = []
        ips = list(blacklist.keys())

        for ip in ips:
            info = blacklist[ip]
            until = info.get('until', 'permanent')
            added = info.get('added_at', 'unknown')

            if until == 'permanent':
                until_str = "Permanent" if self.language == 'en' else "Навсегда"
            else:
                try:
                    until_dt = datetime.fromisoformat(until)
                    until_str = self.settings.format_date(until_dt)
                except:
                    until_str = until

            rows.append([ip, until_str, added[:19]])

        if self.language == 'ru':
            columns = ["IP", "До", "Добавлен"]
        else:
            columns = ["IP", "Until", "Added"]

        self.table.show_table("Blacklist", columns, rows)
        self.console.print()

        # Опции
        if self.language == 'ru':
            choices = ["Удалить запись", "Очистить всё", self.t('common', 'back')]
        else:
            choices = ["Remove entry", "Clear all", self.t('common', 'back')]

        result = self.prompts.select("", choices=choices)

        if result is None or result == self.t('common', 'back'):
            return

        idx = choices.index(result)

        if idx == 0:
            # Удалить запись
            ip_to_remove = self.prompts.select("", choices=ips)
            if ip_to_remove:
                del blacklist[ip_to_remove]
                self.settings.set('network.blacklist', blacklist)
                self.settings.save()
                self.prompts.print_success(self.t('setup', 'saved'))
        elif idx == 1:
            # Очистить всё
            confirm = self.prompts.confirm(
                self.t('setup', 'save_confirm'),
                default=False,
                auto_enter=True
            )
            if confirm:
                self.settings.set('network.blacklist', {})
                self.settings.save()
                self.prompts.print_success(self.t('setup', 'saved'))

        self.prompts.wait_for_key()

    def _setting_reset(self):
        """Сбросить настройки"""
        if self.language == 'ru':
            msg = "Вы уверены? Все настройки будут сброшены"
        else:
            msg = "Are you sure? All settings will be reset"

        confirm = self.prompts.confirm(msg, default=False, auto_enter=True)

        if confirm:
            # Удалить конфиг
            if self.settings.config_path and self.settings.config_path.exists():
                self.settings.config_path.unlink()

            # Удалить файл пароля
            if self.settings.config_path:
                pw_file = self.settings.config_path.parent / '.default_password'
                if pw_file.exists():
                    pw_file.unlink()

            self.prompts.print_success(self.t('setup', 'saved'))

            if self.language == 'ru':
                self.prompts.print_info("   Перезапустите приложение для повторной настройки")
            else:
                self.prompts.print_info("   Restart the app to run setup again")

            self.prompts.wait_for_key()
            sys.exit(0)