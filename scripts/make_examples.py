"""Writes example_workflows/*.json (ComfyUI UI-format workflows). Run from the repo root."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "example_workflows"

# The example on physionlabs.ai/galileo: a public clip, so the URL template runs as it is.
URL_EXAMPLE = "https://physionlabs.ai/media/galileo/pm-astronaut.mp4"
URL_PROMPT = (
    "An astronaut discovers something moving inside an abandoned spaceship. After following it through "
    "several rooms, they find a corgi eating banana. The astronaut transformed into a pug and starts to "
    "fight for the banana with the corgi"
)
FILE_PROMPT = ""  # left for the user: a placeholder sentence would be checked as the prompt

FOOTER = (
    "\n\nThe result appears on the Galileo2-PM node. has_prompt_misalignment (true when the video does not "
    "follow the prompt) can drive a switch: keep the clip, or regenerate.\n"
    "Each run is paid. Paste your Physion API key in Settings > Physion first."
)


def node(id, type, pos, size, outputs, widgets, order, inputs=()):
    return {"id": id, "type": type, "pos": pos, "size": size, "flags": {}, "order": order, "mode": 0,
            "inputs": list(inputs), "outputs": outputs,
            "properties": {"Node name for S&R": type}, "widgets_values": widgets}


def galileo(id, pos, video_link, video_type, prompt_link):
    n = node(id, "PhysionGalileo2PM", pos, [440, 300],
             [{"name": "has_prompt_misalignment", "type": "BOOLEAN", "links": []},
              {"name": "glitches", "type": "STRING", "links": []}],
             [], 3,
             [{"name": "video", "type": "VIDEO,STRING", "link": video_link},
              {"name": "video_prompt", "label": "prompt", "type": "STRING", "link": prompt_link}])
    n["properties"]["cnr_id"] = "comfyui-physion"
    return n


def note(text):
    return node(99, "Note", [0, -200], [900, 170], [], [text], 0)


def text(id, pos, size, value, link, order, multiline=True):
    return node(id, "PrimitiveStringMultiline" if multiline else "PrimitiveString", pos, size,
                [{"name": "STRING", "type": "STRING", "links": [link]}], [value], order)


def workflow(nodes, links):
    return {"last_node_id": 99, "last_link_id": max(l[0] for l in links), "nodes": nodes, "links": links,
            "groups": [], "config": {}, "extra": {}, "version": 0.4}


video_file = workflow(
    [note("Galileo2-PM: does this video follow its prompt?\n\n"
          "1. Upload a video (up to 15 s) in Load Video. In your own workflow, connect your video model's "
          "output to video instead.\n"
          "2. Write the prompt it was generated from in the text node. Connect the same text node to your "
          "video model's prompt as well, so you write it once.\n"
          "3. Run." + FOOTER),
     node(1, "LoadVideo", [0, 0], [320, 420], [{"name": "VIDEO", "type": "VIDEO", "links": [1]}],
          ["", "image"], 1),
     text(2, [0, 460], [360, 160], FILE_PROMPT, 2, 2),
     galileo(3, [440, 120], 1, "VIDEO", 2)],
    [[1, 1, 0, 3, 0, "VIDEO"], [2, 2, 0, 3, 1, "STRING"]])

video_url = workflow(
    [note("Galileo2-PM with a video link: nothing is uploaded from your machine, Physion fetches the clip.\n\n"
          "1. Put a public http(s) link to the video (MP4, MOV or WebM, up to 15 s) in the Text node. "
          "This one is the example from physionlabs.ai.\n"
          "2. Write the prompt it was generated from in the multiline text node.\n"
          "3. Run." + FOOTER),
     text(1, [0, 0], [400, 100], URL_EXAMPLE, 1, 1, multiline=False),
     text(2, [0, 140], [400, 200], URL_PROMPT, 2, 2),
     galileo(3, [460, 0], 1, "STRING", 2)],
    [[1, 1, 0, 3, 0, "STRING"], [2, 2, 0, 3, 1, "STRING"]])

for old in OUT.glob("*.json"):
    old.unlink()
for name, wf in [("galileo2-pm-video-file", video_file), ("galileo2-pm-video-url", video_url)]:
    (OUT / f"{name}.json").write_text(json.dumps(wf, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
