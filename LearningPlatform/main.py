import os
import sys
import types

# --- AGGRESSIVE TORCH _NUMPY & DYNAMO STUBS ---
os.environ["TORCHDYNAMO_DISABLE"] = "1"
os.environ["PYTORCH_JIT"] = "0"


class DummyModule(types.ModuleType):
    def __init__(self, name):
        super().__init__(name)
        self.__file__ = "dummy.py"

    def __getattr__(self, name):
        return DummyModule(name)

    def __call__(self, *args, **kwargs):
        return self


for mod_name in [
    "torch._dynamo",
    "torch._dynamo.utils",
    "torch._dynamo.convert_frame",
    "torch._dynamo.eval_frame",
    "torch._dynamo.resume_execution",
    "torch._numpy",
    "torch._numpy._ndarray",
    "torch._numpy._dtypes",
    "torch._numpy._dtypes_impl",
    "torch._numpy._funcs",
    "torch._numpy._ufuncs",
    "torch._numpy._util",
]:
    sys.modules[mod_name] = DummyModule(mod_name)

sys.modules["torch._dynamo.utils"].is_compile_supported = lambda *args, **kwargs: False

# --- STANDARD IMPORTS ---
import tempfile
import time
import random
import multiprocessing
import webbrowser
import traceback
import re
import threading
import tkinter as tk
from tkinter import simpledialog, messagebox
import numpy as np
import pyautogui
import easyocr
from PIL import Image
from groq import Groq

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

search_box = (810, 390, 300, 300)


def get_asset_path(relative_path):
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative_path)


def create_root():
    window = tk.Tk()
    window.withdraw()
    icon = get_asset_path("icon.ico")
    try:
        window.iconbitmap(default=icon)
        window.iconbitmap(icon)
    except tk.TclError as exc:
        messagebox.showerror("Icon loading failed", f"{icon}\n{exc}", parent=window)
    return window


HEAD_BOT_IMAGE = get_asset_path("head_bot.png")

if getattr(sys, "frozen", False):
    base_dir = os.path.dirname(sys.executable)
else:
    base_dir = os.path.abspath(".")

CONFIG_FILE = os.path.join(base_dir, "groq_key.txt")
LOG_FILE = os.path.join(base_dir, "error_log.txt")


def log_error(e):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("\n--- Error Logged (win32) ---\n")
            traceback.print_exc(file=f)
    except Exception:
        pass


def get_api_key():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            key = f.read().strip()
            if key:
                return key

    temp_root = create_root()
    key = simpledialog.askstring(
        "Groq API Key Required",
        "Enter your Groq API Key (it will be saved for future launches):",
        show="*", parent=temp_root,
    )
    temp_root.destroy()

    if key and key.strip():
        clean_key = key.strip()
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                f.write(clean_key)
        except Exception:
            pass
        return clean_key
    else:
        root_err = create_root()
        messagebox.showerror("Error", "A valid Groq API Key is required to run Membean Bot.")
        root_err.destroy()
        sys.exit(1)


GROQ_API_KEY = get_api_key()
client = Groq(api_key=GROQ_API_KEY)

reader = None


def get_ocr_reader():
    global reader
    if reader is None:
        print("[+] Initializing EasyOCR reader (GPU-accelerated)...")
        reader = easyocr.Reader(["en"], gpu=True)
    return reader


def park_mouse_neutral(full_w, full_h):
    neutral_x = int(full_w * 0.5)
    neutral_y = int(full_h * 0.08)
    pyautogui.moveTo(neutral_x, neutral_y, duration=0.4, tween=pyautogui.easeInOutQuad)


def spatial_sort_ocr(ocr_results):
    boxes = []
    for bbox, text, prob in ocr_results:
        y_center = (bbox[0][1] + bbox[2][1]) / 2
        x_center = (bbox[0][0] + bbox[2][0]) / 2
        boxes.append((y_center, x_center, text))

    rows = []
    boxes_sorted_y = sorted(boxes, key=lambda b: b[0])

    current_row = []
    current_y = None
    row_tolerance = 18

    for box in boxes_sorted_y:
        y, x, text = box
        if current_y is None or abs(y - current_y) <= row_tolerance:
            current_row.append(box)
            if current_y is None:
                current_y = y
        else:
            rows.append(sorted(current_row, key=lambda b: b[1]))
            current_row = [box]
            current_y = y
    if current_row:
        rows.append(sorted(current_row, key=lambda b: b[1]))

    return [box[2] for row in rows for box in row]


def solve_multiple_choice_with_ai(screen_text):
    prompt = f"""You are an expert vocabulary test solver. Read the following Membean multiple-choice question carefully, analyze the context or definition, and select the correct choice.

CRITICAL RULES:
1. NEVER choose option e ('I'm not sure'). You must select the actual correct answer from a, b, c, or d.
2. Output ONLY a single lowercase letter: a, b, c, or d. Absolutely no extra text, punctuation, or explanation.

Screen Text:
"{screen_text}"
"""
    for attempt in range(2):
        try:
            completion = client.chat.completions.create(
                model="qwen/qwen3.8-27b",
                messages=[
                    {"role": "system", "content": "You are a precise test solver. Output only a single lowercase letter: a, b, c, or d. NEVER output e."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                max_tokens=5,
            )
            answer = completion.choices[0].message.content.strip().lower()
            for char in answer:
                if char in ["a", "b", "c", "d"]:
                    time.sleep(0.5)
                    return char
        except Exception:
            time.sleep(1.0)
    return None


def solve_typing_with_ai(screen_text, target_word_hint=""):
    prompt = f"""You are a precise vocabulary assistant solving a Membean fill-in-the-blank or context sentence.
Hint / Recent Target Word: {target_word_hint}

Analyze the missing word based on the sentence context and the hint provided.
CRITICAL RULE: Output ONLY the exact single vocabulary word in lowercase, with no punctuation, spaces, or extra explanation.

Screen Text:
"{screen_text}"
"""
    for attempt in range(2):
        try:
            completion = client.chat.completions.create(
                model="qwen/qwen3.8-27b",
                messages=[
                    {"role": "system", "content": "You are a vocabulary assistant. Output only the single target word with no punctuation."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                max_tokens=15,
            )
            word = completion.choices[0].message.content.strip().lower()
            clean_word = "".join([c for c in word if c.isalpha()])
            if clean_word:
                time.sleep(0.5)
                return clean_word
        except Exception:
            time.sleep(1.0)
    return None


def random_abc_with_try_again(screenshot_path, delay_after_key=1.5):
    choices = ["a", "b", "c"]
    random.shuffle(choices)
    for key in choices:
        time.sleep(3.0)
        pyautogui.press(key)
        time.sleep(delay_after_key)
        pyautogui.screenshot(screenshot_path)
        post_img = Image.open(screenshot_path)
        post_ocr_res = get_ocr_reader().readtext(np.array(post_img))
        post_text = " ".join([text.lower() for _, text, _ in post_ocr_res])
        if not (("try" in post_text and "again!" in post_text) or ("try again" in post_text)):
            print("[+] Answer accepted on analysis screen (no 'Try again!')!")
            break
        else:
            print("[-] 'Try again!' detected on analysis screen. Trying next choice...")
            time.sleep(0.8)


def main_solver():
    webbrowser.open("https://membean.com/training_sessions/new")
    time.sleep(10)
    pyautogui.FAILSAFE = True
    temp_dir = tempfile.gettempdir()
    full_screenshot_path = os.path.join(temp_dir, "temp_full.png")
    crop_screenshot_path = os.path.join(temp_dir, "temp_crop.png")

    pyautogui.screenshot(full_screenshot_path)
    full_img = Image.open(full_screenshot_path)
    full_w, full_h = full_img.size

    ocr_results = get_ocr_reader().readtext(np.array(full_img))

    proceed_clicked = False
    for bbox, text, prob in ocr_results:
        if "proceed" in text.lower():
            pts = bbox
            center_x = int((pts[0][0] + pts[2][0]) / 2)
            center_y = int((pts[0][1] + pts[2][1]) / 2)
            pyautogui.click(center_x, center_y)
            proceed_clicked = True
            break

    if not proceed_clicked:
        pyautogui.press("enter")

    time.sleep(2)
    pyautogui.screenshot(full_screenshot_path)
    full_img = Image.open(full_screenshot_path)
    full_w, full_h = full_img.size
    park_mouse_neutral(full_w, full_h)
    time.sleep(3)

    last_target_word = None
    option_pattern = re.compile(r"^[a-e]\s*[\.\)]")

    while True:
        try:
            time.sleep(random.uniform(1.2, 1.8))
            try:
                anti_bot = pyautogui.locateOnScreen(HEAD_BOT_IMAGE, region=search_box, confidence=0.8)
            except Exception:
                anti_bot = None

            if anti_bot:
                pyautogui.click(x=1045, y=565)
                time.sleep(3.5)
                continue

            pyautogui.screenshot(full_screenshot_path)
            full_img = Image.open(full_screenshot_path)
            full_w, full_h = full_img.size

            crop_x1, crop_y1 = int(full_w * 0.15), int(full_h * 0.08)
            crop_x2, crop_y2 = int(full_w * 0.85), int(full_h * 0.95)

            cropped_img = full_img.crop((crop_x1, crop_y1, crop_x2, crop_y2))
            cropped_img.save(crop_screenshot_path)

            ocr_results = get_ocr_reader().readtext(np.array(cropped_img))
            screen_text = " ".join(spatial_sort_ocr(ocr_results)).lower()

            if not screen_text.strip():
                time.sleep(1)
                continue

            if ("click me to stop" in screen_text) or ("click" in screen_text and "stop" in screen_text):
                stop_candidates = []
                for bbox, text, prob in ocr_results:
                    t_low = text.strip().lower()
                    if any(tok in t_low for tok in ["click", "me", "to", "stop"]):
                        cx = crop_x1 + int((bbox[0][0] + bbox[2][0]) / 2)
                        cy = crop_y1 + int((bbox[0][1] + bbox[2][1]) / 2)
                        stop_candidates.append((cx, cy, t_low))

                if stop_candidates:
                    preferred = [c for c in stop_candidates if "stop" in c[2] or "click me" in c[2]]
                    target_pool = preferred if preferred else stop_candidates
                    tx = int(sum(p[0] for p in target_pool) / len(target_pool))
                    ty = int(sum(p[1] for p in target_pool) / len(target_pool))
                    pyautogui.moveTo(tx, ty, duration=0.25)
                    pyautogui.click(tx, ty)
                    time.sleep(0.4)
                    pyautogui.click(tx, ty)
                    time.sleep(2)
                else:
                    pyautogui.press("enter")
                    time.sleep(2)
                os._exit(0)

            if any(phrase in screen_text for phrase in ["spell the word", "say it once aloud", "you saw"]):
                if last_target_word:
                    time.sleep(0.5)
                    safe_word = "".join([c for c in last_target_word if c.isalpha()]).lower()
                    for letter in safe_word:
                        pyautogui.write(letter)
                        time.sleep(random.uniform(0.03, 0.06))
                    time.sleep(4.0)
                else:
                    pyautogui.press("enter")
                    time.sleep(2.0)
                park_mouse_neutral(full_w, full_h)
                continue

            # --- NEW WORD / ANALYSIS SCREEN HANDLER ---
            is_analysis_screen = any(
                t in screen_text
                for t in [
                    "word theater",
                    "memory hook",
                    "new word",
                ]
            )

            if is_analysis_screen and not ("fits best" in screen_text or "wordmap" in screen_text or "inactive" in screen_text):
                time.sleep(2.0)

                pyautogui.screenshot(full_screenshot_path)
                full_img = Image.open(full_screenshot_path)
                full_w, full_h = full_img.size

                header_box = (int(full_w * 0.43), int(full_h * 0.14), int(full_w * 0.65), int(full_h * 0.205))
                header_ocr = get_ocr_reader().readtext(np.array(full_img.crop(header_box)))

                raw_texts = [text for _, text, _ in header_ocr]
                print(f"\n[DEBUG] Raw Header OCR Output: {raw_texts}")

                ignore_list = {
                    "noun", "verb", "adjective", "adverb", "level", "middle", "high",
                    "school", "done", "next", "ikt", "membean", "new", "word", "newword",
                    "meubeah", "meubean", "liddlehigh", "wait", "add", "note", "im", "suh",
                    "training", "sessions", "user", "state", "rainingsessionsuserstate", "oikt",
                    "inactive", "alert", "start", "again", "session", "closed", "learning",
                }

                words_found = []
                for _, text, prob in header_ocr:
                    cleaned = "".join([c for c in text.strip().lower() if c.isalpha()])
                    if len(cleaned) >= 4 and cleaned not in ignore_list and "-" not in text:
                        words_found.append(cleaned)

                print(f"[DEBUG] Filtered Valid Words: {words_found}")

                if words_found:
                    raw_word = words_found[0]
                    cleaned_word = "".join([c for c in raw_word if c.isalpha()]).lower()
                    if len(cleaned_word) >= 4:
                        last_target_word = cleaned_word
                        print(f"[+] LOCKED TARGET WORD: {last_target_word}")
                    else:
                        last_target_word = None
                        print("[-] Word rejected due to length.")
                else:
                    last_target_word = None
                    print("[-] No target word found in header box!")

                header_text_joined = " ".join([text.lower() for _, text, _ in header_ocr])
                has_ikt = "ikt" in header_text_joined or "oikt" in header_text_joined
                print(f"[DEBUG] Header IKT Present: {has_ikt}")

                clicked_ikt = False
                if has_ikt and random.random() < 0.25:
                    pyautogui.press("k")
                    clicked_ikt = True
                    print("[+] IKT detected in header: Pressed 'K' to skip via 'I Know This'")
                    time.sleep(2.0)

                if not clicked_ikt:
                    random_abc_with_try_again(full_screenshot_path, delay_after_key=1.5)
                    analysis_start = time.time()
                    while time.time() - analysis_start < 180:
                        current_x, current_y = pyautogui.position()
                        pyautogui.moveTo(
                            current_x + random.randint(-95, 95),
                            current_y + random.randint(-75, 75),
                            duration=random.uniform(0.35, 0.65),
                            tween=pyautogui.easeInOutQuad,
                        )
                        if random.random() < 0.45:
                            pyautogui.scroll(random.choice([-240, -140, 140, 240]))
                        time.sleep(random.uniform(2.0, 4.0))

                    pyautogui.moveTo(int(full_w * 0.5), int(full_h * 0.5), duration=0.3)
                    time.sleep(0.3)
                    pyautogui.scroll(5000)
                    time.sleep(1.0)
                    park_mouse_neutral(full_w, full_h)
                    time.sleep(0.5)
                    pyautogui.press("n")
                    time.sleep(3)

                continue

            if any(term in screen_text for term in ["inactive", "closed your learning session", "start again"]):
                print("[!] Session closed due to inactivity. Re-opening session...")
                webbrowser.open("https://membean.com/training_sessions/new")
                time.sleep(8)
                continue

            if any(term in screen_text for term in ["session length", "minutes", "training session for", "start session", "loading", "connection"]):
                time.sleep(1)
                continue

            if "unanswered quiz" in screen_text or ("active learning improves recall" in screen_text):
                ok_clicked = False
                for bbox, text, prob in ocr_results:
                    if text.strip().lower() == "ok":
                        cx = crop_x1 + int((bbox[0][0] + bbox[2][0]) / 2)
                        cy = crop_y1 + int((bbox[0][1] + bbox[2][1]) / 2)
                        pyautogui.click(cx, cy)
                        ok_clicked = True
                        break
                if not ok_clicked:
                    pyautogui.press("enter")
                time.sleep(1.2)
                random_abc_with_try_again(full_screenshot_path, delay_after_key=1.5)
                continue

            if "incorrect" in screen_text or ("try" in screen_text and "again!" in screen_text):
                pyautogui.press("enter")
                time.sleep(2)
                continue

            found_option_count = sum(1 for _, text, _ in ocr_results if option_pattern.match(text.strip().lower()))
            is_multiple_choice = (found_option_count >= 2) or ("not sure" in screen_text) or any(term in screen_text for term in ["which of the following", "definition", "synonym", "antonym"])

            if is_multiple_choice:
                matched_key = solve_multiple_choice_with_ai(screen_text)
                if not matched_key or matched_key not in ["a", "b", "c", "d"]:
                    matched_key = "a"

                time.sleep(3.0)
                pyautogui.press(matched_key)
                time.sleep(5.0)
            else:
                raw_typed = solve_typing_with_ai(screen_text, last_target_word) or last_target_word
                if raw_typed:
                    word_to_type = "".join([c for c in str(raw_typed) if c.isalpha()]).lower()
                    if word_to_type:
                        time.sleep(3.0)
                        for letter in word_to_type:
                            pyautogui.write(letter)
                            time.sleep(random.uniform(0.03, 0.06))
                        time.sleep(5.0)
                else:
                    time.sleep(2)

        except Exception as e:
            log_error(e)
            time.sleep(2)


def start_taskbar_presence():
    root = create_root()
    root.title("Membean Bot")
    root.geometry("1x1+-32000+-32000")

    root.deiconify()

    def on_close():
        root.destroy()
        os._exit(0)

    root.protocol("WM_DELETE_WINDOW", on_close)

    solver_thread = threading.Thread(target=run_solver, daemon=True)
    solver_thread.start()

    root.mainloop()


def run_solver():
    try:
        get_ocr_reader()
        main_solver()
    except Exception as e:
        log_error(e)
        os._exit(1)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    start_taskbar_presence()