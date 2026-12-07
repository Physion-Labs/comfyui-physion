from __future__ import annotations

import io as _io
import logging

from typing_extensions import override

from comfy_api.latest import ComfyExtension, Input, Types, io
from server import PromptServer

from .physion_client import MAX_DURATION_SEC, PhysionClient, PhysionError, resolve_api_key, resolve_base_url

# How long the node waits for a result. The run itself carries on (and is billed) past it.
TIMEOUT_SEC = 600
STATUS_EVENT = "physion.galileo2pm.status"


def _video_bytes(video: Input.Video) -> bytes:
    buf = _io.BytesIO()
    # The API takes H.264/H.265/VP9 in MP4/MOV/WebM; MP4 + H.264 covers every source.
    video.save_to(buf, format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
    return buf.getvalue()


class GalileoPromptAlignment(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="PhysionGalileoPM",
            display_name="Galileo2-PM",
            category="Physion",
            search_aliases=["prompt misalignment", "video judge", "galileo", "physion"],
            # It shows its own result, so a workflow may end here.
            is_output_node=True,
            description=(
                "Checks whether a generated video follows its prompt, using Physion's Galileo2-PM "
                "model. Paid per second of video; needs a Physion API key (PHYSION_API_KEY)."
            ),
            inputs=[
                io.Video.Input("video", tooltip="Up to 15 seconds."),
                io.String.Input(
                    # A socket only, so its name shows; a linked text widget shows no name.
                    # The id cannot be "prompt": ComfyUI gives output nodes a hidden input of that name.
                    "video_prompt",
                    display_name="prompt",
                    force_input=True,
                    tooltip="The prompt the video was generated from (1-500 words). Connect the text node that feeds your video model.",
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
    async def execute(cls, video: Input.Video, video_prompt: str) -> io.NodeOutput:
        node_id = cls.hidden.unique_id

        async def status(text: str) -> None:
            logging.info(f"[Physion] node {node_id}: {text}")
            PromptServer.instance.send_sync(STATUS_EVENT, {"node": node_id, "text": text})

        duration = video.get_duration()
        if duration > MAX_DURATION_SEC:
            raise PhysionError(f"Video is {duration:.1f}s long; Galileo2-PM takes at most {MAX_DURATION_SEC}s.")
        client = PhysionClient(resolve_api_key(), resolve_base_url(), on_status=status)
        verdict = await client.evaluate(_video_bytes(video), video_prompt, timeout_sec=TIMEOUT_SEC)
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
        return [GalileoPromptAlignment]


async def comfy_entrypoint() -> PhysionExtension:
    return PhysionExtension()
