import streamlit as st
import subprocess
import tempfile
import re
import shutil
import os
from pathlib import Path
import uuid
from translator import GeminiTranslator

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Lecture Subtitle Translator",
    page_icon="🎬",
    layout="wide",
)

# ── Session State Initialization ─────────────────────────────────────────────
if "results" not in st.session_state:
    st.session_state.results = None
if "processing_done" not in st.session_state:
    st.session_state.processing_done = False
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

# ── CSS ───────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .main-header {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
        padding: 2rem; border-radius: 12px; margin-bottom: 1.5rem; text-align: center;
    }
    .main-header h1 { color: #e94560; font-size: 2rem; margin: 0; }
    .main-header p  { color: #a8b2d8; margin: 0.4rem 0 0; font-size: 0.95rem; }
    .section-title  { color: #e94560; font-weight: 700; margin-bottom: 0.8rem; font-size: 1rem; }
    .stButton>button {
        background: linear-gradient(135deg, #e94560, #c23152);
        color: white; border: none; border-radius: 8px;
        padding: 0.6rem 2rem; font-weight: 600; font-size: 1rem;
        width: 100%; transition: all 0.3s;
    }
    .stButton>button:hover { opacity: 0.85; transform: translateY(-1px); }
    .tip-box {
        background: #12122a; border-left: 3px solid #e94560;
        padding: 0.7rem 1rem; border-radius: 0 8px 8px 0;
        margin: 0.4rem 0; font-size: 0.85rem; color: #a8b2d8;
    }
    div[data-testid="stExpander"] {
        background: #1e1e2e; border-radius: 10px; border: 1px solid #2a2a4a;
    }
    .preview-wrap {
        background: #111; border-radius: 10px; padding: 1.2rem;
        min-height: 170px; display: flex; flex-direction: column;
        justify-content: flex-end; gap: 6px; margin-top: 0.5rem;
    }
    .sub-line { text-align: center; padding: 3px 10px; border-radius: 4px; line-height: 1.5; }
</style>
""", unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown("""
<div class="main-header">
    <h1>🎬 Arabic / Persian Lecture Translator</h1>
    <p>Transcribe · Choose subtitle languages (English / Hindi / Urdu — any combo) · Burn into video</p>
</div>
""", unsafe_allow_html=True)

# ═════════════════════════════════════════════════════════════════════════════
# HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def hex_to_ass(hex_color: str, alpha: int = 0) -> str:
    """#RRGGBB + alpha (0=opaque, 255=transparent) → ASS &HAABBGGRR"""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


ALIGN_MAP = {
    "Bottom Center": 2, "Bottom Left": 1,  "Bottom Right": 3,
    "Middle Center": 5,
    "Top Center":    8, "Top Left":    7,  "Top Right":    9,
}

POSITIONS = list(ALIGN_MAP.keys())

FONT_OPTIONS = [
    "Arial", "Noto Sans", "Noto Sans Devanagari",
    "FreeSans", "DejaVu Sans", "Liberation Sans",
    "Times New Roman", "Courier New",
]


def make_style_line(name: str, cfg: dict) -> str:
    pc = hex_to_ass(cfg["color"])
    oc = hex_to_ass(cfg["outline_color"])
    sc = hex_to_ass(cfg["shadow_color"], int((1 - cfg["shadow_opacity"]) * 255))
    bold      = -1 if cfg["bold"]      else 0
    italic    = -1 if cfg["italic"]    else 0
    underline = -1 if cfg["underline"] else 0
    border_style = 3 if cfg["box_bg"] else 1
    alignment    = ALIGN_MAP.get(cfg["position"], 2)
    return (
        f"Style: {name},"
        f"{cfg['font']},{cfg['font_size']},"
        f"{pc},{pc},{sc},{oc},"
        f"{bold},{italic},{underline},0,"
        "100,100,0,0,"
        f"{border_style},{cfg['outline_width']},{cfg['shadow_depth']},"
        f"{alignment},"
        f"{cfg['margin_l']},{cfg['margin_r']},{cfg['margin_v']},1"
    )


def build_ass(styles_cfg: dict, track_events: dict) -> str:
    header = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\nPlayResX: 1280\nPlayResY: 720\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,"
        "OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding\n"
    )
    for sname, scfg in styles_cfg.items():
        header += make_style_line(sname, scfg) + "\n"

    header += "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"

    events = []
    for sname, evts in track_events.items():
        cfg = styles_cfg[sname]
        for start, end, text in evts:
            events.append(
                f"Dialogue: 0,{start},{end},{sname},,"
                f"{cfg['margin_l']},{cfg['margin_r']},{cfg['margin_v']},,{text}"
            )
    return header + "\n".join(events) + "\n"


def srt_to_events(srt_text: str):
    """Parse SRT → list of (start_ass, end_ass, text)"""
    blocks = re.split(r"\n\n+", srt_text.strip())
    events = []
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue
        m = re.match(r"(\d+:\d+:\d+,\d+)\s*-->\s*(\d+:\d+:\d+,\d+)", lines[1])
        if not m:
            continue
        start = m.group(1).replace(",", ".")
        end   = m.group(2).replace(",", ".")
        text  = " ".join(lines[2:]).strip()
        events.append((start, end, text))
    return events


@st.cache_resource
def get_transcriber(model_size):
    from Whisper import Transcriber
    return Transcriber(model_size=model_size)


# (Removed install_argos_pkg and argos_translate_srt as they are replaced by Gemini)


# ═════════════════════════════════════════════════════════════════════════════
# SIDEBAR — per-language style panels
# ═════════════════════════════════════════════════════════════════════════════

def style_panel(key: str, defaults: dict) -> dict:
    """Render style controls and return config dict."""
    return {
        "font":           st.selectbox("Font", FONT_OPTIONS,
                              index=defaults.get("font_idx", 0), key=f"{key}_font"),
        "font_size":      st.slider("Size (px)", 12, 60, defaults.get("size", 22), key=f"{key}_sz"),
        "bold":           st.checkbox("Bold",      value=defaults.get("bold", True),  key=f"{key}_b"),
        "italic":         st.checkbox("Italic",    value=False,                        key=f"{key}_i"),
        "underline":      st.checkbox("Underline", value=False,                        key=f"{key}_u"),
        "color":          st.color_picker("Text colour",    defaults.get("color",   "#FFFFFF"), key=f"{key}_col"),
        "outline_color":  st.color_picker("Outline colour", "#000000",                           key=f"{key}_oc"),
        "shadow_color":   st.color_picker("Shadow colour",  "#000000",                           key=f"{key}_sc"),
        "shadow_opacity": st.slider("Shadow opacity", 0.0, 1.0, 0.6, 0.05,             key=f"{key}_so"),
        "position":       st.selectbox("Position", POSITIONS,
                              index=defaults.get("pos_idx", 0),                        key=f"{key}_pos"),
        "outline_width":  st.slider("Outline width", 0, 8, 2,                          key=f"{key}_ow"),
        "shadow_depth":   st.slider("Shadow depth",  0, 8, 2,                          key=f"{key}_sd"),
        "margin_v":       st.slider("Vertical margin (px)", 10, 150, defaults.get("mv", 30), key=f"{key}_mv"),
        "margin_l":       st.slider("Left margin",    10, 120, 20,                     key=f"{key}_ml"),
        "margin_r":       st.slider("Right margin",   10, 120, 20,                     key=f"{key}_mr"),
        "box_bg":         st.checkbox("Background box", value=False,                   key=f"{key}_bb"),
    }


with st.sidebar:
    st.markdown("## 🚀 Operation Mode")
    app_mode = st.radio(
        "Select what you want to do:",
        ["Auto-Transcribe & Translate", "Burn Existing SRT"],
        index=0,
        help="'Auto-Transcribe' uses AI to generate subtitles. 'Burn Existing' uses a file you provide."
    )
    st.markdown("---")

    if app_mode == "Auto-Transcribe & Translate":
        st.markdown("## ⚙️ Whisper Settings")
        with st.expander("Model & Speed", expanded=False):
            model_size = st.selectbox(
                "Whisper Model",
                ["tiny", "base", "small", "medium", "large-v2", "large-v3", "large-v3-turbo"],
                index=6,
                help="'large-v3-turbo' = best balance of speed and accuracy. 'large-v3' = most accurate but slower.",
            )
            beam_size = st.slider("Beam Size", 1, 10, 5)

        st.markdown("---")
        st.markdown("## 💎 Gemini Translation")
        gemini_api_key = st.text_input("Gemini API Key", type="password", value=os.environ.get("GEMINI_API_KEY", ""))
        gemini_model = st.selectbox("Gemini Model", ["gemini-3-flash-preview"], index=0)
        if not gemini_api_key:
            st.warning("⚠️ Enter your Gemini API key to enable high-quality translation.")
    else:
        st.info("ℹ️ Whisper and Gemini are disabled in 'Burn Existing' mode.")
        gemini_api_key = "NOT_NEEDED"
        gemini_model = None

    st.markdown("---")
    st.markdown("## 🌐 Subtitle Language Tracks")
    st.caption("Enable any combination. Each track is independent.")

    # ── English ──────────────────────────────────────────────────────────────
    en_enabled = st.checkbox("🇬🇧 English", value=False)
    en_cfg = None
    if en_enabled:
        with st.expander("🎨 Style — English", expanded=False):
            en_cfg = style_panel("en", {"size": 22, "color": "#FFFFFF", "mv": 30, "pos_idx": 0})

    st.markdown("---")

    # ── Hindi ─────────────────────────────────────────────────────────────────
    hi_enabled = st.checkbox("🇮🇳 Hindi (हिन्दी)", value=False)
    hi_cfg = None
    if hi_enabled:
        with st.expander("🎨 Style — Hindi", expanded=False):
            hi_cfg = style_panel("hi", {"size": 24, "color": "#FFE066", "mv": 65, "pos_idx": 0, "font_idx": 2})

    st.markdown("---")

    # ── Urdu ──────────────────────────────────────────────────────────────────
    ur_enabled = st.checkbox("🇵🇰 Urdu (اردو)", value=False)
    ur_cfg = None
    if ur_enabled:
        with st.expander("🎨 Style — Urdu", expanded=False):
            ur_cfg = style_panel("ur", {"size": 24, "color": "#80FF90", "mv": 105, "pos_idx": 0})

    st.markdown("---")
    
    # ── Arabic (Original) ─────────────────────────────────────────────────────
    ar_enabled = st.checkbox("🇸🇦 Arabic (Original)", value=False)
    ar_cfg = None
    if ar_enabled:
        with st.expander("🎨 Style — Arabic", expanded=False):
            ar_cfg = style_panel("ar_orig", {"size": 24, "color": "#FFFFFF", "mv": 140, "pos_idx": 0})

    st.markdown("---")


# ═════════════════════════════════════════════════════════════════════════════
# MAIN CONTENT
# ═════════════════════════════════════════════════════════════════════════════

left_col, right_col = st.columns([1, 1], gap="large")

with left_col:
    st.markdown('<div class="section-title">📂 Input Video</div>', unsafe_allow_html=True)
    video_file = st.file_uploader(
        "Drag & drop or browse",
        type=["mp4", "mkv", "avi", "mov", "webm"],
        label_visibility="collapsed",
    )
    st.markdown('<div class="tip-box">💡 <b>Required:</b> Upload an Arabic or Persian lecture (MP4, MKV, AVI, MOV, WebM)</div>', unsafe_allow_html=True)

    if app_mode == "Auto-Transcribe & Translate":
        st.markdown("---")
        st.markdown('<div class="section-title">🌍 Source Language</div>', unsafe_allow_html=True)
        source_lang = st.selectbox(
            "Language spoken in the video",
            ["Arabic", "Persian (Farsi)", "Auto-detect"],
            label_visibility="collapsed",
        )
    else:
        st.markdown("---")
        st.markdown('<div class="section-title">📄 Upload Subtitles (.srt)</div>', unsafe_allow_html=True)
        uploaded_srt_file = st.file_uploader(
            "Upload your .srt file",
            type=["srt"],
            label_visibility="collapsed",
        )
        st.markdown('<div class="tip-box">💡 <b>Required:</b> Upload a .srt file to burn into the video.</div>', unsafe_allow_html=True)
        source_lang = "Auto-detect" # Not used in Burn mode

    st.markdown("---")
    st.markdown('<div class="section-title">🗂️ Active Tracks</div>', unsafe_allow_html=True)

    active_tracks = []
    if app_mode == "Auto-Transcribe & Translate":
        if en_enabled and en_cfg: active_tracks.append(("🇬🇧 English", en_cfg))
        if hi_enabled and hi_cfg: active_tracks.append(("🇮🇳 Hindi",   hi_cfg))
        if ur_enabled and ur_cfg: active_tracks.append(("🇵🇰 Urdu",    ur_cfg))
        if ar_enabled and ar_cfg: active_tracks.append(("🇸🇦 Arabic",  ar_cfg))
    else:
        # In Burn mode, we use the 'Arabic' style settings for the uploaded SRT
        if ar_enabled and ar_cfg:
            active_tracks.append(("📄 Uploaded SRT", ar_cfg))
        else:
            st.warning("⚠️ Please enable 'Arabic (Original)' in the sidebar to configure the style for your uploaded SRT.")

    if not active_tracks:
        st.warning("⚠️  No tracks enabled. Turn on at least one language in the sidebar.")
    else:
        for label, cfg in active_tracks:
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:10px;margin:5px 0;">'
                f'<span style="background:{cfg["color"]};width:14px;height:14px;border-radius:3px;'
                f'display:inline-block;border:1px solid #555;flex-shrink:0;"></span>'
                f'<b style="color:#eee;">{label}</b>'
                f'<span style="color:#888;font-size:0.82rem;">'
                f'{cfg["position"]} · size {cfg["font_size"]}px · margin {cfg["margin_v"]}px</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        if len(active_tracks) > 1:
            st.markdown(
                '<div class="tip-box">💡 Use different <b>Vertical Margin</b> values per track '
                'so they stack without overlapping. e.g. English=30, Hindi=65, Urdu=105</div>',
                unsafe_allow_html=True,
            )

with right_col:
    st.markdown('<div class="section-title">🖼️ Live Preview</div>', unsafe_allow_html=True)

    preview_lines = ""
    samples = {
        "🇬🇧 English": "This is an example English subtitle.",
        "🇮🇳 Hindi":   "यह एक उदाहरण हिंदी उपशीर्षक है।",
        "🇵🇰 Urdu":    "یہ ایک مثالی اردو سبٹائٹل ہے۔",
        "🇸🇦 Arabic":  "هذا مثال لترجمة باللغة العربية.",
    }
    for label, cfg in active_tracks:
        sample_text = samples.get(label, "Sample subtitle text.")
        fs = int(cfg["font_size"] * 0.72)
        preview_lines += (
            f'<div class="sub-line" style="'
            f'font-family:\'{cfg["font"]}\',sans-serif;'
            f'font-size:{fs}px;'
            f'color:{cfg["color"]};'
            f'font-weight:{"700" if cfg["bold"] else "400"};'
            f'font-style:{"italic" if cfg["italic"] else "normal"};'
            f'text-decoration:{"underline" if cfg["underline"] else "none"};'
            f'-webkit-text-stroke:{cfg["outline_width"]}px {cfg["outline_color"]};'
            f'text-shadow:{cfg["shadow_depth"]}px {cfg["shadow_depth"]}px 4px {cfg["shadow_color"]};'
            f'{"background:rgba(0,0,0,0.55);padding:3px 10px;border-radius:3px;" if cfg["box_bg"] else ""}'
            f'">{sample_text}</div>'
        )

    if not preview_lines:
        preview_lines = '<div style="color:#555;font-size:0.9rem;text-align:center;">Enable a language in the sidebar to see a preview.</div>'

    st.markdown(f'<div class="preview-wrap">{preview_lines}</div>', unsafe_allow_html=True)
    st.caption("Updates live as you change settings →")

    st.markdown("---")
    st.markdown('<div class="section-title">ℹ️ How It Works</div>', unsafe_allow_html=True)
    st.markdown("""
    1. **Upload** your video file
    2. **Choose Mode**: Auto-Transcribe for AI-generated subs, or Burn Existing for your own SRT  
    3. **Configure Styles**: Set colors, fonts, and positions per track  
    4. **Process**: All tracks are **burned into** the video simultaneously via FFmpeg  
    5. **Download** the finished video and subtitle files  
    """)

# ── Big translate button ──────────────────────────────────────────────────────
st.markdown("---")
_, btn_col, _ = st.columns([1, 2, 1])
with btn_col:
    if app_mode == "Auto-Transcribe & Translate":
        run_label = "🚀 Transcribe & Burn"
        can_run = active_tracks and gemini_api_key
    else:
        run_label = "🔥 Burn Uploaded SRT"
        can_run = active_tracks and (uploaded_srt_file is not None)
    
    run = st.button(run_label, disabled=not can_run)

if not active_tracks and run:
    st.error("Enable at least one subtitle language in the sidebar.")
    st.stop()

# ═════════════════════════════════════════════════════════════════════════════
# PROCESSING
# ═════════════════════════════════════════════════════════════════════════════
# ═════════════════════════════════════════════════════════════════════════════
# PROCESSING
# ═════════════════════════════════════════════════════════════════════════════
if run and active_tracks:
    if video_file is None:
        st.error("⚠️  Please upload a video file first."); st.stop()

    # Create a persistent directory for this session's results
    results_dir = Path("/tmp/lecture_translator") / st.session_state.session_id
    results_dir.mkdir(parents=True, exist_ok=True)
    
    input_path  = results_dir / "input_video.mp4"
    ass_path    = results_dir / "subtitles.ass"
    output_path = results_dir / "output_with_subs.mp4"

    progress = st.progress(0, text="Step 1/5 – Preparing video…")
    status   = st.empty()

    # ── 1. Save uploaded file ─────────────────────────────────────────────
    video_file.seek(0)
    with open(input_path, "wb") as f:
        f.write(video_file.read())

    # ── 2. Whisper → Arabic/Persian SRT (Original) ────────────────────────
    if app_mode == "Auto-Transcribe & Translate":
        progress.progress(15, text="Step 2/5 – Whisper transcription…")
        status.info("🧠 Whisper is transcribing original speech…")

        lang_map  = {"Arabic": "ar", "Persian (Farsi)": "fa", "Auto-detect": None}
        lang_flag = lang_map[source_lang]

        transcriber = get_transcriber(model_size)
        
        try:
            original_srt = transcriber.transcribe(
                str(input_path),
                task="transcribe",
                beam_size=beam_size,
                language=lang_flag
            )
            
            if not original_srt:
                st.error("❌ Whisper produced no output."); st.stop()
        except Exception as e:
            st.error(f"❌ Whisper failed: {e}"); st.stop()

        # ── 3. Translation via Gemini ─────────────────────────────────────────
        progress.progress(40, text="Step 3/5 – Gemini high-quality translation…")
        status.info("🔄 Translating and adjusting subtitles with Gemini…")
        
        translator = GeminiTranslator(api_key=gemini_api_key, model_name=gemini_model)
        english_srt = hindi_srt = urdu_srt = None
        from_lang_name = source_lang if source_lang != "Auto-detect" else "Arabic/Persian"

        if en_enabled:
            status.info("🇬🇧 Translating to English…")
            english_srt = translator.translate_srt(original_srt, from_lang_name, "English")

        if hi_enabled:
            status.info("🇮🇳 Translating to Hindi…")
            hindi_srt = translator.translate_srt(original_srt, from_lang_name, "Hindi")

        if ur_enabled:
            status.info("🇵🇰 Translating to Urdu…")
            urdu_srt = translator.translate_srt(original_srt, from_lang_name, "Urdu")
    else:
        # Burn mode — Use the uploaded SRT
        progress.progress(40, text="Step 2/3 – Reading uploaded subtitles…")
        status.info("📄 Reading your SRT file…")
        original_srt = uploaded_srt_file.read().decode("utf-8")
        english_srt = hindi_srt = urdu_srt = None

    # ── 4. Build multi-track ASS ──────────────────────────────────────────
    progress.progress(65, text="Step 4/5 – Building styled subtitle file…")
    status.info("📝 Composing subtitle tracks…")

    styles_cfg   = {}
    track_events = {}

    if app_mode == "Auto-Transcribe & Translate":
        if ar_enabled and ar_cfg:
            styles_cfg["ArOrigStyle"]   = ar_cfg
            track_events["ArOrigStyle"] = srt_to_events(original_srt)

        if en_enabled and en_cfg and english_srt:
            styles_cfg["EnStyle"]   = en_cfg
            track_events["EnStyle"] = srt_to_events(english_srt)

        if hi_enabled and hi_cfg and hindi_srt:
            styles_cfg["HiStyle"]   = hi_cfg
            track_events["HiStyle"] = srt_to_events(hindi_srt)

        if ur_enabled and ur_cfg and urdu_srt:
            styles_cfg["UrStyle"]   = ur_cfg
            track_events["UrStyle"] = srt_to_events(urdu_srt)
    else:
        # Burn mode — Use ArOrigStyle for the uploaded SRT
        styles_cfg["ArOrigStyle"]   = ar_cfg
        track_events["ArOrigStyle"] = srt_to_events(original_srt)

    if not track_events:
        st.error("❌ No subtitle tracks could be generated."); st.stop()

    ass_path.write_text(build_ass(styles_cfg, track_events), encoding="utf-8")

    # Save individual SRTs
    ar_srt_path = results_dir / "arabic_orig.srt"
    ar_srt_path.write_text(original_srt, encoding="utf-8")
    
    en_srt_path = None
    if english_srt:
        en_srt_path = results_dir / "english.srt"
        en_srt_path.write_text(english_srt, encoding="utf-8")
    
    hi_srt_path = None
    if hindi_srt:
        hi_srt_path = results_dir / "hindi.srt"
        hi_srt_path.write_text(hindi_srt, encoding="utf-8")
        
    ur_srt_path = None
    if urdu_srt:
        ur_srt_path = results_dir / "urdu.srt"
        ur_srt_path.write_text(urdu_srt, encoding="utf-8")

    # ── 5. FFmpeg burn ────────────────────────────────────────────────────
    progress.progress(78, text="Step 5/5 – Burning subtitles into video…")
    status.info("🔥 FFmpeg is baking all subtitle tracks into the video…")

    ass_esc = str(ass_path).replace("\\", "/").replace(":", "\\:")
    r = subprocess.run(
        ["ffmpeg", "-y", "-i", str(input_path),
         "-vf", f"ass={ass_esc}",
         "-c:a", "copy", "-preset", "fast", str(output_path)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        st.error(f"❌ FFmpeg failed:\n```\n{r.stderr[-3000:]}\n```"); st.stop()

    progress.progress(100, text="✅ Done!")
    status.empty()
    
    # Store results in session state
    st.session_state.results = {
        "output_video_path": str(output_path),
        "ass_path": str(ass_path),
        "ar_srt_path": str(ar_srt_path),
        "en_srt_path": str(en_srt_path) if en_srt_path else None,
        "hi_srt_path": str(hi_srt_path) if hi_srt_path else None,
        "ur_srt_path": str(ur_srt_path) if ur_srt_path else None,
        "tracks_done": list(track_events.keys())
    }
    st.session_state.processing_done = True
    st.rerun()

# ── Results Display ──────────────────────────────────────────────────────────
if st.session_state.processing_done and st.session_state.results:
    res = st.session_state.results
    
    st.markdown("---")
    st.success(f"🎉 Done! Burned {len(res['tracks_done'])} subtitle track(s): {', '.join(res['tracks_done'])}")

    dl_col, prev_col = st.columns([1, 1])

    with dl_col:
        st.markdown("### 📥 Downloads")
        
        # We need to check if the files still exist (though they should in /tmp)
        if os.path.exists(res['output_video_path']):
            with open(res['output_video_path'], "rb") as f:
                st.download_button(
                    "⬇️  Video with All Subtitles (.mp4)",
                    data=f, file_name="translated_video.mp4",
                    mime="video/mp4", use_container_width=True,
                )
        
        if os.path.exists(res['ass_path']):
            with open(res['ass_path'], "rb") as f:
                st.download_button(
                    "📄 All Tracks — subtitle file (.ass)",
                    data=f, file_name="all_subtitles.ass",
                    mime="text/plain", use_container_width=True,
                )
        
        if os.path.exists(res['ar_srt_path']):
            with open(res['ar_srt_path'], "rb") as f:
                st.download_button(
                    "📄 Original Arabic/Persian subtitles (.srt)",
                    data=f, file_name="original.srt",
                    mime="text/plain", use_container_width=True,
                )

        if res['en_srt_path'] and os.path.exists(res['en_srt_path']):
            with open(res['en_srt_path'], "rb") as f:
                st.download_button(
                    "📄 English subtitles (.srt)",
                    data=f, file_name="english.srt",
                    mime="text/plain", use_container_width=True,
                )
        
        if res['hi_srt_path'] and os.path.exists(res['hi_srt_path']):
            with open(res['hi_srt_path'], "rb") as f:
                st.download_button(
                    "📄 Hindi subtitles (.srt)",
                    data=f, file_name="hindi.srt",
                    mime="text/plain", use_container_width=True,
                )
                
        if res['ur_srt_path'] and os.path.exists(res['ur_srt_path']):
            with open(res['ur_srt_path'], "rb") as f:
                st.download_button(
                    "📄 Urdu subtitles (.srt)",
                    data=f, file_name="urdu.srt",
                    mime="text/plain", use_container_width=True,
                )
        
        if st.button("🗑️ Clear Results & Start New", use_container_width=True):
            st.session_state.processing_done = False
            st.session_state.results = None
            st.rerun()

    with prev_col:
        st.markdown("### 🎬 Preview")
        if os.path.exists(res['output_video_path']):
            st.video(res['output_video_path'])

# ── Footer ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    '<div style="text-align:center;color:#555;font-size:0.8rem;">'
    'Powered by OpenAI Whisper · Google Gemini · FFmpeg · Streamlit'
    '</div>',
    unsafe_allow_html=True,
)
