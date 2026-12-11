"""Comment-preserving, validated config.yaml reader and editor."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

import yaml

SETTINGS_SCHEMA: tuple[dict[str, Any], ...] = (
    # --- UI & 浮動字幕條 ---
    {
        "key": "ui.overlay.enabled",
        "label": "啟用浮動字幕條 HUD",
        "group": "介面與互動",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "錄音與辨識時顯示無焦點置頂浮動字幕條。",
    },
    {
        "key": "ui.overlay.opacity",
        "label": "控制條平常不透明度",
        "group": "介面與互動",
        "type": "float",
        "min": 0.3,
        "max": 1.0,
        "default": 0.9,
        "apply_mode": "live",
        "description": "未滑鼠懸停時控制條的高對比不透明度（0.30 – 1.00），移入會更清晰。",
    },
    {
        "key": "ui.overlay.theme",
        "label": "浮動條外觀主題",
        "group": "介面與互動",
        "type": "choice",
        "choices": ["smoke", "frost", "glass"],
        "default": "smoke",
        "apply_mode": "live",
        "description": "smoke（柔深霧）／frost（柔淺霧）／glass（極簡透霧）。",
    },
    {
        "key": "ui.overlay.style",
        "label": "浮動條造型",
        "group": "介面與互動",
        "type": "choice",
        "choices": ["pill", "bar"],
        "default": "pill",
        "apply_mode": "live",
        "description": "pill（極簡膠囊）／bar（細長方條）。",
    },
    {
        "key": "ui.overlay.subtitle_opacity",
        "label": "浮動字幕窗不透明度",
        "group": "介面與互動",
        "type": "float",
        "min": 0.25,
        "max": 1.0,
        "default": 0.92,
        "apply_mode": "live",
        "description": "獨立字幕視窗閱讀時的高對比不透明度（0.25 – 1.00）。",
    },
    {
        "key": "ui.overlay.show_subtitle",
        "label": "顯示即時字幕視窗",
        "group": "介面與互動",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "關閉時僅顯示極簡控制膠囊，不展開浮動文字框。",
    },
    {
        "key": "ui.overlay.subtitle_position",
        "label": "字幕窗位置",
        "group": "介面與互動",
        "type": "choice",
        "choices": ["auto", "above", "below"],
        "default": "auto",
        "apply_mode": "live",
        "description": "auto：長條上方放得下就放上方，否則放下方／above：固定上方／below：固定下方。",
    },
    {
        "key": "ui.overlay.persistent_bar",
        "label": "閒置時長條淡色常駐",
        "group": "介面與互動",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "閒置時長條不隱藏、淡色顯示，懸停變亮；長條上的麥克風點了開始／停止錄音。",
    },
    {
        "key": "ui.overlay.hover_ghost_subtitle",
        "label": "滑鼠靠近字幕自動淡避",
        "group": "介面與互動",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "滑鼠游標移入字幕區時自動淡成低透明並穿透，方便查看與點擊下方內容。",
    },
    {
        "key": "ui.overlay.click_through_subtitle",
        "label": "字幕區滑鼠穿透",
        "group": "介面與互動",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "開啟時滑鼠點擊浮動字幕會直接穿透到底下視窗，不擋操作。",
    },
    {
        "key": "ui.overlay.result_hold_sec",
        "label": "結果停留秒數",
        "group": "介面與互動",
        "type": "float",
        "min": 0.5,
        "max": 20.0,
        "default": 3.5,
        "apply_mode": "live",
        "description": "複製完成後浮動條停留幾秒再自動隱藏（滑鼠懸停時暫停倒數）。",
    },
    {
        "key": "ui.overlay.preview_before_copy",
        "label": "送出前預覽編輯",
        "group": "介面與互動",
        "type": "bool",
        "default": False,
        "apply_mode": "live",
        "description": "開啟時，錄完先停在浮動條確認微調，按套用後才寫入剪貼簿。",
    },
    # --- 快捷鍵 ---
    {
        "key": "hotkey.combination",
        "label": "開始／停止錄音快捷鍵",
        "group": "快捷鍵與生命週期",
        "type": "str",
        "default": "ctrl+shift+space",
        "apply_mode": "live",
        "description": "全域切換錄音組合鍵。",
    },
    {
        "key": "hotkey.cancel_combination",
        "label": "錄音緊急取消快捷鍵",
        "group": "快捷鍵與生命週期",
        "type": "str",
        "default": "ctrl+shift+backspace",
        "apply_mode": "live",
        "description": "僅在錄音中有效；立即中止並丟棄本次音訊，不覆寫剪貼簿。",
    },
    {
        "key": "lifecycle.idle_unload_minutes",
        "label": "閒置自動卸載（分鐘）",
        "group": "快捷鍵與生命週期",
        "type": "int",
        "min": 0,
        "max": 480,
        "default": 30,
        "apply_mode": "live",
        "description": "0 表示永不自動卸載；釋放顯示卡記憶體。",
    },
    # --- 後期處理 ---
    {
        "key": "processing.opencc_config",
        "label": "簡繁轉換模式 (D6)",
        "group": "文字後期處理",
        "type": "choice",
        "choices": ["s2t", "s2tw", "s2twp"],
        "default": "s2t",
        "apply_mode": "live",
        "description": "預設 s2t 只轉字形、保留原詞；s2twp 會同時轉換地區慣用詞。",
    },
    {
        "key": "processing.tw_glyphs",
        "label": "台灣標準字形補正 (D27)",
        "group": "文字後期處理",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "補齊 OpenCC s2t 的 6 個常用字形（纔→才、裏→裡等）。",
    },
    {
        "key": "processing.drop_hesitations",
        "label": "移除「呃、嗯」語助詞",
        "group": "文字後期處理",
        "type": "bool",
        "default": False,
        "apply_mode": "live",
        "description": "預設關閉；開啟後於輸出端刪掉「呃、嗯」並整理停頓標點。",
    },
    {
        "key": "processing.fix_misrecognitions",
        "label": "套用辨識錯誤修正（tw_dict）",
        "group": "文字後期處理",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "套用 data/tw_dict.yaml：只收語音辨識實際出過、不會把對的改錯的同音錯字（外餐→外參等）。",
    },
    # --- 麥克風警示 ---
    {
        "key": "microphone.alert_sound",
        "label": "異常警示音 (D23)",
        "group": "麥克風與提示",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "麥克風斷流或全程無聲音時播放一次系統警示音。",
    },
    {
        "key": "microphone.alert_on_no_speech",
        "label": "全程無語音警示音",
        "group": "麥克風與提示",
        "type": "bool",
        "default": True,
        "apply_mode": "live",
        "description": "裝置正常但麥克風被靜音導致整段白費時發出警示音。",
    },
    # --- 串流切段與 ASR ---
    {
        "key": "streaming.min_segment_sec",
        "label": "VAD 短段下限秒數 (D31)",
        "group": "串流切段與辨識",
        "type": "float",
        "min": 0.0,
        "max": 5.0,
        "default": 1.5,
        "apply_mode": "next_capture",
        "description": "短於此秒數不單獨切斷，接續併進下一段（0 關閉）。",
    },
    {
        "key": "streaming.junction_ellipsis_to_comma",
        "label": "接縫刪節號轉逗號 (D32)",
        "group": "串流切段與辨識",
        "type": "bool",
        "default": True,
        "apply_mode": "next_capture",
        "description": "拼接各段時，非最後一段尾端「……」暫時改成「，」。",
    },
    {
        "key": "asr.hotwords",
        "label": "ASR 熱詞提示 (D8)",
        "group": "串流切段與辨識",
        "type": "str",
        "default": "",
        "apply_mode": "reload_model",
        "description": "以空白分隔的短詞（變更後需重載 ASR 模型才生效）。",
    },
    {
        "key": "logging.mode",
        "label": "診斷紀錄模式",
        "group": "儲存與隱私",
        "type": "choice",
        "choices": ["full", "errors", "off"],
        "default": "full",
        "apply_mode": "live",
        "description": "full 保存完整無損音訊；errors 僅留錯誤／復原；off 不留音訊。",
    },
)

SCHEMA_BY_KEY: dict[str, dict[str, Any]] = {item["key"]: item for item in SETTINGS_SCHEMA}


def get_nested(data: dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    cur: Any = data
    for part in dotted_key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def _coerce_value(spec: dict[str, Any], value: Any) -> Any:
    kind = spec["type"]
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            low = value.strip().lower()
            if low in {"true", "1", "yes", "on"}:
                return True
            if low in {"false", "0", "no", "off"}:
                return False
        raise ValueError(f"{spec['key']} 必須是布林值")
    if kind == "int":
        num = int(value)
        if "min" in spec and num < spec["min"]:
            raise ValueError(f"{spec['key']} 不可小於 {spec['min']}")
        if "max" in spec and num > spec["max"]:
            raise ValueError(f"{spec['key']} 不可大於 {spec['max']}")
        return num
    if kind == "float":
        num = round(float(value), 4)
        if "min" in spec and num < spec["min"]:
            raise ValueError(f"{spec['key']} 不可小於 {spec['min']}")
        if "max" in spec and num > spec["max"]:
            raise ValueError(f"{spec['key']} 不可大於 {spec['max']}")
        return num
    if kind == "choice":
        val = str(value).strip()
        if val not in spec["choices"]:
            raise ValueError(f"{spec['key']} 必須是 {spec['choices']} 之一")
        return val
    if kind == "str":
        val = str(value).strip()
        if "\n" in val or "\r" in val:
            raise ValueError(f"{spec['key']} 不可含換行")
        return val
    raise ValueError(f"Unsupported type: {kind}")


def read_settings_view(config_path: Path) -> dict[str, Any]:
    """Load `config.yaml` merged with schema metadata and defaults."""
    raw_cfg: dict[str, Any] = {}
    if config_path.exists():
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw_cfg = loaded

    items: list[dict[str, Any]] = []
    for spec in SETTINGS_SCHEMA:
        value = get_nested(raw_cfg, spec["key"], spec["default"])
        items.append({**spec, "value": value})

    return {
        "config_path": str(config_path),
        "items": items,
        "raw_config": raw_cfg,
    }


def _format_yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _set_nested_in_yaml_lines(lines: list[str], dotted_key: str, value: Any) -> list[str]:
    """Update a scalar key inside YAML lines while keeping surrounding comments intact."""
    parts = dotted_key.split(".")
    formatted_val = _format_yaml_scalar(value)
    target_key = parts[-1]
    target_indent = (len(parts) - 1) * 2

    # Walk lines tracking current path stack of (indent, section_name)
    stack: list[tuple[int, str]] = []
    parent_path = parts[:-1]
    best_insert_idx: int | None = None

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        while stack and stack[-1][0] >= indent:
            stack.pop()

        if ":" not in stripped:
            continue
        code_part, _, comment_part = line.partition("#")
        key_part, _, val_part = code_part.strip().partition(":")
        key_name = key_part.strip().strip('"').strip("'")
        val_stripped = val_part.strip()

        cur_parent = [name for _, name in stack]
        if cur_parent == parent_path:
            best_insert_idx = idx + 1
            if key_name == target_key and indent == target_indent:
                comment_suffix = f"  #{comment_part}" if comment_part else ""
                new_line = f"{' ' * indent}{target_key}: {formatted_val}{comment_suffix}"
                return [*lines[:idx], new_line, *lines[idx + 1 :]]

        if val_stripped == "" or val_stripped.startswith("#"):
            stack.append((indent, key_name))

    # Not found: insert inside existing parent block or append missing sections cleanly
    if best_insert_idx is not None:
        new_line = f"{' ' * target_indent}{target_key}: {formatted_val}"
        return [*lines[:best_insert_idx], new_line, *lines[best_insert_idx:]]

    # Ensure parent path exists by finding deepest matching prefix
    out = list(lines)
    if out and out[-1].strip() != "":
        out.append("")
    # Check existing top/nested prefix
    prefix_depth = 0
    for depth in range(1, len(parent_path) + 1):
        prefix = parent_path[:depth]
        if _find_section_end(out, prefix) is not None:
            prefix_depth = depth
        else:
            break
    if prefix_depth == 0:
        for depth, sec in enumerate(parent_path):
            out.append(f"{' ' * (depth * 2)}{sec}:")
        out.append(f"{' ' * target_indent}{target_key}: {formatted_val}")
        return out

    insert_at = _find_section_end(out, parent_path[:prefix_depth]) or len(out)
    addition = [
        f"{' ' * (depth * 2)}{parent_path[depth]}:"
        for depth in range(prefix_depth, len(parent_path))
    ]
    addition.append(f"{' ' * target_indent}{target_key}: {formatted_val}")
    return [*out[:insert_at], *addition, *out[insert_at:]]


def _find_section_end(lines: list[str], section_path: list[str]) -> int | None:
    stack: list[tuple[int, str]] = []
    found_idx: int | None = None
    found_indent = -1
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if found_idx is not None and indent <= found_indent:
            return idx
        if ":" not in stripped:
            continue
        key_name = stripped.split(":", 1)[0].strip().strip('"').strip("'")
        val_part = stripped.split(":", 1)[1].strip()
        cur_path = [name for _, name in stack] + [key_name]
        if cur_path == section_path and (val_part == "" or val_part.startswith("#")):
            found_idx = idx
            found_indent = indent
        if val_part == "" or val_part.startswith("#"):
            stack.append((indent, key_name))
    return len(lines) if found_idx is not None else None


def update_config_yaml(config_path: Path, updates: dict[str, Any]) -> dict[str, Any]:
    """Validate and update `config.yaml` preserving comments, with `.bak` backup."""
    if not updates:
        return {"updated_keys": [], "apply_modes": [], "config": read_settings_view(config_path)}

    validated: dict[str, Any] = {}
    apply_modes: set[str] = set()
    for key, raw_val in updates.items():
        if key not in SCHEMA_BY_KEY:
            raise KeyError(f"不允許修改未納入白名單的設定鍵：{key}")
        spec = SCHEMA_BY_KEY[key]
        validated[key] = _coerce_value(spec, raw_val)
        apply_modes.add(spec["apply_mode"])

    raw_text = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
    lines = raw_text.splitlines()
    for key, val in validated.items():
        lines = _set_nested_in_yaml_lines(lines, key, val)

    new_text = "\n".join(lines).rstrip() + "\n"
    parsed = yaml.safe_load(new_text)
    if not isinstance(parsed, dict):
        raise RuntimeError("寫入前 YAML 結構驗證失敗")
    for key, val in validated.items():
        actual = get_nested(parsed, key)
        if actual != val:
            raise RuntimeError(f"YAML round-trip 驗證不一致: {key} -> {actual!r} != {val!r}")

    config_path.parent.mkdir(parents=True, exist_ok=True)
    if config_path.exists():
        backup = config_path.with_suffix(config_path.suffix + ".bak")
        shutil.copy2(config_path, backup)
    tmp = config_path.with_suffix(config_path.suffix + ".tmp")
    tmp.write_text(new_text, encoding="utf-8")
    os.replace(tmp, config_path)

    return {
        "updated_keys": list(validated.keys()),
        "apply_modes": sorted(apply_modes),
        "config": read_settings_view(config_path),
    }
