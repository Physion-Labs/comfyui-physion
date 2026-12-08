"""Writes example_workflows/*.json (ComfyUI UI-format workflows). Run from the repo root."""
import json
from pathlib import Path

PROMPT = "Two dogs chase a red ball along a beach, then one drops it at a surfer’s feet."
OUT = Path(__file__).resolve().parent.parent / "example_workflows"


def node(id, type, pos, size, inputs, outputs, widgets, order):
    return {"id": id, "type": type, "pos": pos, "size": size, "flags": {}, "order": order, "mode": 0,
            "inputs": inputs, "outputs": outputs,
            "properties": {"Node name for S&R": type}, "widgets_values": widgets}


def galileo(id, pos, video_link, prompt_link):
    n = node(id, "PhysionGalileo2PM", pos, [420, 260],
             [{"name": "video", "type": "VIDEO", "link": video_link},
              {"name": "video_prompt", "label": "prompt", "type": "STRING", "link": prompt_link},
              {"name": "video_url", "type": "STRING", "widget": {"name": "video_url"}, "link": None}],
             [{"name": "has_prompt_misalignment", "type": "BOOLEAN", "links": []},
              {"name": "glitches", "type": "STRING", "links": []}],
             [""], 2)
    n["properties"]["cnr_id"] = "comfyui-physion"
    return n


def note(text):
    return node(99, "Note", [0, -230], [1000, 190], [], [], [text], 0)


def workflow(nodes, links):
    return {"last_node_id": 99, "last_link_id": max(l[0] for l in links), "nodes": nodes, "links": links,
            "groups": [], "config": {}, "extra": {}, "version": 0.4}


single = workflow(
    [note("Galileo2-PM: does this video follow its prompt?\n\n"
          "1. Pick a video (up to 15 s) in Load Video.\n"
          "2. Write the prompt it was generated from in the text node. In your own workflow, connect the same "
          "text node to your video model's prompt as well, so you only write it once.\n"
          "3. Run. The result appears on the Galileo2-PM node.\n\n"
          "has_prompt_misalignment (true/false) can drive a switch: keep the clip, or regenerate.\n"
          "Each run is paid. Needs a Physion API key: see the README."),
     node(1, "LoadVideo", [0, 0], [320, 420], [], [{"name": "VIDEO", "type": "VIDEO", "links": [1]}],
          ["pm-clip-a.mp4", "image"], 0),
     node(2, "PrimitiveStringMultiline", [0, 460], [360, 160], [],
          [{"name": "STRING", "type": "STRING", "links": [2]}], [PROMPT], 1),
     galileo(3, [440, 120], 1, 2)],
    [[1, 1, 0, 3, 0, "VIDEO"], [2, 2, 0, 3, 1, "STRING"]])

for name, wf in [("galileo2-pm-single-video", single)]:
    (OUT / f"{name}.json").write_text(json.dumps(wf, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
