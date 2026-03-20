import os
import logging
import whisper
import pysubs2
import torch

# Hugging Face ZeroGPU support
try:
    import spaces
except ImportError:
    # Fallback for local development
    class spaces:
        @staticmethod
        def GPU(func):
            return func

class Transcriber:
    """A wrapper for openai-whisper to transcribe and translate videos using ZeroGPU."""
    
    def __init__(self, model_size="large-v3", device="cuda", compute_type="float16"):
        """
        Initialize the Whisper model.
        """
        self.logger = logging.getLogger(__name__)
        self.model_size = model_size
        # Map turbo to large-v3 for standard whisper
        if self.model_size == "large-v3-turbo":
            self.model_size = "large-v3"
            
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = None

    def _load_model(self):
        if self.model is None:
            self.logger.info(f"Loading Whisper model: {self.model_size} on {self.device}...")
            # Use standard HF Hub cache directory if possible
            model_dir = os.environ.get("WHISPER_MODEL_DIR", os.path.expanduser("~/.cache/huggingface/hub"))
            os.makedirs(model_dir, exist_ok=True)
            
            try:
                self.model = whisper.load_model(self.model_size, device=self.device, download_root=model_dir)
                self.logger.info("✅ Whisper model loaded successfully.")
            except Exception as e:
                self.logger.warning(f"⚠️ GPU load failed: {e}. Falling back to CPU.")
                self.model = whisper.load_model(self.model_size, device="cpu", download_root=model_dir)
                self.logger.info("ℹ️ CPU fallback initialized.")

    @spaces.GPU
    def transcribe(self, video_path: str, task="transcribe", beam_size=5, language=None) -> str:
        """
        Transcribes/Translates the video using ZeroGPU.
        """
        self._load_model()
        
        self.logger.info(f"Starting {task} (GPU) for: {video_path}")
        
        options = {
            "task": task,
            "beam_size": beam_size,
            "language": language,
            "fp16": self.device == "cuda"
        }
        
        try:
            result = self.model.transcribe(video_path, **options)
        except Exception as e:
            if "reshape" in str(e) and beam_size > 1:
                self.logger.warning("⚠️ Reshape error during beam search. Retrying with greedy decoding (beam_size=1)...")
                options["beam_size"] = 1
                result = self.model.transcribe(video_path, **options)
            else:
                raise e
        
        # openai-whisper returns a dict with 'segments' as a list of dicts
        # pysubs2 expects a list of objects or dicts with start, end, text
        # But openai-whisper's start/end are in seconds, pysubs2 expects float seconds or ms depending on the method.
        # pysubs2.load_from_whisper expects seconds.
        
        if not result['segments']:
            return ""

        subs = pysubs2.load_from_whisper(result['segments'])
        return subs.to_string("srt")