import streamlit as st
import subprocess
import tempfile
import re
import shutil
import os
from pathlib import Path

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Lecture Subtitle Translator",
    page_icon="🎬",
    layout="wide",
)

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


def install_argos_pkg(from_code: str, to_code: str, status_ph) -> bool:
    try:
        import argostranslate.package
        import argostranslate.translate
        
        # Ensure a writable directory for Argos models on HF Spaces
        argos_dir = os.path.join("/tmp", "argos_models")
        os.makedirs(argos_dir, exist_ok=True)
        os.environ["ARGOS_PACKAGES_DIR"] = argos_dir
        os.environ["ARGOS_DEVICE_TYPE"] = "cpu" # HF Free tier is CPU only
        
        installed_codes = {l.code for l in argostranslate.translate.get_installed_languages()}
        if from_code in installed_codes and to_code in installed_codes:
            return True
        status_ph.info(f"📦 Downloading translation package en→{to_code} (one-time, ~100 MB)…")
        argostranslate.package.update_package_index()
        available = argostranslate.package.get_available_packages()
        pkg = next((p for p in available if p.from_code == from_code and p.to_code == to_code), None)
        if not pkg:
            status_ph.warning(f"⚠️  en→{to_code} package not available.")
            return False
        argostranslate.package.install_from_path(pkg.download())
        return True
    except Exception as e:
        status_ph.warning(f"⚠️  Argos error: {e}")
        return False


def argos_translate_srt(srt_text: str, from_code: str, to_code: str) -> str:
    import argostranslate.translate
    langs     = argostranslate.translate.get_installed_languages()
    from_lang = next((l for l in langs if l.code == from_code), None)
    to_lang   = next((l for l in langs if l.code == to_code),   None)
    if not from_lang or not to_lang:
        return srt_text
    tr = from_lang.get_translation(to_lang)
    blocks = re.split(r"\n\n+", srt_text.strip())
    new_blocks = []
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue
        text = " ".join(lines[2:])
        new_blocks.append(f"{lines[0]}\n{lines[1]}\n{tr.translate(text)}")
    return "\n\n".join(new_blocks)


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
    st.markdown("## ⚙️ Whisper Settings")
    with st.expander("Model & Speed", expanded=False):
        model_size = st.selectbox(
            "Whisper Model",
            ["tiny", "base", "small", "medium", "large-v2", "large-v3"],
            index=2,
            help="'small' = best balance for free CPU. 'large-v3' = most accurate.",
        )
        beam_size = st.slider("Beam Size", 1, 10, 5)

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
    with st.expander("🛠️ Debug & Diagnostics", expanded=False):
        st.info("If YouTube downloads fail, it is likely due to platform restrictions. Please use the **Upload file** option.")
        if st.button("🔍 Run Network Check"):
            import socket
            import requests
            st.write("**Testing YouTube Connectivity...**")
            target = "www.youtube.com"
            try:
                ip = socket.gethostbyname(target)
                st.success(f"✅ DNS: Resolved {target}")
            except Exception:
                st.error(f"❌ DNS Blocked: Hugging Face is preventing access to YouTube.")
            
            try:
                r = requests.get(f"https://{target}", timeout=5)
                st.success(f"✅ HTTP: Success")
            except Exception:
                st.error(f"❌ Network Restricted: External connections are limited.")


# ═════════════════════════════════════════════════════════════════════════════
# MAIN CONTENT
# ═════════════════════════════════════════════════════════════════════════════

left_col, right_col = st.columns([1, 1], gap="large")

with left_col:
    st.markdown('<div class="section-title">📂 Input Video</div>', unsafe_allow_html=True)
    input_source = st.radio("Source", ["Upload file", "YouTube / URL"], horizontal=True)
    video_file = None
    yt_url = ""

    if input_source == "Upload file":
        video_file = st.file_uploader(
            "Drag & drop or browse",
            type=["mp4", "mkv", "avi", "mov", "webm"],
            label_visibility="collapsed",
        )
        st.markdown('<div class="tip-box">💡 <b>Recommended Source:</b> MP4, MKV, AVI, MOV, WebM · max ~1 GB recommended</div>', unsafe_allow_html=True)
    else:
        st.warning("⚠️ **Note:** Direct YouTube links may fail on Hugging Face Spaces due to network restrictions. **Uploading a file is the most reliable method.**")
        yt_url = st.text_input("Paste URL", placeholder="https://youtu.be/...")
        st.markdown('<div class="tip-box">💡 Works best in local development environments.</div>', unsafe_allow_html=True)

    st.markdown("---")
    st.markdown('<div class="section-title">🌍 Source Language</div>', unsafe_allow_html=True)
    source_lang = st.selectbox(
        "Language spoken in the video",
        ["Arabic", "Persian (Farsi)", "Auto-detect"],
        label_visibility="collapsed",
    )

    st.markdown("---")
    st.markdown('<div class="section-title">🗂️ Active Tracks</div>', unsafe_allow_html=True)

    active_tracks = []
    if en_enabled and en_cfg: active_tracks.append(("🇬🇧 English", en_cfg))
    if hi_enabled and hi_cfg: active_tracks.append(("🇮🇳 Hindi",   hi_cfg))
    if ur_enabled and ur_cfg: active_tracks.append(("🇵🇰 Urdu",    ur_cfg))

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
    1. **Upload** your Arabic / Persian video (or paste a YouTube URL)  
    2. **Whisper AI** transcribes the speech → English SRT  
    3. **Argos Translate** converts to Hindi and/or Urdu (fully offline)  
    4. Each enabled track gets its **own colour, font, position & size**  
    5. All tracks are **burned into** the video simultaneously via FFmpeg  
    6. **Download** the finished video plus individual `.srt` files  
    """)

# ── Big translate button ──────────────────────────────────────────────────────
st.markdown("---")
_, btn_col, _ = st.columns([1, 2, 1])
with btn_col:
    run = st.button("🚀 Translate & Burn Subtitles", disabled=not active_tracks)

if not active_tracks and run:
    st.error("Enable at least one subtitle language in the sidebar.")
    st.stop()

# ═════════════════════════════════════════════════════════════════════════════
# PROCESSING
# ═════════════════════════════════════════════════════════════════════════════
if run and active_tracks:
    if input_source == "Upload file" and video_file is None:
        st.error("⚠️  Please upload a video file first."); st.stop()
    if input_source == "YouTube / URL" and not yt_url.strip():
        st.error("⚠️  Please enter a URL."); st.stop()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir      = Path(tmpdir)
        input_path  = tmpdir / "input_video.mp4"
        ass_path    = tmpdir / "subtitles.ass"
        output_path = tmpdir / "output_with_subs.mp4"

        progress = st.progress(0, text="Step 1/5 – Preparing video…")
        status   = st.empty()

        # ── 1. Get video ──────────────────────────────────────────────────────
        if input_source == "Upload file":
            with open(input_path, "wb") as f:
                f.write(video_file.read())
        else:
            status.info("⬇️  Downloading video with yt-dlp…")
            from video_downloader import VideoDownloader
            downloader = VideoDownloader()
            try:
                success = downloader.download(yt_url.strip(), str(input_path))
                if not success:
                    st.error("❌ Download failed. YouTube might be blocking the connection or the URL is invalid.")
                    st.stop()
            except Exception as e:
                st.error(f"❌ Download Error: {e}")
                st.stop()

        # ── 2. Whisper → English SRT ──────────────────────────────────────────
        progress.progress(15, text="Step 2/5 – Whisper transcription & translation…")
        status.info("🧠 Whisper is listening… (may take several minutes for long videos)")

        lang_map  = {"Arabic": "ar", "Persian (Farsi)": "fa", "Auto-detect": None}
        lang_flag = lang_map[source_lang]

        # Use cached transcriber for HF performance
        transcriber = get_transcriber(model_size)
        
        try:
            english_srt = transcriber.transcribe(
                str(input_path),
                task="translate",
                beam_size=beam_size,
                language=lang_flag
            )
            
            if not english_srt:
                st.error("❌ Whisper produced no output. Make sure the video has audible speech."); st.stop()
        except Exception as e:
            st.error(f"❌ Whisper failed: {e}"); st.stop()

        # ── 3. Translate to selected languages ────────────────────────────────
        progress.progress(40, text="Step 3/5 – Translating languages…")
        hindi_srt = urdu_srt = None

        if hi_enabled and hi_cfg:
            status.info("🔄 Translating English → Hindi…")
            if install_argos_pkg("en", "hi", status):
                hindi_srt = argos_translate_srt(english_srt, "en", "hi")
            else:
                st.warning("⚠️  Hindi translation failed — Hindi track skipped.")

        if ur_enabled and ur_cfg:
            status.info("🔄 Translating English → Urdu…")
            if install_argos_pkg("en", "ur", status):
                urdu_srt = argos_translate_srt(english_srt, "en", "ur")
            else:
                st.warning("⚠️  Urdu translation failed — Urdu track skipped.")

        # ── 4. Build multi-track ASS ──────────────────────────────────────────
        progress.progress(65, text="Step 4/5 – Building styled subtitle file…")
        status.info("📝 Composing subtitle tracks…")

        styles_cfg   = {}
        track_events = {}

        if en_enabled and en_cfg:
            styles_cfg["EnStyle"]   = en_cfg
            track_events["EnStyle"] = srt_to_events(english_srt)

        if hi_enabled and hi_cfg and hindi_srt:
            styles_cfg["HiStyle"]   = hi_cfg
            track_events["HiStyle"] = srt_to_events(hindi_srt)

        if ur_enabled and ur_cfg and urdu_srt:
            styles_cfg["UrStyle"]   = ur_cfg
            track_events["UrStyle"] = srt_to_events(urdu_srt)

        if not track_events:
            st.error("❌ No subtitle tracks could be generated."); st.stop()

        ass_path.write_text(build_ass(styles_cfg, track_events), encoding="utf-8")

        # Save individual SRTs
        en_srt_path = tmpdir / "english.srt"
        en_srt_path.write_text(english_srt, encoding="utf-8")
        if hindi_srt:
            (tmpdir / "hindi.srt").write_text(hindi_srt, encoding="utf-8")
        if urdu_srt:
            (tmpdir / "urdu.srt").write_text(urdu_srt, encoding="utf-8")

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

        # ── Results ───────────────────────────────────────────────────────────
        tracks_done = list(track_events.keys())
        st.success(f"🎉 Done! Burned {len(tracks_done)} subtitle track(s): {', '.join(tracks_done)}")

        dl_col, prev_col = st.columns([1, 1])

        with dl_col:
            st.markdown("### 📥 Downloads")
            with open(output_path, "rb") as f:
                st.download_button(
                    "⬇️  Video with All Subtitles (.mp4)",
                    data=f, file_name="translated_video.mp4",
                    mime="video/mp4", use_container_width=True,
                )
            st.download_button(
                "📄 All Tracks — subtitle file (.ass)",
                data=ass_path.read_bytes(), file_name="all_subtitles.ass",
                mime="text/plain", use_container_width=True,
            )
            st.download_button(
                "📄 English subtitles (.srt)",
                data=en_srt_path.read_bytes(), file_name="english.srt",
                mime="text/plain", use_container_width=True,
            )
            if hindi_srt:
                st.download_button(
                    "📄 Hindi subtitles (.srt)",
                    data=(tmpdir / "hindi.srt").read_bytes(), file_name="hindi.srt",
                    mime="text/plain", use_container_width=True,
                )
            if urdu_srt:
                st.download_button(
                    "📄 Urdu subtitles (.srt)",
                    data=(tmpdir / "urdu.srt").read_bytes(), file_name="urdu.srt",
                    mime="text/plain", use_container_width=True,
                )

        with prev_col:
            st.markdown("### 🎬 Preview")
            st.video(str(output_path))

# ── Footer ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    '<div style="text-align:center;color:#555;font-size:0.8rem;">'
    'Powered by OpenAI Whisper · Argos Translate · FFmpeg · Streamlit'
    '</div>',
    unsafe_allow_html=True,
)
