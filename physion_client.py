"""Minimal async client for the Physion Galileo API, as used by the ComfyUI node.

Kept free of ComfyUI imports so it can be tested on its own.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import aiohttp

__version__ = "0.1.0"

DEFAULT_BASE_URL = "https://api.physionlabs.ai"
MODEL = "galileo2-pm"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_DURATION_SEC = 15
# The API asks for at most one poll every 2 s.
POLL_INTERVAL_SEC = 3.0
# 429 means the account is at its concurrency limit; a busy cluster answers 529.
RETRYABLE_STATUSES = {429, 500, 502, 503, 504, 529}
MAX_SUBMIT_ATTEMPTS = 8
TERMINAL = {"completed", "partial", "failed"}
STATUS_TEXT = {"pending_clip": "Preparing video", "queued": "Waiting in queue", "processing": "Analyzing"}

KEY_FILE = Path(__file__).resolve().parent / "physion_api_key.txt"


class PhysionError(RuntimeError):
    pass


def resolve_api_key(from_settings: str = "") -> str:
    """The key from ComfyUI's settings, else PHYSION_API_KEY, else the key file."""
    key = from_settings.strip() or os.environ.get("PHYSION_API_KEY", "").strip()
    if not key and KEY_FILE.is_file():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    if not key:
        raise PhysionError(
            "No Physion API key. In ComfyUI open Settings > Physion and paste your key "
            "(or set PHYSION_API_KEY). Create a key at https://physionlabs.ai (Console > API keys)."
        )
    return key


def resolve_base_url() -> str:
    return os.environ.get("PHYSION_API_BASE", DEFAULT_BASE_URL).rstrip("/")


@dataclass
class Verdict:
    has_prompt_misalignment: bool
    # One line per item of result.glitches; "" when there are none.
    glitches: str
    # The same items, for the on-node display.
    issues: list[dict[str, Any]]
    evaluation_id: str


def summarize(evaluation: dict[str, Any]) -> Verdict:
    result = evaluation.get("result") or {}
    found = [g for g in result.get("glitches") or [] if g.get("type") == "prompt_misalignment"]
    summary = result.get("summary") or {}
    flag = summary.get("has_prompt_misalignment")
    issues = [
        {
            "severity": g.get("severity"),
            "prompt_segment": (g.get("prompt_segment") or {}).get("text") or "",
            "description": g.get("description") or "",
        }
        for g in found
    ]
    lines = []
    for i in issues:
        head = f"[severity {i['severity']}] " if i["severity"] is not None else ""
        head += f'"{i["prompt_segment"]}": ' if i["prompt_segment"] else ""
        lines.append(head + i["description"])
    return Verdict(bool(flag) if flag is not None else bool(issues), "\n".join(lines), issues, evaluation.get("id", ""))


FRIENDLY = {
    401: "The Physion API key was refused. Check the key in Settings > Physion (or PHYSION_API_KEY / physion_api_key.txt).",
    402: "Your Physion balance is too low for this video. Top up at https://playground.physionlabs.ai.",
}


async def _error_from(resp: aiohttp.ClientResponse) -> PhysionError:
    try:
        body = await resp.json(content_type=None)
        err = body.get("error") or {}
        code, message, rid = err.get("code"), err.get("message"), body.get("request_id")
        text = f"{resp.status} {code}: {message}" + (f" (request_id {rid})" if rid else "")
    except Exception:
        text = f"{resp.status}: {(await resp.text())[:300]}"
    if resp.status in FRIENDLY:
        return PhysionError(f"{FRIENDLY[resp.status]} ({text})")
    return PhysionError(f"Physion API error {text}")


def _retry_after(resp: aiohttp.ClientResponse, attempt: int) -> float:
    try:
        return max(1.0, float(resp.headers.get("Retry-After", "")))
    except ValueError:
        return min(60.0, 2.0 * (2**attempt))


class PhysionClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        on_status: Optional[Callable[[str], Awaitable[None] | None]] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            # Cloudflare refuses the default Python-urllib agent; name ourselves.
            "User-Agent": f"comfyui-physion/{__version__}",
        }
        self.on_status = on_status

    async def _status(self, text: str) -> None:
        if self.on_status:
            r = self.on_status(text)
            if asyncio.iscoroutine(r):
                await r

    async def _json(self, session: aiohttp.ClientSession, method: str, path: str, **kw) -> dict:
        async with session.request(method, self.base_url + path, headers=self.headers, **kw) as resp:
            if resp.status >= 400:
                raise await _error_from(resp)
            return await resp.json(content_type=None)

    async def upload(self, session: aiohttp.ClientSession, data: bytes, content_type: str = "video/mp4") -> str:
        if len(data) > MAX_FILE_BYTES:
            raise PhysionError(f"Video is {len(data)} bytes; the API limit is {MAX_FILE_BYTES} (50 MB).")
        reserved = await self._json(
            session,
            "POST",
            "/v1/videos",
            json={
                "content_type": content_type,
                "size_bytes": len(data),
                "content_hash": hashlib.sha256(data).hexdigest(),
                "filename": "comfyui.mp4",
            },
        )
        video_id = reserved["video_id"]
        if reserved.get("skip_upload") or not reserved.get("upload_path"):
            return video_id
        # The upload path is pre-authorized; it takes no bearer token.
        # Deployed servers answer an absolute URL on the upload host; a local one, a path.
        path = reserved["upload_path"]
        upload_url = path if path.startswith(("http://", "https://")) else self.base_url + path
        async with session.put(
            upload_url,
            data=data,
            headers={"Content-Type": content_type, "User-Agent": self.headers["User-Agent"]},
        ) as resp:
            if resp.status >= 400:
                raise await _error_from(resp)
        await self._json(session, "POST", f"/v1/videos/{video_id}/complete")
        return video_id

    async def submit(self, session: aiohttp.ClientSession, video: dict, prompt: str) -> dict:
        body = {"model": MODEL, "prompt": prompt, "video": video}
        # One key for every attempt, so a retry after a lost response is not a second charge.
        headers = {**self.headers, "Idempotency-Key": str(uuid.uuid4())}
        for attempt in range(MAX_SUBMIT_ATTEMPTS):
            async with session.post(self.base_url + "/v1/evaluations", json=body, headers=headers) as resp:
                if resp.status in (200, 201):
                    return await resp.json(content_type=None)
                err = await _error_from(resp)
                in_progress = resp.status == 409 and "submission_in_progress" in str(err)
                if resp.status not in RETRYABLE_STATUSES and not in_progress:
                    raise err
                wait = _retry_after(resp, attempt)
                await self._status(f"Busy ({resp.status}); retrying in {wait:.0f}s")
                await asyncio.sleep(wait)
        raise PhysionError(f"Gave up submitting after {MAX_SUBMIT_ATTEMPTS} attempts.")

    async def wait(self, session: aiohttp.ClientSession, evaluation: dict, timeout_sec: float) -> dict:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_sec
        last = None
        while evaluation.get("status") not in TERMINAL:
            status = evaluation.get("status")
            if status != last:
                await self._status(STATUS_TEXT.get(status, status))
                last = status
            if loop.time() > deadline:
                raise PhysionError(
                    f"Evaluation {evaluation['id']} still {status} after {timeout_sec:.0f}s. "
                    "It keeps running and is still billed; look it up in the Physion Console."
                )
            await asyncio.sleep(POLL_INTERVAL_SEC)
            try:
                evaluation = await self._json(session, "GET", f"/v1/evaluations/{evaluation['id']}")
            except (aiohttp.ClientError, asyncio.TimeoutError):
                continue  # a dropped poll is not a failed run
        return evaluation

    async def evaluate(
        self, prompt: str, *, data: Optional[bytes] = None, url: Optional[str] = None, timeout_sec: float = 600
    ) -> Verdict:
        """Evaluates a clip given as bytes (uploaded first) or as a public URL (fetched by the API)."""
        if not prompt.strip():
            raise PhysionError("Galileo2-PM needs the prompt the video was generated from.")
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=120)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if url:
                video = {"url": url}
            else:
                await self._status("Uploading video")
                video = {"upload_id": await self.upload(session, data)}
            await self._status("Submitting")
            evaluation = await self.submit(session, video, prompt)
            evaluation = await self.wait(session, evaluation, timeout_sec)
        if evaluation["status"] != "completed":
            err = evaluation.get("error") or {}
            raise PhysionError(
                f"Evaluation {evaluation['id']} {evaluation['status']}: {err.get('code')} {err.get('message') or ''}".rstrip()
            )
        return summarize(evaluation)
