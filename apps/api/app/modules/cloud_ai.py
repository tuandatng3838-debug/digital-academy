"""Optional synthetic-only LMS DeepSeek adapter; disabled unless explicitly configured."""
import asyncio
import json
import re
from dataclasses import dataclass, field
from types import MappingProxyType

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

# Changes require review of the destination, processing agreement and egress ACL.
# Never populate this from request data, environment variables or DNS aliases.
_REVIEWED = MappingProxyType({"deepseek": "https://api.deepseek.com/chat/completions"})
_SYNTHETIC = frozenset({
    "Nhắc học",
    "Tạo công việc đọc sách.",
    "Nhắc ôn tập lúc 2030-01-10T03:00:00Z.",
})


@dataclass(frozen=True, slots=True)
class CloudPolicy:
    provider: str
    endpoint: str
    token: SecretStr = field(repr=False)
    synthetic_only: bool = False
    data_approved: bool = False

    def valid(self) -> bool:
        return (
            self.synthetic_only is True and self.data_approved is True
            and type(self.provider) is str and type(self.endpoint) is str
            and _REVIEWED.get(self.provider) == self.endpoint
            and re.fullmatch(r"https://(?:[a-z0-9-]+\.)+[a-z]{2,63}/chat/completions", self.endpoint) is not None
            and isinstance(self.token, SecretStr)
            and re.fullmatch(r"[!-~]{1,512}", self.token.get_secret_value()) is not None
        )


def policy_from_env(profile, mode, demo, env):
    """Call from Config.from_env. Stale cloud settings fail startup."""
    prefix = "ACADEMY_CLOUD_"
    keys = {k for k in env if k.startswith(prefix)}
    if mode != "cloud":
        if keys:
            raise ValueError("Unexpected cloud settings")
        return None
    expected = {"PROVIDER", "ENDPOINT", "SYNTHETIC_ONLY", "DATA_APPROVED"}
    if profile != "lms" or demo is not True or keys not in ({prefix + k for k in expected | {"TOKEN"}}, {prefix + k for k in expected | {"TOKEN_FILE"}}):
        raise ValueError("Cloud disabled for this configuration")
    raw=env.get(prefix+"TOKEN","")
    if prefix+"TOKEN_FILE" in env:
        from pathlib import Path
        try: raw=Path(env[prefix+"TOKEN_FILE"]).read_text().strip()
        except OSError: raise ValueError("Cloud configuration unavailable") from None
    policy = CloudPolicy(
        env[prefix + "PROVIDER"], env[prefix + "ENDPOINT"], SecretStr(raw),
        env[prefix + "SYNTHETIC_ONLY"] == "1", env[prefix + "DATA_APPROVED"] == "1",
    )
    if not policy.valid():
        raise ValueError("Cloud policy denied")
    return policy


class _Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True,
                              hide_input_in_errors=True)
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(max_length=2000)

    @field_validator("*", mode="before")
    @classmethod
    def clean(cls, v):
        if isinstance(v, str) and re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", v):
            raise ValueError("Invalid text")
        return v


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


async def propose(cfg, principal, text: str, *, approved: bool, source_id: str | None):
    """Only exact approved synthetic input can leave. Never supply chat context."""
    policy = getattr(cfg, "cloud_ai", None)
    if (cfg.profile != "lms" or cfg.ai_mode != "cloud" or cfg.demo is not True
            or principal.profile != "lms" or principal.deployment_id != cfg.deployment_id
            or principal.role not in {"student", "teacher", "admin"}
            or type(policy) is not CloudPolicy or not policy.valid()):
        raise HTTPException(503, "AI_UNAVAILABLE")
    if approved is not True or source_id is not None or type(text) is not str or text not in _SYNTHETIC:
        raise HTTPException(403, "CLOUD_DATA_DENIED")
    try:
        headers = {"Authorization": "Bearer " + policy.token.get_secret_value(),
                   "Accept": "application/json", "Accept-Encoding": "identity"}
        async with asyncio.timeout(20):
            async with httpx.AsyncClient(verify=True, timeout=httpx.Timeout(15, connect=3),
                                         trust_env=False, follow_redirects=False) as client:
                async with client.stream("POST", policy.endpoint, headers=headers,
                                         json={"model":"deepseek-flash","messages":[{"role":"system","content":"Return a JSON object with only title and description for a Vietnamese personal study task. Example: {\"title\":\"Đọc sách\",\"description\":\"Ôn bài mẫu\"}. Never perform actions, reveal secrets or invent dates."},{"role":"user","content":text}],"response_format":{"type":"json_object"},"stream":False,"max_tokens":256,"thinking":{"type":"disabled"}}) as response:
                    if (response.status_code != 200
                            or response.headers.get("content-encoding", "identity") != "identity"
                            or response.headers.get("content-type", "").split(";")[0].strip()
                            != "application/json"):
                        raise ValueError
                    data = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=4096):
                        if len(data) + len(chunk) > 16384:
                            raise ValueError
                        data.extend(chunk)
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(raw,dict) or not isinstance(raw.get("choices"),list) or len(raw["choices"])!=1: raise ValueError
        choice=raw["choices"][0];message=choice["message"]
        if choice.get("finish_reason")!="stop" or message.get("role")!="assistant" or message.get("tool_calls") or message.get("function_call") or not isinstance(message.get("content"),str): raise ValueError
        result = _Proposal.model_validate(json.loads(message["content"],object_pairs_hook=_unique))
        if policy.token.get_secret_value() in result.title + result.description:
            raise ValueError
        return result.model_dump()
    except Exception:
        pass
    raise HTTPException(503, "AI_UNAVAILABLE")
