# Models and tools

Every model and tool that the system uses when it is installed, run or tested, with its licence.

## Models

All are Qwen models with published weights, called through OpenRouter.

| Model | OpenRouter name | Used for | Licence |
|---|---|---|---|
| [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) | `qwen/qwen4-35b-a3b` | Supervisor, planner, auditor, fixer, second modeller, single-model setup | Apache 2.0 |
| [Qwen3-Coder-480B-A35B-Instruct](https://huggingface.co/Qwen/Qwen3-Coder-480B-A35B-Instruct) | `qwen/qwen3-coder` | Modeller | Apache 2.0 |
| [Qwen3-VL-235B-A22B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-235B-A22B-Instruct) | `qwen/qwen3-vl-235b-a22b-instruct` | Vision | Apache 2.0 |

The system calls no other models.

## Tools

| Tool | Used for | Licence |
|---|---|---|
| [Python](https://www.python.org) | Language | PSF License |
| [manifold3d](https://github.com/elalish/manifold) | Building and joining solids | Apache 2.0 |
| [trimesh](https://github.com/mikedh/trimesh) | Reading, writing and measuring meshes | MIT |
| [numpy](https://numpy.org) | Arithmetic and rendering | BSD 3-Clause (parts under 0BSD, MIT, Zlib and CC0 1.0) |
| [scipy](https://scipy.org) | Used by trimesh | BSD 3-Clause |
| [networkx](https://networkx.org) | Used by trimesh | BSD 3-Clause |
| [pillow](https://python-pillow.org) | Saving pictures | MIT-CMU |
| [requests](https://requests.readthedocs.io) | Calling OpenRouter | Apache 2.0 |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | Reading the API key from `.env` | BSD 3-Clause |
| [pytest](https://pytest.org) | Offline tests | MIT |

The renderer, the shape library, the sandbox and the web page with its 3D viewer are written for this project.

## Images

No outside images are used as input. The only pictures the vision model sees are rendered by this project from
its own scenes. `check_api.py` also sends a plain red square that it draws itself.
