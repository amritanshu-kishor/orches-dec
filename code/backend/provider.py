"""Optional vision reviewer. It can emphasize a verified cue, never create one."""

import base64
import logging
import os
import time
from pathlib import Path
from typing import Literal, Protocol

import cv2
import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from .domain import Record
from .media import Inspection
from .security import (
    build_vision_messages,
    install_log_redaction,
    redact_secrets,
    validate_provider_url,
)
from .settings import get_settings

logger = logging.getLogger("campaign.provider")
install_log_redaction(logger)


class Config(Record):
    provider: Literal["local", "chat"] = "local"
    model: str = Field(default="", pattern=r"^[a-zA-Z0-9._/-]{0,100}$")
    key: SecretStr | None = None
    base_url: str | None = None
    allow_local: bool | None = None
    timeout_seconds: float | None = Field(default=None, ge=1.0, le=120.0)
    max_retries: int | None = Field(default=None, ge=1, le=6)
    retry_base_seconds: float | None = Field(default=None, ge=0.05, le=5.0)
    max_tokens: int | None = Field(default=None, ge=16, le=1024)
    input_price: float | None = Field(default=None, ge=0)
    output_price: float | None = Field(default=None, ge=0)

    @classmethod
    def load(cls) -> "Config":
        settings = get_settings()
        c = cls.model_validate(
            dict(
                provider=os.getenv("CDA_PROVIDER", "local"),
                model=os.getenv("CDA_MODEL", ""),
                key=os.getenv("CDA_API_KEY"),
                base_url=settings.api_base_url,
                allow_local=settings.allow_local_provider,
                timeout_seconds=settings.provider_timeout_seconds,
                max_retries=settings.provider_max_retries,
                retry_base_seconds=settings.provider_retry_base_seconds,
                max_tokens=settings.provider_max_tokens,
                input_price=os.getenv("CDA_INPUT_USD_PER_MILLION"),
                output_price=os.getenv("CDA_OUTPUT_USD_PER_MILLION"),
            )
        )
        if c.provider == "chat":
            if not (c.key and c.key.get_secret_value().strip() and c.model):
                raise ValueError("chat requires CDA_MODEL and CDA_API_KEY")
            validate_provider_url(
                c.base_url or settings.api_base_url,
                allow_local=bool(c.allow_local),
            )
        return c


class Usage(Record):
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    calls: int
    cue: int


class Review(Record):
    focus: str
    image: str
    observations: list[str]


class Reviewer(Protocol):
    def review(self, prompt: Review) -> Usage: ...


class Choice(Record):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cue: int = Field(ge=0)


class Message(BaseModel):
    content: str


class Completion(BaseModel):
    message: Message


class Counts(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)


class Envelope(BaseModel):
    choices: list[Completion] = Field(min_length=1)
    usage: Counts | None = None


def review_input(path: Path, view: Inspection, focus: str) -> Review:
    cues = view.assets[0].cues
    times = [ms for ms, desc in cues.items() if desc in view.visible]
    if not times:
        raise ValueError("no verified observations")
    if path.suffix.lower() == ".jpg":
        frame = cv2.imread(str(path))
    else:
        cap = cv2.VideoCapture(str(path))
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, times[0])
            frame = cap.read()[1]
        finally:
            cap.release()
    if frame is None:
        raise ValueError("missing review frame")
    ok, buf = cv2.imencode(".jpg", frame)
    if not ok:
        raise ValueError("encoding failure")
    return Review(
        focus=focus,
        image=base64.b64encode(buf.tobytes()).decode(),
        observations=[cues[i] for i in times],
    )


class ChatVision:
    def __init__(self, config: Config):
        if not config.key or not config.model:
            raise ValueError("provider configuration")
        settings = get_settings()
        self.config = config
        self.secret = config.key
        self.base_url = validate_provider_url(
            config.base_url or settings.api_base_url,
            allow_local=(
                settings.allow_local_provider if config.allow_local is None else config.allow_local
            ),
        )
        self.timeout_seconds = config.timeout_seconds or settings.provider_timeout_seconds
        self.max_retries = config.max_retries or settings.provider_max_retries
        self.retry_base_seconds = config.retry_base_seconds or settings.provider_retry_base_seconds
        self.max_tokens = config.max_tokens or settings.provider_max_tokens
        self.max_response_bytes = settings.provider_max_response_bytes

    def review(self, prompt: Review) -> Usage:
        cfg = self.config
        if not prompt.observations:
            raise ValueError("no verified observations")
        payload = {
            "model": cfg.model,
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "messages": build_vision_messages(
                focus=prompt.focus,
                observations=prompt.observations,
                image_b64=prompt.image,
            ),
        }
        endpoint = f"{self.base_url}/chat/completions"
        with httpx.Client(timeout=self.timeout_seconds, trust_env=False) as client:
            for attempt in range(self.max_retries):
                try:
                    result = client.post(
                        endpoint,
                        headers={"Authorization": "Bearer " + self.secret.get_secret_value()},
                        json=payload,
                    )
                    if result.status_code == 429 or result.status_code >= 500:
                        time.sleep(self.retry_base_seconds * 2**attempt)
                        continue
                    result.raise_for_status()
                    if len(result.content) > self.max_response_bytes:
                        raise ValueError("provider response too large")
                    env = Envelope.model_validate_json(result.content)
                    choice = Choice.model_validate_json(env.choices[0].message.content)
                    if choice.cue >= len(prompt.observations):
                        raise ValueError("invalid selection")
                    u = env.usage
                    cost = None
                    if u and cfg.input_price is not None and cfg.output_price is not None:
                        cost = (
                            cfg.input_price * u.prompt_tokens
                            + cfg.output_price * u.completion_tokens
                        ) / 1e6
                    return Usage(
                        provider="OpenAI",
                        model=cfg.model,
                        input_tokens=u.prompt_tokens if u else None,
                        output_tokens=u.completion_tokens if u else None,
                        cost_usd=cost,
                        calls=attempt + 1,
                        cue=choice.cue,
                    )
                except httpx.ConnectError:
                    time.sleep(self.retry_base_seconds * 2**attempt)
                except (httpx.HTTPError, ValidationError, ValueError) as exc:
                    logger.warning("vision review rejected failure=%s", redact_secrets(str(exc)))
                    raise RuntimeError("vision review failed") from None
        raise RuntimeError("vision retry limit")
