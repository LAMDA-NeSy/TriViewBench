<h1 align="center">
  TriViewBench: Diagnosing Cross-View Object Binding Failures in Multi-View Structural Reasoning
</h1>

<p align="center">
  <a href="https://lamda-nesy.github.io/TriViewBench/"><strong>Project Page</strong></a> &nbsp;|&nbsp;
  <a href="https://lamda-nesy.github.io/TriViewBench/leaderboard.html"><strong>Leaderboard</strong></a>
</p>

<p align="center">
  <a href="https://aaai.org/conference/aaai/aaai-27/"><img src="https://img.shields.io/badge/AAAI-2027-3457D5" alt="AAAI 2027"></a>
  <a href="aitest/dataset/4level/"><img src="https://img.shields.io/badge/Dataset-1%2C923%20scenes-0F766E" alt="Dataset with 1,923 scenes"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code-Apache%202.0-49627A" alt="Code license Apache 2.0"></a>
  <a href="DATA_LICENSE.md"><img src="https://img.shields.io/badge/Data-CC%20BY--SA%204.0-7655A8" alt="Data license CC BY-SA 4.0"></a>
</p>

## 🧩 Benchmark

TriViewBench tests whether models can match objects across front, side, and top views and reason about their shared 3D structure. The benchmark covers four levels of object count and occlusion, with **1,923 scenes**, **5,769 images**, and **14,174 question–answer pairs**.

| Front view | Side view | Top view |
| :---: | :---: | :---: |
| <img src="aitest/dataset/4level/images/HighCount_HighOcclusion/9_front_camera.png" width="224" alt="Front view of a high-occlusion scene"> | <img src="aitest/dataset/4level/images/HighCount_HighOcclusion/9_side_camera.png" width="224" alt="Side view of the same scene"> | <img src="aitest/dataset/4level/images/HighCount_HighOcclusion/9_top_camera.png" width="224" alt="Top view of the same scene"> |

The [dataset](aitest/dataset/4level/) includes the three views, scene metadata, and QA annotations. The four `qa_dataset_*.json` files in `qa/` define the evaluation scene list.

## 🚀 Quick start

### API models

Use Python 3.10 or later. Set `TRIVIEW_API_KEY` and `TRIVIEW_API_BASE_URL` for an OpenAI-compatible endpoint, then run these commands from the repository root.

```bash
python -m pip install -r requirements-api.txt
cd aitest
python eval.py --config config/api.yaml
```

Set `api_config.model_name` in the YAML to a model that accepts image inputs. The command evaluates the full benchmark and writes predictions to `aitest/local_runs/`.

### Local models

Install PyTorch, torchvision, and FlashAttention 2 for your CUDA environment, then install `requirements-local.txt` from the repository root. Set `local_config.model_path` in `aitest/config/local.yaml` to a local checkpoint or model repository ID.

```bash
python -m pip install -r requirements-local.txt
cd aitest
python eval.py --config config/local.yaml
```

Use `local_config.model_type` to select `qwen_direct`, `internvl_direct`, or `llava_ov_direct`. Each family also has a `_cot` adapter. The optional top-anchored reconstruction uses `python run_tower_anchor.py --config config/top-anchored.yaml` from `aitest/`. Set the checkpoint in that config before running.

## 🛠️ Data generation

To regenerate the QA annotations from the supplied scene metadata, run these commands from the repository root.

```bash
mkdir -p kubric/project/output/lowhigh
cp aitest/dataset/4level/images/full_benchmark_metadata_*.json kubric/project/output/lowhigh/
cd kubric
python project/qa.py
```

The generated QA files and statistics appear in `kubric/project/qa/`. See [Docker rendering](kubric/TRIVIEW_DOCKER.md) to generate the scenes from scratch.

## 📄 License

- The TriViewBench source code is licensed under [Apache-2.0](LICENSE).
- The dataset is licensed under [CC BY-SA 4.0](DATA_LICENSE.md), which also lists the KuBasic asset credits.
- The bundled Kubric source code retains its [upstream Apache-2.0 license](kubric/LICENSE).
