import yt_dlp
import os
import logging

class VideoDownloader:
    """A wrapper for yt-dlp to download videos from YouTube and other platforms."""
    
    def __init__(self, logger=None):
        self.logger = logger or logging.getLogger(__name__)

    def download(self, url: str, output_path: str) -> bool:
        """
        Downloads a video from the given URL to the specified output path.
        
        Args:
            url: The URL of the video to download.
            output_path: The full path (including filename) where the video should be saved.
            
        Returns:
            True if download was successful, False otherwise.
        """
        ydl_opts = {
            'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
            'outtmpl': output_path,
            'quiet': True,
            'no_warnings': True,
            'nocheckcertificate': True,
            'source_address': '0.0.0.0', 
            'socket_timeout': 30,
            'retries': 3,
            # Spoofing headers
            'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
            'referer': 'https://www.youtube.com/',
            'extractor_args': {
                'youtube': {
                    'player_client': ['android', 'web'],
                    'player_skip': ['webpage', 'configs'],
                }
            },
        }

        # Check if cookies file exists (user can upload a cookies.txt to the root)
        if os.path.exists("cookies.txt"):
            ydl_opts['cookiefile'] = "cookies.txt"
            self.logger.info("Using cookies.txt for authentication")

        try:
            self.logger.info(f"Starting download with advanced spoofing: {url}")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            
            if os.path.exists(output_path):
                self.logger.info(f"Download completed successfully: {output_path}")
                return True
            else:
                self.logger.error(f"Download finished but output file not found: {output_path}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error downloading video: {str(e)}")
            return False

