import socket
import requests
import yt_dlp
import os
import logging
from video_downloader import VideoDownloader

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def diagnose_network():
    target = "www.youtube.com"
    print(f"--- 🛠️ Diagnostic: Testing {target} ---")
    
    # 1. DNS Resolution
    print("\n1. DNS Resolution Check:")
    try:
        ip = socket.gethostbyname(target)
        print(f"✅ Success: {target} resolved to {ip}")
    except socket.gaierror as e:
        print(f"❌ Failed: DNS resolution error: {e}")
        print("💡 This means your environment cannot even find the IP address for YouTube.")
        return

    # 2. Basic Socket Connection
    print("\n2. Port 443 Connectivity Check:")
    try:
        s = socket.create_connection((target, 443), timeout=10)
        s.close()
        print(f"✅ Success: Successfully opened a connection to {target}:443")
    except Exception as e:
        print(f"❌ Failed: Could not connect to {target}:443 - {e}")
        return

    # 3. Simple Requests Test
    print("\n3. HTTP GET Check (requests):")
    try:
        r = requests.get(f"https://{target}", timeout=10)
        print(f"✅ Success: HTTP {r.status_code}")
    except Exception as e:
        print(f"❌ Failed: HTTP request failed - {e}")

    # 4. yt-dlp Test
    print("\n4. yt-dlp Test:")
    test_url = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
    output_file = "diag_test.mp4"
    if os.path.exists(output_file):
        os.remove(output_file)
        
    downloader = VideoDownloader()
    try:
        success = downloader.download(test_url, output_file)
        if success:
            print(f"✅ Success: Video downloaded to {output_file}")
            os.remove(output_file)
        else:
            print("❌ Failed: VideoDownloader failed.")
    except Exception as e:
        print(f"❌ Failed: yt-dlp threw an exception: {e}")

if __name__ == "__main__":
    diagnose_network()