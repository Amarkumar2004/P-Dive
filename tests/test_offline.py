"""Local synthetic checks. No real screen data, desktop actions or network."""
from google.genai import types
from rapidocr_onnxruntime import RapidOCR
import numpy as np
import cv2

def test_mock_screen():
    img = np.full((240,640,3),255,np.uint8)
    cv2.rectangle(img,(120,50),(520,190),(0,0,0),3)
    cv2.putText(img,"TEST 42",(170,140),cv2.FONT_HERSHEY_SIMPLEX,2,(0,0,0),4)
    results, _ = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)(img)
    assert any(text.replace(" ","") == "TEST42" and score > .8 for box,text,score in results)

def test_gemini_desktop_request():
    tool = types.Tool(computer_use=types.ComputerUse(
        environment="ENVIRONMENT_DESKTOP",enable_prompt_injection_detection=True))
    assert tool.computer_use.environment.value == "ENVIRONMENT_DESKTOP"

def test_voice_request():
    cfg = types.LiveConnectConfig(response_modalities=["AUDIO"])
    assert cfg.response_modalities[0].value == "AUDIO"

def test_synthetic_button_only():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from tools import gemini_media
    call = SimpleNamespace(name="click_at", args={"x":500,"y":500})
    model = AsyncMock(return_value=SimpleNamespace(function_calls=[call]))
    fake = SimpleNamespace(models=SimpleNamespace(generate_content=model))
    assert asyncio.run(gemini_media.desktop(fake))
    call.args["x"] = 5
    assert not asyncio.run(gemini_media.desktop(fake))

def test_no_media_sent_by_default(monkeypatch):
    from tools import gemini_media
    import asyncio
    monkeypatch.setattr("sys.argv",["gemini_media.py"])
    monkeypatch.setenv("GEMINI_API_KEY","not-real")
    monkeypatch.setattr(gemini_media.genai, "Client", None)
    assert asyncio.run(gemini_media.main()) == 2
