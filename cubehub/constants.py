"""Every tunable value of the app (port of Sources/CubeWidget/App/Constants.swift).
Sizes are in logical pixels (the macOS points). The widget's own values (cards, halo,
cube animations) live in extension/cubehub@maxel/constants.js, which must stay in step."""
import os
from pathlib import Path

APP_ID = "io.github.CubeHub"
DBUS_NAME = "io.github.CubeHub"
DBUS_PATH = "/io/github/CubeHub"
VERSION = "1.0.0"


# Colors
class Colors:
    card_background = "#000000"
    card_border = "#3A3A3C"
    primary_text = "#FFFFFF"
    secondary_text = "#8E8E93"
    waiting = "#E5671A"
    working = "#6EB4F5"
    completed = "#3FBF6E"
    back_card_name = "#DDDDDD"


STATUS_COLOR = {"working": Colors.working, "waiting": Colors.waiting, "done": Colors.completed}
LONG_LABEL = {"working": "bosse", "waiting": "attend ta réponse", "done": "terminé"}
SHORT_LABEL = {"working": "bosse", "waiting": "attend", "done": "terminé"}


class BackCard:
    max_count = 2


class Cube:
    celebration_duration = 3.0
    color_fade_duration = 0.3
    jump_duration = 0.4
    reminder_jump_interval = 4.0
    working_frame_ms = 90
    working_long_frames_ms = {1: 1000, 11: 1000, 21: 1000, 4: 500, 14: 500}
    working_blink_frames = {7, 8, 9, 10, 17, 18, 19, 20}
    blink_frame_ms = 60
    breath_amplitude = 0.03
    breath_period = 3.0


class Hub:
    window_size = (1100, 700)
    sidebar_width = 290
    font_size = 13
    terminal_padding = 8
    sidebar_background = "#0A0A0B"
    sidebar_padding = 12
    row_spacing = 8
    row_corner_radius = 14
    row_cube_size = 40
    row_name_font_size = 13
    row_detail_font_size = 11
    row_hover_background = "#111113"
    row_selected_background = "#141417"
    selected_glow_opacity = 0.45
    selected_glow_radius = 7
    section_title_font_size = 10.5
    theme_colors = ["#A78BFA", "#F472B6", "#F5C542", "#E879F9", "#E11D48", "#D6C7A1", "#8E8E93"]
    theme_color_names = ["Violet", "Rose", "Jaune", "Fuchsia", "Framboise", "Sable", "Gris"]
    theme_dot_size = 7
    theme_header_top_padding = 8
    theme_animation_duration = 0.22
    theme_tab_opacity = 0.16
    theme_tab_corner_radius = 8
    theme_tab_horizontal_padding = 9
    theme_tab_vertical_padding = 4
    theme_panel_opacity = 0.06
    theme_outline_opacity = 0.28
    theme_panel_corner_radius = 18
    theme_panel_inset = 6
    theme_panel_bottom_padding = 8
    add_theme_font_size = 12
    terminal_tag_font_size = 9
    theme_field_font_size = 12
    theme_field_corner_radius = 7
    new_session_card_top_padding = 6
    new_session_card_dash = (5, 4)
    new_session_card_dash_width = 1.2
    new_session_card_opacity = 0.72
    new_session_cube_size = 30
    new_session_cube_corner_radius = 8
    reorder_animation_duration = 0.22
    settle_duration = 0.25
    drag_start_distance = 4
    drag_scale = 1.03
    drag_shadow_opacity = 0.6
    drag_shadow_radius = 10
    drop_target_opacity = 0.14
    position_font_size = 10
    position_opacity = 0.45
    position_width = 14
    position_to_card_spacing = 6
    header_cube_size = 50
    header_name_font_size = 16
    header_detail_font_size = 12
    open_terminal_icon_size = 18
    open_terminal_icon_color = "#6E6E73"
    widget_button_on_color = "#FFFFFF"
    widget_button_off_color = "#8E8E93"
    volume_popover_width = 240
    volume_icon_thresholds = (0.34, 0.67)
    big_cube_size = 130
    cube_frames_per_second = 20.0
    cube_glow_opacity = 0.32
    cube_jump_fraction = 0.14
    asleep_opacity = 0.55


class Telegram:
    chat_poll_interval = 3.0
    request_timeout = 10.0
    away_delay = 180.0
    task_title_max_length = 60
    answer_excerpt_max_length = 100
    summary_model = "haiku"
    summary_max_bullets = 4
    summary_words_per_bullet = 6
    summary_timeout = 20.0
    summary_prompt = (
        f"Résume cette réponse d'un assistant de code en 2 à {summary_max_bullets} puces très courtes "
        f"({summary_words_per_bullet} mots max chacune), en français : ce qui a été fait, et ce que "
        "j'ai à faire s'il y a quelque chose. Sans titre ni phrase d'intro. Réponds uniquement "
        "avec les puces, chacune commençant par « • »."
    )
    minimum_interval = 120.0
    check_interval = 10.0
    presence_grace = 2.0
    remote_wait = 25
    remote_retry_delay = 5.0
    remote_submit_delay = 0.15
    remote_max_length = 2000
    remote_remembered_messages = 300
    remote_max_age = 60
    remote_max_per_minute = 5
    remote_duplicate_window = 30
    remote_max_refusals = 10
    remote_refusal_window = 10 * 60
    remote_log_excerpt_length = 200
    remote_log_max_size = 1_000_000
    remote_code_wait = 60
    permission_buttons_max_age = 15 * 60
    permission_detail_max_length = 200
    permission_prompt_markers = ("Do you want to", "1. Yes")
    question_button_max_length = 40
    question_prompt_marker = "Enter to select"
    question_match_length = 20
    question_submit_marker = "Submit answers"
    question_submit_delay = 0.2
    question_submit_tries = 15
    remote_sessions_list_max = 10
    clear_max_messages = 1000
    unlock_duration = 30 * 60
    max_failed_codes = 5
    code_tolerance = 1
    code_qr_size = 160
    bell_size = 13
    bell_hit_scale = 1.7
    bell_color = "#48484C"
    bell_hover_color = "#E0E0E0"
    bell_on_color = "#FFFFFF"


class Welcome:
    width = 520
    icon_size = 64
    preview_height = 160
    claude_code_url = "https://claude.com/claude-code"


class Settings:
    color_picker_width = 100
    window_size = (600, 430)
    minimum_window_size = (520, 340)
    sidebar_width = 170
    icon_size = 22
    icon_symbol_size = 12
    icon_corner_radius = 6
    general_color = "#8E8E93"
    widget_color = "#5E5CE6"
    telegram_connection_color = "#2AABEE"
    telegram_notifications_color = "#FF375F"
    telegram_commands_color = "#BF5AF2"
    sounds_color = "#FF2D55"
    hub_color = "#30B0C7"
    volume_slider_width = 130
    theme_dot_size = 9


class Sessions:
    refresh_interval = 2.0
    forget_silent_session_after = 6 * 3600
    transcript_tail_bytes = 2_000_000


class Sound:
    volumes = {"bosse": 0.4, "fini": 1.0, "attente": 1.0, "dodo": 0.4}
    master_volume = 1.0
    # Without a sound file of that name (~/.cube-widget/Sons or the app's), this sound of
    # the freedesktop theme is played instead (/usr/share/sounds/freedesktop/stereo).
    system_sounds = {"bosse": "message-new-instant", "fini": "complete", "attente": "dialog-information",
                     "dodo": "service-logout"}
    cue_max_delay = 3.0
    titles = {"bosse": "Bosse", "fini": "Fini", "attente": "Attente", "dodo": "Dodo"}
    details = {
        "bosse": "Le projet actif commence à bosser.",
        "fini": "Une tâche est terminée, ou Claude a fini sa réponse.",
        "attente": "Une session attend ta réponse.",
        "dodo": "Le cube s'endort : plus aucune session.",
    }
    order = ("bosse", "fini", "attente", "dodo")


class Window:
    scale_choices = (1.0, 0.9, 0.8, 0.7, 0.6)
    toggle_hotkey = "<Control><Alt>w"
    toggle_hotkey_label = "Ctrl+Alt+W"


# Paths
def base_directory() -> Path:
    custom = os.environ.get("CUBE_WIDGET_DIR")
    return Path(custom) if custom else Path.home() / ".cube-widget"


def sessions_directory() -> Path:
    return base_directory() / "sessions"


def config_directory() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "cube-hub"


PACKAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = PACKAGE_DIR.parent
RESOURCES_DIR = ROOT_DIR / "resources"
FRAMES_DIR = RESOURCES_DIR / "frames"
