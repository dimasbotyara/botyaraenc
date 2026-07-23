from rich.theme import Theme

THEMES = {
    "arch_blue": {
        "name": "🔵 Arch Blue",
        "theme": Theme({
            "success": "bold bright_cyan",
            "error": "bold bright_red",
            "warning": "bold bright_yellow",
            "info": "bold bright_blue",
            "key": "bright_cyan",
            "value": "white",
            "prompt": "bold bright_white",
            "text": "white",
            "highlight": "bold bright_cyan",
            "progress.bar": "bright_cyan",
            "progress.percentage": "bright_white",
        }),
        "colors": {
            "primary": "bright_cyan",
            "secondary": "blue",
            "success": "bright_cyan",
            "error": "bright_red",
            "warning": "bright_yellow",
        }
    },
    "dracula": {
        "name": "🧛 Dracula",
        "theme": Theme({
            "success": "bold #50fa7b",
            "error": "bold #ff5555",
            "warning": "bold #f1fa8c",
            "info": "bold #8be9fd",
            "key": "#bd93f9",
            "value": "#f8f8f2",
            "prompt": "bold #f8f8f2",
            "text": "#f8f8f2",
            "highlight": "bold #ff79c6",
            "progress.bar": "#bd93f9",
            "progress.percentage": "#f8f8f2",
        }),
        "colors": {
            "primary": "#bd93f9",
            "secondary": "#8be9fd",
            "success": "#50fa7b",
            "error": "#ff5555",
            "warning": "#f1fa8c",
        }
    },
    "solarized": {
        "name": "☀️ Solarized Dark",
        "theme": Theme({
            "success": "bold #859900",
            "error": "bold #dc322f",
            "warning": "bold #b58900",
            "info": "bold #268bd2",
            "key": "#2aa198",
            "value": "#93a1a1",
            "prompt": "bold #93a1a1",
            "text": "#93a1a1",
            "highlight": "bold #6c71c4",
            "progress.bar": "#268bd2",
            "progress.percentage": "#93a1a1",
        }),
        "colors": {
            "primary": "#268bd2",
            "secondary": "#2aa198",
            "success": "#859900",
            "error": "#dc322f",
            "warning": "#b58900",
        }
    },
    "catppuccin_mocha": {
        "name": "🌙 Catppuccin Mocha",
        "theme": Theme({
            "success": "bold #a6e3a1",
            "error": "bold #f38ba8",
            "warning": "bold #f9e2af",
            "info": "bold #89b4fa",
            "key": "#cba6f7",
            "value": "#cdd6f4",
            "prompt": "bold #cdd6f4",
            "text": "#cdd6f4",
            "highlight": "bold #f5c2e7",
            "progress.bar": "#89b4fa",
            "progress.percentage": "#cdd6f4",
        }),
        "colors": {
            "primary": "#89b4fa",
            "secondary": "#cba6f7",
            "success": "#a6e3a1",
            "error": "#f38ba8",
            "warning": "#f9e2af",
        }
    },
    "catppuccin_latte": {
        "name": "☕ Catppuccin Latte",
        "theme": Theme({
            "success": "bold #40a02b",
            "error": "bold #d20f39",
            "warning": "bold #df8e1d",
            "info": "bold #1e66f5",
            "key": "#8839ef",
            "value": "#4c4f69",
            "prompt": "bold #4c4f69",
            "text": "#4c4f69",
            "highlight": "bold #ea76cb",
            "progress.bar": "#1e66f5",
            "progress.percentage": "#4c4f69",
        }),
        "colors": {
            "primary": "#1e66f5",
            "secondary": "#8839ef",
            "success": "#40a02b",
            "error": "#d20f39",
            "warning": "#df8e1d",
        }
    },
    "nord": {
        "name": "❄️ Nord",
        "theme": Theme({
            "success": "bold #a3be8c",
            "error": "bold #bf616a",
            "warning": "bold #ebcb8b",
            "info": "bold #81a1c1",
            "key": "#88c0d0",
            "value": "#e5e9f0",
            "prompt": "bold #eceff4",
            "text": "#e5e9f0",
            "highlight": "bold #b48ead",
            "progress.bar": "#5e81ac",
            "progress.percentage": "#eceff4",
        }),
        "colors": {
            "primary": "#5e81ac",
            "secondary": "#88c0d0",
            "success": "#a3be8c",
            "error": "#bf616a",
            "warning": "#ebcb8b",
        }
    },
    "gruvbox": {
        "name": "🟤 Gruvbox Dark",
        "theme": Theme({
            "success": "bold #b8bb26",
            "error": "bold #fb4934",
            "warning": "bold #fabd2f",
            "info": "bold #83a598",
            "key": "#8ec07c",
            "value": "#ebdbb2",
            "prompt": "bold #fbf1c7",
            "text": "#ebdbb2",
            "highlight": "bold #d3869b",
            "progress.bar": "#83a598",
            "progress.percentage": "#fbf1c7",
        }),
        "colors": {
            "primary": "#83a598",
            "secondary": "#8ec07c",
            "success": "#b8bb26",
            "error": "#fb4934",
            "warning": "#fabd2f",
        }
    }
}

def get_theme(theme_name: str):
    """Получить тему по имени"""
    return THEMES.get(theme_name, THEMES["arch_blue"])

def get_theme_list():
    """Получить список всех тем для выбора"""
    return [(key, value["name"]) for key, value in THEMES.items()]