import os
import logging
from faster_whisper import WhisperModel
import pysubs2

class Transcriber:
    """A wrapper for faster-whisper to transcribe and translate videos."""
    
    def __init__(self, model_size="large-v3", device="auto", compute_type="float16"):
        """
        Initialize the Whisper model.
        
        Args:
            model_size: The Whisper model size (tiny, base, small, medium, large-v2, large-v3).
            device: Device to use for computation (cuda, cpu, auto).
            compute_type: Computation type (float16, int8, float32, etc.).
        """
        self.logger = logging.getLogger(__name__)
        # device="auto" handles both GPU and CPU
        # compute_type="float16" is usually best on GPU
        # If float16 is not supported (e.g. on older CPUs), you might need "int8" or "float32"
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.model = None

    def _load_model(self):
        if self.model is None:
            self.logger.info(f"Loading Whisper model: {self.model_size} on {self.device}...")
            # Use a writable directory for models (HF Spaces specific)
            model_dir = os.environ.get("WHISPER_MODEL_DIR", os.path.join("/tmp", "whisper_models"))
            os.makedirs(model_dir, exist_ok=True)
            
            try:
                self.model = WhisperModel(
                    self.model_size, 
                    device=self.device, 
                    compute_type=self.compute_type,
                    download_root=model_dir
                )
            except Exception as e:
                self.logger.warning(f"Initial load failed: {e}. Retrying with CPU and float32...")
                self.model = WhisperModel(
                    self.model_size, 
                    device="cpu", 
                    compute_type="float32",
                    download_root=model_dir
                )

    def transcribe(self, video_path: str, task="translate", beam_size=5, language=None) -> str:
        """
        Transcribes/Translates the video and returns SRT content as a string.
        
        Args:
            video_path: Path to the video/audio file.
            task: "transcribe" (same language) or "translate" (to English).
            beam_size: Beam size for decoding.
            language: Source language code (e.g. "ar", "fa"). If None, auto-detects.
            
        Returns:
            SRT content as a string.
        """
        self._load_model()
        
        self.logger.info(f"Starting {task} for: {video_path}")
        segments, info = self.model.transcribe(
            video_path, 
            task=task, 
            beam_size=beam_size, 
            language=language
        )

        # Convert to pysubs2 format for easy SRT generation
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