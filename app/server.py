import asyncio
import io
import logging
import os
import wave
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Literal

import numpy as np
import uvicorn
import wilga
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.event import Event
from wyoming.info import Attribution, Describe, Info, TtsProgram, TtsVoice
from wyoming.server import AsyncEventHandler, AsyncServer
from wyoming.tts import Synthesize

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("wilga-umbrel")

SAMPLE_RATE = 24000
STATIC_DIR = Path(__file__).parent / "static"
WYOMING_URI = os.environ.get("WYOMING_URI", "tcp://0.0.0.0:10200")
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8000"))

MODELS: dict[str, object] = {}


def get_model(language: str):
    if language not in ("pl", "en"):
        raise ValueError(f"Unsupported language: {language}")
    if language not in MODELS:
        logger.info("Loading Wilga model for language=%s", language)
        MODELS[language] = wilga.load(language)
    return MODELS[language]


def synthesize_pcm16(
    text: str,
    language: str = "pl",
    voice: str | None = None,
    speed: float = 1.0,
    pitch_shift: float = 0.0,
) -> bytes:
    model = get_model(language)
    audio = model.speak(
        text,
        voice=voice,
        speed=speed,
        pitch_shift=pitch_shift,
    )
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    return pcm.tobytes()


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def build_wyoming_info() -> Info:
    voices_by_lang = wilga.voices()
    attribution = Attribution(
        name="lion-ai / Wilga",
        url="https://huggingface.co/lion-ai/wilga",
    )
    tts_voices: list[TtsVoice] = []
    for lang, names in voices_by_lang.items():
        lang_tag = "pl-PL" if lang == "pl" else "en-US"
        for name in names:
            tts_voices.append(
                TtsVoice(
                    name=f"{lang}-{name}",
                    description=f"Wilga ({lang}): {name}",
                    attribution=attribution,
                    installed=True,
                    version="0.3.0",
                    languages=[lang_tag, lang],
                )
            )

    return Info(
        tts=[
            TtsProgram(
                name="wilga",
                description="Wilga Polish & English CPU Text-to-Speech",
                attribution=attribution,
                installed=True,
                version="0.3.0",
                voices=tts_voices,
            )
        ]
    )


def resolve_voice(voice_name: str | None) -> tuple[str, str | None]:
    voices_by_lang = wilga.voices()
    if not voice_name:
        return "pl", None

    if "-" in voice_name:
        lang, short_name = voice_name.split("-", 1)
        if lang in voices_by_lang and short_name in voices_by_lang[lang]:
            return lang, short_name

    for lang, names in voices_by_lang.items():
        if voice_name in names:
            return lang, voice_name

    return "pl", None


class WilgaWyomingHandler(AsyncEventHandler):
    def __init__(self, wyoming_info: Info, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.wyoming_info = wyoming_info

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(self.wyoming_info.event())
            return True

        if not Synthesize.is_type(event.type):
            return True

        synthesize = Synthesize.from_event(event)
        text = (synthesize.text or "").strip()
        if not text:
            return True

        requested_voice = synthesize.voice.name if synthesize.voice else None
        lang, voice = resolve_voice(requested_voice)
        logger.info("Wyoming TTS request: lang=%s voice=%s chars=%d", lang, voice, len(text))

        pcm_bytes = await asyncio.to_thread(synthesize_pcm16, text, lang, voice)

        await self.write_event(
            AudioStart(rate=SAMPLE_RATE, width=2, channels=1).event()
        )
        chunk_bytes = 4096
        for offset in range(0, len(pcm_bytes), chunk_bytes):
            await self.write_event(
                AudioChunk(
                    audio=pcm_bytes[offset : offset + chunk_bytes],
                    rate=SAMPLE_RATE,
                    width=2,
                    channels=1,
                ).event()
            )
        await self.write_event(AudioStop().event())
        return True


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(get_model, "pl")
    await asyncio.to_thread(get_model, "en")

    wyoming_info = build_wyoming_info()
    wyoming_server = AsyncServer.from_uri(WYOMING_URI)
    wyoming_task = asyncio.create_task(
        wyoming_server.run(partial(WilgaWyomingHandler, wyoming_info))
    )
    logger.info("Wyoming TTS server listening on %s", WYOMING_URI)
    try:
        yield
    finally:
        await wyoming_server.stop()
        wyoming_task.cancel()
        try:
            await wyoming_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Wilga TTS", version="1.0.0", lifespan=lifespan)


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    language: Literal["pl", "en"] = "pl"
    voice: str | None = None
    speed: float = Field(1.0, ge=0.5, le=2.0)
    pitch_shift: float = Field(0.0, ge=-0.6, le=0.6)


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok", "models": list(MODELS.keys())}


@app.get("/api/voices")
async def list_voices():
    return {"voices": wilga.voices(), "sample_rate": SAMPLE_RATE}


@app.post("/api/tts")
async def tts_post(req: TtsRequest):
    return await _render_wav_response(
        req.text, req.language, req.voice, req.speed, req.pitch_shift
    )


@app.get("/api/tts")
async def tts_get(
    text: str = Query(..., min_length=1, max_length=5000),
    language: Literal["pl", "en"] = "pl",
    voice: str | None = None,
    speed: float = Query(1.0, ge=0.5, le=2.0),
    pitch_shift: float = Query(0.0, ge=-0.6, le=0.6),
):
    return await _render_wav_response(text, language, voice, speed, pitch_shift)


async def _render_wav_response(
    text: str,
    language: str,
    voice: str | None,
    speed: float,
    pitch_shift: float,
) -> Response:
    available = wilga.voices().get(language, ())
    if voice and voice not in available:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown voice '{voice}' for '{language}'. Available: {available}",
        )
    pcm = await asyncio.to_thread(
        synthesize_pcm16, text, language, voice, speed, pitch_shift
    )
    wav_bytes = pcm16_to_wav(pcm)
    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={"Content-Disposition": 'inline; filename="wilga.wav"'},
    )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=HTTP_PORT)
