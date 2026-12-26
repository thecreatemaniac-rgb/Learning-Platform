import os
import sys
import types
import time
import random
import multiprocessing
import webbrowser
import traceback
import re
import threading
import tkinter as tk
from tkinter import messagebox
import numpy as np
import pyautogui
import easyocr
from PIL import Image
from groq import Groq

# --- CROSS-PLATFORM & ENVIRONMENT SETUP ---
if sys.platform == "darwin":
    os.environ['TK_SILENCE_DEPRECATION'] = '1'

# Disable PyTorch Dynamo/JIT in frozen executable builds
os.environ["TORCHDYNAMO_DISABLE"] = "1"
os.environ["PYTORCH_JIT"] = "0"

if getattr(sys, "frozen", False):
    dummy_dynamo = types.ModuleType("torch._dynamo")
    dummy_dynamo_utils = types.ModuleType("torch._dynamo.utils")
    dummy_dynamo_utils.is_compile_supported = lambda *args, **kwargs: False
    sys.modules["torch._dynamo"] = dummy_dynamo
    sys.modules["torch._dynamo.utils"] = dummy_dynamo_utils

def get_asset_path(relative_path):
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

HEAD_BOT_IMAGE = get_asset_path("head_bot.png")

# --- CROSS-PLATFORM APP & CONFIG DIRECTORY ---
def get_app_directory():
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/QuestionAssistant")
    elif sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return os.path.join(appdata, "QuestionAssistant") if appdata else os.path.expanduser("~/.question_assistant")
    return os.path.expanduser("~/.question_assistant")

APP_DIR = get_app_directory()
os.makedirs(APP_DIR, exist_ok=True)

CONFIG_FILE = os.path.join(APP_DIR, "groq_key.txt")
LOG_FILE = os.path.join(APP_DIR, "error_log.txt")

def log_error(e):
    """Safely logs errors to error_log.txt instead of failing silently."""
    try:
        with open(LOG_FILE, "a") as f:
            f.write(f"\n--- Error Logged ({sys.platform}) ---\n")
            traceback.print_exc(file=f)
    except Exception:
        pass

# --- RETINA SCALING DETECTION (DEFERRED TO RUNTIME) ---
RETINA_SCALE = 2.0

def update_retina_scale():
    global RETINA_SCALE
    try:
        logical_w = pyautogui.size().width
        test_screenshot = pyautogui.screenshot()
        RETINA_SCALE = test_screenshot.size[0] / logical_w
    except Exception as e:
        log_error(e)
        RETINA_SCALE = 2.0

def scale_coord(val):
    """Converts physical pixel coordinates to logical points for PyAutoGUI on Retina displays."""
    return int(val / RETINA_SCALE)

def validate_key(key):
    """Tests the Groq API key with a lightweight query. Returns True if valid, False otherwise."""
    try:
        test_client = Groq(api_key=key)
        test_client.models.list()
        return True
    except Exception:
        return False

def get_api_key():
    # 1. Check existing config file and validate content
    try:
        with open(CONFIG_FILE, "r") as f:
            key = f.read().strip()
            if key:
                if validate_key(key):
                    return key
                else:
                    print("[!] Invalid Groq API Key found in config. Removing corrupted file...")
                    if os.path.exists(CONFIG_FILE):
                        os.remove(CONFIG_FILE)
    except Exception:
        pass
                
    # 2. Native macOS AppleScript prompt (Widened via text padding)
    if sys.platform == "darwin":
        try:
            # Added spaces and formatting to force a wider dialog layout
            apple_script = '''
            tell application "System Events"
                activate
                set promptText to "Enter your Groq API Key:                   " & linefeed & "(It will be saved for future launches)"
                set response to text returned of (display dialog promptText default answer "" with hidden answer buttons {"Cancel", "Save & Start"} default button "Save & Start" with title "Groq API Key Required")
                return response
            end tell
            '''
            key = os.popen(f"osascript -e '{apple_script}'").read().strip()
            if key:
                if validate_key(key):
                    try:
                        with open(CONFIG_FILE, "w") as f:
                            f.write(key)
                    except Exception as e:
                        log_error(e)
                    return key
                else:
                    root_err = tk.Tk()
                    root_err.withdraw()
                    messagebox.showerror("Invalid Key", "The API key you entered is invalid. Program will exit.")
                    root_err.destroy()
        except Exception as e:
            log_error(e)

    sys.exit(0)

GROQ_API_KEY = get_api_key()
client = Groq(api_key=GROQ_API_KEY)

# --- OCR READER (DYNAMIC HARDWARE ACCELERATION) ---
reader = None

def get_ocr_reader():
    global reader
    if reader is None:
        import torch
        use_gpu = False
        if torch.cuda.is_available():
            use_gpu = True
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            use_gpu = True
            
        print(f"[+] Initializing EasyOCR reader (gpu={use_gpu})...")
        try:
            reader = easyocr.Reader(['en'], gpu=use_gpu)
        except Exception as e:
            log_error(e)
            print("[-] GPU/MPS initialization failed. Falling back to CPU...")
            reader = easyocr.Reader(['en'], gpu=False)
    return reader

def park_mouse_neutral(full_w, full_h):
    neutral_x = int(full_w * 0.5)
    neutral_y = int(full_h * 0.08)
    pyautogui.moveTo(scale_coord(neutral_x), scale_coord(neutral_y), duration=0.4, tween=pyautogui.easeInOutQuad)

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
    row_tolerance = int(18 * RETINA_SCALE)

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
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=5
            )
            answer = completion.choices[0].message.content.strip().lower()
            for char in answer:
                if char in ['a', 'b', 'c', 'd']:
                    time.sleep(0.5)
                    return char
        except Exception as e:
            log_error(e)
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
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=15
            )
            word = completion.choices[0].message.content.strip().lower()
            clean_word = "".join([c for c in word if c.isalpha()])
            if clean_word:
                time.sleep(0.5)
                return clean_word
        except Exception as e:
            log_error(e)
            time.sleep(1.0)
    return None

def main_solver():
    update_retina_scale()
    search_box = (scale_coord(810), scale_coord(390), scale_coord(300), scale_coord(300))
    
    webbrowser.open("https://membean.com/training_sessions/new")
    time.sleep(10)
    pyautogui.FAILSAFE = True
    
    # Capture initial screen in-memory
    full_img = pyautogui.screenshot()
    full_w, full_h = full_img.size
    
    ocr_results = get_ocr_reader().readtext(np.array(full_img))
    
    proceed_clicked = False
    for bbox, text, prob in ocr_results:
        if "proceed" in text.lower():
            pts = bbox
            center_x = int((pts[0][0] + pts[2][0]) / 2)
            center_y = int((pts[0][1] + pts[2][1]) / 2)
            pyautogui.click(scale_coord(center_x), scale_coord(center_y))
            proceed_clicked = True
            break

    if not proceed_clicked:
        pyautogui.press('enter')

    time.sleep(2)
    full_img = pyautogui.screenshot()
    full_w, full_h = full_img.size
    park_mouse_neutral(full_w, full_h)
    time.sleep(3)
    
    total_questions = 0
    correct_questions = 0
    last_target_word = None
    option_pattern = re.compile(r'^[a-e]\s*[\.\)]')

    while True:
        try:
            time.sleep(random.uniform(1.2, 1.8))
            try:
                anti_bot = pyautogui.locateOnScreen(HEAD_BOT_IMAGE, region=search_box, confidence=0.8)
            except Exception:
                anti_bot = None

            if anti_bot:
                pyautogui.click(scale_coord(1045), scale_coord(565))
                time.sleep(3.5)
                continue
            
            # Capture full screenshot in-memory
            full_img = pyautogui.screenshot()
            full_w, full_h = full_img.size
            
            crop_x1, crop_y1 = int(full_w * 0.15), int(full_h * 0.08)
            crop_x2, crop_y2 = int(full_w * 0.85), int(full_h * 0.95)
            
            # Crop image directly in-memory via PIL
            cropped_img = full_img.crop((crop_x1, crop_y1, crop_x2, crop_y2))
            
            ocr_results = get_ocr_reader().readtext(np.array(cropped_img))
            screen_text = " ".join(spatial_sort_ocr(ocr_results)).lower()

            if not screen_text.strip():
                time.sleep(1)
                continue

            if "click" in screen_text and "stop" in screen_text:
                for bbox, text, prob in ocr_results:
                    if "click" in text.lower() or "stop" in text.lower():
                        pts = bbox
                        cx = crop_x1 + int((pts[0][0] + pts[2][0]) / 2)
                        cy = crop_y1 + int((pts[0][1] + pts[2][1]) / 2)
                        pyautogui.click(scale_coord(cx), scale_coord(cy))
                        time.sleep(2)
                        break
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
                    pyautogui.press('enter')
                    time.sleep(2.0)
                park_mouse_neutral(full_w, full_h)
                continue

            # --- NEW WORD / ANALYSIS SCREEN HANDLER ---
            if any(t in screen_text for t in ["new word", "word theater", "word ingredients", "memory hook", "word constellation", "i know this"]):
                if "fits best" in screen_text or "wordmap" in screen_text:
                    pass
                else:
                    time.sleep(2.0)
                    
                    full_img = pyautogui.screenshot()
                    full_w, full_h = full_img.size

                    header_box = (int(full_w * 0.43), int(full_h * 0.14), int(full_w * 0.65), int(full_h * 0.205))
                    header_ocr = get_ocr_reader().readtext(np.array(full_img.crop(header_box)))
                    
                    ignore_list = {
                        "noun", "verb", "adjective", "adverb", "level", "middle", "high", 
                        "school", "done", "next", "ikt", "membean", "new", "word", "newword",
                        "meubeah", "meubean", "liddlehigh", "wait", "add", "note", "im", "suh",
                        "training", "sessions", "user", "state", "rainingsessionsuserstate", "oikt"
                    }
                    
                    words_found = []
                    for _, text, prob in header_ocr:
                        cleaned = "".join([c for c in text.strip().lower() if c.isalpha()])
                        if len(cleaned) >= 4 and cleaned not in ignore_list and "-" not in text:
                            words_found.append(cleaned)
                    
                    if words_found:
                        raw_word = words_found[0]
                        cleaned_word = "".join([c for c in raw_word if c.isalpha()]).lower()
                        if len(cleaned_word) >= 4:
                            last_target_word = cleaned_word
                        else:
                            last_target_word = None
                    else:
                        last_target_word = None

                    has_options = any(option_pattern.match(text.strip().lower()) for _, text, _ in ocr_results)
                    has_quiz_terms = any(q_term in screen_text for q_term in ["quiz", "example", "following", "what is"])
                    has_section_headers = any(header in screen_text for header in ["word theater", "word ingredients", "memory hook", "word constellation"])

                    if has_options or has_quiz_terms or has_section_headers:
                        tried_options = set()
                        choices = ['a', 'b', 'c', 'd']
                        for attempt in range(3):
                            matched_key = solve_multiple_choice_with_ai(screen_text)
                            if not matched_key or matched_key not in choices or matched_key in tried_options:
                                remaining = [c for c in choices if c not in tried_options]
                                matched_key = random.choice(remaining) if remaining else 'a'
                            
                            tried_options.add(matched_key)
                            pyautogui.press(matched_key)
                            
                            time.sleep(2.2)
                            
                            post_img = pyautogui.screenshot()
                            post_ocr_res = get_ocr_reader().readtext(np.array(post_img))
                            post_text = " ".join([text.lower() for _, text, _ in post_ocr_res])
                            
                            if not ("try" in post_text and "again!" in post_text):
                                break
                            else:
                                time.sleep(0.8)

                    header_text_joined = " ".join([text.lower() for _, text, _ in header_ocr])
                    has_ikt = "ikt" in header_text_joined or "oikt" in header_text_joined

                    clicked_ikt = False
                    if has_ikt and random.random() < 0.25:
                        pyautogui.press('k')
                        clicked_ikt = True
                        time.sleep(2.0)

                    if not clicked_ikt:
                        analysis_start = time.time()
                        while time.time() - analysis_start < 180:
                            current_x, current_y = pyautogui.position()
                            pyautogui.moveTo(current_x + random.randint(-40, 40), current_y + random.randint(-30, 30), duration=0.4)
                            if random.random() < 0.3:
                                pyautogui.scroll(random.choice([-150, 150]))
                            time.sleep(random.uniform(3.0, 5.0))
                        
                        pyautogui.moveTo(scale_coord(int(full_w * 0.5)), scale_coord(int(full_h * 0.5)), duration=0.3)
                        time.sleep(0.3)
                        pyautogui.scroll(5000)
                        time.sleep(1.0)
                        park_mouse_neutral(full_w, full_h)
                        time.sleep(0.5)
                        pyautogui.press('n')
                        time.sleep(3)
                    
                    continue

            if any(term in screen_text for term in ["session length", "minutes", "training session for", "start session", "loading", "connection"]):
                time.sleep(1)
                continue

            if "incorrect" in screen_text or ("try" in screen_text and "again!" in screen_text):
                pyautogui.press('enter')
                time.sleep(2)
                continue

            found_option_count = sum(1 for _, text, _ in ocr_results if option_pattern.match(text.strip().lower()))
            is_multiple_choice = (found_option_count >= 2) or ("not sure" in screen_text) or any(term in screen_text for term in ["which of the following", "definition", "synonym", "antonym"])

            if is_multiple_choice:
                matched_key = solve_multiple_choice_with_ai(screen_text)
                if not matched_key or matched_key not in ['a', 'b', 'c', 'd']:
                    matched_key = 'a'
                
                pyautogui.press(matched_key)
                total_questions += 1
                correct_questions += 1
                
                time.sleep(random.uniform(2.0, 3.5))
            else:
                raw_typed = solve_typing_with_ai(screen_text, last_target_word) or last_target_word
                if raw_typed:
                    word_to_type = "".join([c for c in str(raw_typed) if c.isalpha()]).lower()
                    if word_to_type:
                        time.sleep(0.2)
                        for letter in word_to_type:
                            pyautogui.write(letter)
                            time.sleep(random.uniform(0.03, 0.06))
                        time.sleep(4.0)
                        total_questions += 1
                        correct_questions += 1
                else:
                    time.sleep(2)

        except Exception as e:
            log_error(e)
            time.sleep(2)

def start_taskbar_presence():
    root = tk.Tk()
    root.title("Membean Bot")
    root.overrideredirect(True)
    root.withdraw()
    
    icon_path = get_asset_path("icon.ico")
    if sys.platform != "darwin" and os.path.exists(icon_path):
        try:
            root.iconbitmap(icon_path)
        except Exception:
            pass
        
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

    try:
        print("[+] Checking screen recording permissions...")
        pyautogui.screenshot()
    except Exception:
        pass

    start_taskbar_presence()