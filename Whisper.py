import os
import logging
from faster_whisper import WhisperModel
import pysubs2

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
    """A wrapper for faster-whisper to transcribe and translate videos using ZeroGPU."""
    
    def __init__(self, model_size="large-v3", device="cuda", compute_type="float16"):
        """
        Initialize the Whisper model. Default to CUDA/float16 for ZeroGPU.
        """
        self.logger = logging.getLogger(__name__)
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.model = None

    def _load_model(self):
        if self.model is None:
            self.logger.info(f"Loading Whisper model: {self.model_size} on {self.device}...")
            # Use standard HF Hub cache directory if possible
            model_dir = os.environ.get("WHISPER_MODEL_DIR", os.path.expanduser("~/.cache/huggingface/hub"))
            os.makedirs(model_dir, exist_ok=True)
            
            try:
                # In ZeroGPU, we want to initialize on CUDA
                self.logger.info(f"Attempting CUDA load for {self.model_size} (float16)...")
                self.model = WhisperModel(
                    self.model_size, 
                    device=self.device, 
                    compute_type=self.compute_type,
                    download_root=model_dir
                )
                self.logger.info("✅ CUDA (float16) load successful.")
            except Exception as e:
                self.logger.warning(f"⚠️ CUDA (float16) load failed: {e}. Trying int8_float16...")
                try:
                    self.model = WhisperModel(
                        self.model_size, 
                        device=self.device, 
                        compute_type="int8_float16",
                        download_root=model_dir
                    )
                    self.logger.info("✅ CUDA (int8_float16) load successful.")
                except Exception as e2:
                    error_msg = str(e2)
                    if "driver version is insufficient" in error_msg:
                        self.logger.warning(f"⚠️ CUDA driver version mismatch: {error_msg}. Falling back to CPU. (Hint: Try a different ctranslate2 version or check ZeroGPU drivers)")
                    elif "executable stack" in error_msg:
                        self.logger.warning(f"⚠️ CUDA load failed (execstack): {error_msg}. Falling back to CPU. (Hint: Try a different ctranslate2 version like 4.6.3 or 3.24.0)")
                    else:
                        self.logger.warning(f"⚠️ CUDA load failed: {e2}. Falling back to CPU.")
                    
                    self.model = WhisperModel(
                        self.model_size, 
                        device="cpu", 
                        compute_type="float32",
                        download_root=model_dir
                    )
                    self.logger.info("ℹ️ CPU fallback initialized.")

    @spaces.GPU
    def transcribe(self, video_path: str, task="translate", beam_size=5, language=None) -> str:
        """
        Transcribes/Translates the video using ZeroGPU.
        """
        self._load_model()
        
        self.logger.info(f"Starting {task} (GPU) for: {video_path}")
        segments, info = self.model.transcribe(
            video_path, 
            task=task, 
            beam_size=beam_size, 
            language=language
        )

        segment_dicts = []
        for s in segments:
            segment_dicts.append({
                "start": s.start,
                "end": s.end,
                "text": s.text
            })
            
        if not segment_dicts:
            return ""

        subs = pysubs2.load_from_whisper(segment_dicts)
        return subs.to_string("srt")