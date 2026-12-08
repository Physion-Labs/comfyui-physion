from __future__ import annotations

import io as _io
import json
import logging
import os

from typing_extensions import override

import folder_paths
from comfy_api.latest import ComfyExtension, Input, Types, io
from server import PromptServer

from .physion_client import MAX_DURATION_SEC, PhysionClient, PhysionError, resolve_api_key, resolve_base_url

# How long the node waits for a result. The run itself carries on (and is billed) past it.
TIMEOUT_SEC = 600
STATUS_EVENT = "physion.galileo2pm.status"
# Registered by web/galileo2_pm.js; ComfyUI keeps it in the user's settings file, not in workflows.
SETTING_API_KEY = "Physion.APIKey"


def _key_from_settings() -> str:
    # A prompt does not say which user queued it, so read the default user's settings.
    # With --multi-user, use PHYSION_API_KEY or the key file instead.
    user_dir = folder_paths.get_public_user_directory("default")
    path = os.path.join(user_dir, "comfy.settings.json") if user_dir else None
    try:
        with open(path, encoding="utf-8") as f:
            return str(json.load(f).get(SETTING_API_KEY) or "")
    except (TypeError, OSError, ValueError):
        return ""


def _video_bytes(video: Input.Video) -> bytes:
    buf = _io.BytesIO()
    # The API takes H.264/H.265/VP9 in MP4/MOV/WebM; MP4 + H.264 covers every source.
    video.save_to(buf, format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
    return buf.getvalue()


class Galileo2PM(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PhysionGalileo2PM",
            display_name="Galileo2-PM",
            category="Physion",
            search_aliases=["galileo2-pm", "prompt misalignment", "video judge", "galileo", "physion"],
            # It shows its own result, so a workflow may end here.
            is_output_node=True,
            description=(
                "Checks whether a generated video follows its prompt, using Physion's Galileo2-PM "
                "model. Paid per second of video; needs a Physion API key (Settings > Physion)."
            ),
            inputs=[
                io.Video.Input("video", optional=True, tooltip="Up to 15 seconds. Or leave it empty and give video_url."),
                io.String.Input(
                    # A socket only, so its name shows; a linked text widget shows no name.
                    # The id cannot be "prompt": ComfyUI gives output nodes a hidden input of that name.
                    "video_prompt",
                    display_name="prompt",
                    force_input=True,
                    tooltip="The prompt the video was generated from (1-500 words). Connect the text node that feeds your video model.",
                ),
                io.String.Input(
                    "video_url",
                    optional=True,
                    default="",
                    tooltip=(
                        "Instead of video: a public http(s) link to the clip (MP4, MOV or WebM, up to 15 s). "
                        "Physion fetches it directly. Used when filled in."
                    ),
                ),
            ],
            outputs=[
                io.Boolean.Output(
                    "has_prompt_misalignment",
                    tooltip="True when the video does not follow the prompt (the API's summary.has_prompt_misalignment).",
                ),
                io.String.Output(
                    "glitches",
                    tooltip="One line per issue: severity, the part of the prompt missed, and what the video shows. Empty when there are none.",
                ),
            ],
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    async def execute(cls, video_prompt: str, video: Input.Video | None = None, video_url: str = "") -> io.NodeOutput:
        node_id = cls.hidden.unique_id

        async def status(text: str) -> None:
            logging.info(f"[Physion] node {node_id}: {text}")
            PromptServer.instance.send_sync(STATUS_EVENT, {"node": node_id, "text": text})

        video_url = (video_url or "").strip()
        client = PhysionClient(resolve_api_key(_key_from_settings()), resolve_base_url(), on_status=status)
        if video_url:
            if not video_url.startswith(("http://", "https://")):
                raise PhysionError("video_url must be a public http(s) link.")
            # The API checks length and size when it fetches the clip.
            verdict = await client.evaluate(video_prompt, url=video_url, timeout_sec=TIMEOUT_SEC)
        elif video is not None:
            duration = video.get_duration()
            if duration > MAX_DURATION_SEC:
                raise PhysionError(f"Video is {duration:.1f}s long; Galileo2-PM takes at most {MAX_DURATION_SEC}s.")
            verdict = await client.evaluate(video_prompt, data=_video_bytes(video), timeout_sec=TIMEOUT_SEC)
        else:
            raise PhysionError("Connect a video, or fill in video_url.")
        return io.NodeOutput(
            verdict.has_prompt_misalignment,
            verdict.glitches,
            # Read by web/galileo2_pm.js to draw the result on the node.
            ui={
                "physion_verdict": [
                    {
                        "has_prompt_misalignment": verdict.has_prompt_misalignment,
                        "issues": verdict.issues,
                        "evaluation_id": verdict.evaluation_id,
                    }
                ]
            },
        )


class PhysionExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [Galileo2PM]


async def comfy_entrypoint() -> PhysionExtension:
    return PhysionExtension()
