import google.generativeai as genai
import os
import re

class GeminiTranslator:
    def __init__(self, api_key: str, model_name: str = "gemini-2.5-flash"):
        self.api_key = api_key
        self.model_name = model_name
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(model_name)

    def translate_srt(self, srt_content: str, source_lang: str, target_lang: str) -> str:
        """
        Translates SRT content using Gemini while preserving structure and adjusting for quality.
        """
        if not srt_content.strip():
            return ""

        prompt = f"""
You are an expert professional translator specializing in academic and religious lectures.
Your task is to translate the following SRT subtitles from {source_lang} to {target_lang}.

### Instructions:
1. **Preserve Structure**: Do NOT change any SRT indices (numbers) or timestamps (00:00:00,000 --> 00:00:00,000).
2. **Quality Adjustments**: 
   - Make the translation sound natural, formal, and authoritative, as it is a lecture.
   - Fix any obvious transcription errors in the source that might have been caused by similar-sounding words.
   - Ensure the tone is respectful and appropriate for the context.
   - The text may have name of some book and its author dont translate them into their litreal meaning instead just transliterate it, same goes for the names of books.
   - You may encounter Quranic verses please enclose the verse in double inverted commas and write the refrence for the verse in brackets.
   - Except Quranic verses when the words or sentence are qouted from a book put them in single inverted commas.
   - DO NOT CHANGE THE ORDER, THE TEXT MUST STAY IN ORDER WITH RESTPECT TO THE INPUT FILE !!!.
3. **Format**: Return ONLY the translated SRT content. Do not include any explanations, markdown markers like ```srt, or introductory text.

### SRT Content to Translate:
{srt_content}
        """.strip()

        try:
            response = self.model.generate_content(prompt)
            translated_text = response.text.strip()
            
            # Clean up potential markdown formatting if Gemini included it despite instructions
            translated_text = re.sub(r'^```[a-zA-Z]*\n', '', translated_text)
            translated_text = re.sub(r'\n```$', '', translated_text)
            
            return translated_text
        except Exception as e:
            print(f"Gemini Translation Error: {e}")
            return srt_content  # Fallback to original if Gemini fails
