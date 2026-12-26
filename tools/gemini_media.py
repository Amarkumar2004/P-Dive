"""Opt-in Gemini integration checks with generated media only, never execute model actions."""
import argparse
import asyncio
import io
import os
import time
import wave
from pathlib import Path
from PIL import Image, ImageDraw
from google import genai
from google.genai import types

def demo():
    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((300, 250, 500, 350), fill="navy")
    draw.text((400, 300), "TEST", fill="white", anchor="mm", font_size=32)
    data = io.BytesIO()
    image.save(data, "PNG")
    return data.getvalue()

async def desktop(client):
    request = types.Content(role="user", parts=[
        types.Part.from_text(text="Click the TEST button in this mock desktop."),
        types.Part.from_bytes(data=demo(), mime_type="image/png")])
    computer = types.ComputerUse(environment="ENVIRONMENT_DESKTOP", enable_prompt_injection_detection=True)
    result = await client.models.generate_content(
        model=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite"), contents=request,
        config=types.GenerateContentConfig(tools=[types.Tool(computer_use=computer)]))
    for call in result.function_calls or []:
        xy = call.args or {}
        if call.name in ("click_at", "click") and 375 <= xy.get("x",-1) <= 625 and 417 <= xy.get("y",-1) <= 583:
            return True
    return False

async def live(client):
    async with client.live.connect(model=os.getenv("OPENSKYDIVE_LIVE_MODEL","gemini-live-1"),
                                  config=types.LiveConnectConfig(response_modalities=["AUDIO"],output_audio_transcription=types.AudioTranscriptionConfig())) as session:
        await session.send_realtime_input(video=types.Blob(data=demo(), mime_type="image/png"))
        path = Path(__file__).resolve().parents[1] / "storage" / "mock-command.wav"
        if path.exists():
            with wave.open(str(path),"rb") as recording:
                assert (recording.getframerate(),recording.getnchannels(),recording.getsampwidth()) == (16000,1,2)
                pcm = recording.readframes(recording.getnframes()) + bytes(32000)
            for i in range(0,len(pcm),3200):
                await session.send_realtime_input(audio=types.Blob(data=pcm[i:i+3200],mime_type="audio/pcm;rate=16000"))
                await asyncio.sleep(0.1)
            await session.send_realtime_input(audio_stream_end=True)
        else:
            await session.send_realtime_input(text="Read the button label aloud.")
        transcript = ""
        size = 0
        async for event in session.receive():
            if event.data:
                size += len(event.data)
            if event.server_content and event.server_content.output_transcription:
                transcript += event.server_content.output_transcription.text or ""
        print("Audio bytes:",size,"label recognized:", "test" in transcript.lower())
        return size > 0 and "test" in transcript.lower()

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", choices=["desktop","live"], help="allow one potentially billable check")
    args = parser.parse_args()
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not args.send or not key:
        print("SKIP: both a key and explicit --send mode are required")
        return 2
    start = time.perf_counter()
    try:
        async with genai.Client(api_key=key,http_options=types.HttpOptions(api_version="v1beta" if args.send=="live" else "v1")).aio as client:
            ok = await asyncio.wait_for((live if args.send == "live" else desktop)(client), 40)
        print(args.send, "matched:", ok, "elapsed ms:", round((time.perf_counter()-start)*1000))
        return 0 if ok else 1
    except Exception as exc:
        print("Check failed:", type(exc).__name__, "status", getattr(exc, "code", None) or getattr(getattr(exc,"response",None),"status_code",None))
        return 1

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
