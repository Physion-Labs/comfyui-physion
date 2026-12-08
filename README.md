# Galileo2-PM for ComfyUI

A ComfyUI node that checks whether a generated video follows its prompt, using
Physion's **Galileo2-PM** prompt-misalignment model.

Put it after any video generator (Wan, LTX, Hunyuan, Kling, ...) and it tells
you whether the clip does what the prompt asked, and if not, which part of the
prompt it missed.

## Install

ComfyUI-Manager: search for **Physion**.

Manually:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/Physion-Labs/comfyui-physion
pip install -r comfyui-physion/requirements.txt
```

## API key

The node calls the Physion API, which is paid per second of video. Create a key
at [physionlabs.ai](https://physionlabs.ai) (Console > API keys), then in
ComfyUI open **Settings > Physion** and paste it into **Physion API key**.

The key is kept in ComfyUI's settings on your machine. It is not saved into
workflows or into the images and videos you generate, so sharing them does
not share your key.

Running ComfyUI on a server, or with `--multi-user`? The node also reads the
`PHYSION_API_KEY` environment variable, then
`custom_nodes/comfyui-physion/physion_api_key.txt`, when the setting is empty.

## The node

**Galileo2-PM** (category *Physion*)

| | |
|---|---|
| `video` | The clip to check, up to 15 seconds. |
| `video_url` | Optional, instead of `video`: a public http(s) link to the clip (MP4, MOV or WebM). Physion fetches it directly, so nothing is uploaded from your machine. Used when filled in. |
| `prompt` | The prompt the clip was generated from (1-500 words). Connect a *Text (Multiline)* node: the same one that feeds your video model. |
| **`has_prompt_misalignment`** (BOOLEAN) | `true` when the video does not follow the prompt. The API's `summary.has_prompt_misalignment`. |
| **`glitches`** (STRING) | One line per issue: severity, the part of the prompt missed, and what the video shows. Empty when there are none. |

The result is also shown on the node: whether the video follows the prompt,
and each issue.

Connect `has_prompt_misalignment` to a switch node to keep only clips that
follow the prompt, or to regenerate when one does not.

## Example

Open **Templates**, search for *galileo*, and pick
**galileo2-pm-single-video**: Load Video, a text node for the prompt, and
Galileo2-PM, already connected. In your own workflow, connect one
*Text (Multiline)* node to both your video model's prompt and Galileo2-PM's
`prompt`, so the prompt is written once.

## Notes

- Each run uploads the clip to Physion for evaluation.
- ComfyUI caches node results: re-running a workflow with the same video and
  prompt does not call the API again.
- The node waits up to 10 minutes for a result. A run still unfinished by
  then keeps running on the server and is still billed; it appears in the
  Physion Console.
